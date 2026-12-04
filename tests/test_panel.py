"""The Stash panel in the test window, against the fake Stash."""

import shutil

import pytest
from mosaic.testing import press, running_plugin, wait_until
from PySide6.QtCore import Qt

from conftest import scene


@pytest.fixture
def panel(player, stash, tmp_path, video):
    plugin = running_plugin(player, "stash")
    panel = plugin.panel
    here = tmp_path / "library"
    here.mkdir()
    shutil.copy(video, here / "clip.mp4")
    stash.scenes = [
        scene("1", "Clip", "/stash/media/clip.mp4", performers=["1"], tags=["10"]),
        scene("2", "Elsewhere", "/stash/media/missing.mp4", performers=["1", "2"]),
    ]
    panel.environ = {"STASH_URL": stash.url, "STASH_PATH_MAP": f"/stash/media={here}"}
    panel.client = None
    panel.names_loaded = False
    panel.clear()
    yield panel
    panel.environ = {}
    panel.client = None
    panel.names_loaded = False
    for i in reversed(range(player.playlist.count())):  # the window is shared by the tests
        if player.playlist.item(i).data(Qt.UserRole).startswith(str(here)):
            player.playlist.takeItem(i)
    plugin.dock.setVisible(False)


def connect(panel):
    panel.connect_to_stash()
    wait_until(lambda: panel.status.text().startswith("Connected"), 10, panel.status.text())


def results(panel):
    wait_until(lambda: not panel.summary.text().startswith("Searching"), 10, "no answer")
    return [panel.results.topLevelItem(i) for i in range(panel.results.topLevelItemCount())]


def test_it_says_what_to_set_without_a_url(panel):
    panel.environ = {}
    panel.connect_to_stash()
    assert "STASH_URL" in panel.status.text() and not panel.search_button.isEnabled()


def test_a_wrong_api_key_is_explained(panel, stash):
    stash.api_key = "right"
    panel.environ["STASH_API_KEY"] = "wrong"
    panel.connect_to_stash()
    wait_until(lambda: "API key" in panel.status.text(), 10, panel.status.text())
    assert not panel.search_button.isEnabled()


def test_searching_by_performer_and_tag(panel):
    connect(panel)
    assert panel.edits["performer"].completer().model().stringList()[:2] == ["Alice Example", "Alicia Other"]
    panel.choose("performer", "alice ex")  # the only name containing it
    found = results(panel)
    assert [item.text(0) for item in found] == ["Clip", "Elsewhere"]
    clip, elsewhere = found
    assert clip.text(1) == "Alice Example" and clip.text(2) == "Outdoor" and clip.text(3) == "2:00"
    assert clip.data(0, Qt.UserRole).endswith("library/clip.mp4")
    assert elsewhere.data(0, Qt.UserRole) == "" and "missing.mp4" in elsewhere.toolTip(0)
    assert "1 not on this computer" in panel.summary.text()
    panel.choose("tag", "Outdoor")
    assert [item.text(0) for item in results(panel)] == ["Clip"]
    panel.remove_filter(panel.filter_list.item(1))  # the tag
    assert len(results(panel)) == 2


def test_an_ambiguous_name_is_not_guessed(panel):
    connect(panel)
    panel.choose("performer", "ali")  # Alice and Alicia
    assert panel.chosen == [] and "pick one" in panel.summary.text()


def test_adding_to_the_playlist_and_playing(panel, player):
    connect(panel)
    panel.choose("performer", "Alice Example")
    clip, elsewhere = results(panel)
    before = player.playlist.count()
    panel.add_to_playlist()  # nothing selected: every scene that's here
    assert player.playlist.count() == before + 1
    assert "Added 1 video" in panel.summary.text() and "1 not on this computer" in panel.summary.text()
    panel.play(clip)
    wait_until(lambda: player.context.current_video() == clip.data(0, Qt.UserRole) and not player.seeking,
               30, "the scene didn't play")
    panel.play(elsewhere)
    assert "isn't on this computer" in panel.summary.text()


def test_s_shows_and_hides_the_panel(panel, player):
    plugin = running_plugin(player, "stash")
    plugin.dock.setVisible(False)
    press(Qt.Key_S)
    assert plugin.dock.isVisible()
    wait_until(lambda: panel.status.text().startswith("Connected"), 10, panel.status.text())  # on first show
    press(Qt.Key_S)
    assert not plugin.dock.isVisible()
