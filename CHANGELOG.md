# Changelog

## 0.1.0 (unreleased)

- Sending the tagger's markers and ratings to Stash: **Send to Stash…** (info panel, the video playing) and **Send all to Stash…** (Stash panel, every video). A confirmation lists every change first. Creates, updates and deletes only the markers mosaic sent; creates the missing tags; sends the rating when Stash has none, and asks before replacing another; leaves markers changed in Stash alone unless told to overwrite them. What was sent is kept in `stash.json`.
- The info panel's stars change the scene's rating in Stash (by halves; right-click: no rating), saved at once.
- The Stash info panel (View > Stash info, Shift+S, or the ⓘ button): what Stash knows of the video playing (cover, title, date, studio, rating, play count, O-count, performers and tags that search when clicked, description, file details, Stash's markers, Open in Stash). Found by oshash, then by path.
- The Stash panel (View > Stash, or S): find scenes by performers, tags and words; play one, or add them to mosaic's playlist.
- `STASH_URL`, `STASH_API_KEY` (only for a Stash with a password) and `STASH_PATH_MAP` (Stash's folders to this computer's), set in mosaic's Configuration > Environment.
- No dependency on httpx: Stash is asked with Python's own urllib.
- MIT license.
- Repository created.
