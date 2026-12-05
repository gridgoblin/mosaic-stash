"""The Stash info panel, against the fake Stash: it follows the video playing."""

import shutil

import pytest
from mosaic.plugins import oshash
from mosaic.testing import press, running_plugin, wait_until
from PySide6.QtCore import QBuffer, QByteArray, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from conftest import scene
from mosaic_stash.info import describe
from mosaic_stash.stars import to_rating100, to_stars


def png():
    image = QImage(64, 36, QImage.Format_RGB32)
    image.fill(QColor("orange"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


@pytest.fixture
def plugin(player, stash, tmp_path, video):
    plugin = running_plugin(player, "stash")
    here = tmp_path / "library"
    here.mkdir()
    copy = here / "clip.mp4"
    shutil.copy(video, copy)
    panel = plugin.panel
    panel.environ = {"STASH_URL": stash.url, "STASH_PATH_MAP": f"/stash/media={here}"}
    panel.client = None
    panel.names_loaded = False
    panel.clear()
    plugin.info.shown_path = None
    plugin.copy = str(copy)
    yield plugin
    plugin.info_dock.setVisible(False)
    plugin.dock.setVisible(False)
    panel.environ = {}
    panel.client = None
    panel.names_loaded = False
    panel.clear()
    for i in reversed(range(player.playlist.count())):
        if player.playlist.item(i).data(Qt.UserRole).startswith(str(here)):
            player.playlist.takeItem(i)


def info_text(plugin):
    wait_until(lambda: plugin.info.text.text() != "Asking Stash…", 10, "no answer")
    return plugin.info.text.text()


def test_the_scene_of_the_video_playing_by_its_oshash(plugin, player, stash, video):
    stash.scenes = [scene(
        "7", "A Clip", "/elsewhere/renamed.mp4", performers=["1"], tags=["10"], oshash=oshash(video),
        details="Shot on a sunny day.", rating100=80, play_count=3, o_counter=1,
        studio={"name": "Example Studio"},
        scene_markers=[{"id": "70", "seconds": 75, "end_seconds": None, "title": "", "primary_tag": {"name": "Outdoor"}}],
        paths={"screenshot": f"{stash.url}/scene/7/screenshot"},
    )]  # fmt: skip
    stash.files["/scene/7/screenshot"] = png()
    plugin.info_dock.setVisible(True)
    text = info_text(plugin)
    assert "A Clip" in text and "Example Studio" in text
    assert plugin.info.stars.value == 4 and plugin.info.rating_label.text() == "4 / 5"
    assert "played 3×" in text and "O-count 1" in text and "Shot on a sunny day." in text
    assert "Alice Example" in text and "Outdoor" in text
    assert [plugin.info.marker_list.item(i).text() for i in range(plugin.info.marker_list.count())] == ["1:15  Outdoor"]
    assert f"{stash.url}/scenes/7" in text
    wait_until(plugin.info.cover.isVisible, 10, "no cover")
    assert plugin.info.cover.pixmap().width() == 64


def test_by_path_when_the_oshash_is_unknown_and_following_the_video(plugin, player, stash, video):
    stash.scenes = [scene("8", "Found by its path", "/stash/media/clip.mp4")]
    plugin.info_dock.setVisible(True)
    assert "Not in Stash" in info_text(plugin)  # the test video: neither its oshash nor its path
    player.context.play_video(plugin.copy)
    wait_until(lambda: "Found by its path" in plugin.info.text.text(), 10, plugin.info.text.text())


def test_clicking_a_performer_searches_for_it(plugin, stash, video):
    stash.scenes = [scene("7", "A Clip", "/stash/media/clip.mp4", performers=["1"], oshash=oshash(video))]
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    plugin.info.link_clicked("performer:Alice Example")
    assert plugin.dock.isVisible()
    panel = plugin.panel
    wait_until(lambda: panel.results.topLevelItemCount() == 1, 10, panel.summary.text())
    assert panel.chosen == [("performer", "Alice Example")]


def test_shift_s_and_without_stash(plugin, player):
    plugin.panel.environ = {}
    plugin.info_dock.setVisible(False)
    press(Qt.Key_S, Qt.ShiftModifier)
    assert plugin.info_dock.isVisible() and not plugin.dock.isVisible()
    assert "STASH_URL" in plugin.info.text.text()
    press(Qt.Key_S, Qt.ShiftModifier)
    assert not plugin.info_dock.isVisible()


def test_describing_a_scene():
    assert to_stars(90) == 4.5 and to_stars(None) == 0 and to_rating100(4.5) == 90 and to_rating100(0) is None
    text = describe({"id": "1", "title": "<b>T</b>", "performers": [{"name": 'A "B"'}],
                     "files": [{"width": 1920, "height": 1080, "video_codec": "h264",
                                "size": 3 * 1024**3, "bit_rate": 8_400_000, "frame_rate": 29.97}]})  # fmt: skip
    assert "&lt;b&gt;T&lt;/b&gt;" in text and "Untitled" not in text
    assert "1920×1080 · h264 · 29.97 fps · 8.4 Mb/s · 3.0 GB" in text
    assert 'href="performer:A &quot;B&quot;"' in text


def click_star(plugin, n, button=Qt.LeftButton):
    stars = plugin.info.stars
    QTest.mouseClick(stars, button, Qt.NoModifier, stars.star_rect(n - 1).center().toPoint())


def test_the_stars_change_stashs_rating(plugin, stash, video):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video), rating100=None)]
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    assert plugin.info.stars.value == 0 and plugin.info.rating_label.text() == "not rated"
    click_star(plugin, 4)
    wait_until(lambda: stash.scenes[0]["rating100"] == 80, 10, plugin.info.rating_label.text())
    wait_until(lambda: plugin.info.rating_label.text() == "4 / 5", 5, plugin.info.rating_label.text())
    click_star(plugin, 4)  # again: half a star less
    wait_until(lambda: stash.scenes[0]["rating100"] == 70, 10, plugin.info.rating_label.text())
    wait_until(lambda: plugin.info.stars.isEnabled(), 5, "still saving")
    click_star(plugin, 2, Qt.RightButton)  # no rating
    wait_until(lambda: stash.scenes[0]["rating100"] is None, 10, plugin.info.rating_label.text())
    wait_until(lambda: plugin.info.rating_label.text() == "not rated", 5, plugin.info.rating_label.text())


