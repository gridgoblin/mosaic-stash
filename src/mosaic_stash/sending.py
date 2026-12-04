"""Sending the tagger's markers to Stash, from the window: the confirmation, which says
everything that will change, then the sending in the background. For the video playing
(the info panel's button) or for every video (the Stash panel's "Send all")."""

import html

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

from . import push
from .tags import TagMap


def summary(plans, tags):
    """(the summary as rich text, the details as plain text) of what sending these plans does."""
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
        lines.append(f"<b>{counts['delete']}</b> to delete (deleted in the tagger)")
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
            details.append(f"{plan.path}\n  not in Stash (neither its oshash nor its path)")
            continue
        if not plan.has_work():
            continue
        title = plan.scene.get("title") or plan.path or f"Scene {plan.scene['id']}"
        rows = [f"  {c.kind}: {c.text()}" for c in plan.changes if c.kind not in ("settle", "forget")]
        if plan.rating == "set":
            rows.append(f"  rating: {plan.tagger_stars:g} / 5")
        elif plan.rating == "ask":
            rows.append(f"  rating: {plan.tagger_stars:g} here, {plan.stash_stars:g} in Stash")
        details.append(title + "\n" + "\n".join(rows))
    return text, "\n\n".join(details)


def confirm(parent, plans, tags):
    """Asks before sending. Returns {"overwrite": bool, "replace_rating": bool}, or None
    when cancelled."""
    text, details = summary(plans, tags)
    conflicts = sum(p.count("conflict") for p in plans)
    asks = [p for p in plans if p.rating == "ask"]
    dialog = QDialog(parent)
    dialog.setWindowTitle("Send to Stash")
    layout = QVBoxLayout(dialog)
    label = QLabel(text)
    label.setWordWrap(True)
    layout.addWidget(label)
    if details:
        shown = QTextEdit()
        shown.setReadOnly(True)
        shown.setPlainText(details)
        shown.setMinimumSize(480, 200)
        layout.addWidget(shown)
    overwrite = QButtonGroup(dialog)
    replace = QRadioButton("Overwrite Stash's changes with the tagger's")
    if conflicts:
        layout.addWidget(QLabel("The conflicts (markers changed or deleted in Stash since sent):"))
        leave = QRadioButton("Leave them as they are in Stash, for now")
        leave.setChecked(True)
        for button in (leave, replace):
            overwrite.addButton(button)
            layout.addWidget(button)
    replace_rating = QCheckBox(
        (f"Replace Stash's rating with the tagger's ({asks[0].tagger_stars:g} instead of {asks[0].stash_stars:g})"
         if len(asks) == 1 else f"Replace Stash's rating with the tagger's in {len(asks)} videos where they differ")
    )
    if asks:
        layout.addWidget(replace_rating)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Send")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.Accepted:
        return None
    return {
        "overwrite": bool(conflicts) and replace.isChecked(),
        "replace_rating": bool(asks) and replace_rating.isChecked(),
    }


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
        self.start(lambda client, path_map, sent: [self.plan_one(client, path_map, path, entry, sent, ids)])

    def send_all(self):
        videos = {path: self.copy_entry(path) for path in list(self.store.videos)}
        self.start(lambda client, path_map, sent: push.plan_all(
            client, path_map, videos, sent, self.progress("Asking Stash")))

    def copy_entry(self, path):
        """A copy, read in the window's thread: the tagger may change it meanwhile."""
        entry = self.store.videos.get(path) or {}
        return {"oshash": entry.get("oshash"), "rating": entry.get("rating", 0),
                "markers": [dict(m, tags=list(m["tags"])) for m in entry.get("markers", [])]}  # fmt: skip

    @staticmethod
    def plan_one(client, path_map, path, entry, sent, tagger_ids):
        scene = push.find_scene(client, path_map, path, entry.get("oshash"))
        return push.plan_video(path, entry["markers"], entry["rating"], scene, sent, tagger_ids)

    def start(self, make_plans):
        client, path_map, problem = self.panel.connection()
        if client is None:
            self.report(problem)
            self.done()
            return
        state, url = self.panel.sync_state, client.base()
        sent = state.markers(url)
        self.report("Asking Stash…")
        self.panel.run(lambda: (make_plans(client, path_map, sent), TagMap(client)),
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
