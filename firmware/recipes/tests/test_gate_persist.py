"""The persistent-write guard of the patch gate. No emulator, no firmware."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate_persist  # noqa: E402

RECORD = "s/end1:i2c/settings/0xa2/write@0xff00+2"
STOCK_WRITE = "s/end1:i2c/settings/0xa0/write@0x0c00+1"


def target(*data: str) -> dict:
    return {"writes": len(data), "data": list(data)}


def judged(patched: dict, image: str = "startup-check", stock: dict | None = None, result: str = "no_difference") -> dict:
    stock = {STOCK_WRITE: target("aa")} if stock is None else stock
    results = {"s": {"stock": {"obs": stock}, "stock-3": {"obs": stock}, "patched": {"obs": {**stock, **patched}}}}
    return gate_persist.apply({"result": result, "exit": 0, "problems": []}, results, image)


def test_the_writes_of_stock_pass():
    r = judged({})
    assert (r["exit"], r["persist_guard"]["findings"], r["persist_guard"]["sessions_watched"]) == (0, [], 1)


def test_a_new_i2c_target_or_new_data_or_new_eeprom_content_fails():
    block = {"s/end1:eeprom/0x000c00": {"writes": 1, "content": "11"}}
    for patched in ({RECORD: target("bb")}, {STOCK_WRITE: target("aa", "bb")},
                    {"s/end1:i2c/settings/0x92/write@raw+2": target("cc")}, block):
        r = judged(patched)
        assert (r["result"], r["exit"]) == ("persistent_write", 1), patched


def test_the_loader_record_is_allowed_for_the_loader_images_only():
    assert judged({RECORD: target("bb")}, "safe-loader")["exit"] == 0
    assert judged({RECORD: target("bb")}, "fixes")["exit"] == 1
    other = "s/end1:i2c/settings/0xa2/write@0xff10+2"
    assert judged({other: target("bb")}, "safe-loader")["exit"] == 1


def test_guarded_registers_judge_new_values_and_other_registers_do_not():
    wp = "s/end1:mmio/0xa0000858"
    stock = {wp: {"writes": 2, "values": [0, 1], "more": False}}
    assert judged({wp: {"writes": 9, "values": [0, 1], "more": False}}, stock=stock)["exit"] == 0
    assert judged({wp: {"writes": 2, "values": [8], "more": False}}, stock=stock)["exit"] == 1
    assert judged({"s/end1:mmio/0xa0205e04@10": {"writes": 1, "values": [1], "more": False}}, stock=stock)["exit"] == 0


def test_a_run_that_recorded_nothing_cannot_pass_and_flash_keeps_its_verdict():
    assert judged({}, stock={})["result"] == "writes_not_watched"
    assert judged({RECORD: target("bb")}, result="flash_write")["result"] == "flash_write"


def test_with_a_writes_as_reference_eeprom_content_must_be_what_stock_stores_for_the_accepted_requests():
    key = "s/end1:eeprom/0x000c00"

    def run(patched: str, errors: dict | None = None) -> int:
        def side(content: str, failed: dict | None = None) -> dict:
            return {"obs": {key: {"writes": 1, "content": content}}, "errors": failed or {}}

        results = {"s": {"stock": side("bad"), "reference": side("good", errors), "patched": side(patched)}}
        return gate_persist.apply({"result": "no_difference", "exit": 0, "problems": []}, results, "fixes")["exit"]

    assert run("good") == 0
    assert run("other") == 1
    assert run("bad") == 1  # content only the unfiltered stock session stores: the patch did not refuse the request
    assert run("good", {"s": "stopped"}) == 1


def test_a_counter_line_allows_nearby_values_only_and_the_manager_record_needs_the_manager_image():
    key = "dell_factory_menu_values/end3:i2c/settings/0xa0/write@0x0c01+1"
    def byte(*values: int) -> dict:
        return target(*(hashlib.sha256(bytes([v])).hexdigest()[:16] for v in values))

    stock = {key: byte(0x60, 0xFF)}

    def run(*values: int) -> int:
        return judged({key: byte(*values)}, "safe-loader", stock=stock)["exit"]

    assert run(0x61, 0x02) == 0  # the second wraps from ff
    assert run(0x65) == 1
    assert judged({key: target("not a byte")}, "safe-loader", stock=stock)["exit"] == 1
    assert judged({key: byte(0x61)}, "fixes", stock=stock)["exit"] == 1
    ban = "s/end1:i2c/settings/0xa2/write@0xff10+8"
    assert judged({ban: target("bb")}, "loader-page-stack")["exit"] == 0
    assert judged({ban: target("bb")}, "safe-loader")["exit"] == 1


def test_a_line_with_values_allows_no_other_register_value():
    key = "dell_mdp_tile/end1:mmio/0xa0000840"
    stock = {key: {"writes": 2, "values": [0, 64], "more": False}}

    def run(*values: int) -> int:
        return judged({key: {"writes": 3, "values": list(values), "more": False}}, "loader-page", stock=stock)["exit"]

    assert run(0, 64, 128) == 0
    assert run(0, 64, 128, 8) == 1
