"""Sending the tagger's markers to Stash, against the fake Stash (never a real one)."""

import pytest

from conftest import scene
from mosaic_stash.client import StashClient
from mosaic_stash.paths import PathMap
from mosaic_stash.push import apply, plan_all
from mosaic_stash.sync import SyncState
from mosaic_stash.tags import TagMap

PATH = "/videos/clip.mp4"


@pytest.fixture
def setup(stash, tmp_path):
    stash.scenes = [scene("5", "Clip", PATH, oshash="abc", scene_markers=[
        {"id": "900", "seconds": 3.0, "end_seconds": None, "title": "Stash's own",
         "primary_tag": {"name": "Interview"}, "tags": []},
    ])]  # fmt: skip
    client = StashClient(stash.url)
    state = SyncState(str(tmp_path / "stash.json"))
    return stash, client, state


def marker(id, start, end, *tags):
    return {"id": id, "start": start, "end": end, "tags": list(tags)}


def send(client, state, markers, stars=0, **choice):
    """Plans this video against the scene as Stash has it now, then sends it."""
    plans = plan_all(client, PathMap(), {PATH: {"oshash": "abc", "markers": markers, "rating": stars}},
                     state.markers(client.base()))  # fmt: skip
    return plans, apply(client, TagMap(client), state, client.base(), plans, **choice)


def stash_markers(stash):
    return sorted(((m["seconds"], m["end_seconds"], m["primary_tag"]["name"], [t["name"] for t in m["tags"]])
                   for m in stash.scenes[0]["scene_markers"]), key=str)  # fmt: skip


def test_first_send_creates_markers_tags_and_the_rating(setup):
    stash, client, state = setup
    markers = [marker("a", 10.0, 20.5, "Outdoor", "kiss"), marker("b", 30.0, None, "day")]
    (p,), result = send(client, state, markers, stars=4.5)
    assert (p.count("create"), p.rating) == (2, "set")
    assert (result.created, result.ratings, result.tags_created, result.errors) == (2, 1, ["kiss", "day"], [])
    assert stash_markers(stash) == sorted([(3.0, None, "Interview", []), (10.0, 20.5, "Outdoor", ["kiss"]),
                                           (30.0, None, "day", [])], key=str)  # fmt: skip
    assert stash.scenes[0]["rating100"] == 90
    (again,), result = send(client, state, markers, stars=4.5)
    assert again.up_to_date == 2 and not again.has_work() and result.created == 0
    assert again.status() == "Tagger markers in Stash: 2, up to date."
    assert SyncState(state.path).markers(client.base())["a"]["scene_id"] == "5"  # saved


def test_changes_and_deletions_in_the_tagger_follow_but_stashs_own_markers_stay(setup):
    stash, client, state = setup
    send(client, state, [marker("a", 10.0, None, "Outdoor"), marker("b", 30.0, None, "day")])
    (p,), result = send(client, state, [marker("a", 11.0, 12.0, "Outdoor", "Interview")])
    assert (p.count("update"), p.count("delete")) == (1, 1)
    assert (result.updated, result.deleted) == (1, 1)
    assert stash_markers(stash) == sorted([(3.0, None, "Interview", []), (11.0, 12.0, "Outdoor", ["Interview"])],
                                          key=str)  # fmt: skip


def test_a_marker_changed_in_stash_is_a_conflict_left_alone_unless_overwritten(setup):
    stash, client, state = setup
    send(client, state, [marker("a", 10.0, None, "Outdoor")])
    sent = next(m for m in stash.scenes[0]["scene_markers"] if m["id"] != "900")
    sent["seconds"] = 15.0  # changed in Stash
    (p,), result = send(client, state, [marker("a", 12.0, None, "Outdoor")])
    assert p.count("conflict") == 1 and result.updated == 0 and sent["seconds"] == 15.0
    assert "changed in Stash" in p.status()
    (p,), result = send(client, state, [marker("a", 12.0, None, "Outdoor")], overwrite=True)
    assert result.updated == 1 and sent["seconds"] == 12.0


def test_a_marker_deleted_in_stash_comes_back_only_when_overwriting(setup):
    stash, client, state = setup
    send(client, state, [marker("a", 10.0, None, "Outdoor")])
    stash.scenes[0]["scene_markers"] = [m for m in stash.scenes[0]["scene_markers"] if m["id"] == "900"]
    (p,), result = send(client, state, [marker("a", 10.0, None, "Outdoor")])
    assert p.changes[0].note == "deleted in Stash" and result.created == 0
    (p,), result = send(client, state, [marker("a", 10.0, None, "Outdoor")], overwrite=True)
    assert result.created == 1 and len(stash.scenes[0]["scene_markers"]) == 2


def test_a_different_rating_in_stash_is_asked_about(setup):
    stash, client, state = setup
    stash.scenes[0]["rating100"] = 60
    (p,), result = send(client, state, [], stars=4)
    assert p.rating == "ask" and result.ratings == 0 and stash.scenes[0]["rating100"] == 60
    (p,), result = send(client, state, [], stars=4, replace_rating=True)
    assert result.ratings == 1 and stash.scenes[0]["rating100"] == 80


def test_send_all_also_deletes_the_markers_of_videos_gone_from_the_tagger(setup):
    stash, client, state = setup
    send(client, state, [marker("a", 10.0, None, "Outdoor")])
    store = {"/elsewhere/unknown.mp4": {"oshash": "zzz", "markers": [marker("c", 1.0, None, "x")]}}
    plans = plan_all(client, PathMap(), store, state.markers(client.base()))  # "a"'s video: gone
    missing, orphan = plans
    assert missing.scene is None and missing.status() == "Not in Stash."
    assert orphan.scene["id"] == "5" and orphan.count("delete") == 1
    result = apply(client, TagMap(client), state, client.base(), plans)
    assert result.deleted == 1 and stash_markers(stash) == [(3.0, None, "Interview", [])]
    assert state.markers(client.base()) == {}


def test_errors_are_collected_not_fatal(setup):
    stash, client, state = setup
    stash.read_only = True
    (p,), result = send(client, state, [marker("a", 10.0, None, "Outdoor")], stars=3)
    assert result.created == 0 and len(result.errors) == 2 and "failed" in result.text()
    assert state.markers(client.base()) == {}


def test_two_files_of_one_scene_keep_each_others_markers(setup):
    stash, client, state = setup
    store = {PATH: {"oshash": "abc", "markers": [marker("a", 10.0, None, "Outdoor")]},
             "/copy/clip.mp4": {"oshash": "abc", "markers": [marker("b", 20.0, None, "day")]}}  # fmt: skip
    plans = plan_all(client, PathMap(), store, state.markers(client.base()))
    assert [p.count("create") for p in plans] == [1, 1]
    apply(client, TagMap(client), state, client.base(), plans)
    plans = plan_all(client, PathMap(), store, state.markers(client.base()))
    assert [(p.up_to_date, p.count("delete")) for p in plans] == [(1, 0), (1, 0)]
