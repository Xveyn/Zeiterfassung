"""Zwischengespeicherter Stand des letzten erfolgreichen Update-Checks (#579):
Release (in der Form der GitHub-Antwort), Kanal und Changelog in
`settings.json`. Die Datei ist Fremddaten — alles wird beim Lesen geprüft."""

from src.updater import (
    UPDATE_CACHE_KEY, Asset, Release, UpdateCache, cached_changelog,
    changelog_to_fetch, fetch_missing_changelog, read_update_cache, release_from_payload,
    release_to_payload, remember_check, store_update_cache,
)

STABLE = Release(
    version="1.30.1", html_url="https://github.com/x/releases/tag/v1.30.1",
    assets=(Asset("Zeiterfassung_Setup.exe", "https://dl/setup.exe"),
            Asset("SHA256SUMS", "https://dl/sums")),
    release_id="1.30.1", notes="kuratiert",
)
PRE = Release(
    version="1.30.1", html_url="https://github.com/x/releases/tag/v1.30.1-pre.1",
    assets=(), release_id="1.30.1-pre.1", is_prerelease=True,
    notes="* fix(pwa): etwas by @jemand in #1",
)


class _Settings:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value


def test_a_release_survives_the_round_trip_through_the_github_form():
    for release in (STABLE, PRE):
        assert release_from_payload(release_to_payload(release)) == release


def test_store_and_read_give_back_release_channel_and_changelog():
    raw = store_update_cache(None, STABLE, False, ("1.30.1", "## Neu\n- x"))
    cache = read_update_cache(raw, include_prereleases=False)
    assert cache == UpdateCache(release=STABLE, prereleases=False,
                                changelog_version="1.30.1",
                                changelog_text="## Neu\n- x")


def test_a_cache_of_the_other_channel_is_not_shown():
    raw = store_update_cache(None, PRE, True, None)
    assert read_update_cache(raw, include_prereleases=True) is not None
    assert read_update_cache(raw, include_prereleases=False) is None


def test_foreign_or_broken_data_reads_as_no_cache():
    for raw in (None, "", [], 5, {}, {"release": 5}, {"release": {"tag_name": "v1.0.0"}},
                {"release": release_to_payload(STABLE)},          # Kanal fehlt
                {"release": release_to_payload(STABLE), "prereleases": "nein"}):
        assert read_update_cache(raw, include_prereleases=False) is None, raw


def _with_release(**changes):
    payload = release_to_payload(STABLE)
    payload.update(changes)
    return {"release": payload, "prereleases": False}


def test_wrong_types_in_the_stored_release_never_throw():
    """settings.json ist Fremddaten: ein falscher Typ darf den Einstellungen-
    Dialog nicht am Öffnen hindern, er gilt als kein Stand (M1 aus dem Review)."""
    for raw in (_with_release(tag_name=130), _with_release(tag_name=["v1"]),
                _with_release(tag_name={"v": 1}), _with_release(tag_name=""),
                _with_release(tag_name="v" + "9" * 5000),
                _with_release(tag_name="kein-tag"),
                _with_release(html_url=5), _with_release(html_url="")):
        assert read_update_cache(raw, include_prereleases=False) is None, raw["release"]


def test_unusable_parts_of_the_stored_release_are_dropped_not_fatal():
    cache = read_update_cache(_with_release(
        assets=[{"name": 5, "browser_download_url": "https://dl/x"},
                {"name": "ok.exe", "browser_download_url": ["kaputt"]},
                "kein-asset",
                {"name": "Zeiterfassung_Setup.exe", "browser_download_url": "https://dl/setup.exe"}],
        body=["kein", "text"], prerelease="ja"), include_prereleases=False)
    assert cache is not None
    assert cache.release.assets == (Asset("Zeiterfassung_Setup.exe", "https://dl/setup.exe"),)
    assert cache.release.notes == ""
    assert cache.release.is_prerelease is False
    for assets in (5, "x", {"a": 1}):
        cache = read_update_cache(_with_release(assets=assets), include_prereleases=False)
        assert cache is not None and cache.release.assets == ()


