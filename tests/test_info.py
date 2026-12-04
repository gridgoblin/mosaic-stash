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
        scene_markers=[{"seconds": 75, "end_seconds": None, "title": "", "primary_tag": {"name": "Outdoor"}}],
        paths={"screenshot": f"{stash.url}/scene/7/screenshot"},
    )]  # fmt: skip
    stash.files["/scene/7/screenshot"] = png()
    plugin.info_dock.setVisible(True)
    text = info_text(plugin)
    assert "A Clip" in text and "Example Studio" in text
    assert plugin.info.stars.value == 4 and plugin.info.rating_label.text() == "4 / 5"
    assert "played 3×" in text and "O-count 1" in text and "Shot on a sunny day." in text
    assert "Alice Example" in text and "Outdoor" in text and "1:15 Outdoor" in text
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
