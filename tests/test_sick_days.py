import glob
import json
import logging
import os

import pytest

from src import sick_days
from src.sick_days import SickBlock, SickStore, clean_section


@pytest.fixture
def store(tmp_path):
    return SickStore(str(tmp_path / "sick.json"), device_id="dev-a")


def _rec(minutes=480, deleted=False):
    return {"minutes": minutes, "modified_at": "2026-03-01T10:00:00Z",
            "device_id": "dev-x", "deleted": deleted}


def test_save_range_writes_live_days_with_stamp_and_device(store, monkeypatch):
    monkeypatch.setattr(sick_days, "utc_now_iso", lambda: "2026-03-02T08:00:00Z")
    store.save_range({"2026-03-02": 450})
    assert store.get_all_raw() == {"2026-03-02": {
        "minutes": 450, "deleted": False, "device_id": "dev-a",
        "modified_at": "2026-03-02T08:00:00Z"}}


def test_day_minutes_skips_tombstones(store):
    store.save_range({"2026-03-02": 480, "2026-03-03": 480})
    store.delete_days(["2026-03-03"])
    assert store.day_minutes() == {"2026-03-02": 480}
    assert store.is_sick("2026-03-02")
    assert not store.is_sick("2026-03-03")


def test_delete_days_writes_tombstones_with_zero_minutes(store):
    store.save_range({"2026-03-02": 480})
    store.delete_days(["2026-03-02"])
    rec = store.get_all_raw()["2026-03-02"]
    assert rec["deleted"] is True and rec["minutes"] == 0


def test_block_for_spans_month_and_year_boundary(store):
    days = {"2026-12-30": 480, "2026-12-31": 480, "2027-01-01": 0, "2027-01-02": 0}
    store.save_range(days)
    assert store.block_for("2027-01-01") == SickBlock("2026-12-30", "2027-01-02", days)
    assert store.block_for("2027-01-03") is None


def test_block_for_stops_at_gap_and_at_tombstone(store):
    store.save_range({"2026-03-02": 480, "2026-03-03": 480, "2026-03-04": 480,
                      "2026-03-06": 480})
    store.delete_days(["2026-03-04"])
    block = store.block_for("2026-03-02")
    assert block == SickBlock("2026-03-02", "2026-03-03",
                              {"2026-03-02": 480, "2026-03-03": 480})
    other = store.block_for("2026-03-06")
    assert other is not None and other.date_from == "2026-03-06"


def test_blocks_are_chronological_and_total_minutes_sums(store):
    store.save_range({"2026-05-04": 60, "2026-03-02": 480, "2026-03-03": 240})
    blocks = store.blocks()
    assert [b.date_from for b in blocks] == ["2026-03-02", "2026-05-04"]
    assert blocks[0].total_minutes == 720


def test_replace_block_tombstones_days_outside_new_range(store):
    store.save_range({"2026-03-02": 480, "2026-03-03": 480, "2026-03-04": 480})
    store.replace_block(["2026-03-02", "2026-03-03", "2026-03-04"],
                        {"2026-03-03": 300, "2026-03-04": 480})
    assert store.day_minutes() == {"2026-03-03": 300, "2026-03-04": 480}
    assert store.get_all_raw()["2026-03-02"]["deleted"] is True


def test_load_skips_bad_records_and_logs_no_dates(tmp_path, caplog):
    path = tmp_path / "sick.json"
    path.write_text(json.dumps({
        "2026-03-02": {"minutes": "8h", "modified_at": "x", "device_id": "d",
                       "deleted": False},
        "kaputt": _rec(),
        "2026-03-03": _rec(),
    }), encoding="utf-8")
    with caplog.at_level(logging.DEBUG):
        s = SickStore(str(path))
    assert s.day_minutes() == {"2026-03-03": 480}
    assert "2 unbrauchbare" in caplog.text
    assert "2026-" not in caplog.text


def test_corrupt_file_is_quarantined(tmp_path):
    path = tmp_path / "sick.json"
    path.write_text("{nope", encoding="utf-8")
    s = SickStore(str(path))
    assert s.day_minutes() == {}
    assert glob.glob(str(path) + ".corrupt-*")


def test_failed_write_rolls_back_memory(store, monkeypatch):
    store.save_range({"2026-03-02": 480})

    def boom(path, obj):
        raise OSError("voll")
    monkeypatch.setattr(sick_days, "atomic_write_json", boom)
    with pytest.raises(OSError):
        store.save_range({"2026-03-03": 480})
    with pytest.raises(OSError):
        store.delete_days(["2026-03-02"])
    assert store.day_minutes() == {"2026-03-02": 480}


@pytest.mark.parametrize("minutes", [1441, -1])
def test_save_range_rejects_out_of_range_minutes(store, minutes):
    with pytest.raises(ValueError):
        store.save_range({"2026-03-02": minutes})
    assert store.day_minutes() == {}


def test_save_range_rejects_non_date(store):
    with pytest.raises(ValueError):
        store.save_range({"morgen": 60})


