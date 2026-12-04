"""mosaic-stash: finds Stash's scenes by performers, tags and words, and plays them in
mosaic; shows what Stash knows of the video playing (info.py); and sends the tagger's
markers and ratings to Stash (push.py, sync.py, sending.py). Loading Stash's markers
into the tagger (pull.py) isn't written yet.

It builds on the tagger (context.service("markers")) for the markers; the tagger knows
nothing of it.
"""

from .plugin import StashPlugin

__version__ = "0.1.0"
__all__ = ["StashPlugin"]
