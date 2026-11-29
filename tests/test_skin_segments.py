# -*- coding: utf-8 -*-
"""The segments of the playing item as Home window properties for the skin,
and skips that end at the end of the file."""

from unittest.mock import Mock

import pytest

import jellyfin_kodi.player as player_module
import jellyfin_kodi.segments as segments_module

# A /MediaSegments/<id> answer of Jellyfin 10.10 with the Intro Skipper plugin
RECORDED = {
    "Items": [
        {
            "Id": "5c1b0e6f2a7d4b4e9a8f0d1c2b3a4e5f",
            "ItemId": "9d1f25abc44793dca0ff882455d669cc",
            "Type": "Recap",
            "StartTicks": 0,
            "EndTicks": 452500000,
        },
        {
            "Id": "a0f4e2b1c9d84f7e8b6a5c4d3e2f1a0b",
            "ItemId": "9d1f25abc44793dca0ff882455d669cc",
            "Type": "Intro",
            "StartTicks": 455000000,
            "EndTicks": 1355000000,
        },
        {
            "Id": "0b1a2c3d4e5f60718293a4b5c6d7e8f9",
            "ItemId": "9d1f25abc44793dca0ff882455d669cc",
            "Type": "Commercial",
            "StartTicks": 9000000000,
            "EndTicks": 9300000000,
        },
        {
            "Id": "1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f",
            "ItemId": "9d1f25abc44793dca0ff882455d669cc",
            "Type": "Commercial",
            "StartTicks": 6000000000,
            "EndTicks": 6300000000,
        },
        {
            "Id": "f9e8d7c6b5a4938271605f4e3d2c1b0a",
            "ItemId": "9d1f25abc44793dca0ff882455d669cc",
            "Type": "Outro",
            "StartTicks": 24580000000,
            "EndTicks": 25200000000,
        },
    ],
    "TotalRecordCount": 5,
    "StartIndex": 0,
}
ITEM_ID = "9d1f25abc44793dca0ff882455d669cc"


@pytest.fixture
def home(monkeypatch):
    """The Home window's properties, as the window helper sees them."""
    properties = {}

    def fake_window(key, value=None, clear=False, **kwargs):
        if clear:
            properties.pop(key, None)
        elif value is not None:
            properties[key] = value
        else:
            return properties.get(key, "")

    monkeypatch.setattr(segments_module, "window", fake_window)
    monkeypatch.setattr(segments_module, "event", lambda *args, **kwargs: None)
    return properties


@pytest.fixture
def player():
    return player_module.Player()


def test_properties_of_a_recorded_answer(player):
    segments = player._convert_media_segments(RECORDED)

    assert segments_module.skin_properties(ITEM_ID, segments) == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
        "segments.recap.start": "0",
        "segments.recap.end": "45.25",
        "segments.intro.start": "45.5",
        "segments.intro.end": "135.5",
        # the first of two
        "segments.commercial.start": "600",
        "segments.commercial.end": "630",
        "segments.outro.start": "2458",
        "segments.outro.end": "2520",
    }


def test_properties_without_segments_name_the_item_only():
    assert segments_module.skin_properties(ITEM_ID, None) == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
    }


def test_properties_skip_invalid_segments():
    segments = {"a": {"Type": "Introduction", "Start": 20.0, "End": 10.0}}

    assert segments_module.skin_properties(ITEM_ID, segments) == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
    }


def _server(answer):
    server = Mock()
    server.jellyfin.get_media_segments.return_value = answer
    return server


def _modes(monkeypatch, mode="2", **modes):
    """Segments on, every kind set to MODE (0 off, 1 auto skip, 2 button)
    unless MODES names its own, e.g. skipCreditsMode="1"."""

    def fake_settings(key, value=None):
        if key == "mediaSegmentsEnabled.bool":
            return True
        return modes.get(key, mode)

    monkeypatch.setattr(player_module, "settings", fake_settings)


def _all_off(monkeypatch):
    _modes(monkeypatch, "0")


def test_segments_load_with_buttons(monkeypatch, home, player):
    _modes(monkeypatch)

    player._fetch_skip_segments({"Id": ITEM_ID, "Server": _server(RECORDED)})

    assert home["segments.item"] == ITEM_ID
    assert home["segments.intro.end"] == "135.5"
    assert home["segments.outro.start"] == "2458"


def test_only_kinds_with_a_button_go_to_the_skin(monkeypatch, home, player):
    """Off: no button. Auto skip: the add-on skips itself, a button would flash up."""
    _modes(monkeypatch, skipIntroductionMode="0", skipCreditsMode="1")

    player._fetch_skip_segments({"Id": ITEM_ID, "Server": _server(RECORDED)})

    assert "segments.intro.start" not in home and "segments.outro.start" not in home
    assert home["segments.recap.end"] == "45.25"
    assert home["segments.commercial.start"] == "600"
    # auto skip still knows the credits
    assert any(s["Type"] == "Credits" for s in player.skip_segments[ITEM_ID].values())


