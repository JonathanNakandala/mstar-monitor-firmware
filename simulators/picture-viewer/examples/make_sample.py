"""Writes sample_report.html from three made-up firmwares (tests/synth.py). Needs no firmware file.

    poetry run python simulators/picture-viewer/examples/make_sample.py [OUT.html]
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))

import synth  # noqa: E402
from mstarfw.picture import loader  # noqa: E402
from mstarfw.picture.render.page import build_html  # noqa: E402

out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "sample_report.html"
docs = synth.trio()
docs[1]["tables"][7] = docs[0]["tables"][7]  # the same overdrive table: one drawing instead of two keeps the file small
sets = [loader.from_document(d) for d in docs]
out.write_text(build_html(sets, "Picture-data comparison (synthetic sample)"), encoding="utf-8")
print(f"wrote {out}")