def test_a_refused_rating_shows_stashs_again(plugin, stash, video):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video), rating100=60)]
    stash.read_only = True
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    click_star(plugin, 5)
    wait_until(lambda: plugin.info.rating_label.text().startswith("Not saved"), 10, plugin.info.rating_label.text())
    assert plugin.info.stars.value == 3 and stash.scenes[0]["rating100"] == 60


@pytest.fixture
def tagger_store(player):
    """The tagger's store, emptied before and after: the window is shared by the tests."""
    store = player.context.service("markers")
    store.videos.clear()
    store.save()
    yield store
    store.videos.clear()
    store.save()


@pytest.fixture
def answers(monkeypatch):
    """The confirmation, answered without a dialog: what it was shown, and the answer."""
    import mosaic_stash.sending as sending

    shown = []
    choice = {"overwrite": False, "replace_rating": False}

    def confirm(parent, plans, tags):
        shown.append(sending.summary(plans, tags)[0])
        return choice

    def confirm_load(parent, plans, away=0):
        shown.append(sending.load_summary(plans, away)[0])
        return choice

    monkeypatch.setattr(sending, "confirm", confirm)
    monkeypatch.setattr(sending, "confirm_load", confirm_load)
    return shown


def test_sending_the_video_playing(plugin, stash, video, tagger_store, answers):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video))]
    tagger_store.add(video, {"start": 10.0, "end": 12.0, "tags": ["Outdoor", "kiss"]})
    tagger_store.set_rating(video, 4)
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    info = plugin.info
    assert info.send_row.isVisible()
    assert info.send_status.text() == "1 to send; the rating to send."
    info.send_button.click()
    wait_until(lambda: "created" in info.send_status.text(), 10, info.send_status.text())
    assert "<b>1</b> marker to create" in answers[0] and "kiss" in answers[0]
    assert "Markers 1 created; tags created in Stash: kiss; 1 rating set." in info.send_status.text()
    wait_until(lambda: "up to date" in info.send_status.text(), 10, info.send_status.text())
    assert stash.scenes[0]["rating100"] == 80 and info.stars.value == 4  # shown again from Stash
    assert len(stash.scenes[0]["scene_markers"]) == 1


def test_send_all(plugin, stash, video, tagger_store, answers, tmp_path):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video))]
    tagger_store.add(video, {"start": 10.0, "end": None, "tags": ["Outdoor"]})
    tagger_store.add(plugin.copy, {"start": 2.0, "end": None, "tags": ["day"]})  # a copy: the same scene
    other = tmp_path / "other.mp4"
    other.write_bytes(b"not a video, and not in Stash" * 10000)
    tagger_store.add(str(other), {"start": 1.0, "end": None, "tags": ["Interview"]})
    panel = plugin.panel
    panel.send_all()
    wait_until(lambda: "created" in panel.send_status.text(), 10, panel.send_status.text())
    assert "2 videos to change in Stash; 1 not in Stash, left out" in answers[0]
    assert panel.send_status.text() == "Markers 2 created; tags created in Stash: day."
    assert len(stash.scenes[0]["scene_markers"]) == 2  # one from each file of the scene
    assert panel.send_all_button.isEnabled()
    panel.send_all()  # nothing more to send: no question
    wait_until(lambda: panel.send_status.text().startswith("Stash is up to date"), 10, panel.send_status.text())
    assert len(answers) == 1


