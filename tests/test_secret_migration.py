"""Umzug der Zugangsdaten in den Schlüsselbund beim Start (#101)."""

import json

from src import keyring_store, oauth_utils, secret_migration as sm, webhook_secrets as ws
from src.webhook_store import WebhookStore


def _token(tmp_path, **extra):
    path = tmp_path / "token.json"
    data = {"token": "ya29.a", "refresh_token": "1//r", "client_id": "c",
            "client_secret": "s", "token_uri": "https://oauth2.googleapis.com/token"}
    data.update(extra)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _store(tmp_path, *records):
    store = WebhookStore(str(tmp_path / "webhooks.json"))
    for r in records:
        store.save(r)
    return store


def _hook(hid="w1", name="Ziel", value="Bearer abc"):
    return {"id": hid, "name": name, "url": "https://example.org/h", "enabled": True,
            "payload": {"json": True, "pdf": False},
            "auth": {"mode": "header", "header": "Authorization", "value": value}}


def test_moves_token_and_webhooks(tmp_path, fake_keyring):
    fake_keyring()
    token = _token(tmp_path)
    store = _store(tmp_path, _hook())

    report = sm.migrate(str(token), store)

    assert report.token_moved and report.webhooks_moved == ("Ziel",)
    data = json.loads(token.read_text(encoding="utf-8"))
    assert "refresh_token" not in data and data["token"] == "ya29.a"
    assert data[oauth_utils.REFRESH_TOKEN_LOCATION] == "keyring"
    assert keyring_store.fetch(data[oauth_utils.REFRESH_TOKEN_KEY]) == "1//r"
    saved = store.get_all()[0]
    assert "value" not in saved["auth"] and ws.in_keyring(saved)
    assert keyring_store.fetch("webhook:w1") == "Bearer abc"


def test_nothing_to_move_never_touches_the_keyring(tmp_path, monkeypatch):
    """Ohne Klartext-Funde wird der Schlüsselbund gar nicht gefragt — sonst
    löste jeder normale Start auf macOS einen Keychain-Dialog aus."""
    calls = []
    monkeypatch.setattr(keyring_store, "put", lambda *a: calls.append(("put", a)))
    monkeypatch.setattr(keyring_store, "fetch", lambda *a: calls.append(("fetch", a)))
    report = sm.migrate(str(tmp_path / "token.json"), _store(tmp_path))
    assert not report.moved_anything and calls == []


def test_without_keyring_everything_stays(tmp_path, fake_keyring):
    fake_keyring(working=False)
    token = _token(tmp_path)
    before = token.read_bytes()
    store = _store(tmp_path, _hook())

    report = sm.migrate(str(token), store)

    assert not report.moved_anything
    assert token.read_bytes() == before
    assert store.get_all()[0]["auth"]["value"] == "Bearer abc"


def test_readback_mismatch_leaves_the_files(tmp_path, fake_keyring):
    fake_keyring(lie=True)
    token = _token(tmp_path)
    before = token.read_bytes()
    report = sm.migrate(str(token), _store(tmp_path))
    assert not report.token_moved and report.failures
    assert token.read_bytes() == before


def test_readback_mismatch_removes_the_unverified_entry(tmp_path, fake_keyring):
    fake = fake_keyring(lie=True)
    sm.migrate(str(_token(tmp_path)), _store(tmp_path, _hook()))
    assert fake.store == {}


def test_changed_token_between_check_and_write_is_not_moved(tmp_path, fake_keyring, monkeypatch):
    fake_keyring()
    token = _token(tmp_path)
    orig_fetch = keyring_store.fetch

    def fetch_and_rotate(key):
        value = orig_fetch(key)
        _token(tmp_path, refresh_token="1//rotiert")
        return value

    monkeypatch.setattr(keyring_store, "fetch", fetch_and_rotate)
    report = sm.migrate(str(token), _store(tmp_path))

    assert not report.token_moved
    assert json.loads(token.read_text(encoding="utf-8"))["refresh_token"] == "1//rotiert"


