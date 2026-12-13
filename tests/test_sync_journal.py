import json
import os

import pytest

from src import sync, sync_journal
from src.conflicts_store import ConflictsStore
from src.settings import Settings
from src.storage import Storage


def _stores(tmp_path):
    storage = Storage(str(tmp_path / "zeiterfassung.json"), device_id="A")
    settings = Settings(str(tmp_path / "settings.json"))
    conflicts = ConflictsStore(str(tmp_path / "conflicts.json"))
    return storage, settings, conflicts


def _merged_doc():
    return {
        "schema_version": 4,
        "entries": {
            "2026-05-14": {
                "slots": [{"start": "08:00", "end": "16:00", "pause": 30, "kategorie": ""}],
                "modified_at": "2026-05-14T10:00:00Z", "device_id": "A", "deleted": False,
            }
        },
        "settings": {
            "recipient": {"value": "a@b.de", "modified_at": "2026-05-14T10:00:00Z",
                          "device_id": "A"},
        },
        "conflicts": [{"id": "c1", "kind": "entry", "key": "2026-05-14",
                       "candidates": [], "resolved": True, "resolution": None,
                       "resolved_at": "2026-05-14T10:00:00Z", "resolved_by": "A"}],
        "meta": {"gc_watermark": "2026-05-10T00:00:00Z"},
    }


def test_journaled_apply_writes_all_stores_and_removes_journal(tmp_path):
    storage, settings, conflicts = _stores(tmp_path)
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)

    sync_journal.apply_merged_doc_journaled(_merged_doc(), storage, settings, conflicts, journal)

    assert not os.path.exists(journal)          # Journal nach Erfolg gelöscht
    assert "2026-05-14" in storage.get_all_raw()
    assert settings.get("recipient") == "a@b.de"
    assert settings.get("gc_watermark") == "2026-05-10T00:00:00Z"
    assert conflicts.get_all() == _merged_doc()["conflicts"]


def test_recover_is_noop_without_journal(tmp_path):
    storage, settings, conflicts = _stores(tmp_path)
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)
    assert sync_journal.recover_pending_apply(journal, storage, settings, conflicts) is False


def test_recover_applies_leftover_journal(tmp_path):
    storage, settings, conflicts = _stores(tmp_path)
    journal = tmp_path / sync_journal.JOURNAL_FILENAME
    journal.write_text(json.dumps(_merged_doc()), encoding="utf-8")

    recovered = sync_journal.recover_pending_apply(str(journal), storage, settings, conflicts)

    assert recovered is True
    assert "2026-05-14" in storage.get_all_raw()
    assert settings.get("gc_watermark") == "2026-05-10T00:00:00Z"
    assert not journal.exists()               # Journal nach Recovery gelöscht


def test_crash_during_apply_leaves_journal_then_recovers(tmp_path, monkeypatch):
    # Crash mitten in apply_merged_doc: der dritte Write (conflicts) wirft.
    storage, settings, conflicts = _stores(tmp_path)
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)

    def boom(*_a, **_k):
        raise RuntimeError("simulierter Crash vor dem letzten Write")
    monkeypatch.setattr(conflicts, "save_all", boom)

    with pytest.raises(RuntimeError):
        sync_journal.apply_merged_doc_journaled(_merged_doc(), storage, settings, conflicts, journal)

    assert os.path.exists(journal)                 # Journal überlebt den Crash
    assert settings.get("gc_watermark") == ""      # Write 4 kam nicht mehr dran (inkonsistent)

    # „Neustart": frische Stores lesen den partiellen Disk-Stand, Recovery holt nach.
    storage2, settings2, conflicts2 = _stores(tmp_path)
    assert settings2.get("gc_watermark") == ""     # partieller Stand auf Platte
    recovered = sync_journal.recover_pending_apply(journal, storage2, settings2, conflicts2)

    assert recovered is True
    assert settings2.get("gc_watermark") == "2026-05-10T00:00:00Z"  # jetzt konsistent
    assert conflicts2.get_all() == _merged_doc()["conflicts"]
    assert not os.path.exists(journal)


def test_recover_discards_unreadable_journal(tmp_path):
    storage, settings, conflicts = _stores(tmp_path)
    journal = tmp_path / sync_journal.JOURNAL_FILENAME
    journal.write_text("not json{{{", encoding="utf-8")

    recovered = sync_journal.recover_pending_apply(str(journal), storage, settings, conflicts)

    assert recovered is False
    assert not journal.exists()               # kaputtes Journal verworfen


