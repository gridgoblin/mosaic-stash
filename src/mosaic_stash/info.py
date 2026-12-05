"""The Stash info panel: what Stash knows of the video playing. It follows the video
while it shows, asking Stash in the background: first by the file's oshash (which works
whatever folder Stash sees it in), then by its path (through STASH_PATH_MAP)."""

import html

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import queries
from .client import StashError
from .pull import plan_load
from .push import plan_video
from .scenes import find_scene
from .sending import Loader, Sender
from .stars import Stars, to_rating100, to_stars

COVER_WIDTH = 320  # pixels, at most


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
    markers = scene.get("scene_markers") or []
    if markers:
        rows = []
        for m in sorted(markers, key=lambda m: m.get("seconds") or 0):
            span = clock(m.get("seconds"))
            if m.get("end_seconds") is not None:
                span += f"–{clock(m['end_seconds'])}"
            name = m.get("title") or (m.get("primary_tag") or {}).get("name") or ""
            rows.append(f"{span} {e(name)}")
        blocks.append(f"<b>Stash's markers ({len(markers)}):</b><br>" + "<br>".join(rows))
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
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setWidget(inside)
        self.setMinimumWidth(260)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.say("No video playing.")

    def say(self, text):
        self.scene = None
        self.cover.hide()
        self.rating_row.hide()
        self.send_row.hide()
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
        self.show_rating(result.get("rating100"))
        self.rating_row.show()
        self.show_send_status(client, result)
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
        sent = self.stash_panel.sync_state.markers(client.base())
        ids = {m.get("id") for entry in store.videos.values() for m in entry.get("markers", [])}
        plan = plan_video(self.shown_path, store.markers(self.shown_path), store.rating(self.shown_path),
                          scene, sent, ids)  # fmt: skip
        loading = plan_load(self.shown_path, store.markers(self.shown_path), store.rating(self.shown_path),
                            scene, sent, ids)  # fmt: skip
        note, self.after_refresh_note = self.after_refresh_note, ""
        lines = [note, plan.status(), loading.status()]
        self.send_status.setText("\n".join(line for line in lines if line))
        self.send_button.setEnabled(self.sender is None)
        self.load_button.setEnabled(self.sender is None)
        self.send_row.show()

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
