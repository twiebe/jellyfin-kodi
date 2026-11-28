# -*- coding: utf-8 -*-

import pytest

from jellyfin_kodi import full_sync
from jellyfin_kodi.helper.exceptions import HTTPException


class Library(object):
    def __init__(self):
        self.removed = []

    def remove(self, item_id):
        self.removed.append(item_id)


def fail(status):
    def sync_item(item):
        raise HTTPException(status, "error")

    return sync_item


@pytest.fixture
def sync():
    return full_sync.FullSync.__new__(full_sync.FullSync)


def test_synced_item_is_kept(sync):
    obj = Library()
    synced = []
    assert sync.sync_item(obj, {"Id": "a", "Name": "A"}, synced.append)
    assert synced == [{"Id": "a", "Name": "A"}]
    assert obj.removed == []


# The item was deleted on the server between listing the library and
# requesting its seasons or episodes
def test_item_deleted_on_the_server_is_removed_and_the_sync_goes_on(sync):
    obj = Library()
    assert not sync.sync_item(obj, {"Id": "a", "Name": "A"}, fail(404))
    assert obj.removed == ["a"]


def test_other_errors_end_the_sync(sync):
    obj = Library()
    with pytest.raises(HTTPException):
        sync.sync_item(obj, {"Id": "a", "Name": "A"}, fail(500))
    assert obj.removed == []