def test_every_kind_off_tells_the_skin_of_none(monkeypatch, home, player):
    _all_off(monkeypatch)

    player._fetch_skip_segments({"Id": ITEM_ID, "Server": _server(RECORDED)})

    assert home == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
    }


def test_segments_off_still_tell_the_skin(monkeypatch, home, player):
    """The skin hears of every item, also with segments switched off."""
    monkeypatch.setattr(player_module, "settings", lambda key, value=None: False)
    sent = []
    monkeypatch.setattr(
        segments_module, "event", lambda method, *a, **k: sent.append(method)
    )
    server = _server(RECORDED)

    player._fetch_skip_segments({"Id": ITEM_ID, "Server": server})

    server.jellyfin.get_media_segments.assert_not_called()
    assert home == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
    }
    assert sent == ["segments"]


def test_a_failed_fetch_still_tells_the_skin(monkeypatch, home, player):
    _modes(monkeypatch)
    sent = []
    monkeypatch.setattr(
        segments_module, "event", lambda method, *a, **k: sent.append(method)
    )
    server = Mock()
    server.jellyfin.get_media_segments.side_effect = RuntimeError("offline")

    with pytest.raises(RuntimeError):
        player._fetch_skip_segments({"Id": ITEM_ID, "Server": server})

    assert home == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": ITEM_ID,
    }
    assert sent == ["segments"]


def test_the_next_item_drops_the_properties_before_its_fetch(monkeypatch, home, player):
    _modes(monkeypatch)
    player._fetch_skip_segments({"Id": ITEM_ID, "Server": _server(RECORDED)})
    seen = {}

    def fetch(item_id):
        seen.update(home)
        return None

    server = Mock()
    server.jellyfin.get_media_segments.side_effect = fetch

    player._fetch_skip_segments({"Id": "next", "Server": server})

    assert seen == {}
    assert home == {
        "segments.provider": "plugin.video.jellyfin",
        "segments.item": "next",
    }


def test_stop_drops_the_properties(monkeypatch, home, player):
    _modes(monkeypatch)
    player._fetch_skip_segments({"Id": ITEM_ID, "Server": _server(RECORDED)})
    player.played = {}

    player.stop_playback()

    assert home == {}


def test_stop_leaves_another_add_on_s_properties(home, player):
    """JellyCon or PlexKodiConnect set them for their own playback."""
    home.update(
        {"segments.provider": "plugin.video.jellycon", "segments.outro.start": "525"}
    )
    player.played = {}

    player.stop_playback()

    assert home == {
        "segments.provider": "plugin.video.jellycon",
        "segments.outro.start": "525",
    }


def test_the_log_names_the_kinds(monkeypatch, home):
    logged = []
    monkeypatch.setattr(segments_module.LOG, "info", lambda *args: logged.append(args))

    segments_module.set_skin_properties(
        ITEM_ID, {"a": {"Type": "Credits", "Start": 1.0, "End": 2.0}}
    )

    assert logged[-1][-1] == ["outro.end", "outro.start"]


def test_skin_handles_segments_only_while_it_is_active(monkeypatch, home):
    monkeypatch.setattr(segments_module.xbmc, "getSkinDir", lambda: "skin.nightcity")

    assert not segments_module.skin_handles_segments()

    home["segments.skin"] = "skin.nightcity"
    assert segments_module.skin_handles_segments()

    monkeypatch.setattr(segments_module.xbmc, "getSkinDir", lambda: "skin.estuary")
    assert not segments_module.skin_handles_segments()


def _button_player(monkeypatch, handles):
    player = object.__new__(player_module.Player)
    player._get_safe_seek_time = Mock(side_effect=lambda end: end)
    player._show_skip_button = Mock()
    monkeypatch.setattr(player_module, "skin_handles_segments", lambda: handles)
    return player


def test_no_skip_dialog_while_the_skin_shows_the_button(monkeypatch):
    player = _button_player(monkeypatch, True)

    player._handle_skip_segment("Introduction", 10.0, 90.0, 2)

    player._show_skip_button.assert_not_called()


def test_skip_dialog_for_other_skins(monkeypatch):
    player = _button_player(monkeypatch, False)

    player._handle_skip_segment("Introduction", 10.0, 90.0, 2)

    player._show_skip_button.assert_called_once_with("Introduction", 10.0, 90.0)


def test_the_skin_hears_when_the_segments_are_set(monkeypatch, home):
    sent = []
    monkeypatch.setattr(
        segments_module, "event", lambda method, *a, **k: sent.append(method)
    )

    segments_module.set_skin_properties(ITEM_ID, None)

    assert sent == ["segments"]
    assert home["segments.item"] == ITEM_ID