def test_recover_pending_apply_restores_sick_days(tmp_path):
    from src.sick_days import SickStore
    storage, settings, conflicts = _stores(tmp_path)
    sick = SickStore(str(tmp_path / "sick.json"), device_id="A")
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)
    doc = _merged_doc()
    doc["sick"] = {"2026-03-02": {"minutes": 480, "modified_at": "2026-03-02T10:00:00Z",
                                  "device_id": "A", "deleted": False}}
    with open(journal, "w", encoding="utf-8") as f:
        json.dump(doc, f)

    assert sync_journal.recover_pending_apply(
        journal, storage, settings, conflicts, sick_store=sick) is True

    assert sick.day_minutes() == {"2026-03-02": 480}
    assert not os.path.exists(journal)


# --- Ein liegengebliebenes Journal überschreibt nichts Neueres (#638) ---------------------------

SLOT = {"start": "08:00", "end": "16:00", "pause": 30, "kategorie": ""}
LAST_PULL = "2026-05-01T00:00:00Z"


def _all_stores(tmp_path):
    from src.sick_days import SickStore
    storage, settings, conflicts = _stores(tmp_path)
    settings.device_id_for_sync = "A"
    return storage, settings, conflicts, SickStore(str(tmp_path / "sick.json"), device_id="A")


def _entry(start, stamp, device, deleted=False):
    return {"slots": [] if deleted else [dict(SLOT, start=start)], "modified_at": stamp,
            "device_id": device, "deleted": deleted}


def _sick(minutes, stamp, device="B", deleted=False):
    return {"minutes": minutes, "modified_at": stamp, "device_id": device, "deleted": deleted}


def _before_the_sync(tmp_path):
    """Gerät A vor einem Pull und das Merge-Ergebnis mit Gerät B: ein Konflikt am 04.05., ein neuer und
    ein gelöschter Tag, ein erledigter Tombstone, Einstellung und Krankheitstag von B."""
    storage, settings, conflicts, sick = _all_stores(tmp_path)
    storage.apply_merge({
        "2026-04-01": _entry("06:00", "2026-04-02T10:00:00Z", "A", deleted=True),
        "2026-05-04": _entry("07:00", "2026-05-04T10:00:00Z", "A"),
        "2026-05-05": _entry("07:00", "2026-04-20T10:00:00Z", "A"),
        "2026-05-06": _entry("07:00", "2026-05-06T10:00:00Z", "A")})
    settings.set("last_pull_at", LAST_PULL)
    remote = {
        "schema_version": sync.SCHEMA_VERSION,
        "entries": {"2026-05-04": _entry("09:00", "2026-05-04T11:00:00Z", "B"),
                    "2026-05-05": _entry("", "2026-05-05T10:00:00Z", "B", deleted=True),
                    "2026-05-07": _entry("09:00", "2026-05-07T10:00:00Z", "B")},
        "settings": {"recipient": {"value": "b@b.de", "modified_at": "2026-05-04T10:00:00Z",
                                   "device_id": "B"}},
        "conflicts": [], "sick": {"2026-05-08": _sick(480, "2026-05-08T10:00:00Z")},
        "meta": {"gc_watermark": "2026-04-15T00:00:00Z"}}
    merged = sync.merge(sync.build_local_doc(storage, settings, conflicts, sick_store=sick), remote,
                        LAST_PULL)
    return merged, (storage, settings, conflicts, sick)


def _state(stores):
    storage, settings, conflicts, sick = stores
    return {"entries": storage.get_all_raw(), "settings": settings.get_synced_doc(),
            "conflicts": conflicts.get_all(), "sick": sick.get_all_raw(),
            "watermark": settings.get("gc_watermark")}


def _recover(tmp_path):
    """Neustart: frische Stores von der Platte, dann die Erholung."""
    storage, settings, conflicts, sick = _all_stores(tmp_path)
    recovered = sync_journal.recover_pending_apply(
        str(tmp_path / sync_journal.JOURNAL_FILENAME), storage, settings, conflicts, sick_store=sick)
    return recovered, _state(_all_stores(tmp_path))


def _apply(tmp_path, merged, stores):
    storage, settings, conflicts, sick = stores
    sync_journal.apply_merged_doc_journaled(merged, storage, settings, conflicts,
                                            str(tmp_path / sync_journal.JOURNAL_FILENAME), sick_store=sick)


# Die Schreibvorgänge von `sync.apply_merged_doc` in ihrer Reihenfolge: (Store, Methode).
WRITES = [(0, "apply_merge"), (1, "apply_synced"), (2, "save_all"), (3, "apply_merge"), (1, "set_many")]


