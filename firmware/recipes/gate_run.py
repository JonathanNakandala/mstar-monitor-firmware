"""gate.py: run one scenario on one image, with execution counters for the patched ranges, and cache the stock results.

Built on compare.py: the same scenario kinds and observations, plus the state and the OSD digest at the end of every serve session.
"""
from __future__ import annotations

import json
from pathlib import Path

import compare
import gate_cache

# Stock is also run with the tick period (2000 instructions) changed by these amounts, which moves the code against the tick as
# a patch's extra instructions do: what differs between those runs is timing noise and is not judged (gate_noise.py).
SKEWS = (-3, 3)
HIT_FIELDS = ("insns", "calls", "reads", "bytes_read")


# Scenario files whose recorded route stock leaves once the erased EEPROM and the SPI flash model are attached (a sweep of
# every serve file of the suite with and without them). Each runs twice: without the two for everything, and
# with them only for the EEPROM and flash writes, so no check is dropped.
TWO_RUNS = {f"emulator-rs/data/scenarios/dell_{n}.jsonl" for n in (
    "picture", "hdr_dp", "ddc_menu_values", "halt_pbp_swap", "halt_input_select", "cable_dp", "cable_hdmi", "input_auto")}
DEVICE_KEYS = (":eeprom", ":flash", ":i2c/")


def effects_config(ranges: list[tuple[int, int]], skew: int = 0, devices: bool = True) -> dict:
    """What the emulator records: execution and reads of the changed ranges from the application's first instruction on,
    every register write, and the writes to an (erased) EEPROM and the SPI flash model."""
    return {"ranges": [[a, a + n] for a, n in ranges], "devices": devices, "tick_delta": skew,
            "reads_after": [compare.APP_BASE, compare.APP_BASE + compare.APP.stat().st_size]}


class Record:
    """Everything one scenario run recorded: per changed range the counts, and the writes as observations."""

    def __init__(self, ranges: list[tuple[int, int]]) -> None:
        self.hits = [dict.fromkeys(HIT_FIELDS, 0) | {"reader": None} for _ in ranges]
        self.obs: dict = {}
        self.seen = 0

    def add(self, key: str, record: dict) -> None:
        self.seen += 1
        for total, one in zip(self.hits, record["ranges"]):
            for f in HIT_FIELDS:
                total[f] += one[f]
            total["reader"] = total["reader"] or one["reader"]
        for address, writes in record["mmio"].items():
            self.obs[f"{key}:mmio/{address}"] = writes
        # One observation per block, so that noise in one block does not leave the others unjudged.
        for address, block in (record["eeprom"] or {}).items():
            self.obs[f"{key}:eeprom/{address}"] = block
        for target, writes in record.get("i2c", {}).items():
            self.obs[f"{key}:i2c/{target}"] = writes
        for command, writes in record.get("queues", {}).items():
            self.obs[f"{key}:queue/{command}"] = writes
        flash = record["flash"]
        if flash:
            self.obs[f"{key}:flash"] = {"ops": flash["ops"], "status": flash["status"]}
            for address, sector in flash["sectors"].items():
                self.obs[f"{key}:flash/{address}"] = sector


class ServeSession(compare.Lines):
    """`emu serve`, recording effects from before every boot and observing the final state and picture of every machine."""

    def __init__(self, argv: list[str], log: Path, env: dict | None = None, *, final: dict, record: Record, skew: int,
                 trust: tuple[list, list] | None = None) -> None:
        super().__init__(argv, log, env)
        self.final, self.record, self.skew, self.loads, self.loaded = final, record, skew, 0, False
        self.trust = trust  # (ranges, reports) of the trust recorder of emu serve (emulator-rs/docs)

    def ask(self, request: dict) -> dict:
        op = request.get("op")
        if op in ("load", "unload", "shutdown"):
            self.finish()
        if op == "load":
            request = {**request, "effects": effects_config(self.record_ranges, self.skew, self.devices)}
        reply = super().ask(request)
        if op == "load" and reply.get("ok"):
            self.loads += 1
            self.loaded = True
            if self.trust:
                super().ask({"op": "trust", "action": "start", "ranges": self.trust[0]})
        return reply

    record_ranges: list = []
    devices = True

    def finish(self) -> None:
        if not self.loaded:
            return
        self.loaded = False
        if self.trust:
            try:
                reply = super().ask({"op": "trust", "action": "report"})
            except compare.RecipeError:
                return
            report = (reply.get("result") or {}).get("report", {})
            self.trust[1].append({k: report.get(k) for k in ("verdict", "summary", "run")} if report else reply.get("error"))
        for op in ("effects", "state", "osd"):
            try:
                reply = super().ask({"op": op})
            except compare.RecipeError:
                return
            if not reply.get("ok"):
                if op == "effects":
                    raise compare.RecipeError(f"effects: {reply['error']['message']}")
                continue
            if op == "effects":
                self.record.add(f"end{self.loads}", reply["result"])
                continue
            res = compare.strip(reply["result"])
            self.final[f"end{self.loads}:{op}"] = {k: res[k] for k in ("digest", "width", "height")} if op == "osd" else res

    def close(self) -> None:
        try:
            self.finish()
        finally:
            super().close()