def test_clean_section_drops_non_dict_and_bad_keys():
    assert clean_section([]) == {}
    assert clean_section("x") == {}


def test_clean_record_tombstone_gets_zero_minutes_and_exact_keys():
    rec = sick_days.clean_record({**_rec(300, True), "extra": 1})
    assert rec == {"minutes": 0, "modified_at": "2026-03-01T10:00:00Z",
                   "device_id": "dev-x", "deleted": True}
    assert sick_days.clean_record({**_rec(), "minutes": True}) is None
    assert sick_days.clean_record({**_rec(), "minutes": 1441}) is None


def test_apply_merge_requires_keys_and_replaces(store):
    store.save_range({"2026-03-02": 480})
    with pytest.raises(ValueError):
        store.apply_merge({"2026-03-03": {"minutes": 1}})
    assert store.day_minutes() == {"2026-03-02": 480}
    store.apply_merge({"2026-03-03": _rec(60)})
    assert store.day_minutes() == {"2026-03-03": 60}


def test_runs():
    assert sick_days.runs(["2026-03-04", "2026-03-02", "2026-03-03", "2026-03-09"]) == [
        ("2026-03-02", "2026-03-04"), ("2026-03-09", "2026-03-09")]
    assert sick_days.runs([]) == []


@pytest.mark.parametrize("stamp", ["9999", "", "2026-03-02 10:00:00",
                                   "2026-03-02T10:00:00+00:00", "2026-03-02T10:00Z"])
def test_clean_record_rejects_modified_at_outside_the_fixed_shape(stamp):
    assert sick_days.clean_record({**_rec(), "modified_at": stamp}) is None


def test_apply_merge_error_names_no_date(store):
    with pytest.raises(ValueError) as exc:
        store.apply_merge({"2026-03-03": {"minutes": 1}})
    assert "2026" not in str(exc.value)


def test_apply_merge_with_current_state_does_not_write(store, monkeypatch):
    store.save_range({"2026-03-02": 480})
    calls = []
    monkeypatch.setattr(store, "_save_to_disk", lambda: calls.append(1))
    store.apply_merge(store.get_all_raw())
    assert calls == []
    store.apply_merge({"2026-03-03": _rec(60)})
    assert calls == [1]


def test_apply_merge_empty_on_fresh_store_creates_no_file(tmp_path):
    path = tmp_path / "sick.json"
    SickStore(str(path)).apply_merge({})
    assert not path.exists()


def _at(monkeypatch, stamp):
    monkeypatch.setattr(sick_days, "utc_now_iso", lambda: stamp)


def test_save_range_keeps_the_record_of_unchanged_days(store, monkeypatch):
    _at(monkeypatch, "2026-03-02T08:00:00Z")
    store.save_range({"2026-03-02": 480, "2026-03-03": 480})
    _at(monkeypatch, "2026-03-05T09:00:00Z")
    store.save_range({"2026-03-02": 480, "2026-03-03": 240, "2026-03-04": 60})
    raw = store.get_all_raw()
    assert raw["2026-03-02"]["modified_at"] == "2026-03-02T08:00:00Z"
    assert raw["2026-03-03"] == {"minutes": 240, "deleted": False,
                                 "device_id": "dev-a",
                                 "modified_at": "2026-03-05T09:00:00Z"}
    assert raw["2026-03-04"]["modified_at"] == "2026-03-05T09:00:00Z"


def test_save_range_keeps_an_unchanged_day_of_another_device(store):
    store.apply_merge({"2026-03-02": _rec(480)})
    store.save_range({"2026-03-02": 480})
    assert store.get_all_raw()["2026-03-02"] == _rec(480)


def test_save_range_revives_a_tombstone_with_a_new_stamp(store, monkeypatch):
    store.apply_merge({"2026-03-02": _rec(0, deleted=True)})
    _at(monkeypatch, "2026-03-05T09:00:00Z")
    store.save_range({"2026-03-02": 0})
    assert store.get_all_raw()["2026-03-02"] == {
        "minutes": 0, "deleted": False, "device_id": "dev-a",
        "modified_at": "2026-03-05T09:00:00Z"}


def test_save_range_without_a_change_does_not_write(store, monkeypatch):
    store.save_range({"2026-03-02": 480})
    calls = []
    monkeypatch.setattr(store, "_save_to_disk", lambda: calls.append(1))
    store.save_range({"2026-03-02": 480})
    assert calls == []


def test_replace_block_keeps_unchanged_days_and_tombstones_removed_ones(
        store, monkeypatch):
    store.apply_merge({"2026-03-02": _rec(480), "2026-03-03": _rec(480),
                       "2026-03-04": _rec(480)})
    _at(monkeypatch, "2026-03-05T09:00:00Z")
    store.replace_block(["2026-03-02", "2026-03-03", "2026-03-04"],
                        {"2026-03-03": 480, "2026-03-04": 240})
    raw = store.get_all_raw()
    assert raw["2026-03-02"] == {"minutes": 0, "deleted": True,
                                 "device_id": "dev-a",
                                 "modified_at": "2026-03-05T09:00:00Z"}
    assert raw["2026-03-03"] == _rec(480)
    assert raw["2026-03-04"]["modified_at"] == "2026-03-05T09:00:00Z"
    assert raw["2026-03-04"]["minutes"] == 240


