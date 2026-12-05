"""Send to Stash: what the tagger's markers and rating need in a scene (a Plan), then
doing it: creating, updating and deleting scene markers, and setting the rating.

Only markers that mosaic sent are ever updated or deleted: Stash's own markers are left
alone, unless deleted on purpose: a marker loaded from Stash (origin "stash") and then
deleted in the tagger, or one chosen in the info panel ("delete" in the state). Keeping
it instead stops following it ("dismissed"). A marker changed (or deleted) in Stash since
it was sent is a conflict, and is left as it is unless the user chooses to overwrite
Stash's changes."""

from dataclasses import dataclass, field

from mosaic.plugins import clock_precise

from . import queries
from .client import StashError
from .scenes import find_scene, scene_by_id
from .stars import to_rating100, to_stars


def tagger_values(marker):
    end = marker.get("end")
    return {
        "seconds": round(float(marker["start"]), 2),
        "end_seconds": None if end is None else round(float(end), 2),
        "tags": list(marker["tags"]),
    }


def stash_values(stash_marker):
    primary = (stash_marker.get("primary_tag") or {}).get("name") or ""
    others = [t["name"] for t in stash_marker.get("tags") or [] if t["name"].casefold() != primary.casefold()]
    end = stash_marker.get("end_seconds")
    return {
        "seconds": round(float(stash_marker.get("seconds") or 0), 2),
        "end_seconds": None if end is None else round(float(end), 2),
        "tags": [primary, *others] if primary else others,
    }


def same(a, b):
    """The same times and tags (tags ignoring case; the first one is the main one)."""
    if a is None or b is None:
        return a is b
    return (
        a["seconds"] == b["seconds"]
        and a["end_seconds"] == b["end_seconds"]
        and [t.casefold() for t in a["tags"]] == [t.casefold() for t in b["tags"]]
    )


def describe_values(values):
    times = clock_precise(values["seconds"])
    if values["end_seconds"] is not None:
        times += f"–{clock_precise(values['end_seconds'])}"
    return f"{times} {', '.join(values['tags'])}"


QUIET = ("settle", "forget", "spare")  # only remembered: nothing changes in Stash or the tagger


@dataclass
class Change:
    kind: str  # create, update, delete, conflict; settle, forget, spare (only remembered)
    tagger_id: str
    stash_id: str = None
    values: dict = None  # the tagger's, for create and update (and conflicts it would overwrite)
    note: str = ""  # for conflicts: what happened in Stash
    overwrite: str = ""  # for conflicts: create, update or delete, when overwriting Stash's change

    def text(self):
        what = describe_values(self.values) if self.values else "a marker deleted in the tagger"
        return f"{what} ({self.note})" if self.note else what


@dataclass
class Plan:
    """What sending one video needs."""

    path: str
    scene: dict  # None when the video isn't in Stash
    changes: list = field(default_factory=list)
    up_to_date: int = 0
    rating: str = ""  # "set" (Stash has none) or "ask" (Stash has another)
    tagger_stars: float = 0
    stash_stars: float = 0

    def count(self, kind):
        return sum(1 for c in self.changes if c.kind == kind)

    def tags_needed(self, overwrite=False):
        kinds = {"create", "update"}
        return [t for c in self.changes
                if c.kind in kinds or (overwrite and c.kind == "conflict" and c.overwrite in kinds)
                for t in c.values["tags"]]  # fmt: skip

    def has_work(self):
        return bool(self.rating) or any(c.kind not in QUIET for c in self.changes)

    def status(self):
        """One line on how the tagger's markers stand in Stash."""
        if self.scene is None:
            return "Not in Stash."
        parts = []
        for kind, words in (("create", "to send"), ("update", "changed, to send again"),
                            ("delete", "to delete in Stash"), ("conflict", "changed in Stash")):  # fmt: skip
            if self.count(kind):
                parts.append(f"{self.count(kind)} {words}")
        if self.rating == "set":
            parts.append("the rating to send")
        elif self.rating == "ask":
            parts.append(f"the rating differs ({self.tagger_stars:g} here, {self.stash_stars:g} in Stash)")
        sent = self.up_to_date + self.count("settle")
        if not parts:
            return f"Tagger markers in Stash: {sent}, up to date." if sent else "No tagger markers to send."
        return (f"{sent} up to date; " if sent else "") + "; ".join(parts) + "."


