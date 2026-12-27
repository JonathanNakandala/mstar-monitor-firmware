# picture-viewer

Compares the picture tables of up to eight firmwares (gamma, HDR curves, colour matrices, corner points, backlight curves, overdrive)
in one HTML report. How to use it and how to read the result:
[docs/tools/picture-tables.md](../../docs/tools/picture-tables.md#compare-several-in-one-report).

```sh
# from the repository root
simulators/picture-viewer/bin/picture-viewer build -f FILE_A FILE_B FILE_C --label A B C --out out/compare.html
simulators/picture-viewer/bin/picture-viewer export -f FILE_A FILE_B --format cube --out out/cubes --only gamma_2.2
simulators/picture-viewer/bin/picture-viewer validate -f FILE_A
```

`-f` takes a firmware file or ZIP, a folder written by `mstarfw tables extract --format json`, or a table set (`export --format json`).
Formats: `cube`, `clf`, `icc`, `json`. To see what a report looks like without a firmware, open
[examples/sample_report.html](examples/sample_report.html): three made-up monitors, written by `examples/make_sample.py`.

Finding, drawing and exporting the tables is done by `mstarfw.picture`; this folder is only the command for several files at once.

Tests: `poetry run pytest simulators/picture-viewer`. They use made-up tables. Three more run if your own firmware files are in
`firmware-library/`, and skip otherwise.

## The data format

One JSON document per firmware (`export --format json`), checked by the schemas in
[`mstarfw/src/mstarfw/picture/schema/`](../../mstarfw/src/mstarfw/picture/schema).

* Each table is the object `mstarfw tables extract --format json` writes: name, place in the file, how it was found, the stored
  numbers (`raw`) and the decoded ones (`values`).
* Optional fields may be added without a new `schema_version`. A document with another version is refused.
* Corner points are CIE 1931 xy. `encode` curves go from light to signal, `decode` curves from signal to light. PQ values are fractions
  of 10,000 cd/m².
* A `cube` file holds curves only: a curve with uneven steps is resampled to 1,024 even ones. A `clf` file also holds matrices, written as
  the firmware stores them. That can mean the column order Cr, Y, Cb, so do not use one as a ready colour conversion.
* An `icc` file joins a set of corner points with one gamma table.
