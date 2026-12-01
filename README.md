# mosaic-stash

A [mosaic](../mosaic) plugin that connects its tagger to a [Stash](https://stashapp.cc) instance:

- **Send to Stash:** mosaic's markers become Stash scene markers (start, end, main tag and tags).
- **Load from Stash:** when a file is opened, Stash is asked whether it knows it (by oshash, then by path), and the markers of its scene are loaded into mosaic.

Not written yet. It will use mosaic's plugin API (`mosaic.plugins`), and reach the tagger's markers with `context.service("markers")`.

## Install

In mosaic's virtualenv, after the tagger (which it needs, and which isn't installed with mosaic):

```sh
cd ../mosaic
.venv/bin/pip install -e ../mosaic-tagger
.venv/bin/pip install -e ../mosaic-stash
```

The whole setup, and how to turn plugins off, is in mosaic's [RUNNING.md](../mosaic/RUNNING.md).

## Setup

In mosaic, **File > Configuration… > Environment**:

| Name | Value |
| --- | --- |
| `STASH_URL` | Such as `http://localhost:9999` |
| `STASH_API_KEY` | From Stash's Settings → Security |

## License

MIT: see [LICENSE](LICENSE).