def _abort_at(monkeypatch, stores, step):
    store, method = WRITES[step]

    def locked(*_args, **_kwargs):
        raise PermissionError(13, "gesperrt", "store.json")
    monkeypatch.setattr(stores[store], method, locked)


@pytest.mark.parametrize("step", range(len(WRITES)))
def test_recovery_reaches_the_state_of_an_uninterrupted_apply(tmp_path, monkeypatch, step):
    (tmp_path / "ganz").mkdir()
    (tmp_path / "abbruch").mkdir()
    merged, whole = _before_the_sync(tmp_path / "ganz")
    _apply(tmp_path / "ganz", merged, whole)
    _, broken = _before_the_sync(tmp_path / "abbruch")
    _abort_at(monkeypatch, broken, step)
    with pytest.raises(PermissionError):
        _apply(tmp_path / "abbruch", merged, broken)

    recovered, state = _recover(tmp_path / "abbruch")

    assert recovered is True
    assert state == _state(_all_stores(tmp_path / "ganz"))
    assert len(state["conflicts"]) == 1                       # der echte Konflikt, nicht doppelt
    assert "2026-04-01" not in state["entries"]               # erledigter Tombstone bleibt weg


@pytest.mark.parametrize("step", range(len(WRITES)))
def test_recovery_keeps_what_was_entered_after_the_aborted_apply(tmp_path, monkeypatch, step):
    """Die App lief nach dem Abbruch weiter: neue, geänderte und gelöschte Tage bleiben, wie sie sind."""
    merged, stores = _before_the_sync(tmp_path)
    with monkeypatch.context() as patch:
        _abort_at(patch, stores, step)
        with pytest.raises(PermissionError):
            _apply(tmp_path, merged, stores)
    storage, settings, _conflicts, sick = stores
    storage.save("2026-12-01", [SLOT])
    storage.save("2026-05-04", [dict(SLOT, start="10:00")])
    storage.delete("2026-05-06")
    settings.set_synced("recipient", "neu@a.de")
    sick.save_range({"2026-12-02": 300})

    recovered, state = _recover(tmp_path)

    assert recovered is True
    assert state["entries"]["2026-12-01"]["slots"][0]["start"] == "08:00"
    assert state["entries"]["2026-05-04"]["slots"][0]["start"] == "10:00"
    assert state["entries"]["2026-05-06"]["deleted"] is True
    assert state["settings"]["recipient"]["value"] == "neu@a.de"
    assert state["sick"]["2026-12-02"]["minutes"] == 300
    assert state["entries"]["2026-05-07"]["device_id"] == "B"                     # und der Abgleich ist nachgeholt
    assert state["sick"]["2026-05-08"]["minutes"] == 480
    assert [c["id"] for c in state["conflicts"]] == [c["id"] for c in merged["conflicts"]]


def test_a_day_stripped_by_a_compaction_elsewhere_does_not_return(tmp_path, monkeypatch):
    """Self-Heal des Merges: der Tag fehlt im Journal, weil ihn ein anderes Gerät gelöscht und
    kompaktiert hat; im noch nicht angewandten Store steht er lebend."""
    storage, settings, conflicts, sick = stores = _all_stores(tmp_path)
    storage.apply_merge({"2026-05-04": _entry("07:00", "2026-05-04T10:00:00Z", "A")})
    settings.set("last_pull_at", "2026-05-05T00:00:00Z")
    remote = {"schema_version": sync.SCHEMA_VERSION, "entries": {}, "settings": {}, "conflicts": [],
              "meta": {"gc_watermark": "2026-06-01T00:00:00Z"}}
    merged = sync.merge(sync.build_local_doc(storage, settings, conflicts, sick_store=sick), remote,
                        "2026-05-05T00:00:00Z")
    assert merged["entries"] == {}
    _abort_at(monkeypatch, stores, 0)
    with pytest.raises(PermissionError):
        _apply(tmp_path, merged, stores)

    _, state = _recover(tmp_path)

    assert state["entries"] == {}


def _deleted_day(tmp_path, *, local, remote, conflicts=(), last_pull):
    """Merge-Ergebnis, in dem der 04.05. weg ist, weil seine Löschung unter dem Watermark liegt."""
    storage, settings, store, sick = stores = _all_stores(tmp_path)
    storage.apply_merge({"2026-05-04": local})
    store.save_all(list(conflicts))
    settings.set_many({"last_pull_at": last_pull, "gc_watermark": ""})
    doc = {"schema_version": sync.SCHEMA_VERSION, "entries": remote, "settings": {}, "conflicts": [],
           "meta": {"gc_watermark": "2026-06-01T00:00:00Z"}}
    merged = sync.merge(sync.build_local_doc(storage, settings, store, sick_store=sick), doc, last_pull)
    assert merged["entries"] == {} and merged["conflicts"] == []
    return merged, stores