def test_partial_failure_still_moves_the_rest(tmp_path, fake_keyring, monkeypatch):
    fake_keyring()
    token = _token(tmp_path)
    store = _store(tmp_path, _hook())

    def broken_write(*a, **k):
        raise OSError("Platte voll")

    monkeypatch.setattr(sm, "write_token_json", broken_write)
    report = sm.migrate(str(token), store)

    assert not report.token_moved and report.webhooks_moved == ("Ziel",)
    assert "Google-Anmeldung" in report.failures
    assert json.loads(token.read_text(encoding="utf-8"))["refresh_token"] == "1//r"


def test_second_run_does_nothing(tmp_path, fake_keyring):
    fake_keyring()
    token = _token(tmp_path)
    store = _store(tmp_path, _hook())
    sm.migrate(str(token), store)
    assert sm.migrate(str(token), store) == sm.MigrationReport()


def test_crash_after_put_leaves_a_valid_file_and_is_retried(tmp_path, fake_keyring, monkeypatch):
    fake_keyring()
    token = _token(tmp_path)

    def crash(*a, **k):
        raise KeyboardInterrupt  # Abbruch zwischen Zurücklesen und Datei-Schreiben

    monkeypatch.setattr(sm, "write_token_json", crash)
    try:
        sm.migrate(str(token), None)
    except KeyboardInterrupt:
        pass
    assert json.loads(token.read_text(encoding="utf-8"))["refresh_token"] == "1//r"

    monkeypatch.setattr(sm, "write_token_json", oauth_utils.write_token_json)
    assert sm.migrate(str(token), None).token_moved


def test_forget_all_removes_token_webhook_and_smtp_entries(tmp_path, fake_keyring):
    from src.smtp_store import SmtpStore
    fake = fake_keyring()
    token = _token(tmp_path)
    store = _store(tmp_path, _hook())
    sm.migrate(str(token), store)                         # Token + Webhook im Schlüsselbund
    smtp = SmtpStore(str(tmp_path / "smtp.json"))
    smtp.save({"id": "s1", "name": "Firma", "enabled": True, "host": "smtp.example.org",
               "port": 587, "security": "starttls", "username": "u",
               "from_addr": "a@example.org", "recipient": "b@example.org",
               "password_location": "keyring"})
    keyring_store.set_secret("s1", "pw")

    sm.forget_all(str(tmp_path))

    assert fake.store == {}


def test_migration_reuses_a_key_the_file_already_carries(tmp_path, fake_keyring):
    """Nach einem Datei-Fallback trägt token.json ihren Schlüssel weiter —
    der Umzug überschreibt denselben Eintrag, statt einen neuen anzulegen."""
    fake = fake_keyring()
    fake.store[(keyring_store.service_for("google-oauth:k1"), "google-oauth:k1")] = "1//alt"
    token = _token(tmp_path, refresh_token_key="google-oauth:k1")

    assert sm.migrate(str(token), None).token_moved

    data = json.loads(token.read_text(encoding="utf-8"))
    assert data[oauth_utils.REFRESH_TOKEN_KEY] == "google-oauth:k1"
    assert fake.store == {(keyring_store.service_for("google-oauth:k1"), "google-oauth:k1"): "1//r"}


def test_forget_all_removes_the_entry_of_a_file_mode_token_with_key(tmp_path, fake_keyring):
    fake = fake_keyring()
    fake.store[(keyring_store.service_for("google-oauth:k1"), "google-oauth:k1")] = "1//r"
    _token(tmp_path, refresh_token_key="google-oauth:k1")

    sm.forget_all(str(tmp_path))

    assert fake.store == {}


def test_forget_all_without_files_is_quiet(tmp_path):
    sm.forget_all(str(tmp_path))


def test_notice_texts():
    title, text = sm.notice(sm.MigrationReport(token_moved=True, webhooks_moved=("A", "B")), "Windows")
    assert title == "Zugangsdaten im Schlüsselbund"
    assert text.startswith("Deine Google-Anmeldung und die Zugangsdaten von 2 Webhooks liegen jetzt")
    assert "macOS" not in text
    _t, only_token = sm.notice(sm.MigrationReport(token_moved=True), "Windows")
    assert only_token.startswith("Deine Google-Anmeldung liegt jetzt")
    _t, one_hook = sm.notice(sm.MigrationReport(webhooks_moved=("A",)), "Windows")
    assert one_hook.startswith("Die Zugangsdaten von 1 Webhook liegen jetzt")
    _t, mac = sm.notice(sm.MigrationReport(token_moved=True), "Darwin")
    assert "nach App-Updates" in mac
    assert sm.toast_text(sm.MigrationReport(token_moved=True)) == \
        "Zugangsdaten liegen jetzt im Schlüsselbund."


