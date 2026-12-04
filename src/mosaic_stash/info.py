"""The Stash info panel: what Stash knows of the video playing. It follows the video
while it shows, asking Stash in the background: first by the file's oshash (which works
whatever folder Stash sees it in), then by its path (through STASH_PATH_MAP)."""

import html

from mosaic.plugins import oshash
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from . import queries
from .client import StashError

COVER_WIDTH = 320  # pixels, at most


def find_scene(client, path_map, path):
    """The Stash scene of this file (a dict, as SCENE_FIELDS asks), or None."""
    try:
        fingerprint = oshash(path)
    except OSError:
        fingerprint = None
    if fingerprint:
        scene = client.query(queries.SCENE_BY_HASH, {"oshash": fingerprint}).get("findSceneByHash")
        if scene:
            return scene
    found = client.query(queries.SCENE_BY_PATH, {"path": path_map.stash(path)})
    scenes = (found.get("findScenes") or {}).get("scenes") or []
    return scenes[0] if scenes else None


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


def stars(rating100):
    """★★★★☆ 4 / 5 (by halves), or "" when not rated."""
    if not rating100:
        return ""
    value = round(rating100 / 20 * 2) / 2
    full = int(value)
    text = "★" * full + ("⯪" if value - full else "") + "☆" * (5 - full - (1 if value - full else 0))
    return f"{text} {value:g} / 5"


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
    counts = [stars(scene.get("rating100")), f"played {scene.get('play_count') or 0}×",
              f"O-count {scene.get('o_counter') or 0}"]  # fmt: skip
    head.append(" · ".join(c for c in counts if c))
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
        self.text.setText(describe(result, f"{client.base()}/scenes/{result['id']}"))
        screenshot = (result.get("paths") or {}).get("screenshot")
        if screenshot:
            self.stash_panel.run(lambda: client.fetch(screenshot),
                                 lambda data: self.cover_arrived(number, data))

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
