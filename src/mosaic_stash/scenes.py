"""File to Stash scene: by oshash, then by path (through STASH_PATH_MAP)."""

from mosaic.plugins import oshash

from . import queries


def find_scene(client, path_map, path, fingerprint=None):
    """The Stash scene of this file (a dict, as SCENE_FIELDS asks), or None. fingerprint:
    the file's oshash when known already (else it is read from the file)."""
    if not fingerprint:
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


def scene_by_id(client, scene_id):
    return client.query(queries.SCENE_BY_ID, {"id": scene_id}).get("findScene")
