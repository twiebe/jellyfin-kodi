# -*- coding: utf-8 -*-
"""A skip that ends at the end of the file plays the next item or stops."""

from unittest.mock import Mock

import jellyfin_kodi.player as player_module

ITEM_ID = "9d1f25abc44793dca0ff882455d669cc"


def _skipping_player(monkeypatch, position, size):
    player = object.__new__(player_module.Player)
    player.played = {"episode": {"Id": ITEM_ID, "LastKnownPosition": 2460.0}}
    player.getPlayingFile = Mock(return_value="episode")
    player.getTotalTime = Mock(return_value=2520.5)
    player.getTime = Mock(return_value=2470.0)
    player.seekTime = Mock()
    player.playnext = Mock()
    player.stop = Mock()
    playlist = Mock()
    playlist.getposition.return_value = position
    playlist.size.return_value = size
    monkeypatch.setattr(player_module.xbmc, "PlayList", Mock(return_value=playlist))
    return player


def test_skip_to_the_end_plays_the_next_item(monkeypatch):
    player = _skipping_player(monkeypatch, 0, 2)
    cleared = Mock()
    monkeypatch.setattr(player_module, "clear_skin_properties", cleared)

    player._skip_to(2519.5, 2520.0)

    player.playnext.assert_called_once_with()
    player.seekTime.assert_not_called()
    player.stop.assert_not_called()
    # the skin hides the skip button at once, not when the next item starts
    cleared.assert_called_once_with()


def test_skip_to_the_end_of_the_last_item_stops(monkeypatch):
    player = _skipping_player(monkeypatch, 1, 2)

    player._skip_to(2519.5, 2520.0)

    player.stop.assert_called_once_with()
    player.seekTime.assert_not_called()


def test_skip_to_the_end_reports_the_item_watched(monkeypatch):
    player = _skipping_player(monkeypatch, 1, 2)

    player._skip_to(2519.5, 2520.0)
    # the segment checker goes on tracking until the player has stopped
    player.track_position()

    assert player.played["episode"]["LastKnownPosition"] == 2520.5


def test_skip_before_the_end_seeks(monkeypatch):
    player = _skipping_player(monkeypatch, 0, 2)

    player._skip_to(135.5, 135.5)

    player.seekTime.assert_called_once_with(135.5)
    player.playnext.assert_not_called()
