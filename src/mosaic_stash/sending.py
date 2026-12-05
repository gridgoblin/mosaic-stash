"""Sending the tagger's markers to Stash, from the window: the confirmation, which says
everything that will change, then the sending in the background. For the video playing
(the info panel's button) or for every video (the Stash panel's "Send all")."""

import html
import os

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QRadioButton,
    QTextEdit,
    QVBoxLayout,
)

from . import pull, push
from .tags import TagMap


def summary(plans, tags):
    """(the summary as rich text, the details) of what sending these plans does. The
    details: [(a video, [(a change, whether it deletes)])]."""
    working = [p for p in plans if p.scene is not None and p.has_work()]
    missing = [p for p in plans if p.scene is None]
    counts = {kind: sum(p.count(kind) for p in plans) for kind in ("create", "update", "delete", "conflict")}
    new_tags = tags.missing([t for p in plans for t in p.tags_needed()])
    lines = []
    if counts["create"]:
        lines.append(f"<b>{counts['create']}</b> marker{'s' if counts['create'] != 1 else ''} to create")
    if counts["update"]:
        lines.append(f"<b>{counts['update']}</b> to update (changed in the tagger)")
    if counts["delete"]:
        lines.append(red(f"<b>{counts['delete']}</b> to delete in Stash"))
    if new_tags:
        lines.append(f"{len(new_tags)} tag{'s' if len(new_tags) != 1 else ''} to create in Stash: "
                     + html.escape(", ".join(new_tags)))
    sets = sum(1 for p in plans if p.rating == "set")
    if sets:
        lines.append(f"{sets} rating{'s' if sets != 1 else ''} to send (Stash has none)")
    if counts["conflict"]:
        lines.append(f"<b>{counts['conflict']}</b> conflict{'s' if counts['conflict'] != 1 else ''}: "
                     "changed in Stash since sent")
    if len(plans) > 1 or missing:
        lines.append(f"{len(working)} video{'s' if len(working) != 1 else ''} to change in Stash"
                     + (f"; {len(missing)} not in Stash, left out" if missing else ""))
    text = "<br>".join(lines) or "Nothing to send: Stash is up to date."
    details = []
    for plan in plans:
        if plan.scene is None:
            details.append((plan.path, [("not in Stash (neither its oshash nor its path)", False)]))
            continue
        if not plan.has_work():
            continue
        title = plan.scene.get("title") or plan.path or f"Scene {plan.scene['id']}"
        rows = [(f"{c.kind}: {c.text()}", c.kind == "delete") for c in plan.changes if c.kind not in push.QUIET]
        if plan.rating == "set":
            rows.append((f"rating: {plan.tagger_stars:g} / 5", False))
        elif plan.rating == "ask":
            rows.append((f"rating: {plan.tagger_stars:g} here, {plan.stash_stars:g} in Stash", False))
        details.append((title, rows))
    return text, details


def confirm(parent, plans, tags):
    """Asks before sending. Returns {"overwrite": bool, "replace_rating": bool}, or None
    when cancelled."""
    text, details = summary(plans, tags)
    conflicts = sum(p.count("conflict") for p in plans)
    asks = [p for p in plans if p.rating == "ask"]
    return ask(parent, "Send to Stash", text, details, "Send",
               conflicts and ("The conflicts (markers changed or deleted in Stash since sent):",
                              "Leave them as they are in Stash, for now",
                              "Overwrite Stash's changes with the tagger's"),
               asks and ((f"Replace Stash's rating with the tagger's ({asks[0].tagger_stars:g} instead of "
                          f"{asks[0].stash_stars:g})") if len(asks) == 1 else
                         f"Replace Stash's rating with the tagger's in {len(asks)} videos where they differ"))  # fmt: skip


