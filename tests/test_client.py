import pytest

from mosaic_stash import search
from mosaic_stash.client import StashClient, StashError
from mosaic_stash.paths import PathMap


def test_the_api_key_is_sent_and_checked(stash):
    stash.api_key = "secret-key"
    with pytest.raises(StashError, match="API key"):
        StashClient(stash.url).query("query { findTags { tags { id } } }")
    with pytest.raises(StashError, match="API key"):
        StashClient(stash.url, "wrong").query("query { findTags { tags { id } } }")
    assert search.names(StashClient(stash.url, "secret-key"), "tags") == {"Outdoor": "10", "Interview": "11"}
    path, headers, _body = stash.requests[-1]
    assert path == "/graphql" and headers["apikey"] == "secret-key"


def test_no_key_when_stash_has_no_password(stash):
    assert search.names(StashClient(stash.url + "/"), "performers")["Bob Sample"] == "2"
    assert "apikey" not in stash.requests[-1][1]


def test_unreachable_stash():
    with pytest.raises(StashError, match="Can't reach Stash"):
        StashClient("http://127.0.0.1:9", timeout=2).query("query { x }")


def test_finding_scenes_by_performers_tags_and_words(stash, tmp_path):
    (tmp_path / "here.mp4").write_bytes(b"")
    stash.scenes = [
        search_scene := {"id": "s1", "title": "Beach", "date": "", "files": [{"path": "/stash/here.mp4", "duration": 61}],
                         "performers": [{"id": "1", "name": "Alice Example"}], "tags": [{"id": "10", "name": "Outdoor"}]},
        {"id": "s2", "title": "", "date": "", "files": [{"path": "/stash/gone.mp4", "duration": 0}],
         "performers": [{"id": "1", "name": "Alice Example"}, {"id": "2", "name": "Bob Sample"}], "tags": []},
    ]
    client, paths = StashClient(stash.url), PathMap.parse(f"/stash={tmp_path}")
    count, scenes = search.find_scenes(client, paths, ["1"])
    assert count == 2 and [s.id for s in scenes] == ["s1", "s2"]
    beach, gone = scenes
    assert beach.path == str(tmp_path / "here.mp4") and beach.here and beach.duration == 61
    assert beach.performers == ["Alice Example"] and beach.tags == ["Outdoor"]
    assert not gone.here and gone.name == "gone.mp4"  # no title: the file's name
    assert search.find_scenes(client, paths, ["1", "2"])[0] == 1  # all the performers
    assert search.find_scenes(client, paths, [], ["10"])[0] == 1
    assert search.find_scenes(client, paths, words="beach")[0] == 1
    variables = stash.requests[-1][2]["variables"]
    assert variables["filter"]["q"] == "beach" and variables["scene_filter"] == {}
    assert search_scene["id"] == "s1"
