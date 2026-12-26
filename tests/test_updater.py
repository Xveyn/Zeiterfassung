import json
import socket
from datetime import date
from http.client import BadStatusLine, IncompleteRead
from io import BytesIO
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import pytest

from src.updater import (
    FAILURE_TEXTS, Asset, CheckOutcome, Release, check_for_update,
    check_for_update_outcome, classify_fetch_error, check_latest_release, frequency_for_label,
    is_newer, manual_check_toast_text, pick_asset_url, release_from_payload,
    resolve_check_result, select_newest_payload, should_check, today_iso,
    update_toast_text,
)


class TestIsNewer:
    def test_same_version_is_not_newer(self):
        assert is_newer("1.8.3", "1.8.3") is False

    def test_higher_minor_is_newer(self):
        assert is_newer("1.8.3", "1.9.0") is True

    def test_lower_is_not_newer(self):
        assert is_newer("1.9.0", "1.8.3") is False

    def test_two_digit_patch_compares_numerically_not_lex(self):
        assert is_newer("1.8.3", "1.8.10") is True

    def test_higher_major_is_newer(self):
        assert is_newer("1.8.3", "2.0.0") is True

    def test_prerelease_of_same_base_is_newer_than_release(self):
        assert is_newer("1.18.2", "1.18.2-pre.1") is True

    def test_release_is_not_newer_than_its_own_prerelease(self):
        assert is_newer("1.18.2-pre.1", "1.18.2") is False

    def test_higher_prerelease_number_is_newer(self):
        assert is_newer("1.18.2-pre.1", "1.18.2-pre.2") is True

    def test_same_prerelease_is_not_newer(self):
        assert is_newer("1.18.2-pre.2", "1.18.2-pre.2") is False

    def test_next_patch_is_newer_than_prerelease(self):
        assert is_newer("1.18.2-pre.5", "1.18.3") is True

    def test_unparsable_latest_is_not_newer(self):
        # Kaputter Tag darf die Auswahl nicht sprengen — still ignorieren.
        assert is_newer("1.18.2", "nightly") is False

    def test_unparsable_current_is_not_newer(self):
        assert is_newer("nightly", "1.18.2") is False


class TestTodayIso:
    def test_returns_iso_date_string(self):
        result = today_iso()
        # Roundtrip-Parse stellt sicher, dass es ein gültiges ISO-Datum ist
        assert date.fromisoformat(result) == date.today()


class TestShouldCheck:
    def test_empty_string_daily_returns_true(self):
        assert should_check("", "daily", today=date(2026, 4, 28)) is True

    def test_none_daily_returns_true(self):
        assert should_check(None, "daily", today=date(2026, 4, 28)) is True

    def test_daily_yesterday_returns_true(self):
        assert should_check("2026-04-27", "daily", today=date(2026, 4, 28)) is True

    def test_daily_today_returns_false(self):
        assert should_check("2026-04-28", "daily", today=date(2026, 4, 28)) is False

    def test_daily_invalid_string_returns_true(self):
        assert should_check("not-a-date", "daily", today=date(2026, 4, 28)) is True

    def test_weekly_six_days_ago_returns_false(self):
        assert should_check("2026-04-22", "weekly", today=date(2026, 4, 28)) is False

    def test_weekly_seven_days_ago_returns_true(self):
        assert should_check("2026-04-21", "weekly", today=date(2026, 4, 28)) is True

    def test_monthly_twenty_nine_days_ago_returns_false(self):
        assert should_check("2026-03-31", "monthly", today=date(2026, 4, 29)) is False

    def test_monthly_thirty_days_ago_returns_true(self):
        assert should_check("2026-03-30", "monthly", today=date(2026, 4, 29)) is True

    def test_never_returns_false_even_without_last_check(self):
        assert should_check("", "never", today=date(2026, 4, 28)) is False

    def test_never_returns_false_even_long_overdue(self):
        assert should_check("2020-01-01", "never", today=date(2026, 4, 28)) is False


