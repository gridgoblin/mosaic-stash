# mosaic-stash

A [mosaic](../mosaic) plugin for [Stash](https://stashapp.cc): find your Stash scenes by performers, tags and words, play them in mosaic, and see what Stash knows of the video playing.

Later it will also send mosaic's markers to Stash, and load Stash's markers into mosaic (through the tagger: `context.service("markers")`). That part isn't written yet.

## Install

In mosaic's virtualenv, after the tagger, which it needs and which isn't installed with mosaic:

```sh
cd ../mosaic
.venv/bin/pip install -e ../mosaic-tagger
.venv/bin/pip install -e ../mosaic-stash
```

Or use File > Configuration > Plugins > Install… in mosaic. The whole setup, and how to turn plugins off, is in mosaic's [RUNNING.md](../mosaic/RUNNING.md).

## Setup

In mosaic, open **File > Configuration… > Environment** and set:

| Name | Value |
| --- | --- |
| `STASH_URL` | Stash's address, such as `http://localhost:9999` |
| `STASH_API_KEY` | Only if your Stash asks for a password: the key from Stash's **Settings > Security > Authentication > API Key** (Generate) |
| `STASH_PATH_MAP` | Only if Stash sees your videos under another folder than this computer does (see below) |

The values are saved in mosaic's private `.env` file (`~/.config/mosaic/mosaic.env`, readable only by you), never in a repository. A variable set in the shell wins over the file, for one run.

**The API key.** A Stash without a username and password needs none. Once Stash has a password, every program that talks to it needs the API key, and the panel says so if it's missing or wrong.

**Other folders.** Stash often runs in a container or on another computer, where the videos are under another folder: `/data/videos` for Stash, `/mnt/nas/videos` here, for example. `STASH_PATH_MAP` lists the folders that differ, as `Stash's folder=this computer's folder`, several separated by `;`:

```
STASH_PATH_MAP=/data/videos=/mnt/nas/videos;/data/more=/srv/more
```

A path under one of Stash's folders gets this computer's folder instead (the longest match wins); a path under none of them is used as it is. Scenes whose file isn't found on this computer are shown in grey: hover one to see where it was looked for.

## Use

**View > Stash**, or the **S** key, shows the panel. It connects the first time it shows; **Connect** reads the three values again, after a change.

- **Performers** and **Tags:** type a name (suggestions appear) and press Enter. The scenes must have all the performers and tags chosen. A part of a name is enough when only one name contains it. Double-click a chosen one to remove it.
- **Words:** words in the scene's title or path, then Enter.
- **Results:** title, performers, tags and length, up to 1000 scenes. Double-click a scene, or select it and click **Play**, to play it now. **Add to playlist** adds the selected scenes, or all of them when none is selected, to the end of mosaic's playlist. Scenes not on this computer are left out.

**Stash info:** **View > Stash info**, **Shift+S**, or the ⓘ button at the bottom right shows what Stash knows of the video playing, and follows it from video to video while it shows:

- the cover, title, date and studio; play count and O-count;
- **Stash's rating, which you can change:** click a star to give that many, the same star again for half a star less (5, then 4.5), right-click for no rating. It is saved in Stash at once; if Stash refuses, the panel says why and shows Stash's rating again;
- the performers and tags: click one to search for it in the Stash panel;
- the description, the file (size, resolution, codec, frame rate, bitrate, length);
- Stash's own markers of the scene;
- **Open in Stash**, the scene's page in the browser.

The video is looked up by its oshash first (the same fingerprint Stash computes), so it is found even when Stash sees it under another folder; then by its path, through `STASH_PATH_MAP`. Without a match, the panel says it isn't in Stash. Apart from the rating, it only reads from Stash; it asks nothing while hidden.

Stash is asked in the background: the videos keep playing while it answers.

## Tests

From this folder, with mosaic's virtualenv: `../mosaic/.venv/bin/pytest`. They use a fake Stash, never a real one, and mosaic's hidden test window.

## License

MIT: see [LICENSE](LICENSE).
