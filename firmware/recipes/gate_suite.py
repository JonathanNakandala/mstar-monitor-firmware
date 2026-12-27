"""gate.py: the scenarios of the two tiers. Every file of emulator-rs/data/scenarios is in `full` without being listed here."""
from __future__ import annotations

import compare

DATA = "emulator-rs/data"
QUICK = ["dell_keymap_walk", "dell_nine_walk", "dell_picture", "dell_ddc_identity", "dell_hdr_source"]
QUICK_EXTRA = ["gate_state_save", "gate_regs_hdr", "gate_fald_quick", "gate_settings_dell-hdr-vivid"]


def ours(path) -> bool:
    """Scenarios of other boards share the folder; the patched image is a UP2718Q image."""
    text = path.read_text()
    return "UP2718Q" in text and "up3218k" not in path.stem.lower()


def regs_probe(name: str, signal: dict) -> dict:
    """Register writes of the banked scaler window while a DP source is taken up."""
    source = {"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": "dp"}}, "ports": {"dp1": "d"},
              "signals": {"s": signal}, "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}]}
    return {"name": name, "kind": "probe", "steps": [
        {"op": "watch_regs", "ranges": [["0xa0205e00", 512]]}, {"op": "boot"}, {"op": "regs_report", "as": "boot_regs"},
        {"op": "source", "file": source}, {"op": "run", "ticks": 30000},
        {"op": "read", "addr": "0x473650", "length": 1, "as": "hdr_state"}, {"op": "regs_report", "as": "regs"}]}


def fald(name: str, modes: list[str], scenes: list[str]) -> dict:
    """The local-dimming path up to the LED packet (led_send_frame), which no key walk reaches with its own frames."""
    return {"name": name, "kind": "python", "module": "scenarios/fald_step.py", "args": {"modes": modes, "scenes": scenes}}


def settings_walk(path) -> dict:
    """Boot into a saved-settings profile, take up a DP source and walk into the menus."""
    keys = [k for key in ("ok", "ok", "ok", "up", "down") for k in (
        {"op": "key", "key": key, "action": "tap", "hold": 300, "gap": 5000}, {"op": "state"}, {"op": "osd"})]
    return {"name": f"gate_settings_{path.stem}", "kind": "serve", "requests": [
        {"op": "load", "image": "", "board": "dell-up2718q", "settings": str(path.relative_to(compare.ROOT))},
        {"op": "event", "name": "source_plug_dp1"}, {"op": "run", "ticks": 10000}, {"op": "state"}, {"op": "osd"}, *keys]}


def state_save() -> dict:
    """Settings changed over DDC/CI (brightness, contrast, then a key walk) and given time to be saved to the EEPROM."""
    sets = [{"op": "ddc", "payload": p, "allow_writes": True} for p in ("03100032", "0312002d")]
    keys = [{"op": "key", "key": key, "action": "tap", "hold": 300, "gap": 4000} for key in ("ok", "ok", "down", "back")]
    return {"name": "gate_state_save", "kind": "serve", "requests": [
        {"op": "load", "image": "", "board": "dell-up2718q"}, {"op": "run", "ticks": 10000}, sets[0],
        {"op": "run", "ticks": 20000}, sets[1], {"op": "run", "ticks": 20000}, *keys, {"op": "run", "ticks": 60000},
        {"op": "ddc", "payload": "0110"}, {"op": "ddc", "payload": "0112"}, {"op": "state"}]}


def extras() -> list[dict]:
    return [state_save(), regs_probe("gate_regs_hdr", {"timing": "cta:97", "hdr": "hdr10", "colorimetry": "bt2020"}),
            regs_probe("gate_regs_sdr", {"timing": "cta:97"}),
            fald("gate_fald_quick", ["normal"], ["window"]),
            fald("gate_fald_full", ["normal", "vivid"], ["window", "blink", "moving", "fullframe"]),
            *(settings_walk(p) for p in sorted((compare.ROOT / DATA / "settings").glob("*.json")))]


def scenarios(tier: str) -> list[dict]:
    files = {p.stem: {"name": p.stem, "kind": "serve", "file": str(p.relative_to(compare.ROOT))}
             for p in sorted((compare.ROOT / DATA / "scenarios").glob("*.jsonl")) if ours(p)}
    more = {s["name"]: s for s in extras()}
    if tier == "quick":
        return [files[n] for n in QUICK if n in files] + [more[n] for n in QUICK_EXTRA if n in more]
    return [*files.values(), *(s for n, s in more.items() if n != "gate_fald_quick")]
