"""Every field of a board description and how it can be obtained.

`file`: scripted by `board new`. `match`: by matching functions against a known board. `run`: by running it in
the emulator (`emu boot`, `emu learn`, `emu discover`). `person`: only a person can say or decide it.
"""

from __future__ import annotations

FIELDS: tuple[tuple[str, str, str], ...] = (
    ("id, family, monitor", "person", "board new proposes an id from the file name"),
    ("name", "person", "the EDID names (monitor_name, display_modes) are hints only: some are templates"),
    ("soc", "file", "chip string of the boot loader"),
    ("identify.descriptor_offset", "file", "descriptor search"),
    ("identify.partition_table_offset", "file", "table magic"),
    ("identify.checks", "file", "descriptor word, table magic, chip string"),
    ("flash.size, flash.present, flash.fill", "file", "file length; the real chip size needs the hardware"),
    ("registers.table", "run", "emu learn"),
    ("boot.reset, boot.stage2, boot.prefix", "run", "the generic guesses, confirmed by emu boot"),
    ("boot.app_entry", "file", "read from the prefix jump by the emulator"),
    ("interrupt.handler, interrupt.tick_word", "match", "fingerprint of a known dispatcher"),
    ("hooks.delay_busy, hooks.delay_ms, hooks.assert, hooks.flash_read", "match", "routine fingerprints"),
    ("hooks.main_loop, hooks.standby", "run", "observed in a run"),
    ("hooks.pm_read, hooks.pm_key_xdata, hooks.module_load, hooks.pm_xdata, hooks.key_release_wait", "match", "function matching, then a run"),
    ("dma.withheld_partitions, dma.boot_blob_partition", "file", "protected ids present in the partition table"),
    ("dma.noop_modes, dma.withheld, dma.destination_mask", "run", "seen when the application stalls on a copy"),
    ("fixed_reads", "run", "status registers the boot polls"),
    ("devices, memory_windows", "run", "what the run touches"),
    ("stack", "run", "stack tops and the interrupt frame, from the program and a run; left out while they are not known"),
    ("events", "person", "keys and sources: what the panel buttons are"),
    ("pm_peer, quirks, harness", "person", "modelling choices with evidence"),
    ("mstarfw: chip.jedec, chip.flash_bytes", "person", "a read-only ID read on the hardware"),
    ("mstarfw: signature, transport, second_slot", "person", "reviewed from the updater and the image"),
    ("mstarfw: layout_policy, field_table, trust_map, levels_allowed", "person", "your decisions; a draft stays at L0"),
    ("protected areas", "person", "review; a draft protects the whole flash"),
    ("standby processor image", "file", "location by layout rule only; its bytes are never read"),
    ("languages, fonts", "file", "only for a table layout listed in the protected-area data"),
    ("display modes", "file", "EDID blocks in the application"),
)


def missing() -> list[dict]:
    """What a draft does not have and where it can come from."""
    return [{"field": f, "from": how, "note": note} for f, how, note in FIELDS if how != "file"]
