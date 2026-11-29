# -*- coding: utf-8 -*-

from unittest.mock import Mock

import pytest

import jellyfin_kodi.database as database
from jellyfin_kodi.helper.exceptions import HTTPException
from jellyfin_kodi.jellyfin.api import API
from jellyfin_kodi.objects import actions

ITEM_ID = "abc"


def _server(ticks, played=True):
    """The server: every item has a resume point of TICKS"""
    server = Mock()
    server.jellyfin.get_items.side_effect = lambda ids: {
        "Items": [
            {"Id": x, "UserData": {"PlaybackPositionTicks": ticks, "Played": played}}
            for x in ids
        ]
    }
    return server


@pytest.fixture
def kodi(monkeypatch):
    """Kodi's library: movie 7 is the server's ITEM_ID, episodes 20-29 are "ep20"-"ep29", Kodi's
    resume point in seconds is state["resume"]."""
    state = {"resume": 0.0, "played_lately": False}

    def get_item(kodi_id, media):
        if media == "movie" and kodi_id == 7:
            return (ITEM_ID,)
        if media == "episode" and 20 <= kodi_id < 30:
            return ("ep%s" % kodi_id,)
        return None

    monkeypatch.setattr(database, "get_item", get_item)
    monkeypatch.setattr(
        actions, "played_lately", lambda item_id: state["played_lately"]
    )

    def jsonrpc(method):
        media = method[len("VideoLibrary.Get") : -len("Details")].lower()
        rpc = Mock()
        rpc.execute.return_value = {
            "result": {
                media
                + "details": {"resume": {"position": state["resume"], "total": 600.0}}
            }
        }
        return rpc

    monkeypatch.setattr(actions, "JSONRPC", jsonrpc)
    monkeypatch.setattr(actions, "window", lambda *args, **kwargs: None)
    monkeypatch.setattr(actions, "RESUME_QUIET", 0.05)
    return state


def _settle():
    """Wait for the resets collected so far to be sent."""
    worker = actions._resume_state["worker"]
    if worker is not None:
        worker.join(5)


def test_a_reset_resume_point_goes_to_the_server(kodi):
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    _settle()
    server.jellyfin.reset_resume.assert_called_once_with(ITEM_ID, True)
    server.jellyfin.item_played.assert_not_called()


def test_the_item_form_without_a_play_count_is_a_reset_too(kodi):
    server = _server(3000000000)
    actions.on_update({"item": {"id": 7, "type": "movie"}}, server)
    _settle()
    server.jellyfin.reset_resume.assert_called_once_with(ITEM_ID, True)


def test_the_monitor_callback_does_not_wait_for_the_server(kodi):
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    server.jellyfin.get_items.assert_not_called()
    _settle()
    server.jellyfin.reset_resume.assert_called_once_with(ITEM_ID, True)


def test_kodi_is_asked_after_its_transaction(kodi):
    # A season's reset is announced per episode before Kodi commits it: the old resume point
    # is still there when the announcement comes
    kodi["resume"] = 290.0
    server = _server(3000000000)
    actions.on_update({"id": 21, "type": "episode"}, server)
    kodi["resume"] = 0.0
    _settle()
    server.jellyfin.reset_resume.assert_called_once_with("ep21", True)


def test_a_season_goes_in_one_request_for_the_user_data(kodi):
    server = _server(3000000000, played=False)
    for kodi_id in range(20, 26):
        actions.on_update({"item": {"id": kodi_id, "type": "episode"}}, server)
    _settle()
    server.jellyfin.get_items.assert_called_once_with(
        ["ep%s" % x for x in range(20, 26)]
    )
    assert sorted(x.args for x in server.jellyfin.reset_resume.call_args_list) == [
        ("ep%s" % x, False) for x in range(20, 26)
    ]


def test_nothing_is_sent_when_the_server_has_no_resume_point_either(kodi):
    # e.g. edited details of a movie nobody started
    server = _server(0)
    actions.on_update({"id": 7, "type": "movie"}, server)
    _settle()
    server.jellyfin.reset_resume.assert_not_called()


def test_a_resume_point_kodi_still_has_is_not_sent(kodi):
    # Kodi's own resume point after a playback, or edited details of a started movie: the
    # server knows it from the playback report or the sync, Kodi's value is shifted by the jump back
    kodi["resume"] = 290.0
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    _settle()
    server.jellyfin.get_items.assert_not_called()
    server.jellyfin.reset_resume.assert_not_called()


