# -*- coding: utf-8 -*-
"""A music video's artists join its people, also when it has people of its own."""

from jellyfin_kodi.objects.musicvideos import people_with_artists


def test_artists_join_the_people():
    people = [{"Name": "Director", "Type": "Director"}]
    artists = [{"Name": "Band", "Id": "a"}]

    assert people_with_artists(people, artists) == [
        {"Name": "Director", "Type": "Director"},
        {"Name": "Band", "Id": "a", "Type": "Artist"},
    ]


def test_artists_without_people():
    assert people_with_artists(None, [{"Name": "Band"}]) == [
        {"Name": "Band", "Type": "Artist"}
    ]


def test_neither():
    assert people_with_artists(None, None) == []
