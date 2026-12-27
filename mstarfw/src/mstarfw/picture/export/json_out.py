"""The canonical picture-set JSON writer."""

from __future__ import annotations

import json

from ..loader import SET_KIND
from ..model import PictureSet


def table_doc(t, sha: str) -> dict:
    d = {"schema_version": 1, "kind": "mstarfw.picture_table", "id": t.id, "title": t.title, "group": t.group, "dtype": t.dtype,
         "shape": list(t.shape), "scale": t.scale, "units": t.units,
         "source": {"application_offset": t.source.offset, "found_by": t.source.found_by, "confidence": t.source.confidence,
                    "note": t.source.note, "image_sha256": sha},
         "raw": list(t.raw), "values": list(t.values)}
    if t.source.address is not None:
        d["source"]["run_time_address"] = t.source.address
    if t.inputs is not None:
        d["inputs"] = list(t.inputs)
    if t.extra.get("reference"):
        d["reference"] = t.extra["reference"]
    if getattr(t, "interpretation", None):
        d["interpretation"] = t.interpretation
    return d


def set_to_json(ps: PictureSet) -> str:
    fw = ps.firmware
    doc = {"schema_version": 1, "kind": SET_KIND,
           "firmware": {"id": fw.id, "label": fw.label, "family": fw.family, "image_name": fw.image_name,
                        "application_sha256": fw.application_sha256, "application_size": fw.application_size},
           "tables": [table_doc(t, fw.application_sha256) for t in ps.tables.values()], "not_found": ps.not_found}
    return json.dumps(doc, indent=1) + "\n"