def test_replace_block_without_a_change_does_not_write(store, monkeypatch):
    store.save_range({"2026-03-02": 480, "2026-03-03": 480})
    calls = []
    monkeypatch.setattr(store, "_save_to_disk", lambda: calls.append(1))
    store.replace_block(["2026-03-02", "2026-03-03"],
                        {"2026-03-02": 480, "2026-03-03": 480})
    assert calls == []


# --- Beschädigte Datei (#486) --------------------------------------------------------------------

def _sick_backups(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir() if ".corrupt-" in p.name)


def test_dropped_days_are_backed_up_before_the_file_is_healed(tmp_path):
    original = {"2026-03-02": {"minutes": "8h", "modified_at": "x", "device_id": "d", "deleted": False},
                "kaputt": _rec(), "2026-03-03": _rec()}
    path = tmp_path / "sick.json"
    path.write_text(json.dumps(original), encoding="utf-8")

    store = SickStore(str(path))

    (name,) = _sick_backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original
    assert list(json.loads(path.read_text(encoding="utf-8"))) == ["2026-03-03"]
    assert store.repair_notice is not None
    assert store.repair_notice.backup_path == str(tmp_path / name)
    assert "2" in store.repair_notice.problems and "2026-" not in store.repair_notice.problems
    assert SickStore(str(path)).repair_notice is None                    # geheilt


@pytest.mark.parametrize("content", ["[]", "[1, 2]", '"text"', "42", "{kaputt"])
def test_a_non_object_top_level_is_quarantined_instead_of_overwritten(tmp_path, content):
    path = tmp_path / "sick.json"
    path.write_text(content, encoding="utf-8")

    store = SickStore(str(path))
    notice = store.repair_notice
    store.save_range({"2026-03-02": 480})

    (name,) = _sick_backups(tmp_path)
    assert (tmp_path / name).read_text(encoding="utf-8") == content
    assert notice.backup_path == str(tmp_path / name)                     # nicht still


@pytest.mark.parametrize("write_way", ["save_range", "replace_block", "delete_days", "apply_merge"])
def test_every_way_of_writing_backs_up_first_after_a_failed_backup(tmp_path, monkeypatch, write_way):
    original = {"kaputt": _rec(), "2026-03-03": _rec()}
    path = tmp_path / "sick.json"
    path.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr("src.json_store.backup_corrupt", lambda *_a: (_ for _ in ()).throw(OSError()))
    store = SickStore(str(path), device_id="dev-a")
    monkeypatch.undo()

    {"save_range": lambda: store.save_range({"2026-03-04": 480}),
     "replace_block": lambda: store.replace_block(["2026-03-03"], {"2026-03-03": 300}),
     "delete_days": lambda: store.delete_days(["2026-03-03"]),
     "apply_merge": lambda: store.apply_merge({"2026-03-05": _rec()}),
     }[write_way]()

    (name,) = _sick_backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


def test_without_a_backup_nothing_is_written_until_the_next_save_backs_up(tmp_path, monkeypatch):
    original = {"kaputt": _rec(), "2026-03-03": _rec()}
    path = tmp_path / "sick.json"
    path.write_text(json.dumps(original), encoding="utf-8")

    def refuse(*_args):
        raise OSError("Platte voll")
    monkeypatch.setattr("src.json_store.backup_corrupt", refuse)
    store = SickStore(str(path))

    assert json.loads(path.read_text(encoding="utf-8")) == original
    assert store.repair_notice.backup_path is None

    monkeypatch.undo()
    store.save_range({"2026-03-04": 480})

    (name,) = _sick_backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


def test_a_clean_file_has_no_notice_and_stays_untouched(tmp_path):
    content = json.dumps({"2026-03-02": _rec(), "2026-03-03": _rec(minutes=0, deleted=True)})
    path = tmp_path / "sick.json"
    path.write_text(content, encoding="utf-8")
    mtime = os.path.getmtime(path)

    store = SickStore(str(path))

    assert store.repair_notice is None
    assert _sick_backups(tmp_path) == []
    assert path.read_text(encoding="utf-8") == content and os.path.getmtime(path) == mtime


def test_a_lone_surrogate_in_the_device_drops_the_day_so_saving_works_again(tmp_path):
    path = tmp_path / "sick.json"
    path.write_text('{"2026-03-02": {"minutes": 480, "modified_at": "2026-03-01T10:00:00Z", '
                    '"device_id": "dev\\ud800", "deleted": false}}', encoding="utf-8")

    store = SickStore(str(path), device_id="dev-a")
    store.save_range({"2026-03-04": 480})                                 # warf UnicodeEncodeError

    assert store.day_minutes() == {"2026-03-04": 480}


def test_clean_record_rejects_a_lone_surrogate_in_the_device():
    assert sick_days.clean_record({**_rec(), "device_id": "dev\ud800"}) is None
