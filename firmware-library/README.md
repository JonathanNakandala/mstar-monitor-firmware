# Firmware library

Put your firmware files in this folder. Git ignores them, and none is included here.

| File | What it is |
|---|---|
| [`FIRMWARE_SOURCES.md`](FIRMWARE_SOURCES.md) | Every firmware file read for this project: version, SHA-256, and where its maker offers it |
| `catalog.json` | The same list for the tools: sizes, checksums, and which image came out of which package |
| `monitors_manual.json` | The monitors those files belong to. `library organise` sorts by it |
| `sources.json` | Which folders `library scan` reads, and which it leaves alone |

Any file name will do. [Where the tools look](../docs/firmware-files.md).

## Is a file known?

```sh
poetry run mstarfw library lookup firmware-library/my-file.bin
```

It compares the contents, not the name. Exit code 0: the file is in the catalogue. 1: it is not, and the closest known images are shown.

```sh
poetry run mstarfw library find --model UP3218K     # what is known for a model
poetry run mstarfw library show 8c11                # one record, by the start of its SHA-256
```

`(no copy here)` in a list means that the file is known by its checksums only. That is normal.

## Your own files in the catalogue

```sh
poetry run mstarfw library scan            # what is in this folder; writes nothing
poetry run mstarfw library scan --write    # add it to catalog.json
```

A known file keeps its name, version and source in the catalogue; yours adds where you keep it. `library verify` then tells you if one of your files has changed.

**`--write` changes `catalog.json`, which git does track.** It then holds the names and checksums of your files, so do not commit it. A dump of your
own monitor does not belong in a public catalogue at all, not even its checksum: the `pre-commit` hook refuses that. To go back to the list as it was:
`git checkout firmware-library/catalog.json`.

## Adding a maker's file for everyone

1. `poetry run mstarfw library add FILE --source "where the maker offers it" --vendor NAME --model NAME --version NUMBER --write`
2. In `catalog.json`, set `"published": true` for the new record and make its `locations` empty (`[]`).
3. If the monitor is new, add it to `monitors_manual.json`, and a section with an empty table to `FIRMWARE_SOURCES.md`.
4. `poetry run python scripts/gen_firmware_tables.py` fills in the tables.

Name the maker's page, not a copy of the file elsewhere.
