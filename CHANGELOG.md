# Changelog

## 0.1.0 (unreleased)

- The Stash info panel (View > Stash info, Shift+S, or the ⓘ button): what Stash knows of the video playing (cover, title, date, studio, rating, play count, O-count, performers and tags that search when clicked, description, file details, Stash's markers, Open in Stash). Found by oshash, then by path. Read-only.
- The Stash panel (View > Stash, or S): find scenes by performers, tags and words; play one, or add them to mosaic's playlist.
- `STASH_URL`, `STASH_API_KEY` (only for a Stash with a password) and `STASH_PATH_MAP` (Stash's folders to this computer's), set in mosaic's Configuration > Environment.
- No dependency on httpx: Stash is asked with Python's own urllib.
- MIT license.
- Repository created.
