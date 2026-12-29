import json as _json
import threading

import pytest

from src import sync
from src.conflicts_store import ConflictsStore
from src.devices import device_label
from src.settings import Settings
from src.storage import Storage
from src.sync import (
    _merge_one, apply_merged_doc, build_local_doc, merge, resolve_conflict,
    validate_remote_doc,
)


def _e(start, end, pause, modified_at, device_id="d", deleted=False):
    slots = [] if deleted else [{"start": start, "end": end, "pause": pause, "kategorie": ""}]
    return {
        "slots": slots,
        "modified_at": modified_at, "device_id": device_id, "deleted": deleted,
    }


from tests.conftest import ist_slot as _slot  # geteilte Ist-Zeit-Factory (Audit N22)


def test_merge_one_local_only_keeps_local():
    local = _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z")
    merged, conflict = _merge_one(local, None, "2026-05-13T00:00:00Z")
    assert merged is local
    assert conflict is None


def test_merge_one_remote_only_keeps_remote():
    remote = _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")
    merged, conflict = _merge_one(None, remote, "2026-05-13T00:00:00Z")
    assert merged is remote
    assert conflict is None


def test_merge_one_equal_values_no_conflict():
    e1 = _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z")
    e2 = _e("08:00", "16:00", 30, "2026-05-14T11:00:00Z")
    merged, conflict = _merge_one(e1, e2, "2026-05-13T00:00:00Z")
    assert conflict is None
    # bei gleichen Values darf irgendeine Seite gewinnen, aber kein Conflict
    assert merged["slots"][0]["start"] == "08:00"


def test_merge_one_only_local_changed_no_conflict():
    """remote.modified_at < last_pull_at: nur local hat sich geändert, kein Conflict."""
    local = _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")  # changed after last_pull
    remote = _e("08:00", "16:00", 30, "2026-05-10T00:00:00Z")  # before last_pull
    merged, conflict = _merge_one(local, remote, "2026-05-13T00:00:00Z")
    assert conflict is None
    assert merged is local


def test_merge_one_only_remote_changed_no_conflict():
    local = _e("08:00", "16:00", 30, "2026-05-10T00:00:00Z")
    remote = _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")
    merged, conflict = _merge_one(local, remote, "2026-05-13T00:00:00Z")
    assert conflict is None
    assert merged is remote


def test_merge_one_both_changed_creates_conflict():
    local = _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z", device_id="A")
    remote = _e("09:00", "17:00", 30, "2026-05-14T11:00:00Z", device_id="B")
    merged, conflict = _merge_one(local, remote, "2026-05-13T00:00:00Z")
    assert conflict is not None
    assert conflict["kind"] == "entry"
    # provisorischer Wert = jüngerer (LWW)
    assert merged is remote
    # Beide Kandidaten im Conflict
    candidate_devices = sorted(c["device_id"] for c in conflict["candidates"])
    assert candidate_devices == ["A", "B"]


# --- Task 2.2: Tombstone tests ---

def test_merge_one_tombstone_wins_when_only_remote_changed():
    local = _e("08:00", "16:00", 30, "2026-05-01T10:00:00Z")  # before last_pull
    remote = _e(None, None, None, "2026-05-14T10:00:00Z", deleted=True)
    merged, conflict = _merge_one(local, remote, "2026-05-10T00:00:00Z")
    assert merged is remote
    assert merged["deleted"] is True
    assert conflict is None


def test_merge_one_tombstone_vs_edit_creates_conflict_when_both_changed():
    local = _e("08:00", "16:00", 30, "2026-05-14T09:00:00Z")
    remote = _e(None, None, None, "2026-05-14T10:00:00Z", deleted=True)
    merged, conflict = _merge_one(local, remote, "2026-05-13T00:00:00Z")
    assert conflict is not None
    # LWW: jüngerer gewinnt provisorisch
    assert merged is remote


# --- Task 2.3: merge() for Entries ---

def _doc(entries=None, settings=None, conflicts=None):
    return {
        "schema_version": 1,
        "entries": entries or {},
        "settings": settings or {},
        "conflicts": conflicts or [],
    }


def test_merge_empty_docs_returns_empty():
    merged = merge(_doc(), _doc(), "2026-05-13T00:00:00Z")
    assert merged["entries"] == {}
    assert merged["settings"] == {}
    assert merged["conflicts"] == []


