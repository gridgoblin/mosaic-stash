"""mosaic's fixtures (hidden compositor, test window: see mosaic's src/mosaic/testing.py),
and a fake Stash."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest_plugins = ["mosaic.testing"]

PERFORMERS = [{"id": "1", "name": "Alice Example"}, {"id": "2", "name": "Bob Sample"},
              {"id": "3", "name": "Alicia Other"}]
TAGS = [{"id": "10", "name": "Outdoor"}, {"id": "11", "name": "Interview"}]


def scene(id, title, path, performers=(), tags=(), duration=120.0, oshash=None, **more):
    """A scene as Stash answers it (with every field the plugin asks for). oshash: the
    file's fingerprint, for findSceneByHash."""
    return {
        "id": id, "title": title, "date": "2024-01-01", "oshash": oshash,
        "files": [{"path": path, "duration": duration}] if path else [],
        "performers": [p for p in PERFORMERS if p["id"] in performers],
        "tags": [t for t in TAGS if t["id"] in tags],
        **more,
    }


class FakeStash:
    """Answers the panel's GraphQL queries from a few made-up scenes, and checks the
    API key when one is set."""

    def __init__(self):
        self.api_key = ""
        self.scenes = []
        self.requests = []
        self.files = {}  # URL path → bytes, for GET (such as a screenshot)
        self.read_only = False  # True: changes fail, as with a Stash that refuses them
        self.tags = [dict(t) for t in TAGS]
        self.next_id = 1000
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                if fake.api_key and self.headers.get("ApiKey") != fake.api_key:
                    self.send_response(401)
                    self.end_headers()
                    return
                try:
                    answer = json.dumps({"data": fake.answer(body["query"], body.get("variables") or {})})
                except PermissionError as error:
                    answer = json.dumps({"data": None, "errors": [{"message": str(error)}]})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(answer.encode())

            def do_GET(self):
                fake.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, None))
                data = fake.files.get(self.path)
                if (fake.api_key and self.headers.get("ApiKey") != fake.api_key) or data is None:
                    self.send_response(401 if data is not None else 404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, query, variables):
        if "findPerformers" in query:
            return {"findPerformers": {"performers": PERFORMERS}}
        if "findTags" in query:
            return {"findTags": {"tags": self.tags}}
        if "mutation" in query and self.read_only:
            raise PermissionError("read only")
        if "tagCreate" in query:
            tag = {"id": self.new_id(), "name": variables["name"]}
            self.tags.append(tag)
            return {"tagCreate": tag}
        if "sceneMarkerCreate" in query:
            marker = {"id": self.new_id()}
            self.set_marker(marker, variables)
            self.scene(variables["scene_id"]).setdefault("scene_markers", []).append(marker)
            return {"sceneMarkerCreate": {"id": marker["id"]}}
        if "sceneMarkerUpdate" in query:
            self.set_marker(self.marker(variables["id"]), variables)
            return {"sceneMarkerUpdate": {"id": variables["id"]}}
        if "sceneMarkerDestroy" in query:
            for item in self.scenes:
                item["scene_markers"] = [m for m in item.get("scene_markers", []) if m["id"] != variables["id"]]
            return {"sceneMarkerDestroy": True}
        if "findScene(" in query:
            return {"findScene": next((s for s in self.scenes if s["id"] == variables["id"]), None)}
        if "sceneUpdate" in query:
            item = next(s for s in self.scenes if s["id"] == variables["id"])
            item["rating100"] = variables.get("rating100")
            return {"sceneUpdate": {"id": item["id"], "rating100": item["rating100"]}}
        if "findSceneByHash" in query:
            match = [s for s in self.scenes if s.get("oshash") and s["oshash"] == variables.get("oshash")]
            return {"findSceneByHash": match[0] if match else None}
        if "SceneByPath" in query:
            match = [s for s in self.scenes if any(f["path"] == variables["path"] for f in s["files"])]
            return {"findScenes": {"scenes": match[:1]}}
        if "has_markers" in query:
            return {"findScenes": {"scenes": [s for s in self.scenes if s.get("scene_markers")]}}
        criteria = variables.get("scene_filter") or {}
        words = (variables.get("filter") or {}).get("q", "").lower()
        found = []
        for item in self.scenes:
            have_p = {p["id"] for p in item["performers"]}
            have_t = {t["id"] for t in item["tags"]}
            if not set(criteria.get("performers", {}).get("value", [])) <= have_p:
                continue
            if not set(criteria.get("tags", {}).get("value", [])) <= have_t:
                continue
            text = (item["title"] + " " + " ".join(f["path"] for f in item["files"])).lower()
            if words and words not in text:
                continue
            found.append(item)
        limit = (variables.get("filter") or {}).get("per_page", -1)
        return {"findScenes": {"count": len(found), "scenes": found if limit < 0 else found[:limit]}}

    def new_id(self):
        self.next_id += 1
        return str(self.next_id)

    def scene(self, scene_id):
        return next(s for s in self.scenes if s["id"] == scene_id)

    def marker(self, marker_id):
        return next(m for s in self.scenes for m in s.get("scene_markers", []) if m["id"] == marker_id)

    def tag_name(self, tag_id):
        return next(t["name"] for t in self.tags if t["id"] == tag_id)

    def set_marker(self, marker, variables):
        marker.update(title="", seconds=variables["seconds"], end_seconds=variables.get("end_seconds"),
                      primary_tag={"name": self.tag_name(variables["primary_tag_id"])},
                      tags=[{"name": self.tag_name(t)} for t in variables.get("tag_ids") or []])

    def close(self):
        self.server.shutdown()


@pytest.fixture
def stash():
    fake = FakeStash()
    yield fake
    fake.close()