def test_our_own_playback_is_left_to_the_playback_report(kodi):
    kodi["played_lately"] = True
    server = _server(3000000000)
    actions.on_update({"id": 7, "type": "movie"}, server)
    _settle()
    server.jellyfin.get_items.assert_not_called()
    server.jellyfin.reset_resume.assert_not_called()


def test_items_of_other_sources_and_other_types_are_left_alone(kodi):
    server = _server(3000000000)
    actions.on_update({"id": 8, "type": "movie"}, server)
    actions.on_update({"id": 7, "type": "tvshow"}, server)
    _settle()
    server.jellyfin.reset_resume.assert_not_called()


def test_a_play_count_still_sets_the_watched_state(kodi):
    server = _server(3000000000)
    actions.on_update({"item": {"id": 7, "type": "movie"}, "playcount": 0}, server)
    _settle()
    server.jellyfin.item_played.assert_called_once_with(ITEM_ID, 0)
    server.jellyfin.reset_resume.assert_not_called()


@pytest.mark.parametrize("data", (None, {}, {"type": "movie"}, {"item": None}))
def test_invalid_updates_are_dropped(kodi, data):
    server = _server(3000000000)
    actions.on_update(data, server)
    _settle()
    server.jellyfin.reset_resume.assert_not_called()
    server.jellyfin.item_played.assert_not_called()


@pytest.mark.parametrize(
    "error", (HTTPException(500, "error"), HTTPException("ServerUnreachable", "error"))
)
def test_a_refused_reset_is_logged_not_raised(kodi, error):
    server = _server(3000000000)
    server.jellyfin.reset_resume.side_effect = error
    actions.reset_resume_points([(7, "movie")], server)


@pytest.mark.parametrize(
    "answer",
    (
        None,
        {},
        {"Items": []},
        HTTPException(500, "error"),
        HTTPException("ServerUnreachable", "error"),
    ),
)
def test_no_user_data_from_the_server_sends_nothing(kodi, answer):
    server = _server(3000000000)
    if isinstance(answer, Exception):
        server.jellyfin.get_items.side_effect = answer
    else:
        server.jellyfin.get_items.side_effect = None
        server.jellyfin.get_items.return_value = answer
    actions.reset_resume_points([(7, "movie")], server)
    server.jellyfin.reset_resume.assert_not_called()


def test_a_failed_reset_leaves_the_other_episodes_to_go(kodi):
    server = _server(3000000000)
    server.jellyfin.reset_resume.side_effect = [ValueError("broken"), "POST", "POST"]
    actions.reset_resume_points(
        [(20, "episode"), (21, "episode"), (22, "episode")], server
    )
    assert server.jellyfin.reset_resume.call_count == 3


def test_the_worker_survives_anything(kodi, monkeypatch):
    def broken(items, server):
        raise RuntimeError("broken")

    monkeypatch.setattr(actions, "reset_resume_points", broken)
    actions.on_update({"id": 7, "type": "movie"}, _server(3000000000))
    _settle()
    assert actions._resume_state["worker"] is None


# The requests


def _api(fail=None):
    """The API with a client that records the requests, answering FAIL's status to the user
    data route"""
    client = Mock()
    requests = []

    def request(data):
        requests.append((data["type"], data["handler"], data.get("json")))
        assert data.get("raise_500"), "a 500 would read as success"
        if fail and "UserItems" in data["handler"]:
            raise HTTPException(fail, "refused")
        return {}

    client.request.side_effect = request
    return API(client), requests


def test_the_reset_uses_the_user_data_route():
    api, requests = _api()
    assert api.reset_resume("abc", True) == "POST UserItems/abc/UserData"
    assert requests == [
        ("POST", "UserItems/abc/UserData", {"PlaybackPositionTicks": 0})
    ]


@pytest.mark.parametrize("status", (403, 404, 405))
@pytest.mark.parametrize("played, method", ((True, "POST"), (False, "DELETE")))
def test_a_refused_user_data_route_marks_it_played_again(status, played, method):
    # 403: a user without "EnableUserPreferenceAccess"; 404/405: a server before 10.9. Marking
    # played removes the resume point and keeps the play count, unplayed removes it too
    api, requests = _api(fail=status)
    assert api.reset_resume("abc", played) == "%s PlayedItems/abc" % method
    assert requests[1] == (method, "Users/{UserId}/PlayedItems/abc", None)


def test_other_errors_are_raised():
    api, requests = _api(fail=500)
    with pytest.raises(HTTPException):
        api.reset_resume("abc", True)
    assert len(requests) == 1