def test_loading_the_video_playing(plugin, player, stash, video, tagger_store, answers):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video), rating100=80, scene_markers=[
        {"id": "900", "seconds": 3.0, "end_seconds": None, "title": "", "primary_tag": {"name": "Outdoor"}, "tags": []},
    ])]  # fmt: skip
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    info = plugin.info
    assert "From Stash: 1 only in Stash; Stash's rating to load." in info.send_status.text()
    info.load_button.click()
    wait_until(lambda: "loaded" in info.send_status.text(), 10, info.send_status.text())
    assert "<b>1</b> marker to load" in answers[0]
    assert tagger_store.markers(video)[0]["tags"] == ["Outdoor"] and tagger_store.rating(video) == 4
    tagger = running_plugin(player, "tagger")
    wait_until(lambda: tagger.marker_list.count() == 1, 5, "the tagger didn't show it")
    wait_until(lambda: "up to date" in info.send_status.text(), 10, info.send_status.text())


def test_load_all(plugin, stash, tagger_store, answers):
    stash.scenes = [
        scene("8", "Here", "/stash/media/clip.mp4", scene_markers=[
            {"id": "901", "seconds": 1.0, "end_seconds": 2.0, "title": "", "primary_tag": {"name": "day"}, "tags": []}]),
        scene("9", "Away", "/stash/media/away.mp4", scene_markers=[
            {"id": "902", "seconds": 1.0, "end_seconds": None, "title": "", "primary_tag": {"name": "x"}, "tags": []}]),
    ]  # fmt: skip
    panel = plugin.panel
    panel.load_all()
    wait_until(lambda: "loaded" in panel.send_status.text(), 10, panel.send_status.text())
    assert "1 scene not on this computer, left out" in answers[0]
    assert [m["tags"] for m in tagger_store.markers(plugin.copy)] == [["day"]]
    assert panel.load_all_button.isEnabled()


def rows(info):
    return [(info.marker_list.item(i).text(), info.marker_list.item(i).background().style() != Qt.NoBrush)
            for i in range(info.marker_list.count())]  # fmt: skip


def test_deleting_stash_markers_from_the_info_panel(plugin, stash, video, tagger_store, answers):
    stash.scenes = [scene("7", "A Clip", "/x.mp4", oshash=oshash(video), scene_markers=[
        {"id": "900", "seconds": 3.0, "end_seconds": None, "title": "", "primary_tag": {"name": "Outdoor"}, "tags": []},
        {"id": "901", "seconds": 9.0, "end_seconds": None, "title": "", "primary_tag": {"name": "day"}, "tags": []},
    ])]  # fmt: skip
    plugin.info_dock.setVisible(True)
    info_text(plugin)
    info = plugin.info
    assert rows(info) == [("0:03  Outdoor", False), ("0:09  day", False)]
    info.marker_list.item(0).setSelected(True)
    assert info.delete_button.text() == "Delete in Stash"
    info.delete_button.click()  # not in the tagger: remembered for the next send
    assert rows(info) == [("0:03  Outdoor", True), ("0:09  day", False)]
    assert not info.marker_list.selectedItems() and "1 to delete" in info.markers_title.text()
    info.marker_list.item(0).setSelected(True)
    assert info.delete_button.text() == "Keep in Stash"
    info.delete_button.click()  # changed my mind
    assert rows(info) == [("0:03  Outdoor", False), ("0:09  day", False)]
    info.marker_list.item(0).setSelected(True)
    info.delete_button.click()
    info.load_button.click()  # the other one comes into the tagger; this one doesn't
    wait_until(lambda: "loaded" in info.send_status.text(), 10, info.send_status.text())
    wait_until(lambda: info.marker_list.count() == 2 and info.sender is None, 10, "not shown again")
    assert [m["tags"] for m in tagger_store.markers(video)] == [["day"]]
    tagger_store.remove(video, [0])  # deleted in the tagger: red too
    wait_until(lambda: rows(info)[1][1], 5, "not red")
    info.send_button.click()
    wait_until(lambda: "Markers 2 deleted" in info.send_status.text(), 10, info.send_status.text())
    assert "<b>2</b> to delete" in answers[-1]
    assert stash.scenes[0]["scene_markers"] == []