class Sender:
    """Runs a send, from asking Stash what is there to the result. stash_panel gives the
    connection, the background thread and the state; report(text) shows progress and
    the result; done() is called at the end, whatever happened."""

    def __init__(self, stash_panel, store, report, done=lambda: None):
        self.panel = stash_panel
        self.store = store
        self.report = report
        self.done = done

    def progress(self, verb):
        def tell(done, total):
            self.panel.bridge.done.emit(lambda _: self.report(f"{verb}… {done} / {total}"), None)

        return tell

    def send_video(self, path):
        """The tagger's markers and rating of this video."""
        entry = self.copy_entry(path)
        ids = {m.get("id") for e in self.store.videos.values() for m in e.get("markers", [])}
        self.start(lambda client, path_map, sent, doomed: [self.plan_one(client, path_map, path, entry, sent, ids,
                                                                         doomed)])

    def send_all(self):
        videos = {path: self.copy_entry(path) for path in list(self.store.videos)}
        self.start(lambda client, path_map, sent, doomed: push.plan_all(
            client, path_map, videos, sent, self.progress("Asking Stash"), doomed))

    def copy_entry(self, path):
        """A copy, read in the window's thread: the tagger may change it meanwhile."""
        entry = self.store.videos.get(path) or {}
        return {"oshash": entry.get("oshash"), "rating": entry.get("rating", 0),
                "markers": [dict(m, tags=list(m["tags"])) for m in entry.get("markers", [])]}  # fmt: skip

    @staticmethod
    def plan_one(client, path_map, path, entry, sent, tagger_ids, doomed):
        scene = push.find_scene(client, path_map, path, entry.get("oshash"))
        return push.plan_video(path, entry["markers"], entry["rating"], scene, sent, tagger_ids, doomed)

    def start(self, make_plans):
        client, path_map, problem = self.panel.connection()
        if client is None:
            self.report(problem)
            self.done()
            return
        state, url = self.panel.sync_state, client.base()
        sent, doomed = state.markers(url), state.doomed(url)
        self.report("Asking Stash…")
        self.panel.run(lambda: (make_plans(client, path_map, sent, doomed), TagMap(client)),
                       lambda result: self.planned(client, state, url, result))

    def planned(self, client, state, url, result):
        if isinstance(result, Exception):
            self.report(str(result))
            self.done()
            return
        plans, tags = result
        if not any(p.has_work() for p in plans if p.scene is not None):
            # Only remembering what Stash already has, if anything: no need to ask.
            missing = sum(1 for p in plans if p.scene is None)
            note = "Stash is up to date" + (f"; {missing} video{'s' if missing != 1 else ''} not in Stash" if missing else "")
            self.panel.run(lambda: push.apply(client, tags, state, url, plans), lambda _: self.finished(note + "."))
            return
        choice = confirm(self.panel.window(), plans, tags)
        if choice is None:
            self.report("Nothing sent.")
            self.done()
            return
        self.report("Sending…")
        self.panel.run(
            lambda: push.apply(client, tags, state, url, plans, progress=self.progress("Sending"), **choice),
            self.finished,
        )

    def finished(self, result):
        self.report(result if isinstance(result, str) else str(result) if isinstance(result, Exception)
                    else result.text())
        self.done()


# Loading from Stash


def load_summary(plans, away=0):
    """(the summary as rich text, the details, as summary() gives them) of what loading does."""
    counts = {kind: sum(p.count(kind) for p in plans) for kind in ("import", "update", "remove", "conflict")}
    working = [p for p in plans if p.has_work()]
    lines = []
    if counts["import"]:
        lines.append(f"<b>{counts['import']}</b> marker{'s' if counts['import'] != 1 else ''} to load "
                     "(only in Stash)")
    if counts["update"]:
        lines.append(f"<b>{counts['update']}</b> to update in the tagger (changed in Stash)")
    if counts["remove"]:
        lines.append(red(f"<b>{counts['remove']}</b> to remove from the tagger (deleted in Stash)"))
    sets = sum(1 for p in plans if p.rating == "set")
    if sets:
        lines.append(f"{sets} rating{'s' if sets != 1 else ''} to load (the tagger has none)")
    if counts["conflict"]:
        lines.append(f"<b>{counts['conflict']}</b> conflict{'s' if counts['conflict'] != 1 else ''}: "
                     "changed in the tagger too")
    if len(plans) > 1 or away:
        lines.append(f"{len(working)} video{'s' if len(working) != 1 else ''} to change in the tagger"
                     + (f"; {away} scene{'s' if away != 1 else ''} not on this computer, left out" if away else ""))
    details = []
    for plan in working:
        rows = [(f"{c.kind}: {c.text()}", c.kind == "remove") for c in plan.changes if c.kind not in push.QUIET]
        if plan.rating == "set":
            rows.append((f"rating: {plan.stash_stars:g} / 5", False))
        elif plan.rating == "ask":
            rows.append((f"rating: {plan.stash_stars:g} in Stash, {plan.tagger_stars:g} here", False))
        details.append((plan.path, rows))
    return "<br>".join(lines) or "Nothing to load: the tagger is up to date.", details


def confirm_load(parent, plans, away=0):
    """Asks before loading. Returns {"overwrite": bool, "replace_rating": bool}, or None."""
    text, details = load_summary(plans, away)
    conflicts = sum(p.count("conflict") for p in plans)
    asks = [p for p in plans if p.rating == "ask"]
    return ask(parent, "Load from Stash", text, details, "Load",
               conflicts and ("The conflicts (markers changed in the tagger too):",
                              "Keep the tagger's version, for now", "Take Stash's version"),
               asks and ((f"Replace the tagger's rating with Stash's ({asks[0].stash_stars:g} instead of "
                          f"{asks[0].tagger_stars:g})") if len(asks) == 1 else
                         f"Replace the tagger's rating with Stash's in {len(asks)} videos where they differ"))  # fmt: skip


