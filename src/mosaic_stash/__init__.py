"""mosaic-stash: sends mosaic's markers to a Stash instance, and loads Stash's markers
into mosaic when a file is opened.

It builds on the tagger (context.service("markers")); the tagger knows nothing of it.
StashPlugin (setup, shutdown) is not written yet.
"""

__version__ = "0.1.0"
