"""Load from Stash: what a scene's markers and rating need in the tagger (a LoadPlan),
then doing it, through the tagger's store, in the window's thread.

- Stash markers the tagger doesn't follow are imported, and followed from then on
  (origin "stash"), so changes on either side can go to the other. A tagger marker with
  the same times and tags is linked instead of imported twice.
- A followed marker changed in Stash (and not in the tagger since) is updated in the
  tagger; deleted in Stash, it is removed from the tagger. When the tagger changed it
  too, it is a conflict, left as it is unless the user chooses Stash's version.
- Markers the tagger stopped following (deleted there after loading) are not imported
  again.
- Stash's rating is loaded when the tagger has none; when both differ, the user decides.
"""

from dataclasses import dataclass, field

from . import queries
from .push import QUIET, describe_values, same, stash_values, tagger_values
from .scenes import scene_by_id
from .stars import to_stars


@dataclass
class Load:
    kind: str  # import, link, update, remove, conflict, settle (only remember), forget
    stash_id: str
    tagger_id: str = None
    values: dict = None  # Stash's
    note: str = ""
    overwrite: str = ""  # for conflicts: update or remove, when taking Stash's version

    def text(self):
        what = describe_values(self.values) if self.values else "a marker deleted in Stash"
        return f"{what} ({self.note})" if self.note else what


@dataclass
class LoadPlan:
    path: str
    scene: dict
    changes: list = field(default_factory=list)
    rating: str = ""  # "set" (the tagger has none) or "ask" (it has another)
    tagger_stars: float = 0
    stash_stars: float = 0

    def count(self, kind):
        return sum(1 for c in self.changes if c.kind == kind)

    def has_work(self):
        return bool(self.rating) or any(c.kind not in QUIET for c in self.changes)

    def status(self):
        """One line on what Stash has that the tagger hasn't."""
        if self.scene is None:
            return ""
        parts = []
        for kind, words in (("import", "only in Stash"), ("update", "changed in Stash"),
                            ("remove", "deleted in Stash"), ("conflict", "changed on both sides")):  # fmt: skip
            if self.count(kind):
                parts.append(f"{self.count(kind)} {words}")
        if self.rating == "set":
            parts.append("Stash's rating to load")
        return ("From Stash: " + "; ".join(parts) + ".") if parts else ""


def plan_load(path, markers, stars, scene, sent, tagger_ids=(), doomed=None):
    """What loading this scene into the tagger's markers of path needs. sent: the state's
    {tagger id: entry} for this Stash; tagger_ids: every marker id the tagger has."""
    plan = LoadPlan(path, scene, tagger_stars=stars or 0)
    if scene is None:
        return plan
    links = {e["stash_id"]: (tid, e) for tid, e in sent.items() if e["scene_id"] == scene["id"]}
    mine = {m["id"]: m for m in markers if m.get("id")}
    linked = {tid for tid, _e in links.values()}
    in_stash = set()
    for stash_marker in scene.get("scene_markers") or []:
        theirs = stash_values(stash_marker)
        if not theirs["tags"]:
            continue
        in_stash.add(stash_marker["id"])
        link = links.get(stash_marker["id"])
        if link is None and stash_marker["id"] in (doomed or {}):
            continue  # to be deleted in Stash: not loaded
        if link is None:
            twin = next((m for m in markers if m.get("id") and m["id"] not in linked
                         and same(tagger_values(m), theirs)), None)  # fmt: skip
            if twin is not None:
                linked.add(twin["id"])
                plan.changes.append(Load("link", stash_marker["id"], twin["id"], theirs))
            else:
                plan.changes.append(Load("import", stash_marker["id"], values=theirs))
            continue
        tagger_id, entry = link
        marker = mine.get(tagger_id)
        if entry.get("dismissed") or marker is None:
            continue  # stopped following, or deleted in the tagger (or in another file): sending's business
        ours = tagger_values(marker)
        if same(theirs, ours):
            if not same(entry["sent"], theirs):
                plan.changes.append(Load("settle", stash_marker["id"], tagger_id, theirs))
        elif same(theirs, entry["sent"]):
            continue  # only the tagger changed: for sending
        elif same(ours, entry["sent"]):
            plan.changes.append(Load("update", stash_marker["id"], tagger_id, theirs))
        else:
            plan.changes.append(Load("conflict", stash_marker["id"], tagger_id, theirs,
                                     note="changed on both sides", overwrite="update"))  # fmt: skip
    for stash_id, (tagger_id, entry) in links.items():
        if stash_id in in_stash or entry.get("dismissed"):
            continue
        marker = mine.get(tagger_id)
        if marker is None:
            if tagger_id not in tagger_ids:
                plan.changes.append(Load("forget", stash_id, tagger_id))
        elif same(tagger_values(marker), entry["sent"]):
            plan.changes.append(Load("remove", stash_id, tagger_id, tagger_values(marker), note="deleted in Stash"))
        else:
            plan.changes.append(Load("conflict", stash_id, tagger_id, tagger_values(marker),
                                     note="deleted in Stash, changed in the tagger", overwrite="remove"))  # fmt: skip
    plan.stash_stars = to_stars(scene.get("rating100"))
    if plan.stash_stars and not plan.tagger_stars:
        plan.rating = "set"
    elif plan.stash_stars and plan.stash_stars != plan.tagger_stars:
        plan.rating = "ask"
    return plan