def test_a_deletion_below_the_watermark_is_not_undone(tmp_path, monkeypatch):
    """Der Tombstone fiel beim Merge schon weg. Der lebende Tag im Store ist älter als das Watermark,
    also keine spätere Eingabe."""
    merged, stores = _deleted_day(
        tmp_path, local=_entry("07:00", "2026-05-04T10:00:00Z", "A"),
        remote={"2026-05-04": _entry("", "2026-05-05T10:00:00Z", "B", deleted=True)},
        last_pull="2026-06-02T00:00:00Z")
    _abort_at(monkeypatch, stores, 0)
    with pytest.raises(PermissionError):
        _apply(tmp_path, merged, stores)

    _, state = _recover(tmp_path)

    assert state["entries"] == {}


@pytest.mark.parametrize("step", range(len(WRITES)))
def test_an_old_resolution_does_not_bring_a_deleted_day_back(tmp_path, monkeypatch, step):
    """Konflikt gelöst, Tag danach gelöscht, beides kompaktiert: im Journal fehlen Tag und Konflikt,
    in `conflicts.json` steht die Auflösung nach dem Abbruch noch."""
    resolved = {"id": "c1", "kind": "entry", "key": "2026-05-04", "candidates": [],
                "detected_at": "2026-05-04T10:00:00Z", "resolved": True,
                "resolution": {"slots": [SLOT], "deleted": False},
                "resolved_at": "2026-05-04T11:00:00Z", "resolved_by": "A"}
    merged, stores = _deleted_day(
        tmp_path, local=_entry("", "2026-05-05T10:00:00Z", "A", deleted=True), remote={},
        conflicts=[resolved], last_pull="2026-05-06T00:00:00Z")
    merged["sick"] = {"2026-05-08": _sick(480, "2026-05-08T10:00:00Z")}
    _abort_at(monkeypatch, stores, step)
    with pytest.raises(PermissionError):
        _apply(tmp_path, merged, stores)

    _, state = _recover(tmp_path)

    assert state["entries"] == {} and state["conflicts"] == []


def test_a_journal_that_cannot_be_deleted_does_not_fail_the_sync(tmp_path, monkeypatch, caplog):
    merged, stores = _before_the_sync(tmp_path)
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)
    real_remove = os.remove

    def locked(path, *args, **kwargs):
        if os.fspath(path) == journal:
            raise PermissionError(13, "gesperrt", journal)
        return real_remove(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "remove", locked)
        _apply(tmp_path, merged, stores)                      # kein Fehler: alles ist angewandt
    assert os.path.exists(journal)
    assert "nicht löschbar" in caplog.text
    stores[0].save("2026-12-01", [SLOT])

    _, state = _recover(tmp_path)

    assert "2026-12-01" in state["entries"]
    assert not os.path.exists(journal)


def test_a_locked_journal_is_reported_and_left_alone(tmp_path, monkeypatch):
    """Gesperrt ist nicht kaputt: der Aufrufer entscheidet über einen zweiten Versuch."""
    storage, settings, conflicts = _stores(tmp_path)
    journal = tmp_path / sync_journal.JOURNAL_FILENAME
    journal.write_text(json.dumps(_merged_doc()), encoding="utf-8")

    def locked(*_args, **_kwargs):
        raise PermissionError(13, "gesperrt", str(journal))
    with monkeypatch.context() as patch:
        patch.setattr(sync_journal, "open", locked, raising=False)
        with pytest.raises(PermissionError):
            sync_journal.recover_pending_apply(str(journal), storage, settings, conflicts)

    assert json.loads(journal.read_text(encoding="utf-8")) == _merged_doc()
    assert sync_journal.recover_pending_apply(str(journal), storage, settings, conflicts) is True


@pytest.mark.parametrize("content", ["[]", "null", '{"entries": {"2026-05-14": {"slots": []}}}',
                                     '{"entries": {}, "conflicts": [{}]}'])
def test_a_journal_without_the_shape_of_a_sync_doc_is_discarded(tmp_path, content):
    storage, settings, conflicts = _stores(tmp_path)
    storage.save("2026-12-01", [SLOT])
    journal = tmp_path / sync_journal.JOURNAL_FILENAME
    journal.write_text(content, encoding="utf-8")

    assert sync_journal.recover_pending_apply(str(journal), storage, settings, conflicts) is False

    assert "2026-12-01" in storage.get_all_raw()
    assert not journal.exists()