def plan_video(path, markers, stars, scene, sent, tagger_ids=None, doomed=None):
    """What sending this video's tagger markers (and rating, in stars) to its scene needs.
    sent: the state's {tagger id: entry} for this Stash. tagger_ids: every marker id the
    tagger has, in any video; a marker sent to this scene is deleted only once the
    tagger has it nowhere (two files of one scene each keep their markers). doomed: the
    state's {stash id: scene id} of Stash markers chosen for deletion."""
    plan = Plan(path, scene, tagger_stars=stars or 0)
    if scene is None:
        return plan
    in_stash = {m.get("id"): m for m in scene.get("scene_markers") or []}
    here = set()
    for marker in markers:
        if not marker.get("tags") or not marker.get("id"):
            continue
        here.add(marker["id"])
        mine = tagger_values(marker)
        entry = sent.get(marker["id"])
        if entry is None or entry["scene_id"] != scene["id"]:
            plan.changes.append(Change("create", marker["id"], values=mine))
            continue
        theirs = in_stash.get(entry["stash_id"])
        if theirs is None:
            plan.changes.append(Change("conflict", marker["id"], values=mine, note="deleted in Stash",
                                       overwrite="create"))  # fmt: skip
        elif same(stash_values(theirs), mine):
            if same(entry["sent"], mine):
                plan.up_to_date += 1
            else:
                plan.changes.append(Change("settle", marker["id"], entry["stash_id"], mine))
        elif not same(stash_values(theirs), entry["sent"]):
            plan.changes.append(Change("conflict", marker["id"], entry["stash_id"], mine,
                                       note="changed in Stash", overwrite="update"))  # fmt: skip
        else:
            plan.changes.append(Change("update", marker["id"], entry["stash_id"], mine))
    for tagger_id, entry in sent.items():
        if entry["scene_id"] != scene["id"] or tagger_id in here or tagger_id in (tagger_ids or ()):
            continue
        if entry.get("dismissed"):
            continue
        theirs = in_stash.get(entry["stash_id"])
        if theirs is None:
            plan.changes.append(Change("forget", tagger_id))
        elif same(stash_values(theirs), entry["sent"]):
            plan.changes.append(Change("delete", tagger_id, entry["stash_id"], entry["sent"]))
        else:
            plan.changes.append(Change("conflict", tagger_id, entry["stash_id"], None,
                                       note="changed in Stash, deleted in the tagger", overwrite="delete"))  # fmt: skip
    linked = {e["stash_id"] for e in sent.values()}
    for stash_id, scene_id in (doomed or {}).items():
        if scene_id != scene["id"] or stash_id in linked:
            continue
        theirs = in_stash.get(stash_id)
        if theirs is None:
            plan.changes.append(Change("spare", None, stash_id))  # gone already
        else:
            plan.changes.append(Change("delete", None, stash_id, stash_values(theirs), note="deleted in the info panel"))
    plan.stash_stars = to_stars(scene.get("rating100"))
    if plan.tagger_stars and not plan.stash_stars:
        plan.rating = "set"
    elif plan.tagger_stars and plan.tagger_stars != plan.stash_stars:
        plan.rating = "ask"
    return plan


def plan_all(client, path_map, store_videos, sent, progress=None, doomed=None):
    """Plans for every video with markers or a rating in the tagger, and for the scenes
    that only have markers sent before (deleted from the tagger since). store_videos:
    a copy of the tagger's {path: entry}. progress(done, total) while asking Stash."""
    videos = [(p, e) for p, e in store_videos.items() if e.get("markers") or e.get("rating")]
    tagger_ids = {m.get("id") for _path, entry in videos for m in entry.get("markers", [])}
    orphan_scenes = sorted({e["scene_id"] for tid, e in sent.items() if tid not in tagger_ids and not e.get("dismissed")}
                           | set((doomed or {}).values()))
    total = len(videos) + len(orphan_scenes)
    plans, seen = [], set()
    for done, (path, entry) in enumerate(videos):
        if progress:
            progress(done, total)
        scene = find_scene(client, path_map, path, entry.get("oshash"))
        plans.append(plan_video(path, entry.get("markers", []), entry.get("rating", 0), scene, sent, tagger_ids,
                                doomed))
        if scene is not None:
            seen.add(scene["id"])
    for done, scene_id in enumerate(orphan_scenes, len(videos)):
        if progress:
            progress(done, total)
        if scene_id in seen:
            continue
        scene = scene_by_id(client, scene_id)
        if scene is not None:
            plans.append(plan_video("", [], 0, scene, sent, tagger_ids, doomed))
        else:  # the scene itself is gone: nothing left to delete
            gone = [Change("forget", tid) for tid, e in sent.items() if e["scene_id"] == scene_id]
            gone += [Change("spare", None, sid) for sid, sc in (doomed or {}).items() if sc == scene_id]
            plans.append(Plan("", {"id": scene_id}, changes=gone))
    if progress:
        progress(total, total)
    return plans


