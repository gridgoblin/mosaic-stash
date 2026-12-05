"""The Stash panel: find scenes by performers, tags and words, then add them to mosaic's
playlist or play one. Stash is asked in the background, so the window keeps playing."""

import os
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import search
from .client import StashClient, StashError
from .paths import ENV as PATH_MAP_ENV
from .paths import PathMap
from .sync import SyncState

NOT_SET = (
    "Set STASH_URL (such as http://localhost:9999) in File > Configuration > Environment, "
    "and STASH_API_KEY if your Stash has a password; then click Connect."
)
KINDS = {"performer": "Performer", "tag": "Tag"}


class _Bridge(QObject):
    """Brings a background job's result back to the window's thread."""

    done = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.done.connect(lambda callback, result: callback(result))


def clock(seconds):
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


class StashPanel(QWidget):
    def __init__(self, context, environ=os.environ):
        super().__init__()
        self.context = context
        self.environ = environ
        self.client = None
        self.names_loaded = False  # the performers' and tags' names asked for
        self.path_map = PathMap()
        self.ids = {"performer": {}, "tag": {}}  # name → Stash id
        self.chosen = []  # [(kind, name)]: the filters, all of which must match
        self.search_number = 0  # only the latest search's answer is shown
        self.on_filter_added = None  # called when another panel adds a filter (to show this one)
        self.sync_state = SyncState()  # what was sent to Stash (stash.json)
        self.sender = None  # the Send all in progress
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="stash")
        self.bridge = _Bridge()

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.connect_button = QPushButton("Connect")
        self.connect_button.setFocusPolicy(Qt.NoFocus)
        self.connect_button.setToolTip("Reads STASH_URL, STASH_API_KEY and STASH_PATH_MAP again, "
                                       "and loads Stash's performers and tags")
        self.connect_button.clicked.connect(self.connect_to_stash)
        top = QHBoxLayout()
        top.addWidget(self.status, 1)
        top.addWidget(self.connect_button)

        self.edits = {}
        fields = QGridLayout()
        for row, (kind, label) in enumerate(KINDS.items()):
            edit = QLineEdit()
            edit.setFocusPolicy(Qt.ClickFocus)
            edit.setPlaceholderText(f"{label}: type, then Enter")
            edit.setClearButtonEnabled(True)
            completer = QCompleter([], edit)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            completer.activated.connect(lambda text, kind=kind: self.choose(kind, text))
            edit.setCompleter(completer)
            edit.returnPressed.connect(lambda kind=kind: self.choose(kind, self.edits[kind].text()))
            fields.addWidget(QLabel(label + "s"), row, 0)
            fields.addWidget(edit, row, 1)
            self.edits[kind] = edit
        self.words = QLineEdit()
        self.words.setFocusPolicy(Qt.ClickFocus)
        self.words.setPlaceholderText("Words in the title or path (optional)")
        self.words.setClearButtonEnabled(True)
        self.words.returnPressed.connect(self.search)
        fields.addWidget(QLabel("Words"), len(KINDS), 0)
        fields.addWidget(self.words, len(KINDS), 1)

        self.filter_list = QListWidget()
        self.filter_list.setFocusPolicy(Qt.NoFocus)
        self.filter_list.setMaximumHeight(90)
        self.filter_list.setToolTip("Scenes must have all of these. Double-click one to remove it")
        self.filter_list.itemDoubleClicked.connect(self.remove_filter)

        self.search_button = QPushButton("Search")
        self.clear_button = QPushButton("Clear")
        for widget in (self.search_button, self.clear_button):
            widget.setFocusPolicy(Qt.NoFocus)
        self.search_button.clicked.connect(self.search)
        self.clear_button.clicked.connect(self.clear)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search_button)
        search_row.addWidget(self.clear_button)
        search_row.addStretch(1)

        self.results = QTreeWidget()
        self.results.setFocusPolicy(Qt.NoFocus)
        self.results.setColumnCount(4)
        self.results.setHeaderLabels(["Title", "Performers", "Tags", "Length"])
        self.results.setRootIsDecorated(False)
        self.results.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.results.setToolTip("Double-click: play it")
        self.results.itemDoubleClicked.connect(lambda item: self.play(item))
        self.summary = QLabel()
        self.summary.setWordWrap(True)

        self.add_button = QPushButton("Add to playlist")
        self.add_button.setToolTip("The selected scenes, or all of them when none is selected")
        self.play_button = QPushButton("Play")
        self.play_button.setToolTip("The selected scene, now")
        for widget in (self.add_button, self.play_button):
            widget.setFocusPolicy(Qt.NoFocus)
        self.add_button.clicked.connect(self.add_to_playlist)
        self.play_button.clicked.connect(lambda: self.play())
        actions = QHBoxLayout()
        actions.addWidget(self.add_button)
        actions.addWidget(self.play_button)
        actions.addStretch(1)

        # Every video's tagger markers and rating, to Stash, after a confirmation.
        self.send_all_button = QPushButton("Send all to Stash…")
        self.send_all_button.setFocusPolicy(Qt.NoFocus)
        self.send_all_button.setToolTip(
            "Sends the tagger's markers and ratings of every video to their Stash scenes: "
            "creates, updates and deletes the markers mosaic sent, never Stash's own. "
            "Says everything that will change, and asks, first."
        )
        self.send_all_button.clicked.connect(self.send_all)
        self.load_all_button = QPushButton("Load all from Stash…")
        self.load_all_button.setFocusPolicy(Qt.NoFocus)
        self.load_all_button.setToolTip(
            "Loads the markers and ratings of every Stash scene with markers whose file is on this "
            "computer into the tagger. Says everything that will change, and asks, first."
        )
        self.load_all_button.clicked.connect(self.load_all)
        self.send_status = QLabel()
        self.send_status.setWordWrap(True)
        send_row = QHBoxLayout()
        send_row.addWidget(self.send_all_button)
        send_row.addWidget(self.load_all_button)
        send_row.addWidget(self.send_status, 1)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(fields)
        layout.addWidget(self.filter_list)
        layout.addLayout(search_row)
        layout.addWidget(self.results, 1)
        layout.addWidget(self.summary)
        layout.addLayout(actions)
        layout.addLayout(send_row)
        self.show_filters()
        self.set_connected(False)
        self.status.setText(NOT_SET if not self.environ.get("STASH_URL") else "Not connected yet.")

    # In the background

    def run(self, job, callback):
        """job() in a background thread; then callback(its result, or the StashError)."""

        def finished(future):
            error = future.exception()
            if error is not None and not isinstance(error, StashError):
                error = StashError(f"Unexpected error: {error}")
            self.bridge.done.emit(callback, error or future.result())

        self.pool.submit(job).add_done_callback(finished)

    def close_pool(self):
        self.pool.shutdown(wait=False, cancel_futures=True)

    # Connecting

    def set_connected(self, connected):
        for widget in (*self.edits.values(), self.words, self.search_button, self.clear_button):
            widget.setEnabled(connected)

    def connection(self):
        """(client, path map, None), made from the environment values if needed, or
        (None, None, what is wrong). For the info panel, which needs no names."""
        if self.client is None:
            url = self.environ.get("STASH_URL", "").strip()
            if not url:
                return None, None, NOT_SET
            try:
                self.path_map = PathMap.parse(self.environ.get(PATH_MAP_ENV, ""))
            except ValueError as error:
                return None, None, str(error)
            self.client = StashClient(url, self.environ.get("STASH_API_KEY", "").strip())
        return self.client, self.path_map, None

    def connect_to_stash(self):
        self.client = None  # the values may have changed
        self.names_loaded = False
        client, _path_map, problem = self.connection()
        if client is None:
            self.status.setText(problem)
            self.set_connected(False)
            return
        self.status.setText(f"Connecting to {client.base()}…")
        self.connect_button.setEnabled(False)
        self.names_loaded = True
        self.run(lambda: (search.names(client, "performers"), search.names(client, "tags")),
                 self.connected)

    def connected(self, result):
        self.connect_button.setEnabled(True)
        if isinstance(result, StashError):
            self.status.setText(str(result))
            self.set_connected(False)
            return
        self.ids["performer"], self.ids["tag"] = result
        for kind, edit in self.edits.items():
            edit.completer().model().setStringList(sorted(self.ids[kind], key=str.casefold))
        self.chosen = [(kind, name) for kind, name in self.chosen if name in self.ids[kind]]
        self.show_filters()
        self.status.setText(f"Connected: {len(self.ids['performer'])} performers, "
                            f"{len(self.ids['tag'])} tags.")
        self.set_connected(True)
        if self.chosen:
            self.search()  # filters added before the names came (from the info panel)

    # Sending to Stash

    def send_all(self):
        from .sending import Sender

        store = self.context.service("markers")
        if store is None:
            self.send_status.setText("The tagger isn't running: there are no markers to send.")
            return
        self.busy(True)
        self.sender = Sender(self, store, self.send_status.setText, self.sent_all)
        self.sender.send_all()

    def load_all(self):
        from .sending import Loader

        store = self.context.service("markers")
        if store is None:
            self.send_status.setText("The tagger isn't running: there is nowhere to load markers to.")
            return
        self.busy(True)
        self.sender = Loader(self, store, self.send_status.setText, self.sent_all)
        self.sender.load_all()

    def busy(self, busy):
        self.send_all_button.setEnabled(not busy)
        self.load_all_button.setEnabled(not busy)

    def sent_all(self):
        self.busy(False)
        self.sender = None

    # Filters

    def find_name(self, kind, text):
        """The performer or tag meant by text: the same name ignoring case, or the only
        name containing it. None if there's no such name, or several."""
        text = text.strip().casefold()
        if not text:
            return None
        names = self.ids[kind]
        for name in names:
            if name.casefold() == text:
                return name
        containing = [name for name in names if text in name.casefold()]
        return containing[0] if len(containing) == 1 else None

    def choose(self, kind, text):
        name = self.find_name(kind, text)
        if name is None:
            if text.strip():
                self.summary.setText(f"No single {KINDS[kind].lower()} matches \"{text.strip()}\": "
                                     "pick one from the suggestions.")
            return
        if (kind, name) not in self.chosen:
            self.chosen.append((kind, name))
            self.show_filters()
        self.edits[kind].clear()
        self.search()

    def add_filter(self, kind, name):
        """A performer or tag clicked elsewhere (in the info panel): added to the
        filters, then searched."""
        if self.on_filter_added is not None:
            self.on_filter_added()
        if (kind, name) not in self.chosen:
            self.chosen.append((kind, name))
            self.show_filters()
        if not self.names_loaded:
            self.connect_to_stash()  # searches once the names are there
        elif name in self.ids[kind]:
            self.search()

    def remove_filter(self, item):
        self.chosen.remove(item.data(Qt.UserRole))
        self.show_filters()
        self.search()

    def show_filters(self):
        self.filter_list.clear()
        for kind, name in self.chosen:
            item = QListWidgetItem(f"{KINDS[kind]}: {name}")
            item.setData(Qt.UserRole, (kind, name))
            self.filter_list.addItem(item)
        self.filter_list.setVisible(bool(self.chosen))

    def clear(self):
        self.chosen = []
        self.words.clear()
        self.show_filters()
        self.results.clear()
        self.summary.clear()

    # Searching

    def search(self):
        if self.client is None:
            return
        self.search_number += 1
        number = self.search_number
        client, path_map = self.client, self.path_map
        performers = [self.ids["performer"][name] for kind, name in self.chosen if kind == "performer"]
        tags = [self.ids["tag"][name] for kind, name in self.chosen if kind == "tag"]
        words = self.words.text()
        self.summary.setText("Searching…")
        self.run(lambda: search.find_scenes(client, path_map, performers, tags, words),
                 lambda result: self.found(number, result))

    def found(self, number, result):
        if number != self.search_number:
            return  # a newer search is on its way
        self.results.clear()
        if isinstance(result, StashError):
            self.summary.setText(str(result))
            return
        count, scenes = result
        missing = 0
        for scene in scenes:
            length = clock(scene.duration) if scene.duration else ""
            item = QTreeWidgetItem([scene.name, ", ".join(scene.performers), ", ".join(scene.tags), length])
            item.setData(0, Qt.UserRole, scene.path if scene.here else "")
            item.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
            if scene.here:
                item.setToolTip(0, scene.path)
            else:
                missing += 1
                for column in range(4):
                    item.setForeground(column, Qt.gray)
                item.setToolTip(0, self.missing_tip(scene))
            self.results.addTopLevelItem(item)
        for column in range(3):
            self.results.resizeColumnToContents(column)
        text = f"{count} scene{'s' if count != 1 else ''}"
        if count > len(scenes):
            text += f", the first {len(scenes)} listed"
        if missing:
            text += (f"; {missing} not on this computer (grey: hover one to see where it was "
                     f"looked for, and set {PATH_MAP_ENV} if Stash sees them under another folder)")
        self.summary.setText(text + ".")

    def missing_tip(self, scene):
        if not scene.stash_path:
            return "Stash has no file for this scene"
        if scene.path == scene.stash_path:
            return f"Not on this computer: {scene.path}"
        return f"Not on this computer: {scene.path}\n(Stash's path: {scene.stash_path})"

    # Using the results

    def chosen_paths(self):
        """The selected scenes' paths (all scenes' when none is selected), leaving out
        those not on this computer; and how many scenes were asked for."""
        items = self.results.selectedItems()
        if not items:
            items = [self.results.topLevelItem(i) for i in range(self.results.topLevelItemCount())]
        paths = [item.data(0, Qt.UserRole) for item in items]
        return [path for path in paths if path], len(paths)

    def add_to_playlist(self):
        paths, asked = self.chosen_paths()
        if paths:
            self.context.add_videos(paths)
        skipped = asked - len(paths)
        text = f"Added {len(paths)} video{'s' if len(paths) != 1 else ''} to the playlist"
        self.summary.setText(text + (f" ({skipped} not on this computer)." if skipped else "."))

    def play(self, item=None):
        if item is None:
            items = self.results.selectedItems()
            item = items[0] if items else None
        if item is None:
            return
        path = item.data(0, Qt.UserRole)
        if path:
            self.context.play_video(path)
        else:
            self.summary.setText("This scene isn't on this computer: " + item.toolTip(0))
