import pytest

from mosaic_stash.paths import PathMap


def test_stash_folders_become_this_computers():
    paths = PathMap.parse("/data/videos=/mnt/nas/videos; /data/videos/old=/archive/")
    assert paths.local("/data/videos/a/b.mkv") == "/mnt/nas/videos/a/b.mkv"
    assert paths.local("/data/videos/old/c.mp4") == "/archive/c.mp4"  # the longest folder wins
    assert paths.local("/data/videos") == "/mnt/nas/videos"
    assert paths.local("/data/videos2/d.mp4") == "/data/videos2/d.mp4"  # not inside /data/videos
    assert paths.local("/elsewhere/e.mp4") == "/elsewhere/e.mp4"  # under no folder: as it is


def test_windows_paths_from_stash():
    paths = PathMap.parse(r"D:\Videos=/mnt/d/Videos")
    assert paths.local(r"D:\Videos\Trip\f.mkv") == "/mnt/d/Videos/Trip/f.mkv"


def test_empty_or_wrong_values():
    assert PathMap.parse("").local("/x/y.mp4") == "/x/y.mp4"
    assert PathMap.parse(None).pairs == []
    for wrong in ("/data/videos", "=/mnt", "/data="):
        with pytest.raises(ValueError, match="STASH_PATH_MAP"):
            PathMap.parse(wrong)


def test_this_computers_paths_become_stashs():
    paths = PathMap.parse("/data/videos=/mnt/nas/videos; /data/old=/mnt/nas/videos/old")
    assert paths.stash("/mnt/nas/videos/a/b.mkv") == "/data/videos/a/b.mkv"
    assert paths.stash("/mnt/nas/videos/old/c.mp4") == "/data/old/c.mp4"  # the longest folder wins
    assert paths.stash("/mnt/nas/videos2/d.mp4") == "/mnt/nas/videos2/d.mp4"
    assert PathMap.parse(r"D:\Videos=/mnt/d/Videos").stash("/mnt/d/Videos/Trip/f.mkv") == r"D:\Videos\Trip\f.mkv"