def test_forget_all_goes_on_when_webhooks_json_is_broken(tmp_path, fake_keyring):
    fake = fake_keyring()
    token = _token(tmp_path)
    sm.migrate(str(token), None)                          # Token im Schlüsselbund
    (tmp_path / "webhooks.json").write_text("kaputt", encoding="utf-8")

    sm.forget_all(str(tmp_path))

    assert fake.store == {}


# --- Race mit Bearbeiten/Löschen (Xveyn#173) --------------------------------
# Jeder Auslöser hängt an einer Stelle, die alter und neuer Ablauf gleich
# durchlaufen — sonst wäre der Test schon gegen den alten Code grün.

def _token_path(tmp_path):
    return str(tmp_path / "token.json")   # existiert nicht: nur Webhooks


def _before_move(monkeypatch, action):
    """`action` läuft, bevor _move_webhook den Webhook anfasst (nach dem
    Snapshot in migrate) — z. B. der Dialog speichert vorher."""
    orig = sm._move_webhook

    def wrapped(store, record):
        action()
        return orig(store, record)
    monkeypatch.setattr(sm, "_move_webhook", wrapped)


def _at_first_put(monkeypatch, action):
    """`action` läuft am Anfang des ersten keyring_store.put — also mitten
    im Umzug, bevor das Secret im Schlüsselbund liegt."""
    orig = keyring_store.put
    fired = {"done": False}

    def put(key, value):
        if not fired["done"]:
            fired["done"] = True
            action()
        return orig(key, value)
    monkeypatch.setattr(keyring_store, "put", put)


def _before_save(monkeypatch, action):
    """`action` läuft unmittelbar bevor der Umzug den Datensatz speichert
    (stored_in_keyring baut ihn, direkt vor save/save_if_unchanged)."""
    orig = ws.stored_in_keyring

    def stored_in_keyring(record):
        action()
        return orig(record)
    monkeypatch.setattr(ws, "stored_in_keyring", stored_in_keyring)


def test_new_secret_saved_by_dialog_is_not_overwritten(tmp_path, fake_keyring, monkeypatch):
    """Fall 2: der Dialog hat nach dem Start-Snapshot, aber vor dem Umzug
    dieses Webhooks ein neues Secret abgelegt. Alt: put(alt) überschrieb es."""
    fake_keyring()
    store = _store(tmp_path, _hook(value="Bearer alt"))

    def dialog_save():
        keyring_store.put(ws.keyring_key("w1"), "Bearer neu")
        store.save(ws.stored_in_keyring(_hook(value="Bearer neu")))
    _before_move(monkeypatch, dialog_save)

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == ()
    assert keyring_store.fetch("webhook:w1") == "Bearer neu"
    assert ws.in_keyring(store.get_all()[0])


def test_webhook_deleted_during_move_leaves_no_entry(tmp_path, fake_keyring, monkeypatch):
    """Fall 1 (das Issue): gelöscht, während der Umzug läuft. Alt: der
    Eintrag blieb verwaist, kein Codepfad erreicht ihn mehr."""
    fake = fake_keyring()
    store = _store(tmp_path, _hook())

    def delete():
        store.delete("w1")
        ws.forget_by_id("w1")
    _at_first_put(monkeypatch, delete)

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == ()
    assert store.get_all() == []
    assert fake.store == {}


def test_webhook_deleted_right_before_save_stays_deleted(tmp_path, fake_keyring, monkeypatch):
    """Fall 3: gelöscht unmittelbar vor dem Speichern. Alt: save legte den
    Webhook wieder an."""
    fake = fake_keyring()
    store = _store(tmp_path, _hook())
    _before_save(monkeypatch, lambda: store.delete("w1"))

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == ()
    assert store.get_all() == []
    assert fake.store == {}


def test_webhook_deleted_before_move_touches_no_keyring(tmp_path, fake_keyring, monkeypatch):
    fake = fake_keyring()
    store = _store(tmp_path, _hook())
    _before_move(monkeypatch, lambda: store.delete("w1"))

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == ()
    assert fake.store == {}