class TestFrequencyForLabel:
    def test_known_label_maps_to_value(self):
        assert frequency_for_label("Wöchentlich") == "weekly"

    def test_unknown_label_falls_back_to_daily(self):
        assert frequency_for_label("Quatsch") == "daily"


class TestUpdateToastText:
    def test_contains_version_and_hint(self):
        from src.updater import Release
        release = Release(version="1.9.0", html_url="https://x", assets=())
        text = update_toast_text(release)
        assert "1.9.0" in text
        assert "Updates" in text


def _three_assets(version: str) -> list[Asset]:
    return [
        Asset(name="Zeiterfassung_Setup.exe", url="https://example.com/exe"),
        Asset(name=f"Zeiterfassung-{version}-arm64.dmg", url="https://example.com/dmg"),
        Asset(name=f"Zeiterfassung-{version}-x86_64.AppImage", url="https://example.com/appimage"),
    ]


class TestPickAssetUrl:
    def test_windows_picks_exe(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "Windows", "1.9.0", "AMD64") == "https://example.com/exe"

    def test_darwin_picks_arm_dmg(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "Darwin", "1.9.0", "arm64") == "https://example.com/dmg"

    def test_linux_picks_appimage(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "Linux", "1.9.0", "x86_64") == "https://example.com/appimage"

    def test_unknown_system_returns_none(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "FreeBSD", "1.9.0", "x86_64") is None

    def test_missing_asset_returns_none(self):
        assets = [Asset(name="Zeiterfassung-1.9.0-x86_64.AppImage", url="u")]
        assert pick_asset_url(assets, "Windows", "1.9.0", "AMD64") is None

    def test_version_mismatch_in_dmg_name_returns_none(self):
        assets = [Asset(name="Zeiterfassung-1.8.0-arm64.dmg", url="u")]
        assert pick_asset_url(assets, "Darwin", "1.9.0", "arm64") is None

    def test_intel_mac_gets_nothing(self):
        # CI baut nur arm64. Ohne Architektur-Pruefung bekaeme ein Intel-Mac
        # die arm64-DMG angeboten — sie laeuft dort nicht.
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "Darwin", "1.9.0", "x86_64") is None

    def test_arm_linux_gets_nothing(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(assets, "Linux", "1.9.0", "aarch64") is None

    def test_apple_silicon_gets_the_dmg(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(
            assets, "Darwin", "1.9.0", "arm64") == "https://example.com/dmg"

    def test_amd64_linux_gets_the_appimage(self):
        assets = _three_assets("1.9.0")
        assert pick_asset_url(
            assets, "Linux", "1.9.0", "x86_64") == "https://example.com/appimage"

    def test_windows_ignores_the_machine(self):
        # Der Setup-Name traegt keine Architektur; Windows-Builds sind x64.
        assets = _three_assets("1.9.0")
        assert pick_asset_url(
            assets, "Windows", "1.9.0", "AMD64") == "https://example.com/exe"


def _api_response(payload: dict) -> BytesIO:
    return BytesIO(json.dumps(payload).encode("utf-8"))


HAPPY_PAYLOAD = {
    "tag_name": "v1.9.0",
    "html_url": "https://github.com/MargenHeld/Zeiterfassung/releases/tag/v1.9.0",
    "assets": [
        {"name": "Zeiterfassung_Setup.exe", "browser_download_url": "https://example.com/exe"},
        {"name": "Zeiterfassung-1.9.0-arm64.dmg", "browser_download_url": "https://example.com/dmg"},
        {"name": "Zeiterfassung-1.9.0-x86_64.AppImage", "browser_download_url": "https://example.com/appimage"},
    ],
}


class TestCheckLatestRelease:
    def test_happy_path_strips_v_prefix_and_parses_assets(self):
        with patch("src.updater.urlopen", return_value=_api_response(HAPPY_PAYLOAD)):
            release = check_latest_release("MargenHeld/Zeiterfassung")
        assert release is not None
        assert release.version == "1.9.0"
        assert release.html_url.endswith("/v1.9.0")
        assert len(release.assets) == 3
        assert release.assets[0].name == "Zeiterfassung_Setup.exe"
        assert release.assets[0].url == "https://example.com/exe"

    def test_url_error_returns_none(self):
        with patch("src.updater.urlopen", side_effect=URLError("offline")):
            assert check_latest_release("any/repo") is None

    def test_http_404_returns_none(self):
        err = HTTPError(url="x", code=404, msg="Not Found", hdrs=None, fp=None)
        with patch("src.updater.urlopen", side_effect=err):
            assert check_latest_release("any/repo") is None

    def test_socket_timeout_returns_none(self):
        with patch("src.updater.urlopen", side_effect=socket.timeout()):
            assert check_latest_release("any/repo") is None

    def test_invalid_json_returns_none(self):
        with patch("src.updater.urlopen", return_value=BytesIO(b"not json{{")):
            assert check_latest_release("any/repo") is None

    def test_missing_tag_name_returns_none(self):
        payload = {"html_url": "x", "assets": []}
        with patch("src.updater.urlopen", return_value=_api_response(payload)):
            assert check_latest_release("any/repo") is None

    def test_missing_html_url_returns_none(self):
        payload = {"tag_name": "v1.9.0", "assets": []}
        with patch("src.updater.urlopen", return_value=_api_response(payload)):
            assert check_latest_release("any/repo") is None

    def test_malformed_assets_are_filtered(self):
        # Asset ohne browser_download_url + Asset als String → werden geskippt
        payload = {
            "tag_name": "v1.9.0",
            "html_url": "x",
            "assets": [
                {"name": "ok", "browser_download_url": "u1"},
                {"name": "incomplete"},                       # ohne URL
                "not-a-dict",                                 # falscher Typ
                {"name": "ok2", "browser_download_url": "u2"},
            ],
        }
        with patch("src.updater.urlopen", return_value=_api_response(payload)):
            release = check_latest_release("any/repo")
        assert release is not None
        assert len(release.assets) == 2
        assert {a.name for a in release.assets} == {"ok", "ok2"}

    def test_uppercase_v_prefix_is_stripped(self):
        payload = dict(HAPPY_PAYLOAD, tag_name="V1.9.0")
        with patch("src.updater.urlopen", return_value=_api_response(payload)):
            release = check_latest_release("any/repo")
        assert release is not None
        assert release.version == "1.9.0"


class TestResolveCheckResult:
    def test_no_connection_returns_failure_status_without_changelog(self):
        result = resolve_check_result("1.18.0", None)
        assert result == {
            "status_text": FAILURE_TEXTS["other"],
            "show_download": False,
            "changelog_version": None,
            "changelog_notes": None,
            "persist": None,
            "latest_release": None,
        }

    def test_current_version_shows_changelog_of_installed_version(self):
        release = Release(version="1.18.0", html_url="https://x", assets=())
        result = resolve_check_result("1.18.0", release)
        assert result["status_text"] == "Du hast die aktuelle Version (1.18.0)."
        assert result["show_download"] is False
        assert result["changelog_version"] == "1.18.0"
        assert result["changelog_notes"] is None
        assert result["persist"] is None
        assert result["latest_release"] is None

    def test_newer_release_shows_download_and_persists_dismissal(self):
        release = Release(version="1.19.0", html_url="https://x", assets=())
        result = resolve_check_result("1.18.0", release)
        assert result["status_text"] == "Version 1.19.0 verfügbar"
        assert result["show_download"] is True
        assert result["changelog_version"] == "1.19.0"
        assert result["changelog_notes"] is None
        assert result["persist"] == {
            "dismissed_version": "1.19.0",
            "update_toast_shown_version": "1.19.0",
        }
        assert result["latest_release"] is release

    def test_newer_prerelease_labels_status_and_uses_release_notes(self):
        release = Release(
            version="1.19.0", html_url="https://x", assets=(),
            release_id="1.19.0-pre.2", is_prerelease=True, notes="## What's Changed",
        )
        result = resolve_check_result("1.19.0", release)
        assert result["status_text"] == "Vorabversion 1.19.0-pre.2 verfügbar"
        assert result["show_download"] is True
        assert result["changelog_version"] is None
        assert result["changelog_notes"] == "## What's Changed"
        assert result["persist"] == {
            "dismissed_version": "1.19.0-pre.2",
            "update_toast_shown_version": "1.19.0-pre.2",
        }
        assert result["latest_release"] is release

    def test_own_prerelease_build_shows_its_own_notes(self):
        # Der Tester läuft auf genau diesem Build: der CHANGELOG der
        # Basisversion wäre der Stand, den er NICHT mehr hat.
        release = Release(
            version="1.19.0", html_url="https://x", assets=(),
            release_id="1.19.0-pre.2", is_prerelease=True, notes="## What's Changed",
        )
        result = resolve_check_result("1.19.0-pre.2", release)
        assert result["status_text"] == "Du hast die aktuelle Version (1.19.0-pre.2)."
        assert result["show_download"] is False
        assert result["changelog_version"] is None
        assert result["changelog_notes"] == "## What's Changed"
        assert result["persist"] is None

    def test_older_prerelease_than_installed_shows_installed_changelog(self):
        # Pre-Nutzer auf pre.3 bekommt pre.2 angeboten (kann bei Alt-Builds
        # passieren): kein Download, Changelog der eigenen Basisversion.
        release = Release(
            version="1.19.0", html_url="https://x", assets=(),
            release_id="1.19.0-pre.2", is_prerelease=True, notes="## What's Changed",
        )
        result = resolve_check_result("1.19.0-pre.3", release)
        assert result["show_download"] is False
        assert result["changelog_version"] == "1.19.0"
        assert result["changelog_notes"] is None

    def test_prerelease_user_is_not_offered_the_plain_release(self):
        # Nach der Ordnung ist der Pre-Build neuer als sein echtes Release.
        release = Release(version="1.19.0", html_url="https://x", assets=())
        result = resolve_check_result("1.19.0-pre.2", release)
        assert result["status_text"] == "Du hast die aktuelle Version (1.19.0-pre.2)."
        assert result["show_download"] is False
        assert result["changelog_version"] == "1.19.0"


PRERELEASE_PAYLOAD = {
    "tag_name": "v1.19.0-pre.2",
    "html_url": "https://github.com/MargenHeld/Zeiterfassung/releases/tag/v1.19.0-pre.2",
    "prerelease": True,
    "body": "## What's Changed\n* feat: etwas Neues by @someone in #170",
    "assets": [
        {"name": "Zeiterfassung_Setup.exe", "browser_download_url": "https://example.com/pre-exe"},
        {"name": "Zeiterfassung-1.19.0-arm64.dmg", "browser_download_url": "https://example.com/pre-dmg"},
    ],
}


class TestReleaseIdentity:
    def test_release_id_defaults_to_version(self):
        # Alt-Konstruktion ohne release_id (Tests, echte Releases): die
        # Kennung IST die Version.
        release = Release(version="1.19.0", html_url="x", assets=())
        assert release.release_id == "1.19.0"
        assert release.is_prerelease is False
        assert release.notes == ""


class TestReleaseFromPayload:
    def test_prerelease_payload_splits_id_and_base_version(self):
        release = release_from_payload(PRERELEASE_PAYLOAD)
        assert release is not None
        assert release.release_id == "1.19.0-pre.2"
        # version = Basisversion, weil die Assets so heißen
        assert release.version == "1.19.0"
        assert release.is_prerelease is True
        assert release.notes.startswith("## What's Changed")
        assert len(release.assets) == 2

    def test_real_release_payload_has_matching_id_and_version(self):
        release = release_from_payload(HAPPY_PAYLOAD)
        assert release is not None
        assert release.release_id == "1.9.0"
        assert release.version == "1.9.0"
        assert release.is_prerelease is False
        assert release.notes == ""

    def test_missing_tag_returns_none(self):
        assert release_from_payload({"html_url": "x"}) is None

    def test_missing_html_url_returns_none(self):
        assert release_from_payload({"tag_name": "v1.9.0"}) is None

    def test_non_dict_returns_none(self):
        assert release_from_payload("not-a-dict") is None


def _entry(tag, prerelease=False, draft=False):
    return {
        "tag_name": tag, "html_url": f"https://x/{tag}",
        "prerelease": prerelease, "draft": draft, "assets": [],
    }


class TestSelectNewestPayload:
    def test_picks_prerelease_over_its_own_release(self):
        newest = select_newest_payload([
            _entry("v1.19.0"),
            _entry("v1.19.0-pre.2", prerelease=True),
            _entry("v1.19.0-pre.1", prerelease=True),
        ])
        assert newest["tag_name"] == "v1.19.0-pre.2"

    def test_picks_higher_release_over_older_prerelease(self):
        newest = select_newest_payload([
            _entry("v1.18.2-pre.5", prerelease=True),
            _entry("v1.19.0"),
        ])
        assert newest["tag_name"] == "v1.19.0"

    def test_order_in_list_does_not_matter(self):
        newest = select_newest_payload([
            _entry("v1.19.0-pre.1", prerelease=True),
            _entry("v1.19.0-pre.10", prerelease=True),
            _entry("v1.18.0"),
        ])
        assert newest["tag_name"] == "v1.19.0-pre.10"

    def test_drafts_are_skipped(self):
        newest = select_newest_payload([
            _entry("v1.20.0", draft=True),
            _entry("v1.19.0"),
        ])
        assert newest["tag_name"] == "v1.19.0"

    def test_unparsable_tags_are_skipped(self):
        newest = select_newest_payload([
            _entry("nightly"),
            _entry("v1.19.0"),
        ])
        assert newest["tag_name"] == "v1.19.0"

    def test_empty_list_returns_none(self):
        assert select_newest_payload([]) is None

    def test_only_unparsable_returns_none(self):
        assert select_newest_payload([_entry("nightly")]) is None


class TestCheckForUpdate:
    def test_without_prereleases_uses_latest_endpoint(self):
        seen = {}

        def fake_urlopen(request, timeout=None):
            seen["url"] = request.full_url
            return _api_response(HAPPY_PAYLOAD)

        with patch("src.updater.urlopen", side_effect=fake_urlopen):
            release = check_for_update("any/repo", include_prereleases=False)
        assert seen["url"].endswith("/releases/latest")
        assert release.release_id == "1.9.0"

    def test_with_prereleases_uses_list_endpoint_and_picks_maximum(self):
        seen = {}

        def fake_urlopen(request, timeout=None):
            seen["url"] = request.full_url
            return _api_response([HAPPY_PAYLOAD, PRERELEASE_PAYLOAD])

        with patch("src.updater.urlopen", side_effect=fake_urlopen):
            release = check_for_update("any/repo", include_prereleases=True)
        assert "/releases?per_page=10" in seen["url"]
        assert release.release_id == "1.19.0-pre.2"

    def test_list_endpoint_network_error_returns_none(self):
        with patch("src.updater.urlopen", side_effect=URLError("offline")):
            assert check_for_update("any/repo", include_prereleases=True) is None

    def test_list_endpoint_unexpected_shape_returns_none(self):
        # API liefert wider Erwarten ein Objekt statt einer Liste.
        with patch("src.updater.urlopen", return_value=_api_response({"message": "rate limited"})):
            assert check_for_update("any/repo", include_prereleases=True) is None

    def test_list_endpoint_empty_returns_none(self):
        with patch("src.updater.urlopen", return_value=_api_response([])):
            assert check_for_update("any/repo", include_prereleases=True) is None


class TestPickAssetUrlForPrerelease:
    def test_prerelease_assets_carry_base_version_in_name(self):
        release = release_from_payload(PRERELEASE_PAYLOAD)
        url = pick_asset_url(release.assets, "Darwin", release.version, "arm64")
        assert url == "https://example.com/pre-dmg"


class TestUpdateToastTextForPrerelease:
    def test_prerelease_toast_names_it_a_vorabversion(self):
        release = Release(
            version="1.19.0", html_url="https://x", assets=(),
            release_id="1.19.0-pre.2", is_prerelease=True,
        )
        text = update_toast_text(release)
        assert text.startswith("Vorabversion 1.19.0-pre.2 verfügbar")
        assert "Einstellungen → Updates" in text

    def test_real_release_toast_unchanged(self):
        release = Release(version="1.19.0", html_url="https://x", assets=())
        assert update_toast_text(release).startswith("Version 1.19.0 verfügbar")


class TestManualCheckToastText:
    """Der Tray-Menüpunkt „Nach Updates suchen" meldet sich in JEDEM Fall —
    anders als der Hintergrund-Check, der bei „alles aktuell" schweigt. Bei
    verstecktem Fenster ist der Toast die einzige Antwortmöglichkeit."""

    def test_failed_fetch_says_so(self):
        assert manual_check_toast_text("1.19.1", None) == FAILURE_TEXTS["other"]

    def test_failed_fetch_names_the_reason(self):
        assert manual_check_toast_text(
            "1.19.1", None, "offline") == FAILURE_TEXTS["offline"]

    def test_up_to_date_names_the_installed_build(self):
        release = Release(version="1.19.1", html_url="https://x", assets=())
        assert manual_check_toast_text("1.19.1", release) == (
            "Du hast die aktuelle Version (1.19.1).")

    def test_newer_release_points_at_the_updates_tab(self):
        release = Release(version="1.20.0", html_url="https://x", assets=())
        text = manual_check_toast_text("1.19.1", release)
        assert text == update_toast_text(release)
        assert "1.20.0" in text and "Einstellungen" in text

    def test_newer_prerelease_is_labelled_as_such(self):
        release = Release(version="1.19.1", html_url="https://x", assets=(),
                          release_id="1.19.1-pre.1", is_prerelease=True)
        assert manual_check_toast_text("1.19.1", release).startswith(
            "Vorabversion 1.19.1-pre.1 verfügbar")


class TestFetchFailureIsLogged:
    """Ein gescheiterter Release-Abruf hinterlässt eine Spur mit Grund
    (sonst ist „Update nicht gefunden" im --noconsole-Build unauffindbar)."""

    def test_http_403_logged_with_status(self, caplog):
        err = HTTPError(url="x", code=403, msg="rate limit exceeded", hdrs=None, fp=None)
        with patch("src.updater.urlopen", side_effect=err), \
                caplog.at_level("WARNING", logger="src.updater"):
            assert check_latest_release("any/repo") is None
        assert "403" in caplog.text

    def test_offline_logged_with_exception_type(self, caplog):
        with patch("src.updater.urlopen", side_effect=URLError("offline")), \
                caplog.at_level("WARNING", logger="src.updater"):
            assert check_latest_release("any/repo") is None
        assert "URLError" in caplog.text

    def test_any_variant_logged(self, caplog):
        err = HTTPError(url="x", code=403, msg="rate limit exceeded", hdrs=None, fp=None)
        with patch("src.updater.urlopen", side_effect=err), \
                caplog.at_level("WARNING", logger="src.updater"):
            assert check_for_update("any/repo", True) is None
        assert "403" in caplog.text


def _http(code):
    return HTTPError(url="x", code=code, msg="m", hdrs=None, fp=None)


class TestClassifyFetchError:
    @pytest.mark.parametrize("exc,kind", [
        (_http(403), "rate_limited"),
        (_http(429), "rate_limited"),
        (_http(500), "server"),
        (_http(503), "server"),
        (_http(404), "other"),
        (URLError("offline"), "offline"),
        (socket.timeout(), "offline"),
        (OSError("boom"), "offline"),
        (json.JSONDecodeError("bad", "", 0), "other"),
        (KeyError("tag_name"), "other"),
        (IncompleteRead(b"x"), "offline"),
        (BadStatusLine("x"), "offline"),
        (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), "other"),
    ])
    def test_kind(self, exc, kind):
        assert classify_fetch_error(exc) == kind

    def test_http_error_is_not_mistaken_for_offline(self):
        """HTTPError ist selbst ein URLError/OSError — die Reihenfolge der
        Prüfung entscheidet, ob aus „GitHub antwortet 500" ein „offline" wird."""
        assert isinstance(_http(500), OSError)
        assert classify_fetch_error(_http(500)) != "offline"


class TestCheckOutcome:
    def test_rate_limit_is_reported_with_its_kind(self):
        with patch("src.updater.urlopen", side_effect=_http(403)):
            assert check_for_update_outcome("any/repo", False) == CheckOutcome(
                None, "rate_limited")

    def test_offline_is_reported_with_its_kind(self):
        with patch("src.updater.urlopen", side_effect=URLError("x")):
            assert check_for_update_outcome("any/repo", True).failure == "offline"

    def test_empty_release_list_is_other_not_a_silent_none(self):
        resp = BytesIO(b"[]")
        resp.__enter__ = lambda self: self  # type: ignore[method-assign]
        resp.__exit__ = lambda *a: False  # type: ignore[method-assign]
        with patch("src.updater.urlopen", return_value=resp):
            outcome = check_for_update_outcome("any/repo", True)
        assert outcome == CheckOutcome(None, "other")

    def test_success_has_release_and_no_failure(self):
        payload = {"tag_name": "v1.9.0", "html_url": "https://x", "assets": []}
        resp = BytesIO(json.dumps(payload).encode())
        resp.__enter__ = lambda self: self  # type: ignore[method-assign]
        resp.__exit__ = lambda *a: False  # type: ignore[method-assign]
        with patch("src.updater.urlopen", return_value=resp):
            outcome = check_for_update_outcome("any/repo", False)
        assert outcome.failure is None
        assert outcome.release is not None and outcome.release.version == "1.9.0"

    def test_check_for_update_keeps_returning_only_the_release(self):
        with patch("src.updater.urlopen", side_effect=_http(403)):
            assert check_for_update("any/repo", False) is None


class TestFailureTexts:
    def test_every_kind_has_its_own_text(self):
        assert set(FAILURE_TEXTS) == {"offline", "rate_limited", "server", "other"}
        assert len(set(FAILURE_TEXTS.values())) == 4

    def test_texts_are_for_users_not_for_logs(self):
        for text in FAILURE_TEXTS.values():
            for technical in ("HTTP", "403", "429", "500", "Exception", "URLError",
                              "api.github.com"):
                assert technical not in text

    def test_only_the_offline_text_talks_about_the_connection(self):
        for kind, text in FAILURE_TEXTS.items():
            assert ("Verbindung" in text) == (kind == "offline")

    def test_resolve_uses_the_text_of_the_failure(self):
        result = resolve_check_result("1.18.0", None, "rate_limited")
        assert result["status_text"] == FAILURE_TEXTS["rate_limited"]
        assert result["latest_release"] is None
        assert result["show_download"] is False

    def test_resolve_without_reason_falls_back_to_the_generic_text(self):
        assert resolve_check_result("1.18.0", None)["status_text"] == (
            FAILURE_TEXTS["other"])

    def test_failure_reason_is_ignored_when_a_release_was_found(self):
        release = Release(version="1.19.0", html_url="https://x", assets=())
        result = resolve_check_result("1.18.0", release, "offline")
        assert result["status_text"] == "Version 1.19.0 verfügbar"


@pytest.mark.parametrize("include_prereleases", [False, True])
@pytest.mark.parametrize("read, kind", [
    (Mock(side_effect=IncompleteRead(b"{")), "offline"),
    (Mock(return_value=b"\xff\xfe"), "other"),
])
def test_broken_response_body_is_a_failure_not_an_exception(include_prereleases, read, kind):
    with patch("src.updater.urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read = read
        outcome = check_for_update_outcome("o/r", include_prereleases)
    assert (outcome.release, outcome.failure) == (None, kind)
