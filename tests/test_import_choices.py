"""Logik der Pro-Tag-Wahl beim Import (#686)."""

from src.import_choices import IMPORT, LOCAL, DayChoices, text_lines


def _rec(*slots):
    return {"slots": [
        {"start": s, "end": e, "pause": p, "kategorie": k} for s, e, p, k in slots]}


LOKAL_1 = _rec(("08:00", "12:00", 0, "Montage"))
IMPORT_1 = _rec(("09:00", "12:00", 15, ""), ("13:00", "17:00", 0, "Büro"))
LOKAL_2 = _rec(("10:00", "11:00", 0, ""))
IMPORT_2 = _rec(("10:00", "11:30", 0, ""))
NEU = _rec(("07:00", "08:00", 0, ""))


def _choices(has_pause=True):
    return DayChoices({
        "additions": [("2026-11-01", NEU)],
        "conflicts": [("2026-11-02", LOKAL_1, IMPORT_1),
                      ("2026-11-03", LOKAL_2, IMPORT_2)],
        "untouched": [], "out_of_range": 0,
    }, has_pause)


def test_default_keeps_local_and_takes_only_new_days():
    c = _choices()
    assert [c.get(i) for i in range(len(c))] == [LOCAL, LOCAL]
    assert c.decisions() == [{"date": "2026-11-01", "entry": NEU}]


def test_choice_applies_to_its_day_only():
    c = _choices()
    c.set(1, IMPORT)
    assert c.get(0) == LOCAL
    assert c.decisions() == [{"date": "2026-11-01", "entry": NEU},
                             {"date": "2026-11-03", "entry": IMPORT_2}]
    c.set(1, LOCAL)
    assert c.decisions() == [{"date": "2026-11-01", "entry": NEU}]


def test_set_all():
    c = _choices()
    c.set_all(IMPORT)
    assert [d["date"] for d in c.decisions()] == [
        "2026-11-01", "2026-11-02", "2026-11-03"]
    c.set_all(LOCAL)
    assert [d["date"] for d in c.decisions()] == ["2026-11-01"]


def test_row_label_names_day_and_choice():
    c = _choices()
    assert c.row_label(0) == "Mo, 02.11.2026 · lokal"
    c.set(0, IMPORT)
    assert c.row_label(0) == "Mo, 02.11.2026 · Import"
    assert c.title(0) == "Montag, 02.11.2026"


def test_texts_show_one_line_per_slot():
    local, imported = _choices().texts(0)
    assert local == "08:00 – 12:00 · Pause 0 min · Montage"
    assert imported == ("09:00 – 12:00 · Pause 15 min\n"
                        "13:00 – 17:00 · Pause 0 min · Büro")


def test_reservations_show_no_pause():
    assert _choices(has_pause=False).texts(0)[0] == "08:00 – 12:00 · Montage"


def test_day_without_slots_shows_dash():
    c = DayChoices({"additions": [],
                    "conflicts": [("2026-11-02", {"slots": []}, NEU)]}, True)
    assert c.texts(0)[0] == "—"


def test_text_lines_follow_the_longest_day_within_limits():
    c = _choices()
    assert c.max_lines() == 2
    assert text_lines(1) == 3
    assert text_lines(5) == 5
    assert text_lines(40) == 8