def test_failed_save_removes_the_entry_and_keeps_plaintext(tmp_path, fake_keyring, monkeypatch):
    fake = fake_keyring()
    store = _store(tmp_path, _hook())
    monkeypatch.setattr(store, "save_if_unchanged",
                        lambda *a: (_ for _ in ()).throw(OSError("voll")))

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == () and report.failures
    assert fake.store == {}
    assert store.get_all()[0]["auth"]["value"] == "Bearer abc"
    assert not ws.SECRETS_LOCK.locked()


def test_lock_is_held_during_put(tmp_path, fake_keyring, monkeypatch):
    fake_keyring()
    store = _store(tmp_path, _hook())
    seen = []
    orig = keyring_store.put

    def put(key, value):
        seen.append(ws.SECRETS_LOCK.locked())
        return orig(key, value)
    monkeypatch.setattr(keyring_store, "put", put)

    sm.migrate(_token_path(tmp_path), store)

    assert seen == [True]
    assert not ws.SECRETS_LOCK.locked()


def test_deleted_webhook_does_not_block_the_others(tmp_path, fake_keyring, monkeypatch):
    fake = fake_keyring()
    store = _store(tmp_path, _hook(), _hook(hid="w3", name="Zweites", value="Bearer z"))
    orig = sm._move_webhook

    def wrapped(s, record):
        if record["id"] == "w1":
            store.delete("w1")
        return orig(s, record)
    monkeypatch.setattr(sm, "_move_webhook", wrapped)

    report = sm.migrate(_token_path(tmp_path), store)

    assert report.webhooks_moved == ("Zweites",)
    assert list(fake.store.values()) == ["Bearer z"]


def test_forget_all_removes_the_mobile_keys_of_every_keyring_device(tmp_path, monkeypatch):
    removed = []
    monkeypatch.setattr("src.keyring_store.remove", lambda key: removed.append(key))
    (tmp_path / "mobile_keys.json").write_text(json.dumps({"schema_version": 1, "keys": {
        "phone-0001": {"location": "keyring"},
        "phone-0002": {"location": "file", "key": "A" * 43},
        "phone-0003": {"location": "keyring"}}}), encoding="utf-8")
    sm.forget_all(str(tmp_path))
    assert sorted(k for k in removed if k.startswith("mobile:")) == ["mobile:phone-0001", "mobile:phone-0003"]


def test_forget_all_survives_a_broken_mobile_keys_file(tmp_path, monkeypatch):
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    (tmp_path / "mobile_keys.json").write_text("{kaputt", encoding="utf-8")
    sm.forget_all(str(tmp_path))                     # wirft nicht


def _box_file(tmp_path, pending, device):
    (tmp_path / "mobile_box.json").write_text(json.dumps({
        "schema_version": 1,
        "pending": {"secret": pending, "created_at": "2026-11-03T10:00:00Z"},
        "devices": {"phone-0001": {"secret": device}}}), encoding="utf-8")


def test_forget_all_deletes_boxes(tmp_path, monkeypatch):
    from src.mobile_relay_codec import generate_box_secret
    pending, device = generate_box_secret(), generate_box_secret()
    _box_file(tmp_path, pending, device)
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    deleted = []
    monkeypatch.setattr("src.box_relay.delete_box", lambda s: deleted.append(s) or True)
    sm.forget_all(str(tmp_path))
    assert deleted == [pending, device]


def test_forget_all_survives_corrupt_box_file(tmp_path, monkeypatch):
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    calls = []
    monkeypatch.setattr("src.box_relay.delete_box", _recorder(calls, "Box"))
    (tmp_path / "mobile_box.json").write_text("{kaputt", encoding="utf-8")
    sm.forget_all(str(tmp_path))                     # wirft nicht
    assert calls == []


def test_forget_all_goes_on_when_delete_box_raises(tmp_path, monkeypatch):
    from src.mobile_relay_codec import generate_box_secret
    _box_file(tmp_path, generate_box_secret(), generate_box_secret())
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    calls = []

    def boom(s):
        calls.append(s)
        raise RuntimeError("x")

    monkeypatch.setattr("src.box_relay.delete_box", boom)
    sm.forget_all(str(tmp_path))
    assert len(calls) == 2


