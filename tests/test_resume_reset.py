# -*- coding: utf-8 -*-

from unittest.mock import Mock

import pytest

import jellyfin_kodi.database as database
from jellyfin_kodi.objects import actions

ITEM_ID = "abc"


def _server(ticks):
    server = Mock()
    server.jellyfin.get_item.return_value = {
        "Id": ITEM_ID,
        "UserData": {"PlaybackPositionTicks": ticks, "Played": True},
    }
    return server


@pytest.fixture
def kodi(monkeypatch):
    """Kodi's library: movie 7 is the server's ITEM_ID, its resume point in seconds is state["resume"]."""
    state = {"resume": 0.0, "played_lately": False}
    monkeypatch.setattr(
        database,
        "get_item",
        lambda kodi_id, media: (ITEM_ID,) if kodi_id == 7 else None,
    )
    monkeypatch.setattr(
        actions, "played_lately", lambda item_id: state["played_lately"]
    )

    def jsonrpc(method):
        rpc = Mock()
        rpc.execute.return_value = {
            "result": {
                "moviedetails": {
                    "resume": {"position": state["resume"], "total": 600.0}
                }
            }
        }
        return rpc

    monkeypatch.setattr(actions, "JSONRPC", jsonrpc)
    monkeypatch.setattr(actions, "window", lambda *args, **kwargs: None)
    return state


def test_a_reset_resume_point_goes_to_the_server(kodi):
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    server.jellyfin.item_resume.assert_called_once_with(ITEM_ID, 0)
    server.jellyfin.item_played.assert_not_called()


def test_the_item_form_without_a_play_count_is_a_reset_too(kodi):
    server = _server(3000000000)
    actions.on_update({"item": {"id": 7, "type": "movie"}}, server)
    server.jellyfin.item_resume.assert_called_once_with(ITEM_ID, 0)


def test_nothing_is_sent_when_the_server_has_no_resume_point_either(kodi):
    # e.g. edited details of a movie nobody started
    server = _server(0)
    actions.on_update({"id": 7, "type": "movie"}, server)
    server.jellyfin.item_resume.assert_not_called()


def test_a_resume_point_kodi_still_has_is_not_sent(kodi):
    # Kodi's own resume point after a playback, or edited details of a started movie: the
    # server knows it from the playback report or the sync, Kodi's value is shifted by the jump back
    kodi["resume"] = 290.0
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    server.jellyfin.get_item.assert_not_called()
    server.jellyfin.item_resume.assert_not_called()


def test_our_own_playback_is_left_to_the_playback_report(kodi):
    kodi["played_lately"] = True
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    server.jellyfin.get_item.assert_not_called()
    server.jellyfin.item_resume.assert_not_called()


def test_items_of_other_sources_and_other_types_are_left_alone(kodi):
    server = _server(3000000000)
    actions.on_update({"id": 8, "type": "movie"}, server)
    actions.on_update({"id": 7, "type": "tvshow"}, server)
    server.jellyfin.item_resume.assert_not_called()


def test_a_play_count_still_sets_the_watched_state(kodi):
    server = _server(3000000000)
    actions.on_update({"item": {"id": 7, "type": "movie"}, "playcount": 0}, server)
    server.jellyfin.item_played.assert_called_once_with(ITEM_ID, 0)
    server.jellyfin.item_resume.assert_not_called()


@pytest.mark.parametrize("data", (None, {}, {"type": "movie"}, {"item": None}))
def test_invalid_updates_are_dropped(kodi, data):
    server = _server(3000000000)
    actions.on_update(data, server)
    server.jellyfin.item_resume.assert_not_called()
    server.jellyfin.item_played.assert_not_called()
