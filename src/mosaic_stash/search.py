"""Finding scenes by performers, tags and words, and where their files are here."""

import os
from dataclasses import dataclass, field

from . import queries

LIMIT = 1000  # scenes listed for one search


@dataclass
class Scene:
    id: str
    title: str
    date: str
    path: str  # this computer's path to its first file ("" without a file)
    stash_path: str  # the same, as Stash knows it
    duration: float
    performers: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    here: bool = False  # the file exists on this computer

    @property
    def name(self):
        """The title, or the file's name for a scene without one."""
        return self.title or os.path.basename(self.stash_path) or f"Scene {self.id}"


def names(client, kind):
    """{name: id} of every performer ("performers") or tag ("tags")."""
    if kind == "performers":
        found = client.query(queries.PERFORMERS)["findPerformers"]["performers"]
    else:
        found = client.query(queries.TAGS)["findTags"]["tags"]
    return {item["name"]: item["id"] for item in found}


def scene_filter(performer_ids, tag_ids):
    """Scenes with all these performers and all these tags."""
    criteria = {}
    if performer_ids:
        criteria["performers"] = {"value": list(performer_ids), "modifier": "INCLUDES_ALL"}
    if tag_ids:
        criteria["tags"] = {"value": list(tag_ids), "modifier": "INCLUDES_ALL", "depth": 0}
    return criteria


def find_scenes(client, path_map, performer_ids=(), tag_ids=(), words=""):
    """(how many scenes match, the first LIMIT of them as Scenes), by title."""
    variables = {
        "scene_filter": scene_filter(performer_ids, tag_ids),
        "filter": {"q": words.strip(), "per_page": LIMIT, "sort": "title", "direction": "ASC"},
    }
    found = client.query(queries.SCENES, variables)["findScenes"]
    scenes = []
    for item in found["scenes"]:
        files = item.get("files") or []
        stash_path = files[0]["path"] if files else ""
        path = path_map.local(stash_path) if stash_path else ""
        scenes.append(Scene(
            id=item["id"],
            title=item.get("title") or "",
            date=item.get("date") or "",
            path=path,
            stash_path=stash_path,
            duration=float(files[0].get("duration") or 0) if files else 0.0,
            performers=[p["name"] for p in item.get("performers") or []],
            tags=[t["name"] for t in item.get("tags") or []],
            here=bool(path) and os.path.isfile(path),
        ))
    return found["count"], scenes