def _push_file(tmp_path, *secrets):
    from src.mobile_relay_store import MobileRelayStore
    relay = MobileRelayStore(str(tmp_path / "mobile_relay.json"))
    for index, secret in enumerate(secrets, start=1):
        relay.set(f"phone-{index:04d}", secret)


PUSH_A, PUSH_B = "P" * 43, "Q" * 43


def _recorder(calls, what):
    """Schreibt mit statt zu werfen: einen `AssertionError` finge der Catch-all des Abräumens
    als „nicht gelöscht“ ab, der Test bemerkte den Aufruf nie."""
    return lambda s: calls.append(what) or True


def test_forget_relay_stops_after_the_first_unreached_box_and_skips_the_push_devices(tmp_path, monkeypatch):
    """Nicht gelöscht (offline, Zeitüberschreitung, Fehlerstatus): die übrigen Boxen warten nicht
    je eine volle Frist, sondern zählen gleich als nicht gelöscht — die Push-Geräte ebenso, sie
    liegen auf demselben Relay (#606)."""
    from src.mobile_relay_codec import generate_box_secret
    _box_file(tmp_path, generate_box_secret(), generate_box_secret())
    _push_file(tmp_path, PUSH_A, PUSH_B)
    calls, pushed = [], []
    monkeypatch.setattr("src.box_relay.delete_box", lambda s: calls.append(s) and False)
    monkeypatch.setattr("src.push_relay.delete_device", _recorder(pushed, "Push-Gerät"))

    missed = sm.forget_relay(str(tmp_path))

    assert len(calls) == 1 and pushed == []
    assert (missed.missed_boxes, missed.missed_devices) == (2, 2)


def test_forget_relay_deletes_the_push_devices_after_the_boxes(tmp_path, monkeypatch):
    from src.mobile_relay_codec import generate_box_secret
    pending, device = generate_box_secret(), generate_box_secret()
    _box_file(tmp_path, pending, device)
    _push_file(tmp_path, PUSH_A, PUSH_B)
    calls = []
    monkeypatch.setattr("src.box_relay.delete_box", lambda s: calls.append(("box", s)) or True)
    monkeypatch.setattr("src.push_relay.delete_device", lambda s: calls.append(("push", s)) or True)

    missed = sm.forget_relay(str(tmp_path))

    assert calls[:2] == [("box", pending), ("box", device)]
    assert sorted(calls[2:]) == [("push", PUSH_A), ("push", PUSH_B)]
    assert missed == sm.RelayCleanup(missed_boxes=0, missed_devices=0, devices=2)


def test_forget_relay_stops_after_the_first_unreached_push_device(tmp_path, monkeypatch):
    _push_file(tmp_path, PUSH_A, PUSH_B)
    calls = []
    monkeypatch.setattr("src.push_relay.delete_device", lambda s: calls.append(s) and False)

    missed = sm.forget_relay(str(tmp_path))

    assert len(calls) == 1
    assert (missed.missed_boxes, missed.missed_devices) == (0, 2)


def test_forget_relay_goes_on_when_delete_device_raises(tmp_path, monkeypatch):
    _push_file(tmp_path, PUSH_A, PUSH_B)
    calls = []

    def boom(s):
        calls.append(s)
        raise RuntimeError("x")

    monkeypatch.setattr("src.push_relay.delete_device", boom)

    missed = sm.forget_relay(str(tmp_path))

    assert len(calls) == 2 and missed.missed_devices == 2


def test_forget_relay_survives_a_corrupt_push_file_without_network(tmp_path, monkeypatch):
    (tmp_path / "mobile_relay.json").write_text("{kaputt", encoding="utf-8")
    pushed = []
    monkeypatch.setattr("src.push_relay.delete_device", _recorder(pushed, "Push-Gerät"))

    missed = sm.forget_relay(str(tmp_path))                 # wirft nicht

    assert (missed.missed_boxes, missed.missed_devices) == (0, 0) and pushed == []


