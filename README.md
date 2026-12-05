# mosaic-stash

A [mosaic](../mosaic) plugin for [Stash](https://stashapp.cc): find your Stash scenes by performers, tags and words, play them in mosaic, and see what Stash knows of the video playing.

It also sends the tagger's markers and ratings to Stash, and loads Stash's into the tagger (through the tagger's store: `context.service("markers")`).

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

## Sending the tagger's markers to Stash

**Send to Stash…** in the info panel sends the video playing; **Send all to Stash…** in the Stash panel sends every video that has markers or a rating in the tagger. Both first ask Stash what is there, then show everything that will change, and send only after **Send**:

- **Create:** markers not sent yet. The first tag becomes the marker's primary tag, the others its tags; the title stays empty, so Stash shows the primary tag.
- **Update:** markers changed in the tagger since they were sent.
- **Delete:** markers deleted in the tagger (in every file of the scene) that mosaic sent or loaded, and the Stash markers chosen in the info panel (see below). Other markers made in Stash are never touched.
- **Tags** that Stash doesn't have yet are created, and listed first.
- **Rating:** the tagger's rating is sent when Stash has none. When Stash has another one, a box asks whether to replace it (off by default).
- **Conflicts:** a marker sent before and then changed, or deleted, in Stash is left as Stash has it, unless you choose **Overwrite Stash's changes with the tagger's**.
- Videos not found in Stash (by oshash, then path) are listed and left out. Failures don't stop the rest: the result says what failed.

The info panel also says how the video's markers stand, such as "2 up to date; 1 to send". What was sent is remembered in `~/.local/share/mosaic/stash.json`, for each Stash address, next to the tagger's `markers.json`, which gets nothing of Stash's. That is how a later send knows what changed on each side.

## Loading Stash's markers into the tagger

**Load from Stash…** in the info panel loads the video playing; **Load all from Stash…** in the Stash panel loads every Stash scene that has markers and whose file is on this computer. As with sending, everything that will change is listed first:

- **Load:** Stash markers the tagger doesn't have. A tagger marker with the same times and tags is linked to it instead of doubled.
- **Update:** markers changed in Stash since they were last sent or loaded, when the tagger didn't change them.
- **Remove:** markers deleted in Stash.
- **Conflicts:** changed on both sides. The tagger's version stays, unless you choose **Take Stash's version**.
- **Rating:** Stash's rating is loaded when the tagger has none; when both differ, a box asks.

Loaded markers stay linked to Stash's: a change in the tagger can be sent back, and a change in Stash loaded again.

## Deleting Stash's markers

The info panel lists the scene's Stash markers. Those the next **Send to Stash** deletes have a light red background:

- markers deleted in the tagger that came from Stash (or were sent to it);
- markers chosen here: select one and click **Delete in Stash** (if the tagger has it, it is deleted there too).

Select a red one and click **Keep in Stash** to cancel: it stays in Stash (a marker deleted in the tagger is then no longer followed, and isn't loaded again). Nothing is deleted before the send's confirmation, which lists them. A marker waiting to be deleted isn't loaded into the tagger.

Stash is asked in the background: the videos keep playing while it answers.

## Tests

From this folder, with mosaic's virtualenv: `../mosaic/.venv/bin/pytest`. They use a fake Stash, never a real one, and mosaic's hidden test window.

## License

MIT: see [LICENSE](LICENSE).
