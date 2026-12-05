"""Loading Stash's markers and ratings into the tagger, against the fake Stash."""

import pytest
from mosaic_tagger.markers import MarkerStore

from conftest import scene
from mosaic_stash.client import StashClient
from mosaic_stash.paths import PathMap
from mosaic_stash.pull import apply_load, plan_load, plan_load_all
from mosaic_stash.push import apply, plan_video
from mosaic_stash.sync import SyncState
from mosaic_stash.tags import TagMap

PATH = "/videos/clip.mp4"


def stash_marker(id, seconds, end, primary, *tags):
    return {"id": id, "seconds": seconds, "end_seconds": end, "title": "",
            "primary_tag": {"name": primary}, "tags": [{"name": t} for t in tags]}  # fmt: skip


@pytest.fixture
def setup(stash, tmp_path, monkeypatch):
    monkeypatch.setattr("mosaic_tagger.markers.oshash", lambda path: "abc")  # no file to read
    stash.scenes = [scene("5", "Clip", PATH, oshash="abc",
                          scene_markers=[stash_marker("900", 3.0, 8.0, "Interview", "day")])]  # fmt: skip
    client = StashClient(stash.url)
    store = MarkerStore(str(tmp_path / "markers.json"))
    state = SyncState(str(tmp_path / "stash.json"))
    return stash, client, store, state


def load(client, store, state, **choice):
    """Plans the video against the scene as Stash has it now, then loads it."""
    scene_now = client.query("query($id: ID!) { findScene(id: $id) { id } }", {"id": "5"})["findScene"]
    ids = {m["id"] for e in store.videos.values() for m in e["markers"]}
    plan = plan_load(PATH, store.markers(PATH), store.rating(PATH), scene_now, state.markers(client.base()), ids,
                     state.doomed(client.base()))
    return plan, apply_load(store, state, client.base(), [plan], **choice)


def send(client, store, state, **choice):
    scene_now = client.query("query($id: ID!) { findScene(id: $id) { id } }", {"id": "5"})["findScene"]
    ids = {m["id"] for e in store.videos.values() for m in e["markers"]}
    plan = plan_video(PATH, store.markers(PATH), store.rating(PATH), scene_now, state.markers(client.base()), ids,
                      state.doomed(client.base()))
    return plan, apply(client, TagMap(client), state, client.base(), [plan], **choice)


def tagger(store):
    return [(m["start"], m["end"], m["tags"]) for m in store.markers(PATH)]


def test_stashs_markers_are_imported_once(setup):
    stash, client, store, state = setup
    plan, result = load(client, store, state)
    assert plan.count("import") == 1 and result.imported == 1
    assert tagger(store) == [(3.0, 8.0, ["Interview", "day"])]
    (followed,) = state.markers(client.base()).values()
    assert followed["origin"] == "stash" and followed["stash_id"] == "900"
    plan, result = load(client, store, state)
    assert not plan.has_work() and plan.status() == ""
    plan, _ = send(client, store, state)
    assert not plan.has_work()  # and nothing to send back


def test_an_identical_tagger_marker_is_linked_not_doubled(setup):
    stash, client, store, state = setup
    store.add(PATH, {"start": 3.0, "end": 8.0, "tags": ["interview", "Day"]})
    plan, result = load(client, store, state)
    assert plan.count("link") == 1 and result.imported == 0 and len(store.markers(PATH)) == 1


def test_changes_in_stash_come_into_the_tagger_and_conflicts_wait(setup):
    stash, client, store, state = setup
    load(client, store, state)
    stash.marker("900")["seconds"] = 4.0
    plan, result = load(client, store, state)
    assert plan.status() == "From Stash: 1 changed in Stash." and result.updated == 1
    assert tagger(store) == [(4.0, 8.0, ["Interview", "day"])]
    stash.marker("900")["seconds"] = 5.0  # both sides change
    store.update(PATH, 0, {"start": 4.5, "end": 8.0, "tags": ["Interview", "day"]})
    plan, result = load(client, store, state)
    assert plan.count("conflict") == 1 and result.updated == 0 and tagger(store)[0][0] == 4.5
    plan, result = load(client, store, state, overwrite=True)  # take Stash's version
    assert result.updated == 1 and tagger(store)[0][0] == 5.0