def sent_origin(state, url, tagger_id):
    """{"origin": "stash"} for a marker loaded from Stash (kept when it is sent again), else {}."""
    entry = state.markers(url).get(tagger_id) or {}
    return {"origin": entry["origin"]} if entry.get("origin") else {}


@dataclass
class Result:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    tags_created: list = field(default_factory=list)
    ratings: int = 0
    errors: list = field(default_factory=list)

    def text(self):
        counts = ((self.created, "created"), (self.updated, "updated"), (self.deleted, "deleted"))
        parts = [f"{n} {word}" for n, word in counts if n]
        text = ("Markers " + ", ".join(parts)) if parts else "No marker changed"
        if self.tags_created:
            text += f"; tags created in Stash: {', '.join(self.tags_created)}"
        if self.ratings:
            text += f"; {self.ratings} rating{'s' if self.ratings != 1 else ''} set"
        text += "."
        if self.errors:
            text += f" {len(self.errors)} failed: " + "; ".join(self.errors[:3]) + ("; …" if len(self.errors) > 3 else "")
        return text


def apply(client, tags, state, url, plans, overwrite=False, replace_rating=False, progress=None):
    """Does what the plans say, saving the state after each video. tags: a TagMap.
    Errors don't stop the rest: they are collected in the result."""
    result = Result()
    for done, plan in enumerate(plans):
        if progress:
            progress(done, len(plans))
        scene_id = plan.scene["id"] if plan.scene else None
        for change in plan.changes:
            kind = change.overwrite if change.kind == "conflict" and overwrite else change.kind
            try:
                if kind in ("create", "update"):
                    missing = tags.missing(change.values["tags"])
                    ids = [tags.id(t) for t in change.values["tags"]]
                    result.tags_created += [t for t in missing if t not in result.tags_created]
                    variables = {"seconds": change.values["seconds"], "end_seconds": change.values["end_seconds"],
                                 "primary_tag_id": ids[0], "tag_ids": ids[1:]}  # fmt: skip
                    if kind == "create":
                        made = client.query(queries.CREATE_MARKER, {"scene_id": scene_id, **variables})
                        stash_id = made["sceneMarkerCreate"]["id"]
                        result.created += 1
                    else:
                        client.query(queries.UPDATE_MARKER, {"id": change.stash_id, **variables})
                        stash_id = change.stash_id
                        result.updated += 1
                    origin = sent_origin(state, url, change.tagger_id)
                    state.set(url, change.tagger_id, {"stash_id": stash_id, "scene_id": scene_id,
                                                      "sent": change.values, **origin})  # fmt: skip
                elif kind == "delete":
                    client.query(queries.DELETE_MARKER, {"id": change.stash_id})
                    if change.tagger_id is None:
                        state.spare(url, change.stash_id)
                    else:
                        state.set(url, change.tagger_id, None)
                    result.deleted += 1
                elif kind == "spare":
                    state.spare(url, change.stash_id)
                elif kind == "settle":
                    origin = sent_origin(state, url, change.tagger_id)
                    state.set(url, change.tagger_id, {"stash_id": change.stash_id, "scene_id": scene_id,
                                                      "sent": change.values, **origin})  # fmt: skip
                elif kind == "forget":
                    state.set(url, change.tagger_id, None)
            except StashError as error:
                result.errors.append(f"{change.text()}: {error}")
        if plan.rating == "set" or (plan.rating == "ask" and replace_rating):
            try:
                client.query(queries.SET_RATING, {"id": scene_id, "rating100": to_rating100(plan.tagger_stars)})
                result.ratings += 1
            except StashError as error:
                result.errors.append(f"the rating: {error}")
        state.save()
    if progress:
        progress(len(plans), len(plans))
    return result