DELETION = QColor(255, 0, 0)  # deletions are shown on a light red background, as in the info panel
DELETION_MIX = 0.18


def deletion_color(base):
    """Light red over base (rich text has no transparency): the info panel's red rows."""
    mix = DELETION_MIX
    return QColor.fromRgbF(*((1 - mix) * b + mix * r for b, r in
                             zip(base.getRgbF()[:3], DELETION.getRgbF()[:3], strict=True)))  # fmt: skip


def red(html_text):
    """A summary line about deletions, marked for ask() to colour."""
    return f'<span class="deletion">{html_text}</span>'


def details_html(details, base):
    background = deletion_color(base).name()
    parts = []
    for title, rows in details:
        cells = "".join(
            f'<tr><td style="padding: 1px 6px 1px 18px"{f" bgcolor={background}" if deleting else ""}>'
            f"{html.escape(text)}</td></tr>"
            for text, deleting in rows
        )
        parts.append(f"<p><b>{html.escape(title)}</b></p><table width=100% cellspacing=0>{cells}</table>")
    return "".join(parts)


def ask(parent, title, text, details, verb, conflicts, rating):
    """The confirmation: the summary, the details, a choice for the conflicts (title,
    keep, overwrite) and a box for the ratings, when there are some."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    background = deletion_color(dialog.palette().color(QPalette.Window)).name()
    label = QLabel(text.replace('<span class="deletion">', f'<span style="background-color: {background}">'))
    label.setWordWrap(True)
    layout.addWidget(label)
    if details:
        shown = QTextEdit()
        shown.setReadOnly(True)
        shown.setHtml(details_html(details, shown.palette().color(QPalette.Base)))
        shown.setMinimumSize(480, 200)
        layout.addWidget(shown)
    group = QButtonGroup(dialog)
    overwrite = QRadioButton()
    if conflicts:
        heading, keep_text, overwrite_text = conflicts
        layout.addWidget(QLabel(heading))
        keep = QRadioButton(keep_text)
        keep.setChecked(True)
        overwrite.setText(overwrite_text)
        for button in (keep, overwrite):
            group.addButton(button)
            layout.addWidget(button)
    replace = QCheckBox(rating or "")
    if rating:
        layout.addWidget(replace)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(verb)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.Accepted:
        return None
    return {"overwrite": bool(conflicts) and overwrite.isChecked(), "replace_rating": bool(rating) and replace.isChecked()}


class Loader(Sender):
    """Runs a load from Stash: asks Stash in the background, confirms, then changes the
    tagger's store in the window's thread."""

    def load_video(self, path):
        entry = self.copy_entry(path)
        ids = {m.get("id") for e in self.store.videos.values() for m in e.get("markers", [])}

        def plans(client, path_map, sent, doomed):
            scene = push.find_scene(client, path_map, path, entry.get("oshash"))
            return [pull.plan_load(path, entry["markers"], entry["rating"], scene, sent, ids, doomed)], 0

        self.begin(plans)

    def load_all(self):
        videos = {path: self.copy_entry(path) for path in list(self.store.videos)}
        self.begin(lambda client, path_map, sent, doomed: pull.plan_load_all(
            client, path_map, videos, sent, os.path.isfile, self.progress("Asking Stash"), doomed))

    def begin(self, make_plans):
        client, path_map, problem = self.panel.connection()
        if client is None:
            self.report(problem)
            self.done()
            return
        state, url = self.panel.sync_state, client.base()
        sent, doomed = state.markers(url), state.doomed(url)
        self.report("Asking Stash…")
        self.panel.run(lambda: make_plans(client, path_map, sent, doomed), lambda result: self.loaded(state, url, result))

    def loaded(self, state, url, result):
        if isinstance(result, Exception):
            self.report(str(result))
            self.done()
            return
        plans, away = result
        plans = [p for p in plans if p.scene is not None]
        if not any(p.has_work() for p in plans):
            pull.apply_load(self.store, state, url, plans)  # only remembering, if anything
            self.report("The tagger is up to date with Stash" + (f"; {away} scenes not on this computer." if away else "."))
            self.done()
            return
        choice = confirm_load(self.panel.window(), plans, away)
        if choice is None:
            self.report("Nothing loaded.")
        else:
            self.report(pull.apply_load(self.store, state, url, plans, **choice).text())
        self.done()