def test_a_marker_deleted_in_stash_leaves_the_tagger(setup):
    stash, client, store, state = setup
    load(client, store, state)
    stash.scenes[0]["scene_markers"] = []
    plan, result = load(client, store, state)
    assert plan.count("remove") == 1 and result.removed == 1 and store.markers(PATH) == []
    assert state.markers(client.base()) == {}


def test_a_loaded_marker_deleted_in_the_tagger_is_deleted_in_stash_unless_kept(setup):
    stash, client, store, state = setup
    load(client, store, state)
    store.remove(PATH, [0])
    plan, _ = load(client, store, state)
    assert not plan.has_work()  # not loaded again while it waits to be deleted
    url = client.base()
    (tagger_id,) = state.markers(url)
    state.keep(url, tagger_id)  # "Keep in Stash"
    plan, result = send(client, store, state)
    assert plan.count("delete") == 0 and len(stash.scenes[0]["scene_markers"]) == 1
    plan, _ = load(client, store, state)
    assert not plan.has_work() and store.markers(PATH) == []  # and never loaded again
    state.set(url, tagger_id, {**state.markers(url)[tagger_id], "dismissed": False})
    plan, result = send(client, store, state)  # not kept: deleted
    assert plan.count("delete") == 1 and result.deleted == 1 and stash.scenes[0]["scene_markers"] == []


def test_stash_markers_chosen_in_the_info_panel_are_deleted_at_the_next_send(setup):
    stash, client, store, state = setup
    url = client.base()
    state.doom(url, "900", "5")
    plan, _ = load(client, store, state)
    assert not plan.has_work()  # not loaded: it is going
    plan, result = send(client, store, state)
    assert plan.changes[0].note == "deleted in the info panel" and result.deleted == 1
    assert stash.scenes[0]["scene_markers"] == [] and state.doomed(url) == {}


def test_a_loaded_marker_changed_in_the_tagger_is_sent_back(setup):
    stash, client, store, state = setup
    load(client, store, state)
    store.update(PATH, 0, {"start": 3.0, "end": 9.0, "tags": ["Interview", "day"]})
    plan, result = send(client, store, state)
    assert result.updated == 1 and stash.marker("900")["end_seconds"] == 9.0
    assert state.markers(client.base())[store.markers(PATH)[0]["id"]]["origin"] == "stash"  # still Stash's


def test_stashs_rating(setup):
    stash, client, store, state = setup
    stash.scenes[0]["rating100"] = 70
    plan, result = load(client, store, state)
    assert plan.rating == "set" and store.rating(PATH) == 3.5
    stash.scenes[0]["rating100"] = 90
    plan, result = load(client, store, state)
    assert plan.rating == "ask" and store.rating(PATH) == 3.5
    plan, result = load(client, store, state, replace_rating=True)
    assert store.rating(PATH) == 4.5


def test_load_all_takes_the_scenes_on_this_computer(setup):
    stash, client, store, state = setup
    stash.scenes.append(scene("6", "Away", "/videos/away.mp4", scene_markers=[stash_marker("901", 1.0, None, "x")]))
    stash.scenes.append(scene("7", "No markers", "/videos/none.mp4"))
    plans, away = plan_load_all(client, PathMap(), {}, {}, lambda path: path == PATH)
    assert away == 1 and [p.path for p in plans] == [PATH]
    apply_load(store, state, client.base(), plans)
    assert len(store.markers(PATH)) == 1
    stash.scenes[0]["scene_markers"] = []  # its scene has no markers now: still looked at
    plans, away = plan_load_all(client, PathMap(), store.videos, state.markers(client.base()), lambda p: p == PATH)
    assert [p.count("remove") for p in plans] == [1]


def test_new_videos_take_stashs_oshash_without_reading_the_file(setup, monkeypatch):
    stash, client, store, state = setup
    stash.scenes[0]["files"][0]["fingerprints"] = [{"type": "oshash", "value": "from-stash"}]

    def no_reading(path):
        raise AssertionError("the file was read")

    monkeypatch.setattr("mosaic_tagger.markers.oshash", no_reading)
    load(client, store, state)
    assert store.videos[PATH]["oshash"] == "from-stash" and len(store.markers(PATH)) == 1