class EffectsProbe(compare.Probe):
    def __init__(self, bin_dir: Path, image: Path, log: Path, registers: Path | None = None, *, record: Record,
                 ranges: list, skew: int, number: int) -> None:
        super().__init__(bin_dir, image, log, registers)
        self.record, self.number, self.booted = record, number, False
        super().op("effects_start", **effects_config(ranges, skew))

    def op(self, what: str, /, **fields):
        value = super().op(what, **fields)
        self.booted = self.booted or what == "boot"
        return value

    def close(self) -> None:
        try:
            if self.booted and self.p.poll() is None:
                self.record.add(f"probe{self.number}", super().op("effects"))
        finally:
            super().close()


def merge_runs(main: dict, extra: dict) -> dict:
    """The run without the devices, plus the EEPROM and flash writes, errors and execution counts of the run with them."""
    obs = {**{k: v for k, v in main["obs"].items() if ":i2c/" not in k},
           **{k: v for k, v in extra["obs"].items() if any(d in k for d in DEVICE_KEYS)}}
    hits = main["hits"] or extra["hits"]
    if main["hits"] and extra["hits"]:
        hits = [{f: a[f] + b[f] for f in HIT_FIELDS} | {"reader": a["reader"] or b["reader"]}
                for a, b in zip(main["hits"], extra["hits"])]
    return {**main, "obs": obs, "errors": {**extra["errors"], **main["errors"]}, "hits": hits}


def run_one(tag: str, image: Path, scenario: dict, out: Path, bin_dir: Path, registers: Path | None,
            ranges: list[tuple[int, int]], trust: bool = False, skew: int = 0) -> dict:
    """One scenario on one image: {obs, errors, hits}."""
    if scenario.get("file") not in TWO_RUNS:
        return run_once(tag, image, scenario, out, bin_dir, registers, ranges, trust, skew, True)
    (out / "devices").mkdir(parents=True, exist_ok=True)
    return merge_runs(run_once(tag, image, scenario, out, bin_dir, registers, ranges, trust, skew, False),
                      run_once(tag, image, scenario, out / "devices", bin_dir, registers, ranges, False, skew, True))


def run_once(tag: str, image: Path, scenario: dict, out: Path, bin_dir: Path, registers: Path | None,
             ranges: list[tuple[int, int]], trust: bool, skew: int, devices: bool) -> dict:
    record = Record(ranges)
    final: dict = {}
    seen: list = []
    wanted = ([[a, a + n] for a, n in ranges], seen) if trust and ranges else None
    if skew:
        out = out / f"skew{skew:+d}"
        out.mkdir(exist_ok=True)
    run = compare.Run(tag, image, out, bin_dir, registers)

    def server(argv, log, env=None):
        s = ServeSession(argv, log, env or gate_cache.emulator_env(), final=final, record=record, skew=skew, trust=wanted)
        s.record_ranges = ranges
        s.devices = devices
        return s

    opened: list = []

    def probe(b, i, log, regs=None):
        opened.append(1)
        table = regs or Path(gate_cache.emulator_env()["EMU_REGISTERS_JSON"])
        return EffectsProbe(b, i, log, table, record=record, ranges=ranges, skew=skew, number=len(opened))

    run.server_class, run.probe_class = server, probe
    run.all([scenario])
    obs = {**run.obs, **{f"{scenario['name']}/{k}": v for k, v in {**final, **record.obs}.items()}}
    # Through JSON, so that a fresh result and a stored one have the same types.
    return json.loads(json.dumps({"obs": obs, "trust": seen, "errors": run.errors, "hits": record.hits if record.seen else None}))


def cached_stock(cache: Path, scenario: dict, out: Path, bin_dir: Path, registers: Path | None, use: bool,
                 skew: int = 0) -> dict:
    return gate_cache.cached(cache, scenario, bin_dir, registers, use, skew,
                             lambda: run_one("stock", compare.STOCK, scenario, out, bin_dir, registers, [], skew=skew))
