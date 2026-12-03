"""Stash's paths to this computer's: Stash often sees the videos under another folder
(in a container, on a server) than this computer does.

STASH_PATH_MAP lists the folders that differ, as `stash folder=this computer's folder`,
several separated by `;`:

    STASH_PATH_MAP=/data/videos=/mnt/nas/videos;/data/more=/srv/more

A path under a Stash folder gets this computer's folder instead (the longest match wins);
a path under none of them is used as it is.
"""

import posixpath

ENV = "STASH_PATH_MAP"


class PathMap:
    def __init__(self, pairs=()):
        # Longest Stash folder first, so /data/videos/old wins over /data/videos.
        self.pairs = sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)

    @classmethod
    def parse(cls, text):
        """From STASH_PATH_MAP's value. Raises ValueError, saying which entry is wrong."""
        pairs = []
        for entry in (text or "").split(";"):
            entry = entry.strip()
            if not entry:
                continue
            stash, equals, local = entry.partition("=")
            stash, local = stash.strip(), local.strip()
            if not equals or not stash or not local:
                raise ValueError(f"{ENV}: \"{entry}\" isn't stash folder=this computer's folder")
            pairs.append((_folder(stash), _folder(local)))
        return cls(pairs)

    def local(self, stash_path):
        """This computer's path for a path Stash gave."""
        for stash, local in self.pairs:
            windows = "\\" in stash
            path = stash_path.replace("\\", "/") if windows else stash_path
            prefix = stash.replace("\\", "/") if windows else stash
            if path == prefix or path.startswith(prefix + "/"):
                rest = path[len(prefix):].lstrip("/")
                return posixpath.join(local, rest) if rest else local
        return stash_path


def _folder(path):
    """Without its trailing separators (but "/" stays "/")."""
    stripped = path.rstrip("/\\")
    return stripped or path[:1]
