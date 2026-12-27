"""DDC/CI across firmwares: capability string VCP codes, and whether the Dell vendor handler code is present.

[C] The capability string of each firmware lists the VCP codes it advertises; the Dell lists vendor codes E0..F2 that
the others do not. [I] A code in that list is advertised, not necessarily handled, and a handler can exist without
being advertised (the Dell's F0/F1 calibration commands are not all listed). So the second view looks for the handler
code itself: the Dell functions of the `ddc_vcp` subsystem and the vendor-command routers, matched into the other
application by `matrix.functions`.
"""

from __future__ import annotations

from mstarfw.core.containers import DEFAULT_APP_BASE
from mstarfw.image.facts import capability
from mstarfw.matrix import vendor

VENDOR_FUNCTIONS = ("dell_cal_subcode_dispatch", "ddc_vendor_type_router", "ddc_vendor_backlight_testpattern_cmds",
                    "port3_uniformity_command", "vendor_reg_write", "vendor_scaler_reg_read8", "ddc_slave_port_service",
                    "ddc_reply_checksum_and_transmit", "ddc_ci_request_complete_handler", "ddc_slave_init",
                    "factory_get_model_name", "factory_get_fw_part_string", "factory_get_build_date")


def code_matrix(apps: dict[str, bytes]) -> dict:
    """{code: {label: advertised?}} for every code any application advertises, plus the per-firmware lists."""
    caps = {lab: capability(app) for lab, app in apps.items()}
    codes = sorted({c for cap in caps.values() for c in cap.get("vcp_codes", [])}, key=lambda c: int(c, 16))
    return {"labels": list(apps), "family": {lab: c.get("family") for lab, c in caps.items()},
            "model": {lab: c.get("model") for lab, c in caps.items()},
            "codes": {c: {lab: c in caps[lab].get("vcp_codes", []) for lab in apps} for c in codes},
            "only_in_one": {c: [lab for lab in apps if c in caps[lab].get("vcp_codes", [])] for c in codes
                            if sum(c in caps[lab].get("vcp_codes", []) for lab in apps) == 1},
            "vendor_codes_e0_f2": {lab: [c for c in caps[lab].get("vcp_codes", []) if 0xE0 <= int(c, 16) <= 0xF2] for lab in apps}}


def handler_presence(rows_by_label: dict[str, list[dict]], names: tuple[str, ...] = VENDOR_FUNCTIONS) -> dict:
    """{function: {label: (matched, similarity)}} from `functions.match_functions` rows of each firmware."""
    out = {}
    for n in names:
        out[n] = {}
        for lab, rows in rows_by_label.items():
            r = next((r for r in rows if r["name"] == n), None)
            out[n][lab] = None if r is None else {"matched": r["matched"], "weak": r.get("weak", False), "similarity": r["similarity"], "size": r["size"]}
    return out


def vendor_tables(apps: dict[str, bytes], bases: dict[str, int] | None = None) -> dict:
    """Per firmware: where the DDC/CI vendor sub-command jump tables are (`matrix.vendor`): the MStar 39-sub-command table
    (F0/F1/CC opcodes of the SDK handler) and the Dell's own `dell_cal_subcode_dispatch` table, plus the overlap of the two sets.
    `bases`: the run-time address of each application's first byte."""
    bases = bases or {}
    return {"per_firmware": {lab: vendor.vendor_report(app, bases.get(lab, DEFAULT_APP_BASE)) for lab, app in apps.items()}, "sets": vendor.compare_subcodes()}