def test_merge_local_only_entry_preserved():
    local = _doc(entries={"2026-05-14": _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z")})
    merged = merge(local, _doc(), "2026-05-13T00:00:00Z")
    assert "2026-05-14" in merged["entries"]


def test_merge_remote_only_entry_added():
    remote = _doc(entries={"2026-05-14": _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")})
    merged = merge(_doc(), remote, "2026-05-13T00:00:00Z")
    assert merged["entries"]["2026-05-14"]["slots"][0]["start"] == "09:00"


def test_merge_conflict_creates_conflict_object():
    local = _doc(entries={"D": _e("08:00", "16:00", 30, "2026-05-14T09:00:00Z", "A")})
    remote = _doc(entries={"D": _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z", "B")})
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    assert len(merged["conflicts"]) == 1
    c = merged["conflicts"][0]
    assert c["kind"] == "entry"
    assert c["key"] == "D"
    assert c["resolved"] is False


def test_merge_no_conflict_when_only_one_side_changed():
    local = _doc(entries={"D": _e("08:00", "16:00", 30, "2026-05-01T09:00:00Z")})
    remote = _doc(entries={"D": _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")})
    merged = merge(local, remote, "2026-05-10T00:00:00Z")
    assert merged["conflicts"] == []
    assert merged["entries"]["D"]["slots"][0]["start"] == "09:00"


# --- Task 2.4: merge() for Settings (Whitelist) ---

def _s(value, modified_at, device_id="d"):
    return {"value": value, "modified_at": modified_at, "device_id": device_id}


def test_merge_setting_local_only():
    local = _doc(settings={"recipient": _s("a@b.de", "2026-05-14T10:00:00Z")})
    merged = merge(local, _doc(), "2026-05-13T00:00:00Z")
    assert merged["settings"]["recipient"]["value"] == "a@b.de"


def test_merge_setting_conflict_creates_setting_conflict():
    local = _doc(settings={
        "recipient": _s("a@b.de", "2026-05-14T09:00:00Z", "A"),
    })
    remote = _doc(settings={
        "recipient": _s("x@y.de", "2026-05-14T10:00:00Z", "B"),
    })
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    assert len(merged["conflicts"]) == 1
    assert merged["conflicts"][0]["kind"] == "setting"
    assert merged["conflicts"][0]["key"] == "recipient"


def test_merge_setting_ignores_non_whitelisted():
    """Settings außerhalb der SYNCED_SETTING_KEYS werden im Merge ignoriert."""
    local = _doc(settings={"autostart": _s(True, "2026-05-14T10:00:00Z")})
    remote = _doc(settings={"autostart": _s(False, "2026-05-14T11:00:00Z")})
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    assert "autostart" not in merged["settings"]


# --- Task 2.5: Conflict-list merge + idempotency ---

def _conflict(id_, key="D", kind="entry", resolved=False,
              resolution=None, resolved_at=None, resolved_by=None,
              candidates=None):
    return {
        "id": id_, "kind": kind, "key": key,
        "candidates": candidates or [],
        "detected_at": "2026-05-14T10:00:00Z",
        "resolved": resolved, "resolution": resolution,
        "resolved_at": resolved_at, "resolved_by": resolved_by,
    }


def test_merge_conflicts_union_by_id():
    local = _doc(conflicts=[_conflict("c-1"), _conflict("c-2")])
    remote = _doc(conflicts=[_conflict("c-2"), _conflict("c-3")])
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    ids = sorted(c["id"] for c in merged["conflicts"])
    assert ids == ["c-1", "c-2", "c-3"]


def test_merge_conflicts_resolved_wins_over_unresolved():
    """Wenn dasselbe Konflikt-ID auf einer Seite resolved ist, gilt resolved."""
    resolved = _conflict("c-1", resolved=True,
                         resolution={"slots": [_slot("08:00", "16:00", 30)]},
                         resolved_at="2026-05-14T11:00:00Z",
                         resolved_by="A")
    unresolved = _conflict("c-1", resolved=False)
    merged = merge(_doc(conflicts=[resolved]), _doc(conflicts=[unresolved]),
                    "2026-05-13T00:00:00Z")
    assert len(merged["conflicts"]) == 1
    assert merged["conflicts"][0]["resolved"] is True


def test_merge_conflicts_lww_on_resolved_at_when_both_resolved():
    c_a = _conflict("c-1", resolved=True,
                    resolution={"slots": [_slot("08:00", "16:00", 30)]}, resolved_at="2026-05-14T11:00:00Z",
                    resolved_by="A")
    c_b = _conflict("c-1", resolved=True,
                    resolution={"slots": [_slot("09:00", "17:00", 30)]}, resolved_at="2026-05-14T12:00:00Z",
                    resolved_by="B")
    merged = merge(_doc(conflicts=[c_a]), _doc(conflicts=[c_b]), "2026-05-13T00:00:00Z")
    assert len(merged["conflicts"]) == 1
    assert merged["conflicts"][0]["resolved_by"] == "B"


def test_merge_idempotent_does_not_duplicate_unresolved_conflict():
    """Bei wiederholtem merge mit denselben Inputs entsteht kein zweiter Eintrag."""
    local = _doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-14T09:00:00Z", "A")},
        conflicts=[_conflict("c-1", key="D",
                              candidates=[_e("08:00", "16:00", 30, "2026-05-14T09:00:00Z", "A"),
                                          _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z", "B")])],
    )
    remote = _doc(entries={"D": _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z", "B")})
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    # Conflict für D existiert schon → kein neuer
    entry_conflicts_for_d = [c for c in merged["conflicts"]
                              if c["kind"] == "entry" and c["key"] == "D"]
    assert len(entry_conflicts_for_d) == 1
    assert entry_conflicts_for_d[0]["id"] == "c-1"


# --- Task 2.6: Resolution-Propagation ---

def test_merge_applies_resolved_conflict_to_entry():
    """Resolved Konflikt aktualisiert merged.entries auf die Resolution."""
    resolved = _conflict("c-1", key="D",
                         resolved=True,
                         resolution={"slots": [_slot("10:00", "18:00", 30)]},
                         resolved_at="2026-05-14T12:00:00Z",
                         resolved_by="A")
    local = _doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-14T11:00:00Z")},
        conflicts=[resolved],
    )
    remote = _doc(entries={"D": _e("09:00", "17:00", 30, "2026-05-14T10:00:00Z")})
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    e = merged["entries"]["D"]
    assert e["slots"][0]["start"] == "10:00"
    assert e["slots"][0]["end"] == "18:00"
    assert e["modified_at"] == "2026-05-14T12:00:00Z"
    assert e["device_id"] == "A"
    assert e["deleted"] is False


def test_merge_applies_resolved_setting_conflict():
    resolved = _conflict("c-1", kind="setting", key="recipient",
                         resolved=True, resolution={"value": "final@x.de"},
                         resolved_at="2026-05-14T12:00:00Z", resolved_by="A")
    local = _doc(
        settings={"recipient": _s("a@b.de", "2026-05-14T09:00:00Z")},
        conflicts=[resolved],
    )
    merged = merge(local, _doc(), "2026-05-13T00:00:00Z")
    assert merged["settings"]["recipient"]["value"] == "final@x.de"
    assert merged["settings"]["recipient"]["device_id"] == "A"


# --- Task 2.7: build_local_doc + apply_merged_doc ---

def test_build_local_doc_includes_storage_settings_conflicts(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("2026-05-14", [_slot("08:00", "16:00", 30)])
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    settings.set_synced("recipient", "a@b.de")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    conflicts.save_all([{"id": "c-1", "kind": "entry", "key": "D", "resolved": False}])

    doc = build_local_doc(storage, settings, conflicts)
    assert "2026-05-14" in doc["entries"]
    assert doc["settings"]["recipient"]["value"] == "a@b.de"
    assert doc["conflicts"][0]["id"] == "c-1"
    assert doc["schema_version"] == 4


def test_round_trip_no_loss(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("2026-05-14", [_slot("08:00", "16:00", 30)])
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    settings.set_synced("name", "Max")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))

    local = build_local_doc(storage, settings, conflicts)
    merged = merge(local, _doc(), "2025-01-01T00:00:00Z")
    apply_merged_doc(merged, storage, settings, conflicts)

    assert storage.get("2026-05-14") == {"slots": [_slot("08:00", "16:00", 30)]}
    assert settings.get("name") == "Max"


def test_per_day_category_times_survives_sync_cycle(tmp_path):
    """per_day category_times-Shape überlebt build→merge→apply unverändert (Datenintegrität)."""
    per_day_value = {
        "Büro": {
            "mode": "per_day",
            "pause": 30,
            "days": {
                "mon": {"start": "08:00", "end": "17:00"},
                "fri": {"start": "09:00", "end": "15:00"},
            },
        }
    }
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    settings.set_synced("category_times", per_day_value)
    conflicts = ConflictsStore(str(tmp_path / "c.json"))

    local = build_local_doc(storage, settings, conflicts)
    merged = merge(local, _doc(), "2025-01-01T00:00:00Z")
    apply_merged_doc(merged, storage, settings, conflicts)

    assert settings.get("category_times") == per_day_value


# --- Task 2.8: resolve_conflict ---

def test_resolve_entry_conflict_updates_storage_and_marks_resolved(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    conflicts.save_all([{
        "id": "c-1", "kind": "entry", "key": "2026-05-14",
        "candidates": [
            {"slots": [_slot("08:00", "16:00", 30)],
             "modified_at": "2026-05-14T09:00:00Z", "device_id": "A", "deleted": False},
            {"slots": [_slot("09:00", "17:00", 30)],
             "modified_at": "2026-05-14T10:00:00Z", "device_id": "B", "deleted": False},
        ],
        "detected_at": "2026-05-14T11:00:00Z",
        "resolved": False, "resolution": None,
        "resolved_at": None, "resolved_by": None,
    }])

    chosen = {"slots": [_slot("09:00", "17:00", 30)]}
    resolve_conflict("c-1", chosen, conflicts, storage, settings, device_id="A")

    # storage hat den Wert
    assert storage.get("2026-05-14") == {"slots": [_slot("09:00", "17:00", 30)]}
    # conflict ist resolved
    c = conflicts.get_all()[0]
    assert c["resolved"] is True
    assert c["resolution"] == chosen
    assert c["resolved_by"] == "A"
    assert c["resolved_at"].endswith("Z")


def test_resolve_setting_conflict_updates_settings(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    conflicts.save_all([{
        "id": "c-2", "kind": "setting", "key": "recipient",
        "candidates": [
            {"value": "a@b.de", "modified_at": "...", "device_id": "A"},
            {"value": "x@y.de", "modified_at": "...", "device_id": "B"},
        ],
        "detected_at": "...", "resolved": False, "resolution": None,
        "resolved_at": None, "resolved_by": None,
    }])
    resolve_conflict("c-2", {"value": "x@y.de"}, conflicts, storage, settings, device_id="A")
    assert settings.get("recipient") == "x@y.de"
    assert conflicts.get_all()[0]["resolved"] is True


def test_main_pull_quarantines_corrupt_remote():
    """Wenn die Drive-Datei kein gültiges JSON ist, wird sie via Drive umbenannt
    und der Pull behandelt sie als 'leer'.
    Wir testen das auf der Sync-Engine-Ebene: parse_remote_or_quarantine sollte
    bei kaputtem Inhalt ein leeres Doc zurückgeben und einen Callback aufrufen."""
    from src.sync_runtime import _parse_remote_or_quarantine

    quarantined = []
    def fake_quarantine(file_id):
        quarantined.append(file_id)

    doc = _parse_remote_or_quarantine(b"not json{{{", "file-1", fake_quarantine)
    assert doc == {"schema_version": 1, "entries": {}, "settings": {}, "conflicts": []}
    assert quarantined == ["file-1"]


def test_main_pull_returns_doc_when_valid_json():
    from src.sync_runtime import _parse_remote_or_quarantine
    raw = _json.dumps({"schema_version": 1, "entries": {"D": {}}, "settings": {}, "conflicts": []})
    doc = _parse_remote_or_quarantine(raw.encode(), "file-1", lambda fid: None)
    assert "D" in doc["entries"]


# --- validate_remote_doc (Audit M5) ---

def _valid_remote_doc():
    return {
        "schema_version": 4,
        "entries": {"2026-05-14": _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z")},
        "settings": {"recipient": {"value": "a@b.de", "modified_at": "2026-05-14T10:00:00Z",
                                   "device_id": "d"}},
        "conflicts": [],
        "meta": {"gc_watermark": ""},
    }


def test_validate_accepts_valid_doc():
    ok, reason = validate_remote_doc(_valid_remote_doc())
    assert ok is True
    assert reason == ""


def test_validate_accepts_empty_doc():
    ok, _ = validate_remote_doc({"entries": {}, "settings": {}, "conflicts": []})
    assert ok is True


def test_validate_rejects_non_dict():
    ok, reason = validate_remote_doc(["not", "a", "doc"])
    assert ok is False


def test_validate_rejects_entry_missing_modified_at():
    # Genau der Fall, der merge()/_merge_one mit KeyError abstürzen ließ.
    doc = _valid_remote_doc()
    del doc["entries"]["2026-05-14"]["modified_at"]
    ok, reason = validate_remote_doc(doc)
    assert ok is False
    assert "modified_at" in reason or "Felder" in reason


def test_validate_rejects_entry_missing_required_key():
    doc = _valid_remote_doc()
    del doc["entries"]["2026-05-14"]["device_id"]  # apply_merge würde ValueError werfen
    ok, reason = validate_remote_doc(doc)
    assert ok is False


def test_validate_rejects_entry_modified_at_not_string():
    doc = _valid_remote_doc()
    doc["entries"]["2026-05-14"]["modified_at"] = 12345
    ok, _ = validate_remote_doc(doc)
    assert ok is False

@pytest.mark.parametrize("junk", [None, "x", 5, ["a"], [None]], ids=repr)
def test_validate_rejects_a_slot_that_is_not_an_object(junk):
    # slots war nur als Liste geprüft: [null] lief durch und ließ später get_all() abstürzen
    doc = _valid_remote_doc()
    doc["entries"]["2026-05-14"]["slots"] = [junk]
    ok, reason = validate_remote_doc(doc)
    assert ok is False
    assert "slots" in reason and "2026-05-14" in reason


def test_validate_still_accepts_slots_with_unusual_values():
    # Wertfehler fängt die Lese-Grenze von Storage ab; abgelehnt wird nur die Struktur
    doc = _valid_remote_doc()
    doc["entries"]["2026-05-14"]["slots"] = [
        {"start": "08:00", "end": "12:00", "pause": None, "kategorie": 5}, {}]
    ok, reason = validate_remote_doc(doc)
    assert ok is True, reason


def test_validate_rejects_setting_missing_value():
    doc = _valid_remote_doc()
    del doc["settings"]["recipient"]["value"]
    ok, reason = validate_remote_doc(doc)
    assert ok is False
    assert "value" in reason


def test_validate_rejects_setting_missing_modified_at():
    doc = _valid_remote_doc()
    del doc["settings"]["recipient"]["modified_at"]
    ok, _ = validate_remote_doc(doc)
    assert ok is False


def test_validate_rejects_conflict_without_id():
    doc = _valid_remote_doc()
    doc["conflicts"] = [{"kind": "entry", "key": "2026-05-14", "candidates": []}]
    ok, reason = validate_remote_doc(doc)
    assert ok is False
    assert "id" in reason


def test_validate_rejects_conflict_bad_kind():
    doc = _valid_remote_doc()
    doc["conflicts"] = [{"id": "c1", "kind": "bogus", "key": "x", "candidates": []}]
    ok, _ = validate_remote_doc(doc)
    assert ok is False


def test_validate_rejects_conflicts_not_a_list():
    doc = _valid_remote_doc()
    doc["conflicts"] = {"nope": True}
    ok, _ = validate_remote_doc(doc)
    assert ok is False


def test_invalid_remote_doc_would_crash_merge_but_validate_catches_it():
    # Regression-Beleg: ohne Validierung wirft merge() KeyError, sobald BEIDE
    # Seiten denselben Tag haben (nur-Remote short-circuitet vor dem Zugriff).
    doc = _valid_remote_doc()
    del doc["entries"]["2026-05-14"]["modified_at"]
    local = {
        "schema_version": 4,
        "entries": {"2026-05-14": _e("07:00", "15:00", 0, "2026-05-14T09:00:00Z")},
        "settings": {}, "conflicts": [],
    }
    with pytest.raises(KeyError):
        merge(local, doc, "")
    ok, _ = validate_remote_doc(doc)
    assert ok is False


def test_resolve_nonexistent_conflict_raises(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    with pytest.raises(KeyError):
        resolve_conflict("missing", {}, conflicts, storage, settings, device_id="A")


# --- Tombstone-Kompaktierung: Watermark-Propagation ---

def _meta_doc(entries=None, conflicts=None, watermark=""):
    d = _doc(entries=entries, conflicts=conflicts)
    d["schema_version"] = 2
    d["meta"] = {"gc_watermark": watermark}
    return d


def test_merge_watermark_propagates_max():
    local = _meta_doc(watermark="2026-05-01T00:00:00Z")
    remote = _meta_doc(watermark="2026-05-10T00:00:00Z")
    merged = merge(local, remote, "2026-04-01T00:00:00Z")
    assert merged["meta"]["gc_watermark"] == "2026-05-10T00:00:00Z"


def test_merge_watermark_monotonic_local_wins_when_remote_missing_meta():
    """v1-Remote ohne meta darf das lokale Watermark nicht zurücksetzen."""
    local = _meta_doc(watermark="2026-05-10T00:00:00Z")
    remote = _doc()  # schema_version 1, kein meta
    merged = merge(local, remote, "2026-04-01T00:00:00Z")
    assert merged["meta"]["gc_watermark"] == "2026-05-10T00:00:00Z"


def test_merge_no_meta_either_side_yields_empty_watermark():
    merged = merge(_doc(), _doc(), "2026-04-01T00:00:00Z")
    assert merged["meta"]["gc_watermark"] == ""


def test_build_local_doc_includes_watermark_from_settings(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.set("gc_watermark", "2026-05-10T00:00:00Z")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    doc = build_local_doc(storage, settings, conflicts)
    assert doc["meta"]["gc_watermark"] == "2026-05-10T00:00:00Z"


def test_apply_merged_doc_persists_watermark(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    merged = _meta_doc(watermark="2026-05-11T00:00:00Z")
    apply_merged_doc(merged, storage, settings, conflicts)
    assert settings.get("gc_watermark") == "2026-05-11T00:00:00Z"


# --- Regel 1: settled Tombstones droppen ---

def test_merge_drops_settled_entry_tombstone():
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e(None, None, None, "2026-05-05T00:00:00Z", deleted=True)},
        watermark=wm,
    )
    merged = merge(local, _meta_doc(watermark=wm), "2026-04-01T00:00:00Z")
    assert "D" not in merged["entries"]


def test_merge_keeps_tombstone_at_or_after_watermark():
    wm = "2026-05-10T00:00:00Z"
    # genau auf der Grenze: strikt < → bleibt
    local = _meta_doc(
        entries={"D": _e(None, None, None, wm, deleted=True)},
        watermark=wm,
    )
    merged = merge(local, _meta_doc(watermark=wm), "2026-04-01T00:00:00Z")
    assert "D" in merged["entries"]


def test_merge_keeps_live_entry_older_than_watermark():
    """Regel 1 entfernt nur deleted-Einträge, keine lebenden.
    last_pull_at == wm → Gerät ist nicht excluded (kein Regel-2-Eingriff)."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-05T00:00:00Z")},
        watermark=wm,
    )
    merged = merge(local, _meta_doc(watermark=wm), wm)
    assert "D" in merged["entries"]


def test_merge_compaction_propagates_and_sticks():
    """Gerät B hält lokalen Tombstone, pullt kompaktierten Remote (ohne D,
    Watermark gesetzt) → B verwirft den Tombstone, lädt ihn nicht erneut hoch."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(  # B hat den alten Tombstone noch
        entries={"D": _e(None, None, None, "2026-05-05T00:00:00Z", deleted=True)},
        watermark="",
    )
    remote = _meta_doc(entries={}, watermark=wm)  # bereits kompaktiert
    merged = merge(local, remote, "2026-05-06T00:00:00Z")
    assert "D" not in merged["entries"]
    assert merged["meta"]["gc_watermark"] == wm


def test_merge_recovers_after_failed_compaction_push():
    """Partial-Failure: lokal wurde kompaktiert (Watermark=now gesetzt), aber der
    Push schlug fehl → Remote trägt den Tombstone noch. Beim nächsten Sync gewinnt
    das höhere lokale Watermark monoton und Regel 1 entfernt den Remote-Tombstone."""
    now = "2026-06-09T12:00:00Z"
    local = _meta_doc(entries={}, watermark=now)  # lokal schon kompaktiert
    remote = _meta_doc(  # Remote hat den alten Tombstone noch, altes/leeres Watermark
        entries={"D": _e(None, None, None, "2026-05-05T00:00:00Z", deleted=True)},
        watermark="",
    )
    merged = merge(local, remote, "2026-05-06T00:00:00Z")
    assert "D" not in merged["entries"]
    assert merged["meta"]["gc_watermark"] == now


def test_merge_drops_settled_resolved_conflict():
    wm = "2026-05-10T00:00:00Z"
    c = _conflict("c-1", resolved=True, resolution={"slots": [_slot("08:00", "16:00", 30)]},
                  resolved_at="2026-05-05T00:00:00Z", resolved_by="A")
    local = _meta_doc(conflicts=[c], watermark=wm)
    merged = merge(local, _meta_doc(watermark=wm), "2026-04-01T00:00:00Z")
    assert merged["conflicts"] == []


def test_merge_keeps_resolved_conflict_without_resolved_at():
    """Defensiv: resolved=True aber resolved_at None/'' → nicht droppen (kein Crash)."""
    wm = "2026-05-10T00:00:00Z"
    c = _conflict("c-1", resolved=True, resolution={"slots": [_slot("08:00", "16:00", 30)]},
                  resolved_at=None, resolved_by="A")
    local = _meta_doc(conflicts=[c], watermark=wm)
    merged = merge(local, _meta_doc(watermark=wm), "2026-04-01T00:00:00Z")
    assert len(merged["conflicts"]) == 1


def test_merge_keeps_unresolved_conflict_regardless_of_watermark():
    wm = "2026-05-10T00:00:00Z"
    c = _conflict("c-1", resolved=False)
    local = _meta_doc(conflicts=[c], watermark=wm)
    merged = merge(local, _meta_doc(watermark=wm), "2026-04-01T00:00:00Z")
    assert len(merged["conflicts"]) == 1


def test_merge_no_drop_when_watermark_empty():
    """Backwards-compat: ohne Watermark verhält sich merge wie bisher."""
    local = _doc(entries={"D": _e(None, None, None, "2026-05-05T00:00:00Z", deleted=True)})
    merged = merge(local, _doc(), "2026-04-01T00:00:00Z")
    assert "D" in merged["entries"]


# --- Regel 2: Self-Heal-Suppression ---

def test_merge_suppresses_stale_live_entry_for_excluded_device():
    """Zurückkehrendes Gerät (last_pull_at < remote.watermark) verwirft einen
    alten, anderswo gelöschten-und-kompaktierten Tag statt ihn aufstehen zu lassen."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-05T00:00:00Z")},  # alt, lebend
        watermark="",
    )
    remote = _meta_doc(entries={}, watermark=wm)  # D wurde anderswo kompaktiert
    # last_pull_at < remote.watermark → excluded
    merged = merge(local, remote, "2026-05-06T00:00:00Z")
    assert "D" not in merged["entries"]


def test_merge_first_sync_device_keeps_history():
    """Erstsync (last_pull_at == '') ist NICHT excluded → Historie bleibt/lädt hoch."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-05T00:00:00Z")},
        watermark="",
    )
    remote = _meta_doc(entries={}, watermark=wm)
    merged = merge(local, remote, "")  # Erstsync
    assert merged["entries"]["D"]["slots"][0]["start"] == "08:00"


def _resolved_day(resolved_at):
    return {"id": "c1", "kind": "entry", "key": "D", "candidates": [], "detected_at": resolved_at,
            "resolved": True, "resolution": {"slots": [_slot("08:00", "16:00", 30)], "deleted": False},
            "resolved_at": resolved_at, "resolved_by": "A"}


@pytest.mark.parametrize("entries", [
    {"D": {"slots": [], "modified_at": "2026-05-05T00:00:00Z", "device_id": "A", "deleted": True}},
    {"D": _e("08:00", "16:00", 30, "2026-05-04T00:00:00Z")},
    {},
], ids=["hier gelöscht", "anderswo gelöscht", "schon entfernt"])
def test_merge_old_resolution_does_not_recreate_a_compacted_day(entries):
    """Konflikt gelöst, Tag später gelöscht, anderes Gerät kompaktiert: dort fehlen Tag und
    Konflikt. Die alte Auflösung hier darf den Tag nicht neu anlegen."""
    local = _meta_doc(entries=entries, conflicts=[_resolved_day("2026-05-04T00:00:00Z")])
    remote = _meta_doc(entries={}, watermark="2026-05-10T00:00:00Z")

    merged = merge(local, remote, "2026-05-06T00:00:00Z")

    assert merged["entries"] == {} and merged["conflicts"] == []


def test_merge_resolution_after_the_watermark_still_creates_a_missing_day():
    remote = _meta_doc(conflicts=[_resolved_day("2026-05-15T00:00:00Z")],
                       watermark="2026-05-10T00:00:00Z")
    merged = merge(_meta_doc(), remote, "2026-05-06T00:00:00Z")
    assert merged["entries"]["D"]["slots"][0]["start"] == "08:00"


def test_merge_keeps_fresh_offline_edit_for_excluded_device():
    """Excluded, aber Eintrag NEUER als Watermark → echter Offline-Edit, bleibt."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-15T00:00:00Z")},  # > watermark
        watermark="",
    )
    remote = _meta_doc(entries={}, watermark=wm)
    merged = merge(local, remote, "2026-05-06T00:00:00Z")  # excluded
    assert merged["entries"]["D"]["slots"][0]["start"] == "08:00"


def test_merge_no_suppression_when_remote_present():
    """Suppression greift nur bei remote-fehlendem Key."""
    wm = "2026-05-10T00:00:00Z"
    local = _meta_doc(
        entries={"D": _e("08:00", "16:00", 30, "2026-05-05T00:00:00Z")},
        watermark="",
    )
    remote = _meta_doc(
        entries={"D": _e("09:00", "17:00", 30, "2026-05-04T00:00:00Z")},
        watermark=wm,
    )
    merged = merge(local, remote, "2026-05-06T00:00:00Z")
    assert "D" in merged["entries"]


# --- Kompaktierungs-Helfer ---

from src.sync import compact_local


def test_compact_local_strips_stores_and_sets_watermark(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("LIVE", [_slot("08:00", "16:00", 30)])
    storage.save("DEL", [_slot("08:00", "16:00", 30)])
    storage.delete("DEL")  # Tombstone
    settings = Settings(str(tmp_path / "s.json"))
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    conflicts.save_all([
        {"id": "c-1", "kind": "entry", "key": "X", "candidates": [],
         "detected_at": "...", "resolved": True, "resolution": {"slots": [_slot("08:00", "16:00", 30)]},
         "resolved_at": "2026-05-05T00:00:00Z", "resolved_by": "A"},
        {"id": "c-2", "kind": "entry", "key": "Y", "candidates": [],
         "detected_at": "...", "resolved": False, "resolution": None,
         "resolved_at": None, "resolved_by": None},
    ])
    # Watermark unzweideutig in der Zukunft jeder realen delete()-Stempelung
    # (storage.delete stempelt modified_at = wall-clock UTC); sonst flippt
    # der Strip ab dem Watermark-Zeitpunkt (_is_settled_entry nutzt strikt <).
    now = "2099-01-01T00:00:00Z"
    compact_local(storage, settings, conflicts, now)

    assert settings.get("gc_watermark") == now
    raw = storage.get_all_raw()
    assert "DEL" not in raw            # Tombstone gestrippt
    assert "LIVE" in raw               # lebend bleibt
    remaining = [c["id"] for c in conflicts.get_all()]
    assert remaining == ["c-2"]        # nur unresolved bleibt


def test_merge_slot_reorder_is_not_a_conflict():
    """Gleiche Slots in unterschiedlicher Reihenfolge zählen als gleich →
    kein Konflikt, auch wenn beide Seiten seit last_pull geändert haben."""
    a = {"slots": [_slot("08:00", "12:00", 0, "Büro"), _slot("13:00", "17:00", 0, "HO")],
         "modified_at": "2026-05-14T10:00:00Z", "device_id": "A", "deleted": False}
    b = {"slots": [_slot("13:00", "17:00", 0, "HO"), _slot("08:00", "12:00", 0, "Büro")],
         "modified_at": "2026-05-14T11:00:00Z", "device_id": "B", "deleted": False}
    local = _doc(entries={"D": a})
    remote = _doc(entries={"D": b})
    merged = merge(local, remote, "2026-05-13T00:00:00Z")
    assert merged["conflicts"] == []


def test_merge_different_slots_conflict_candidates_carry_slots():
    """Unterschiedliche Slot-Listen, beide geändert → Konflikt; die Kandidaten
    tragen die jeweilige Slot-Liste."""
    a = {"slots": [_slot("08:00", "16:00", 30, "Büro")],
         "modified_at": "2026-05-14T09:00:00Z", "device_id": "A", "deleted": False}
    b = {"slots": [_slot("09:00", "17:00", 30, "HO")],
         "modified_at": "2026-05-14T10:00:00Z", "device_id": "B", "deleted": False}
    merged = merge(_doc(entries={"D": a}), _doc(entries={"D": b}), "2026-05-13T00:00:00Z")
    assert len(merged["conflicts"]) == 1
    cand_by_dev = {c["device_id"]: c for c in merged["conflicts"][0]["candidates"]}
    assert cand_by_dev["A"]["slots"] == [_slot("08:00", "16:00", 30, "Büro")]
    assert cand_by_dev["B"]["slots"] == [_slot("09:00", "17:00", 30, "HO")]


# --- Forward-Compat (>v4 abweisen) + Absorb/Migration älterer Docs (v1/v2) ---

from src.sync import (
    NEWER_REMOTE_VERSION_MSG, SCHEMA_VERSION, remote_is_newer, migrate_doc_to_current,
)


def testremote_is_newer():
    assert remote_is_newer({"schema_version": SCHEMA_VERSION + 1, "entries": {}}) is True
    assert remote_is_newer({"schema_version": 99, "entries": {}}) is True
    assert remote_is_newer({"schema_version": SCHEMA_VERSION, "entries": {}}) is False
    assert remote_is_newer({"schema_version": 2, "entries": {}}) is False  # älter → absorb
    assert remote_is_newer({"entries": {}}) is False


def test_migrate_doc_to_current_wraps_flat_entries():
    doc = {
        "schema_version": 2,
        "entries": {
            "2026-06-04": {"start": "08:00", "end": "16:00", "pause": 30,
                           "modified_at": "2026-06-04T10:00:00Z",
                           "device_id": "B", "deleted": False},
            "2026-06-05": {"start": None, "end": None, "pause": 0,
                           "modified_at": "2026-06-05T10:00:00Z",
                           "device_id": "B", "deleted": True},
        },
        "settings": {"recipient": {"value": "x", "modified_at": "t", "device_id": "B"}},
        "conflicts": [], "meta": {"gc_watermark": "wm"},
    }
    out = migrate_doc_to_current(doc)
    assert out["schema_version"] == 4
    assert out["entries"]["2026-06-04"]["slots"] == [
        {"start": "08:00", "end": "16:00", "pause": 30, "kategorie": ""}]
    assert out["entries"]["2026-06-05"]["slots"] == []        # Tombstone → leer
    assert out["entries"]["2026-06-05"]["deleted"] is True
    assert out["settings"] == doc["settings"]                 # unberührt
    assert out["meta"] == {"gc_watermark": "wm"}


def test_migrate_doc_to_current_is_idempotent():
    slots = [{"start": "08:00", "end": "16:00", "pause": 0, "kategorie": "X"}]
    v3 = {"schema_version": 3,
          "entries": {"D": {"slots": slots, "modified_at": "t",
                            "device_id": "B", "deleted": False}},
          "settings": {}, "conflicts": [], "meta": {"gc_watermark": ""}}
    out = migrate_doc_to_current(v3)
    assert out["schema_version"] == 4
    assert out["entries"]["D"]["slots"] == slots


def _newer_remote_bytes():
    """Remote-Doc eines NEUEREN Schemas (>v4), das dieser Client nicht versteht."""
    return _json.dumps({
        "schema_version": SCHEMA_VERSION + 1,
        "entries": {}, "settings": {}, "conflicts": [],
        "meta": {"gc_watermark": ""},
    }, ensure_ascii=False).encode("utf-8")


def _v2_remote_bytes(entries):
    """Remote-Doc im alten v2-Flachformat (start/end/pause je Tag)."""
    return _json.dumps({
        "schema_version": 2, "entries": entries, "settings": {},
        "conflicts": [], "meta": {"gc_watermark": ""},
    }, ensure_ascii=False).encode("utf-8")


def _mock_drive(monkeypatch, remote_bytes):
    from src import drive
    monkeypatch.setattr(drive, "get_drive_service", lambda *a, **k: object())
    monkeypatch.setattr(drive, "find_sync_file", lambda service: "file-1")
    monkeypatch.setattr(drive, "download", lambda service, fid: (remote_bytes, "etag-x"))
    return drive


def test_run_pull_aborts_on_newer_remote(tmp_path, monkeypatch):
    """Pull gegen ein neueres Schema (>v3): Abbruch, nichts angewendet."""
    import src.sync_runtime as sync_runtime
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    before = settings.get("last_pull_at")
    _mock_drive(monkeypatch, _newer_remote_bytes())
    received = {}
    def cb(ok, error, tb=""):
        received["ok"] = ok
        received["error"] = error
    sync_runtime.run_pull_in_background(storage, settings, conflicts, str(tmp_path), cb)
    assert received["ok"] is False
    assert str(received["error"]) == NEWER_REMOTE_VERSION_MSG
    assert storage.get_all_raw() == {}
    assert settings.get("last_pull_at") == before


def test_run_pull_absorbs_v2_remote(tmp_path, monkeypatch):
    """Pull gegen ein älteres v2-Remote: migriert + gemergt (nicht abgewiesen)."""
    import src.sync_runtime as sync_runtime
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    _mock_drive(monkeypatch, _v2_remote_bytes({"2026-06-20": {
        "start": "08:00", "end": "16:00", "pause": 30,
        "modified_at": "2026-06-20T10:00:00Z", "device_id": "B", "deleted": False}}))
    received = {}
    def cb(ok, error, tb=""):
        received["ok"] = ok
        received["error"] = error
    sync_runtime.run_pull_in_background(storage, settings, conflicts, str(tmp_path), cb)
    assert received["ok"] is True
    assert storage.get_all_raw()["2026-06-20"]["slots"] == [
        {"start": "08:00", "end": "16:00", "pause": 30, "kategorie": ""}]


def test_run_push_aborts_on_newer_remote(tmp_path, monkeypatch):
    """Push gegen ein neueres Schema (>v3): Abbruch, kein Upload, lokal unverändert."""
    import src.sync_runtime as sync_runtime
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("2026-06-09", [_slot("09:00", "17:00")])
    before = storage.get_all_raw()
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    drive = _mock_drive(monkeypatch, _newer_remote_bytes())
    upload_calls = []
    monkeypatch.setattr(drive, "upload",
                        lambda *a, **k: (upload_calls.append(a), ("id", "etag"))[1])
    res = sync_runtime.run_push_blocking(storage, settings, conflicts, str(tmp_path))
    assert res.get("ok") is False
    assert str(res.get("error")) == NEWER_REMOTE_VERSION_MSG
    assert upload_calls == []
    assert storage.get_all_raw() == before


def test_run_push_absorbs_v2_remote_before_upload(tmp_path, monkeypatch):
    """Push gegen ein v2-Remote: migriert + merged, lädt die Vereinigung als v3
    hoch — fremde v2-Einträge gehen nicht verloren."""
    import src.sync_runtime as sync_runtime
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("2026-06-09", [_slot("09:00", "17:00")])   # lokal A
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    drive = _mock_drive(monkeypatch, _v2_remote_bytes({"2026-06-20": {
        "start": "08:00", "end": "16:00", "pause": 30,
        "modified_at": "2026-06-20T10:00:00Z", "device_id": "B", "deleted": False}}))
    uploaded = {}
    def _fake_upload(service, content, file_id=None, expected_etag=None):
        uploaded["doc"] = _json.loads(content)
        return ("file-1", "etag-new")
    monkeypatch.setattr(drive, "upload", _fake_upload)
    res = sync_runtime.run_push_blocking(storage, settings, conflicts, str(tmp_path))
    assert res.get("ok") is True
    assert uploaded["doc"]["schema_version"] == 4
    assert set(uploaded["doc"]["entries"]) == {"2026-06-09", "2026-06-20"}
    assert "slots" in storage.get_all_raw()["2026-06-20"]


def test_run_compaction_aborts_on_newer_remote(tmp_path, monkeypatch):
    """Kompaktierung gegen ein neueres Schema (>v4): bricht freundlich ab."""
    import src.sync_runtime as sync_runtime
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    drive = _mock_drive(monkeypatch, _newer_remote_bytes())
    upload_calls = []
    monkeypatch.setattr(drive, "upload",
                        lambda *a, **k: (upload_calls.append(a), ("id", "etag"))[1])
    res = sync_runtime.run_compaction_blocking(storage, settings, conflicts, str(tmp_path))
    assert res.get("ok") is False
    assert res.get("reason") == "newer_version"
    assert upload_calls == []
    assert storage.get_all_raw() == {}


# --- Kompaktierung: defektes Remote und Fehlerpfad ---
#
# Die Kompaktierung schreibt den lokalen Stand als neue Remote-Wahrheit hoch.
# Ein kaputtes Remote darf sie deshalb weder abbrechen noch in den Merge
# tragen — und ein gescheiterter Lauf darf keinen späteren Sync blockieren.

def _compaction_stores(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    storage.save("2026-06-09", [_slot("09:00", "17:00")])
    settings = Settings(str(tmp_path / "s.json"))
    settings.device_id_for_sync = "A"
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    return storage, settings, conflicts


def _capture_upload(monkeypatch, drive):
    uploaded = []

    def _fake_upload(service, content, file_id=None, expected_etag=None):
        uploaded.append(_json.loads(content))
        return ("file-1", "etag-new")

    monkeypatch.setattr(drive, "upload", _fake_upload)
    return uploaded


def test_run_compaction_with_unparsable_remote_uploads_the_local_state(
        tmp_path, monkeypatch):
    import src.sync_runtime as sync_runtime
    storage, settings, conflicts = _compaction_stores(tmp_path)
    uploaded = _capture_upload(monkeypatch, _mock_drive(monkeypatch, b"{kaputt"))

    res = sync_runtime.run_compaction_blocking(storage, settings, conflicts, str(tmp_path))

    assert res == {"ok": True}
    assert len(uploaded) == 1
    assert uploaded[0]["schema_version"] == 4
    assert set(uploaded[0]["entries"]) == {"2026-06-09"}


def test_run_compaction_with_invalid_remote_doc_keeps_its_entries_out(
        tmp_path, monkeypatch):
    """Audit M5: ein strukturell defektes Remote (Eintrag ohne Pflichtfelder)
    wird verworfen, statt mitten im Merge zu scheitern oder lokal zu landen."""
    import src.sync_runtime as sync_runtime
    storage, settings, conflicts = _compaction_stores(tmp_path)
    defect = _json.dumps({
        "schema_version": 4, "settings": {}, "conflicts": [],
        "entries": {"2026-06-20": {"slots": []}},
    }).encode("utf-8")
    uploaded = _capture_upload(monkeypatch, _mock_drive(monkeypatch, defect))

    res = sync_runtime.run_compaction_blocking(storage, settings, conflicts, str(tmp_path))

    assert res == {"ok": True}
    assert set(uploaded[0]["entries"]) == {"2026-06-09"}
    assert "2026-06-20" not in storage.get_all_raw()


def test_run_compaction_upload_failure_is_reported_and_releases_the_guard(
        tmp_path, monkeypatch):
    """Der Guard serialisiert ALLE Drive-Sync-Einstiege. Bliebe er nach einem
    Fehler gehalten, übersprängen Pull, Push und Quit-Push für den Rest der
    Sitzung still jeden Lauf."""
    import src.sync_runtime as sync_runtime
    storage, settings, conflicts = _compaction_stores(tmp_path)
    drive = _mock_drive(monkeypatch, _v2_remote_bytes({}))

    def _failing_upload(service, content, file_id=None, expected_etag=None):
        raise RuntimeError("upload 500")

    monkeypatch.setattr(drive, "upload", _failing_upload)
    etag_before = settings.get("drive_etag")
    guard = threading.Lock()

    res = sync_runtime.run_compaction_blocking(
        storage, settings, conflicts, str(tmp_path),
        timeout_seconds=5, sync_guard=guard)

    assert res["ok"] is False
    assert res["error"] == "upload 500"
    assert "RuntimeError: upload 500" in res["tb"]
    assert settings.get("drive_etag") == etag_before
    assert guard.acquire(blocking=False)
    guard.release()


def test_run_pull_without_token_reports_auth_instead_of_opening_the_browser(
        tmp_path, monkeypatch):
    """Xveyn#129: der Start-Pull läuft ohne Klick. Fehlt token.json, darf er
    keinen Browser-Consent im Hintergrund starten — der Nutzer bekommt den
    Auth-Hinweis, der ihn zu „Google neu verbinden" schickt."""
    import src.sync_runtime as sync_runtime
    from src.sync_orchestrator import classify_sync_error
    from tests.conftest import forbid_consent_flow

    storage, settings, conflicts = _compaction_stores(tmp_path)
    (tmp_path / "credentials.json").write_text('{"installed": {}}')
    forbid_consent_flow(monkeypatch)
    received = {}

    def ui_callback(ok, error, tb=""):
        received.update(ok=ok, error=error)

    sync_runtime.run_pull_in_background(storage, settings, conflicts, str(tmp_path),
                                        ui_callback)

    assert received["ok"] is False
    assert classify_sync_error(received["error"]) == "auth"


# --- Geräte-Registry (devices) ---
#
# Additiv und OHNE Schema-Bump: SCHEMA_VERSION bleibt 4, damit ältere Clients
# das Doc weiter annehmen (eine 5 würde ihren Sync über `remote_is_newer`
# dauerhaft pausieren). Ein Doc ohne `devices` ist deshalb der Normalfall,
# nicht der Fehlerfall.

def _named_settings(tmp_path, device_id="A", name="Laptop Arbeit", filename="s.json"):
    settings = Settings(str(tmp_path / filename))
    settings.device_id_for_sync = device_id
    settings.set("device_id", device_id)
    settings.set("device_name", name)
    return settings


def test_build_local_doc_includes_own_device_entry(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    doc = build_local_doc(storage, _named_settings(tmp_path), conflicts)
    assert doc["devices"]["A"]["name"] == "Laptop Arbeit"
    assert doc["devices"]["A"]["updated_at"]


def test_build_local_doc_without_device_name_has_empty_registry(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    doc = build_local_doc(storage, _named_settings(tmp_path, name=""), conflicts)
    assert doc["devices"] == {}


def test_build_local_doc_carries_known_devices_forward(tmp_path):
    """Der lokale Spiegel reist wieder mit hoch — sonst verlöre jeder Push die
    Namen der anderen Geräte."""
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    settings = _named_settings(tmp_path)
    settings.set("known_devices", {"B": {"name": "Büro-PC", "updated_at": "2026-07-01T00:00:00Z"}})
    doc = build_local_doc(storage, settings, conflicts)
    assert doc["devices"]["B"]["name"] == "Büro-PC"
    assert doc["devices"]["A"]["name"] == "Laptop Arbeit"


def test_build_local_doc_keeps_own_timestamp_across_pushes(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    settings = _named_settings(tmp_path)
    settings.set("known_devices", {"A": {"name": "Laptop Arbeit", "updated_at": "2026-07-01T00:00:00Z"}})
    doc = build_local_doc(storage, settings, conflicts)
    assert doc["devices"]["A"]["updated_at"] == "2026-07-01T00:00:00Z"


def test_merge_unions_device_registries():
    local = _doc()
    local["devices"] = {"A": {"name": "Laptop", "updated_at": "2026-07-01T00:00:00Z"}}
    remote = _doc()
    remote["devices"] = {"B": {"name": "Büro-PC", "updated_at": "2026-07-01T00:00:00Z"}}
    merged = merge(local, remote, "2026-06-01T00:00:00Z")
    assert set(merged["devices"]) == {"A", "B"}


def test_merge_prefers_newer_device_name():
    local = _doc()
    local["devices"] = {"A": {"name": "Alter Name", "updated_at": "2026-07-01T00:00:00Z"}}
    remote = _doc()
    remote["devices"] = {"A": {"name": "Neuer Name", "updated_at": "2026-07-09T00:00:00Z"}}
    merged = merge(local, remote, "2026-06-01T00:00:00Z")
    assert merged["devices"]["A"]["name"] == "Neuer Name"


def test_merge_without_devices_yields_empty_registry():
    """Remote-Doc einer älteren App-Version: kein `devices`-Feld, kein Fehler."""
    merged = merge(_doc(), _doc(), "2026-06-01T00:00:00Z")
    assert merged["devices"] == {}


def test_merge_survives_broken_devices_field():
    local = _doc()
    local["devices"] = "kaputt"
    remote = _doc()
    remote["devices"] = [{"name": "nope"}]
    merged = merge(local, remote, "2026-06-01T00:00:00Z")
    assert merged["devices"] == {}


def test_apply_merged_doc_persists_device_registry(tmp_path):
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    merged = _doc()
    merged["devices"] = {"B": {"name": "Büro-PC", "updated_at": "2026-07-01T00:00:00Z"}}
    apply_merged_doc(merged, storage, settings, conflicts)
    assert settings.get("known_devices") == {
        "B": {"name": "Büro-PC", "updated_at": "2026-07-01T00:00:00Z"},
    }


def test_apply_merged_doc_without_devices_keeps_local_mirror(tmp_path):
    """Ein alter Client droppt `devices` beim Push. Der Spiegel darf davon
    nicht leergeräumt werden — sonst wäre nach jedem Sync mit einem alten
    Gerät jeder Name weg."""
    storage = Storage(str(tmp_path / "z.json"), device_id="A")
    settings = Settings(str(tmp_path / "s.json"))
    settings.set("known_devices", {"B": {"name": "Büro-PC", "updated_at": "2026-07-01T00:00:00Z"}})
    conflicts = ConflictsStore(str(tmp_path / "c.json"))
    apply_merged_doc(_doc(), storage, settings, conflicts)
    assert settings.get("known_devices")["B"]["name"] == "Büro-PC"


def test_validate_remote_doc_accepts_broken_devices():
    """Ein Anzeige-Detail darf das ganze Remote-Doc nicht in Quarantäne
    schicken — kaputte Registry wird verworfen, nicht das Doc."""
    doc = _doc()
    doc["devices"] = "kaputt"
    ok, reason = validate_remote_doc(doc)
    assert ok, reason


def test_device_registry_round_trip(tmp_path):
    """Zwei Geräte, ein Sync: A lernt den Namen von B."""
    storage_a = Storage(str(tmp_path / "za.json"), device_id="A")
    conflicts_a = ConflictsStore(str(tmp_path / "ca.json"))
    settings_a = _named_settings(tmp_path, "A", "Laptop Arbeit", "sa.json")

    storage_b = Storage(str(tmp_path / "zb.json"), device_id="B")
    conflicts_b = ConflictsStore(str(tmp_path / "cb.json"))
    settings_b = _named_settings(tmp_path, "B", "Büro-PC", "sb.json")

    remote = build_local_doc(storage_b, settings_b, conflicts_b)
    local = build_local_doc(storage_a, settings_a, conflicts_a)
    merged = merge(local, remote, "")
    apply_merged_doc(merged, storage_a, settings_a, conflicts_a)

    known = settings_a.get("known_devices")
    assert known["B"]["name"] == "Büro-PC"
    assert known["A"]["name"] == "Laptop Arbeit"


def test_cleared_device_name_does_not_come_back(tmp_path, monkeypatch):
    """A leert seinen Namen, B pusht danach: der alte Name darf nicht global
    zurückkommen. Die Union kennt keine Abwesenheit — das Leeren trägt deshalb
    einen Grabstein, der die ältere Kopie auf B schlägt.

    Die Zeit wird hereingereicht, weil `utc_now_iso` nur Sekunden auflöst: alle
    Schritte fielen sonst in dieselbe Sekunde, und bei Gleichstand gewinnt (wie
    überall im Merge) die lokale Seite — der Test prüfte dann die Uhr statt der
    Propagierung."""
    clock = iter(["2026-07-02T10:00:00Z", "2026-07-02T10:00:01Z",
                  "2026-07-05T12:00:00Z", "2026-07-05T12:00:01Z"])
    monkeypatch.setattr(sync, "utc_now_iso", lambda: next(clock))

    storage_a = Storage(str(tmp_path / "za.json"), device_id="A")
    conflicts_a = ConflictsStore(str(tmp_path / "ca.json"))
    settings_a = _named_settings(tmp_path, "A", "Laptop Arbeit", "sa.json")

    storage_b = Storage(str(tmp_path / "zb.json"), device_id="B")
    conflicts_b = ConflictsStore(str(tmp_path / "cb.json"))
    settings_b = _named_settings(tmp_path, "B", "Büro-PC", "sb.json")

    # Erster Austausch: beide kennen sich.
    remote = sync.merge(build_local_doc(storage_a, settings_a, conflicts_a),
                        build_local_doc(storage_b, settings_b, conflicts_b), "")
    apply_merged_doc(remote, storage_a, settings_a, conflicts_a)
    apply_merged_doc(remote, storage_b, settings_b, conflicts_b)
    assert settings_b.get("known_devices")["A"]["name"] == "Laptop Arbeit"

    # A leert seinen Namen und pusht.
    settings_a.set("device_name", "")
    local_a = build_local_doc(storage_a, settings_a, conflicts_a)
    remote = sync.merge(local_a, remote, "")
    apply_merged_doc(remote, storage_a, settings_a, conflicts_a)
    assert settings_a.get("known_devices")["A"]["name"] == ""

    # B pullt/pusht danach — mit seiner noch alten Kopie von A.
    local_b = build_local_doc(storage_b, settings_b, conflicts_b)
    remote = sync.merge(local_b, remote, "")
    apply_merged_doc(remote, storage_b, settings_b, conflicts_b)

    assert settings_b.get("known_devices")["A"]["name"] == ""
    assert device_label("A", settings_b.get("known_devices")) == "A"


# --- Slots gemischter Typen (Review Storage-Härtung, I1) -----------------------------------------
# validate_remote_doc lässt Wertfehler in Slots bewusst durch; der Gleichheitsvergleich im
# Merge darf daran nicht scheitern, sonst bliebe der Sync dauerhaft gesperrt (kein lokaler Weg).

def _two_slots(first, second, modified_at, device_id="other"):
    return {"slots": [first, second], "modified_at": modified_at,
            "device_id": device_id, "deleted": False}


_MIXED = {
    "pause None gegen 0": ({"start": "08:00", "end": "12:00", "pause": None, "kategorie": ""},
                           {"start": "08:00", "end": "12:00", "pause": 0, "kategorie": ""}),
    "start None gegen Text": ({"start": None, "end": "12:00", "pause": 0, "kategorie": ""},
                              {"start": "08:00", "end": "12:00", "pause": 0, "kategorie": ""}),
    "kategorie Zahl gegen Text": ({"start": "08:00", "end": "12:00", "pause": 0, "kategorie": 5},
                                  {"start": "08:00", "end": "12:00", "pause": 0, "kategorie": "A"}),
    "pause Text gegen Zahl": ({"start": "08:00", "end": "12:00", "pause": "30", "kategorie": ""},
                              {"start": "08:00", "end": "12:00", "pause": 30, "kategorie": ""}),
}


@pytest.mark.parametrize("first,second", _MIXED.values(), ids=_MIXED.keys())
def test_merge_survives_slots_of_mixed_types(first, second):
    local = _doc({"2026-05-14": _e("08:00", "16:00", 30, "2026-05-14T10:00:00Z", "mine")})
    remote = _doc({"2026-05-14": _two_slots(first, second, "2026-05-14T11:00:00Z")})

    merged = merge(local, remote, "2026-05-13T00:00:00Z")

    assert "2026-05-14" in merged["entries"]


@pytest.mark.parametrize("first,second", _MIXED.values(), ids=_MIXED.keys())
def test_the_same_mixed_slots_in_another_order_are_equal_not_a_conflict(first, second):
    a = _doc({"2026-05-14": _two_slots(first, second, "2026-05-14T10:00:00Z", "A")})
    b = _doc({"2026-05-14": _two_slots(second, first, "2026-05-14T11:00:00Z", "B")})

    merged = merge(a, b, "2026-05-13T00:00:00Z")

    assert merged["conflicts"] == []


def test_a_reorder_of_clean_slots_is_still_no_change():
    s1 = {"start": "08:00", "end": "12:00", "pause": 0, "kategorie": ""}
    s2 = {"start": "13:00", "end": "17:00", "pause": 30, "kategorie": "B"}
    a = _doc({"2026-05-14": _two_slots(s1, s2, "2026-05-14T10:00:00Z", "A")})
    b = _doc({"2026-05-14": _two_slots(s2, s1, "2026-05-14T11:00:00Z", "B")})
    assert merge(a, b, "2026-05-13T00:00:00Z")["conflicts"] == []


def _compact_with_upload(tmp_path, monkeypatch, upload):
    """Kompaktierung mit einem zuvor gelöschten Tag; liefert Ergebnis, Stores und Zeitpunkt."""
    import src.sync_runtime as sync_runtime
    storage, settings, conflicts = _compaction_stores(tmp_path)
    storage.save("2026-06-10", [_slot("09:00", "17:00")])
    storage.delete("2026-06-10")
    now = "2099-01-01T00:00:00Z"
    monkeypatch.setattr(sync_runtime, "utc_now_iso", lambda: now)
    drive = _mock_drive(monkeypatch, _v2_remote_bytes({}))
    monkeypatch.setattr(drive, "upload", lambda service, content, *a, **k: upload(storage, content))
    return sync_runtime.run_compaction_blocking(storage, settings, conflicts, str(tmp_path)), storage, settings, now


def test_a_failed_compaction_upload_keeps_tombstones_and_watermark(tmp_path, monkeypatch):
    """Sonst kennt niemand mehr die noch nicht übertragene Löschung, und der Tag kommt zurück."""
    def upload(_storage, _content):
        raise RuntimeError("upload 500")

    res, storage, settings, _now = _compact_with_upload(tmp_path, monkeypatch, upload)

    assert res["ok"] is False
    assert storage.get_all_raw()["2026-06-10"]["deleted"] is True
    assert not settings.get("gc_watermark")


def test_compaction_uploads_the_stripped_doc_and_strips_locally_afterwards(tmp_path, monkeypatch):
    seen = {}

    def upload(storage, content):
        seen.update(doc=_json.loads(content), local=set(storage.get_all_raw()))
        return ("file-1", "etag-new")

    res, storage, settings, now = _compact_with_upload(tmp_path, monkeypatch, upload)

    assert res == {"ok": True}
    assert set(seen["doc"]["entries"]) == {"2026-06-09"}
    assert seen["doc"]["meta"]["gc_watermark"] == now
    assert seen["local"] == {"2026-06-09", "2026-06-10"}
    assert set(storage.get_all_raw()) == {"2026-06-09"}
    assert settings.get("gc_watermark") == now


def test_a_change_during_the_compaction_upload_survives(tmp_path, monkeypatch):
    def upload(storage, _content):
        monkeypatch.setattr("src.storage.utc_now_iso", lambda: "2099-01-01T00:00:05Z")
        storage.save("2026-06-11", [_slot("10:00", "11:00")])
        storage.delete("2026-06-09")
        return ("file-1", "etag-new")

    res, storage, _settings, _now = _compact_with_upload(tmp_path, monkeypatch, upload)

    raw = storage.get_all_raw()
    assert res == {"ok": True}
    assert raw["2026-06-11"]["slots"] and raw["2026-06-09"]["deleted"] is True
    assert "2026-06-10" not in raw


@pytest.mark.parametrize("with_live_sick_day", [True, False])
def test_compact_doc_equals_the_doc_built_after_compact_local(tmp_path, with_live_sick_day):
    """Hochgeladen wird genau der Stand, den die Stores nach dem Aufräumen haben."""
    from src.sick_days import SickStore
    storage, settings, conflicts = _compaction_stores(tmp_path)
    storage.save("2026-06-10", [_slot("09:00", "17:00")])
    storage.delete("2026-06-10")
    sick = SickStore(str(tmp_path / "sick.json"), device_id="A")
    sick.save_range({"2026-06-11": 480, **({"2026-06-12": 480} if with_live_sick_day else {})})
    sick.delete_days(["2026-06-11"])
    base = {"kind": "entry", "key": "X", "candidates": [], "detected_at": "", "resolution": {"slots": []}}
    conflicts.save_all([
        {**base, "id": "alt", "resolved": True, "resolved_at": "2026-05-05T00:00:00Z", "resolved_by": "A"},
        {**base, "id": "offen", "resolved": False, "resolved_at": None, "resolved_by": None}])
    now = "2099-01-01T00:00:00Z"

    doc = build_local_doc(storage, settings, conflicts, sick_store=sick)
    compacted = sync.compact_doc(doc, now)
    assert "2026-06-10" in storage.get_all_raw()          # die Stores bleiben unangetastet
    compact_local(storage, settings, conflicts, now, sick_store=sick)
    after = build_local_doc(storage, settings, conflicts, sick_store=sick)

    for part in (compacted, after):
        part.pop("devices")                               # trägt den Zeitpunkt des Aufrufs
    assert compacted == after