def plan_load_all(client, path_map, store_videos, sent, here, progress=None, doomed=None):
    """Plans for every Stash scene with markers whose file is on this computer, and for
    the scenes of markers followed before (whose markers may all be gone since).
    store_videos: a copy of the tagger's {path: entry}; here(path): the file exists."""
    found = client.query(queries.SCENES_WITH_MARKERS)["findScenes"]["scenes"]
    scenes = {s["id"]: s for s in found}
    followed = sorted({e["scene_id"] for e in sent.values() if not e.get("dismissed")} - set(scenes))
    tagger_ids = {m.get("id") for e in store_videos.values() for m in e.get("markers", [])}
    total = len(followed)
    for done, scene_id in enumerate(followed):
        if progress:
            progress(done, total)
        scene = scene_by_id(client, scene_id)
        if scene is not None:
            scenes[scene_id] = scene
    plans, away = [], 0
    for scene in scenes.values():
        files = scene.get("files") or []
        if not files:
            continue
        path = path_map.local(files[0]["path"])
        if not here(path):
            away += 1
            continue
        entry = store_videos.get(path, {})
        plans.append(plan_load(path, entry.get("markers", []), entry.get("rating", 0), scene, sent, tagger_ids,
                               doomed))
    if progress:
        progress(total, total)
    return plans, away


@dataclass
class LoadResult:
    imported: int = 0
    updated: int = 0
    removed: int = 0
    ratings: int = 0

    def text(self):
        counts = ((self.imported, "loaded"), (self.updated, "updated"), (self.removed, "removed"))
        parts = [f"{n} {word}" for n, word in counts if n]
        text = ("Markers " + ", ".join(parts)) if parts else "No marker changed"
        if self.ratings:
            text += f"; {self.ratings} rating{'s' if self.ratings != 1 else ''} loaded"
        return text + "."


def apply_load(store, state, url, plans, overwrite=False, replace_rating=False):
    """Does what the plans say, in the tagger's store (in the window's thread), and
    remembers the markers followed. Saves the state once at the end."""
    result = LoadResult()
    with store.batch():  # saved once, however many markers
        apply_plans(store, state, url, plans, overwrite, replace_rating, result)
    state.save()
    return result


def stash_oshash(scene):
    """The oshash Stash computed for the scene's first file, or None."""
    files = scene.get("files") or []
    prints = files[0].get("fingerprints") or [] if files else []
    return next((f["value"] for f in prints if f.get("type") == "oshash"), None)


def apply_plans(store, state, url, plans, overwrite, replace_rating, result):
    for plan in plans:
        scene_id = plan.scene["id"]
        fingerprint = stash_oshash(plan.scene)
        if fingerprint and plan.path not in store.videos and (plan.rating or plan.count("import")):
            store.entry(plan.path, fingerprint)  # Stash's oshash: the file isn't read again
        for change in plan.changes:
            kind = change.overwrite if change.kind == "conflict" and overwrite else change.kind
            marker = None if change.values is None else {
                "start": round(change.values["seconds"], 3),
                "end": None if change.values["end_seconds"] is None else round(change.values["end_seconds"], 3),
                "tags": list(change.values["tags"]),
            }
            follow = {"stash_id": change.stash_id, "scene_id": scene_id, "sent": change.values}
            if kind == "import":
                added = store.add(plan.path, marker)
                state.set(url, added["id"], {**follow, "origin": "stash"})
                result.imported += 1
            elif kind == "link":  # made in Stash too: never deleted there
                state.set(url, change.tagger_id, {**follow, "origin": "stash"})
            elif kind in ("update", "settle"):
                index = store.index(plan.path, change.tagger_id)
                if index is None:
                    continue
                if kind == "update":
                    store.update(plan.path, index, marker)
                    result.updated += 1
                origin = state.markers(url).get(change.tagger_id, {}).get("origin")
                state.set(url, change.tagger_id, {**follow, **({"origin": origin} if origin else {})})
            elif kind == "remove":
                index = store.index(plan.path, change.tagger_id)
                if index is not None:
                    store.remove(plan.path, [index])
                    result.removed += 1
                state.set(url, change.tagger_id, None)
            elif kind == "forget":
                state.set(url, change.tagger_id, None)
        if plan.rating == "set" or (plan.rating == "ask" and replace_rating):
            store.set_rating(plan.path, plan.stash_stars)
            result.ratings += 1
