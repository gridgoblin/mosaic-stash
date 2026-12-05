"""mosaic-stash's own state, in its own file (stash.json, next to the tagger's
markers.json): for each Stash instance, each tagger marker id sent with its Stash
marker id, its scene, and what was sent. Comparing what was sent with each side tells
which side changed since, and the conflicts. The tagger knows nothing of it."""

import json
import os
import sys
import threading


def state_path():
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(data, "mosaic", "stash.json")


class SyncState:
    """{"stashes": {url: {"markers": {tagger id: {"stash_id", "scene_id", "sent"}},
                          "delete": {stash id: scene id}}}},
    where sent is {"seconds", "end_seconds", "tags"}, and delete lists Stash markers to
    delete at the next send (chosen in the info panel). Safe to use from several threads."""

    def __init__(self, path=None):
        self.path = path or state_path()
        self.lock = threading.Lock()
        self.data = {"stashes": {}}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
            self.data.setdefault("stashes", {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            print(f"mosaic-stash: {self.path}: can't be read ({error}), moved to {self.path}.broken",
                  file=sys.stderr)
            os.replace(self.path, self.path + ".broken")

    def markers(self, url):
        """A copy of what was sent to this Stash: {tagger id: entry}."""
        with self.lock:
            found = self.data["stashes"].get(url, {}).get("markers", {})
            return json.loads(json.dumps(found))

    def set(self, url, tagger_id, entry):
        """entry None forgets the marker."""
        with self.lock:
            markers = self.data["stashes"].setdefault(url, {}).setdefault("markers", {})
            if entry is None:
                markers.pop(tagger_id, None)
            else:
                markers[tagger_id] = entry

    def doomed(self, url):
        """{stash marker id: scene id} of the markers to delete at the next send."""
        with self.lock:
            return dict(self.data["stashes"].get(url, {}).get("delete", {}))

    def doom(self, url, stash_id, scene_id):
        with self.lock:
            self.data["stashes"].setdefault(url, {}).setdefault("delete", {})[stash_id] = scene_id

    def spare(self, url, stash_id):
        with self.lock:
            self.data["stashes"].get(url, {}).get("delete", {}).pop(stash_id, None)

    def keep(self, url, tagger_id):
        """A marker deleted in the tagger stays in Stash: the tagger stops following it."""
        with self.lock:
            entry = self.data["stashes"].get(url, {}).get("markers", {}).get(tagger_id)
            if entry is not None:
                entry["dismissed"] = True

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            temporary = self.path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(temporary, self.path)
