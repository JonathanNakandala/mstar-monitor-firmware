"""The flash guard of the patch gate. No emulator, no firmware."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate_flash  # noqa: E402

ERASE = ["SectorErase4K", 0xF00000, 0x1000, "Applied"]
STATUS = ["WriteStatus", 0, 0, "NoWriteEnable"]


def sides(patched_ops: list, stock_ops: tuple = (), sector: str | None = None) -> dict:
    def obs(ops: list, content: str | None) -> dict:
        out = {"s/end1:flash": {"ops": ops, "status": 0}}
        if content:
            out["s/end1:flash/0xf00000"] = {"writes": 1, "content": content}
        return {"obs": out}

    stock = obs(list(stock_ops), "stockdata" if stock_ops else None)
    return {"stock": stock, "stock-3": stock, "patched": obs(patched_ops, sector)}


def judged(results: dict) -> dict:
    report = {"result": "expected_difference", "exit": 0, "problems": []}
    return gate_flash.apply(report, results)


def test_no_flash_operation_passes():
    r = judged({"s": sides([])})
    assert (r["exit"], r["flash_guard"]["findings"], r["flash_guard"]["sessions_watched"]) == (0, [], 1)


def test_any_new_operation_fails_even_refused_and_even_when_differences_are_expected():
    for op in (ERASE, STATUS):
        r = judged({"s": sides([op])})
        assert (r["result"], r["exit"]) == ("flash_write", 1)


def test_what_stock_does_is_allowed_once_per_time_stock_does_it():
    assert judged({"s": sides([ERASE], (ERASE,), "stockdata")})["exit"] == 0
    assert judged({"s": sides([ERASE, ERASE], (ERASE,), "stockdata")})["exit"] == 1
    assert judged({"s": sides([ERASE], (ERASE,), "other")})["exit"] == 1


def test_a_run_that_watched_no_flash_is_not_a_pass():
    r = judged({"s": {"stock": {"obs": {}}, "patched": {"obs": {}}}})
    assert (r["result"], r["exit"]) == ("flash_not_watched", 2)
