"""The Stash info panel: what Stash knows of the video playing. It follows the video
while it shows, asking Stash in the background: first by the file's oshash (which works
whatever folder Stash sees it in), then by its path (through STASH_PATH_MAP)."""

import html

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import queries
from .client import StashError
from .pull import plan_load
from .push import plan_video
from .scenes import find_scene
from .sending import Loader, Sender
from .stars import Stars, to_rating100, to_stars

COVER_WIDTH = 320  # pixels, at most
DOOMED = QColor(255, 0, 0, 45)  # the background of Stash markers the next send deletes


def marker_text(stash_marker):
    span = clock(stash_marker.get("seconds"))
    if stash_marker.get("end_seconds") is not None:
        span += f"–{clock(stash_marker['end_seconds'])}"
    tags = [(stash_marker.get("primary_tag") or {}).get("name") or ""]
    tags += [t["name"] for t in stash_marker.get("tags") or [] if t["name"] != tags[0]]
    title = stash_marker.get("title") or ""
    return f"{span}  {', '.join(t for t in tags if t)}" + (f"  “{title}”" if title else "")


def clock(seconds):
    seconds = int(seconds or 0)
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def size_text(size):
    size = float(size or 0)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def links(kind, names):
    """Names as links that add them to the search (kind: performer or tag)."""
    return ", ".join(
        f'<a href="{kind}:{html.escape(name, quote=True)}">{html.escape(name)}</a>' for name in names
    )


def describe(scene, url=""):
    """The scene as rich text (without its cover)."""
    e = html.escape
    head = [f"<h3>{e(scene.get('title') or 'Untitled')}</h3>"]
    line = [e(x) for x in (scene.get("date") or "", (scene.get("studio") or {}).get("name") or "") if x]
    if line:
        head.append(" · ".join(line) + "<br>")
    head.append(f"played {scene.get('play_count') or 0}× · O-count {scene.get('o_counter') or 0}")
    blocks = ["".join(head)]
    performers = [p["name"] for p in scene.get("performers") or []]
    tags = [t["name"] for t in scene.get("tags") or []]
    if performers:
        blocks.append(f"<b>Performers:</b> {links('performer', performers)}")
    if tags:
        blocks.append(f"<b>Tags:</b> {links('tag', tags)}")
    if scene.get("details"):
        blocks.append(e(scene["details"]).replace("\n", "<br>"))
    files = scene.get("files") or []
    if files:
        f = files[0]
        file_line = [
            f"{f.get('width')}×{f.get('height')}" if f.get("width") else "",
            f.get("video_codec") or "",
            f"{round(f['frame_rate'], 2):g} fps" if f.get("frame_rate") else "",
            f"{f['bit_rate'] / 1e6:.1f} Mb/s" if f.get("bit_rate") else "",
            size_text(f.get("size")) if f.get("size") else "",
            clock(f.get("duration")) if f.get("duration") else "",
        ]
        blocks.append("<b>File:</b> " + e(" · ".join(x for x in file_line if x)))
    if url:
        blocks.append(f'<a href="open:{e(url, quote=True)}">Open in Stash</a>')
    return "<br><br>".join(blocks)