def test_forget_relay_goes_on_when_a_store_cannot_be_read(tmp_path, monkeypatch):
    from src.mobile_relay_codec import generate_box_secret
    box = generate_box_secret()
    _box_file(tmp_path, box, box)
    _push_file(tmp_path, PUSH_A)

    def broken(path):
        raise RuntimeError("fremdes Format")

    monkeypatch.setattr(sm, "MobileRelayStore", broken)
    boxes, pushed = [], []
    monkeypatch.setattr("src.box_relay.delete_box", _recorder(boxes, "Box"))
    monkeypatch.setattr("src.push_relay.delete_device", _recorder(pushed, "Push-Gerät"))

    assert sm.forget_relay(str(tmp_path)) == sm.RelayCleanup(0, 0, 0)
    assert len(boxes) == 1 and pushed == []


def test_forget_relay_without_files_makes_no_network_call(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("src.box_relay.delete_box", _recorder(calls, "Box"))
    monkeypatch.setattr("src.push_relay.delete_device", _recorder(calls, "Push-Gerät"))

    assert sm.forget_relay(str(tmp_path)) == sm.RelayCleanup(0, 0, 0)
    assert calls == []


def test_forget_relay_logs_no_secret(tmp_path, monkeypatch, caplog):
    _push_file(tmp_path, PUSH_A)
    monkeypatch.setattr("src.push_relay.delete_device", lambda s: False)

    with caplog.at_level("DEBUG"):
        sm.forget_relay(str(tmp_path))

    assert PUSH_A not in caplog.text


def test_forget_all_deletes_the_push_devices_for_the_uninstaller(tmp_path, monkeypatch):
    """`--forget-secrets` (Windows-Deinstaller) löscht auch die Push-Geräte am Relay (#606)."""
    _push_file(tmp_path, PUSH_A)
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    deleted = []
    monkeypatch.setattr("src.push_relay.delete_device", lambda s: deleted.append(s) or True)

    sm.forget_all(str(tmp_path))

    assert deleted == [PUSH_A]


def test_forget_all_without_relay_flag_skips_boxes_and_push_devices(tmp_path, monkeypatch):
    from src.mobile_relay_codec import generate_box_secret
    _box_file(tmp_path, generate_box_secret(), generate_box_secret())
    _push_file(tmp_path, PUSH_A)
    monkeypatch.setattr("src.keyring_store.remove", lambda key: None)
    calls = []
    monkeypatch.setattr("src.box_relay.delete_box", _recorder(calls, "Box"))
    monkeypatch.setattr("src.push_relay.delete_device", _recorder(calls, "Push-Gerät"))

    sm.forget_all(str(tmp_path), relay=False)

    assert calls == []


def test_forget_all_counts_the_entries_that_may_remain(tmp_path, monkeypatch):
    """#605: Token, ein Webhook, ein SMTP-Konto und zwei Handys, davon scheitern drei."""
    from src.smtp_store import SmtpStore
    _token(tmp_path, refresh_token_key="google-oauth:k1")
    _store(tmp_path, dict(_hook(), auth={"mode": "header", "header": "Authorization",
                                        ws.SECRET_LOCATION: "keyring"}))
    SmtpStore(str(tmp_path / "smtp.json")).save({
        "id": "s1", "name": "Firma", "enabled": True, "host": "smtp.example.org", "port": 587,
        "security": "starttls", "username": "u", "from_addr": "a@example.org",
        "recipient": "b@example.org", "password_location": "keyring"})
    (tmp_path / "mobile_keys.json").write_text(json.dumps({"schema_version": 1, "keys": {
        "phone-0001": {"location": "keyring"}, "phone-0002": {"location": "keyring"}}}),
        encoding="utf-8")
    stays = {"google-oauth:k1", "mobile:phone-0002"}
    monkeypatch.setattr(keyring_store, "remove", lambda key: key not in stays)
    monkeypatch.setattr(keyring_store, "delete_secret", lambda record_id: False)

    assert sm.forget_all(str(tmp_path), relay=False) == 3


def test_forget_all_counts_nothing_when_every_entry_is_gone(tmp_path, fake_keyring):
    fake = fake_keyring()
    fake.store[(keyring_store.service_for("google-oauth:k1"), "google-oauth:k1")] = "1//r"
    _token(tmp_path, refresh_token_key="google-oauth:k1")

    assert sm.forget_all(str(tmp_path), relay=False) == 0
    assert fake.store == {}