def test_a_broken_changelog_part_keeps_the_release_but_drops_the_text():
    raw = {"release": release_to_payload(STABLE), "prereleases": False,
           "changelog": {"version": 7, "text": ["kaputt"]}}
    cache = read_update_cache(raw, include_prereleases=False)
    assert cache is not None and cache.release == STABLE
    assert (cache.changelog_version, cache.changelog_text) == ("", "")


def test_a_new_check_without_changelog_keeps_the_stored_one():
    raw = store_update_cache(None, STABLE, False, ("1.30.1", "Text 1.30.1"))
    raw = store_update_cache(raw, PRE, True, None)
    assert cached_changelog(raw, "1.30.1") == "Text 1.30.1"


def test_the_changelog_is_looked_up_by_version_regardless_of_channel():
    raw = store_update_cache(None, PRE, True, ("1.30.1", "Text"))
    assert cached_changelog(raw, "1.30.1") == "Text"
    assert cached_changelog(raw, "1.30.0") is None
    assert cached_changelog(None, "1.30.1") is None
    assert cached_changelog({"changelog": {"version": "1.30.1", "text": ""}}, "1.30.1") is None


def test_the_changelog_to_fetch_is_the_one_the_result_needs_unless_cached():
    # Neuere Version: deren Changelog; aktuell: der der installierten Version.
    assert changelog_to_fetch(None, STABLE, "1.30.0") == "1.30.1"
    assert changelog_to_fetch(None, STABLE, "1.30.1") == "1.30.1"
    raw = store_update_cache(None, STABLE, False, ("1.30.1", "Text"))
    assert changelog_to_fetch(raw, STABLE, "1.30.0") is None


def test_a_prerelease_needs_no_changelog_its_notes_come_with_the_release():
    assert changelog_to_fetch(None, PRE, "1.30.1") is None


def test_remember_check_writes_the_cache_under_its_key():
    settings = _Settings({UPDATE_CACHE_KEY: store_update_cache(None, STABLE, False, ("1.30.1", "T"))})
    remember_check(settings, PRE, True, None)
    cache = read_update_cache(settings.data[UPDATE_CACHE_KEY], include_prereleases=True)
    assert cache is not None and cache.release == PRE
    assert cache.changelog_text == "T"


def test_the_cache_is_a_local_setting_that_survives_loading(tmp_path):
    """Gerätelokal: der Stand hängt an der installierten Version und am Kanal
    dieses Geräts. Die Vorgabe ist ein Dict, weil `_coerce` beim Laden nur Werte
    vom Typ der Vorgabe durchlässt."""
    from src.settings import DEFAULTS, SYNCED_SETTING_KEYS, Settings
    assert UPDATE_CACHE_KEY not in SYNCED_SETTING_KEYS
    assert DEFAULTS[UPDATE_CACHE_KEY] == {}
    path = tmp_path / "settings.json"
    stored = store_update_cache(None, STABLE, False, ("1.30.1", "T"))
    Settings(str(path)).set(UPDATE_CACHE_KEY, stored)
    assert Settings(str(path)).get(UPDATE_CACHE_KEY) == stored


def test_fetch_missing_changelog_loads_only_what_is_needed_and_not_stored():
    calls = []

    def fetch(version):
        calls.append(version)
        return "Text " + version

    assert fetch_missing_changelog(None, STABLE, "1.30.0", fetch) == ("1.30.1", "Text 1.30.1")
    raw = store_update_cache(None, STABLE, False, ("1.30.1", "Text 1.30.1"))
    assert fetch_missing_changelog(raw, STABLE, "1.30.0", fetch) is None
    assert fetch_missing_changelog(None, PRE, "1.30.1", fetch) is None
    assert calls == ["1.30.1"]


def test_a_failed_changelog_fetch_stores_nothing():
    assert fetch_missing_changelog(None, STABLE, "1.30.0", lambda version: None) is None