class InfoPanel(QWidget):
    """Shows the playing video's scene. stash_panel gives the connection, and takes the
    performers and tags clicked as search filters."""

    def __init__(self, context, stash_panel):
        super().__init__()
        self.context = context
        self.stash_panel = stash_panel
        self.number = 0  # only the latest lookup's answer is shown
        self.shown_path = None  # the video whose scene is shown (or being looked up)
        self.scene = None

        self.cover = QLabel()
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.hide()
        # Stash's rating, which can be changed here: saved in Stash at once.
        self.stars = Stars()
        self.stars.setToolTip(
            "Stash's rating of this scene, saved in Stash at once. Click a star to give that "
            "many; click it again for half a star less (5, then 4.5). Right-click: no rating"
        )
        self.stars.rated.connect(self.rate)
        self.rating_label = QLabel()
        self.rating_label.setWordWrap(True)
        self.rating_row = QWidget()
        row = QHBoxLayout(self.rating_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.stars)
        row.addWidget(self.rating_label, 1)
        self.rating_row.hide()
        # The tagger's markers and rating of this video, to its scene.
        self.send_button = QPushButton("Send to Stash…")
        self.send_button.setFocusPolicy(Qt.NoFocus)
        self.send_button.setToolTip(
            "Sends the tagger's markers and rating of this video to its Stash scene: creates, "
            "updates and deletes the markers mosaic sent, never Stash's own. Says what will "
            "change, and asks, first."
        )
        self.send_button.clicked.connect(self.send)
        self.load_button = QPushButton("Load from Stash…")
        self.load_button.setFocusPolicy(Qt.NoFocus)
        self.load_button.setToolTip(
            "Loads this scene's Stash markers and rating into the tagger: imports the markers it "
            "doesn't have, and takes the changes made in Stash. Says what will change, and asks, first."
        )
        self.load_button.clicked.connect(self.load)
        self.send_status = QLabel()
        self.send_status.setWordWrap(True)
        self.send_row = QWidget()
        send_layout = QVBoxLayout(self.send_row)
        send_layout.setContentsMargins(0, 0, 0, 0)
        buttons = QHBoxLayout()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.load_button)
        send_layout.addLayout(buttons)
        send_layout.addWidget(self.send_status)
        self.send_row.hide()
        self.sender = None
        self.after_refresh_note = ""  # the last send's result, kept over the refresh after it
        # Stash's markers of the scene; the red ones go at the next send.
        self.markers_title = QLabel()
        self.marker_list = QListWidget()
        self.marker_list.setFocusPolicy(Qt.NoFocus)
        self.marker_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.marker_list.setToolTip(
            "Stash's markers of this scene. Red: deleted at the next Send to Stash "
            "(deleted in the tagger, or here)"
        )
        self.marker_list.itemSelectionChanged.connect(self.show_delete_button)
        self.delete_button = QPushButton("Delete in Stash")
        self.delete_button.setFocusPolicy(Qt.NoFocus)
        self.delete_button.clicked.connect(self.toggle_delete)
        self.markers_box = QWidget()
        markers_layout = QVBoxLayout(self.markers_box)
        markers_layout.setContentsMargins(0, 0, 0, 0)
        markers_layout.addWidget(self.markers_title)
        markers_layout.addWidget(self.marker_list)
        markers_layout.addWidget(self.delete_button)
        self.markers_box.hide()
        self.listening = False  # to the tagger's store, for the red rows
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.text.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.text.setFocusPolicy(Qt.NoFocus)
        self.text.linkActivated.connect(self.link_clicked)
        inside = QWidget()
        layout = QVBoxLayout(inside)
        layout.addWidget(self.cover)
        layout.addWidget(self.rating_row)
        layout.addWidget(self.send_row)
        layout.addWidget(self.text)
        layout.addWidget(self.markers_box)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setWidget(inside)
        self.setMinimumWidth(300)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.say("No video playing.")

    def say(self, text):
        self.scene = None
        self.cover.hide()
        self.rating_row.hide()
        self.send_row.hide()
        self.markers_box.hide()
        self.text.setText(html.escape(text))

    def refresh(self, force=False):
        """Looks the playing video up, unless it is the one shown already."""
        path = self.context.current_video()
        if path == self.shown_path and not force:
            return
        self.shown_path = path
        self.number += 1
        number = self.number
        if path is None:
            self.say("No video playing.")
            return
        client, path_map, problem = self.stash_panel.connection()
        if client is None:
            self.say(problem)
            return
        self.text.setText("Asking Stash…")
        self.cover.hide()
        self.rating_row.hide()
        self.markers_box.hide()
        self.stash_panel.run(lambda: find_scene(client, path_map, path),
                             lambda result: self.found(number, client, result))

    def found(self, number, client, result):
        if number != self.number:
            return  # another video since
        if isinstance(result, StashError):
            self.shown_path = None  # asked again next time
            self.say(str(result))
            return
        if result is None:
            self.say("Not in Stash: neither its oshash nor its path is known there "
                     "(STASH_PATH_MAP gives Stash's folders).")
            return
        self.scene = result
        self.url = client.base()
        self.show_rating(result.get("rating100"))
        self.rating_row.show()
        self.show_send_status(client, result)
        self.show_markers()
        self.text.setText(describe(result, f"{client.base()}/scenes/{result['id']}"))
        screenshot = (result.get("paths") or {}).get("screenshot")
        if screenshot:
            self.stash_panel.run(lambda: client.fetch(screenshot),
                                 lambda data: self.cover_arrived(number, data))

    def show_send_status(self, client, scene):
        """How the tagger's markers of this video stand in Stash (without the tagger: no button)."""
        store = self.context.service("markers")
        if store is None or self.shown_path is None:
            self.send_row.hide()
            return
        state = self.stash_panel.sync_state
        sent, doomed = state.markers(client.base()), state.doomed(client.base())
        ids = {m.get("id") for entry in store.videos.values() for m in entry.get("markers", [])}
        plan = plan_video(self.shown_path, store.markers(self.shown_path), store.rating(self.shown_path),
                          scene, sent, ids, doomed)  # fmt: skip
        loading = plan_load(self.shown_path, store.markers(self.shown_path), store.rating(self.shown_path),
                            scene, sent, ids, doomed)  # fmt: skip
        note, self.after_refresh_note = self.after_refresh_note, ""
        lines = [note, plan.status(), loading.status()]
        self.send_status.setText("\n".join(line for line in lines if line))
        self.send_button.setEnabled(self.sender is None)
        self.load_button.setEnabled(self.sender is None)
        self.send_row.show()

    # Stash's markers, and deleting them

    def marker_states(self):
        """{stash id: (tagger id or None, "doomed" / "deleted in the tagger" / "")} of the scene's markers."""
        store = self.context.service("markers")
        state = self.stash_panel.sync_state
        sent, doomed = state.markers(self.url), state.doomed(self.url)
        ids = {m.get("id") for e in store.videos.values() for m in e.get("markers", [])} if store else set()
        links = {e["stash_id"]: (tid, e) for tid, e in sent.items() if e["scene_id"] == self.scene["id"]}
        states = {}
        for stash_marker in self.scene.get("scene_markers") or []:
            tagger_id, entry = links.get(stash_marker["id"], (None, {}))
            if stash_marker["id"] in doomed:
                why = "deleted here"
            elif tagger_id and not entry.get("dismissed") and tagger_id not in ids:
                why = "deleted in the tagger"
            else:
                why = ""
            states[stash_marker["id"]] = (tagger_id if not entry.get("dismissed") else None, why)
        return states

    def show_markers(self):
        """Stash's markers of the scene, the ones the next send deletes in red."""
        if self.scene is None:
            return
        store = self.context.service("markers")
        if store is not None and not self.listening:
            store.listeners.append(lambda: QTimer.singleShot(0, self.tagger_changed))
            self.listening = True
        markers = sorted(self.scene.get("scene_markers") or [], key=lambda m: m.get("seconds") or 0)
        selected = self.selected_marker()
        states = self.marker_states()
        self.marker_list.clear()
        for stash_marker in markers:
            item = QListWidgetItem(marker_text(stash_marker))
            item.setData(Qt.UserRole, stash_marker["id"])
            why = states[stash_marker["id"]][1]
            if why:
                item.setBackground(DOOMED)
                item.setToolTip(f"Deleted at the next Send to Stash ({why}). Keep in Stash cancels it.")
            self.marker_list.addItem(item)
            item.setSelected(stash_marker["id"] == selected)
        doomed = sum(1 for _tid, why in states.values() if why)
        self.markers_title.setText(f"<b>Stash's markers ({len(markers)})</b>"
                                   + (f" · {doomed} to delete" if doomed else ""))  # fmt: skip
        self.marker_list.setFixedHeight(min(len(markers), 8) * 22 + 6)
        self.markers_box.setVisible(bool(markers))
        self.show_delete_button()

    def selected_marker(self):
        items = self.marker_list.selectedItems()
        return items[0].data(Qt.UserRole) if items else None

    def show_delete_button(self):
        selected = self.selected_marker()
        why = self.marker_states().get(selected, (None, ""))[1] if selected and self.scene else ""
        self.delete_button.setText("Keep in Stash" if why else "Delete in Stash")
        self.delete_button.setEnabled(selected is not None and self.sender is None)
        self.delete_button.setToolTip(
            "Cancels the deletion: the marker stays in Stash" if why else
            "Deletes the selected marker in Stash at the next Send to Stash (and in the tagger, if it has it)"
        )

    def toggle_delete(self):
        stash_id = self.selected_marker()
        if stash_id is None or self.scene is None:
            return
        state, store = self.stash_panel.sync_state, self.context.service("markers")
        tagger_id, why = self.marker_states()[stash_id]
        if why == "deleted here":
            state.spare(self.url, stash_id)
        elif why:
            state.keep(self.url, tagger_id)  # stays in Stash; the tagger stops following it
        elif not (tagger_id and store is not None and self.remove_from_tagger(store, tagger_id)):
            # Not in the tagger: remembered here. (In the tagger, deleting it there is enough:
            # the next send deletes it in Stash, as for any marker deleted in the tagger.)
            state.doom(self.url, stash_id, self.scene["id"])
        state.save()
        self.marker_list.clearSelection()  # so its red (or not) shows
        self.after_change()

    @staticmethod
    def remove_from_tagger(store, tagger_id):
        for path in list(store.videos):
            index = store.index(path, tagger_id)
            if index is not None:
                store.remove(path, [index])
                return True
        return False

    def tagger_changed(self):
        if self.scene is not None and self.sender is None:
            self.after_change()

    def after_change(self):
        client, _path_map, _problem = self.stash_panel.connection()
        if client is not None:
            self.show_send_status(client, self.scene)
        self.show_markers()

    def send(self):
        store = self.context.service("markers")
        if store is None or self.shown_path is None or self.sender is not None:
            return
        self.send_button.setEnabled(False)
        self.load_button.setEnabled(False)
        self.sender = Sender(self.stash_panel, store, self.send_status.setText, self.sent)
        self.sender.send_video(self.shown_path)

    def load(self):
        store = self.context.service("markers")
        if store is None or self.shown_path is None or self.sender is not None:
            return
        self.send_button.setEnabled(False)
        self.load_button.setEnabled(False)
        self.sender = Loader(self.stash_panel, store, self.send_status.setText, self.sent)
        self.sender.load_video(self.shown_path)

    def sent(self):
        """After a send: Stash's scene again, as it is now."""
        self.sender = None
        self.send_button.setEnabled(True)
        self.load_button.setEnabled(True)
        self.after_refresh_note = self.send_status.text()
        self.refresh(force=True)

    def show_rating(self, rating100, note=""):
        value = to_stars(rating100)
        self.stars.set_value(value)
        self.rating_label.setText(note or (f"{value:g} / 5" if value else "not rated"))

    def rate(self, value):
        """Saves the stars clicked in Stash; on failure, shows Stash's rating again."""
        if self.scene is None:
            return
        client, _path_map, problem = self.stash_panel.connection()
        scene, number = self.scene, self.number
        if client is None:
            self.show_rating(scene.get("rating100"), problem)
            return
        rating100 = to_rating100(value)
        self.stars.setEnabled(False)
        self.rating_label.setText("Saving…")
        self.stash_panel.run(
            lambda: client.query(queries.SET_RATING, {"id": scene["id"], "rating100": rating100}),
            lambda result: self.rated(number, scene, result),
        )

    def rated(self, number, scene, result):
        self.stars.setEnabled(True)
        if number != self.number:
            return  # another video since: the rating was saved for its own scene all the same
        if isinstance(result, StashError):
            self.show_rating(scene.get("rating100"), f"Not saved: {result}")
            return
        scene["rating100"] = (result.get("sceneUpdate") or {}).get("rating100")
        self.show_rating(scene["rating100"])

    def cover_arrived(self, number, data):
        if number != self.number or isinstance(data, StashError):
            return
        picture = QPixmap()
        if picture.loadFromData(data):
            self.cover.setPixmap(picture.scaledToWidth(min(COVER_WIDTH, picture.width()),
                                                       Qt.SmoothTransformation))
            self.cover.show()

    def link_clicked(self, link):
        kind, _, value = link.partition(":")
        if kind == "open":
            QDesktopServices.openUrl(QUrl(value))
        elif kind in ("performer", "tag"):
            self.stash_panel.add_filter(kind, value)
