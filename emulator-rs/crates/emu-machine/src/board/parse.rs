//! JSON text to [`Board`] with validation. Every error names the field path; nothing here panics on any input.

use super::json::{Obj, Res, array, hex_bytes, obj, only, opt_num, opt_text, req, req_num, status, text};
use super::parse_parts::{dma_of, fixed_of, strings, windows_of};
use super::{
    Board, Boot, Check, Delivery, Device, Events, FlashGeometry, Harness, Hooks, Identify, Interrupt, Quirk,
    RegisterTable, Status,
};
use emu_core::{EmuError, EmuResult};
use serde_json::Value;
use std::collections::BTreeMap;

/// The schema name a profile must carry.
pub const SCHEMA: &str = "emu.board/1";
/// Keys of the `dma` group (`r2_partition` is the deprecated spelling of `boot_blob_partition`).
const DMA: &[&str] = &[
    "status",
    "noop_modes",
    "withheld",
    "boot_blob_partition",
    "r2_partition",
    "withheld_partitions",
    "destination_mask",
];
/// Keys of the `hooks` group (`standby`, `pm_read`, `pm_key_xdata`, `module_load` were added).
const HOOKS: &[&str] = &[
    "status",
    "delay_busy",
    "delay_ms",
    "assert",
    "flash_read",
    "main_loop",
    "standby",
    "pm_read",
    "pm_key_xdata",
    "module_load",
    "pm_xdata",
    "key_release_wait",
];
const TOP: &[&str] = &[
    "schema",
    "id",
    "name",
    "family",
    "soc",
    "monitor",
    "identify",
    "flash",
    "registers",
    "boot",
    "interrupt",
    "hooks",
    "dma",
    "fixed_reads",
    "devices",
    "memory_windows",
    "harness",
    "events",
    "pm_peer",
    "pm_peer_off",
    "quirks",
    "stack",
];

impl Board {
    /// Parses and validates a profile.
    ///
    /// # Errors
    /// `InvalidArgument` naming the offending field: bad JSON, wrong schema, unknown key, missing or malformed field,
    /// an address that is not 4-aligned for an entry, overlapping withheld ranges, a duplicate device id.
    pub fn parse(text: &str) -> EmuResult<Self> {
        let wrap = |e: String| EmuError::InvalidArgument(format!("board profile: {e}"));
        let value: Value = serde_json::from_str(text).map_err(|e| wrap(e.to_string()))?;
        let (mut merged, base) = super::extends::resolve(value).map_err(wrap)?;
        let builds = super::builds::take(&mut merged).map_err(wrap)?;
        let mut board = build(&merged).map_err(wrap)?;
        board.embedded_table = super::registry::table_text(&board.registers.file);
        board.extends = base;
        board.raw = merged;
        board.builds = builds;
        for b in board.builds.clone() {
            board.with_build(&b)?;
        }
        Ok(board)
    }
}

/// The optional top-level groups `harness`, `events` and `quirks`; `pm_peer` is only validated here and read
/// back by `Board::pm_peer`.
fn optional_groups(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<(Option<Harness>, Events, Vec<Quirk>)> {
    super::pm_peer::pm_peer_of(top, statuses)?;
    let quirks = super::quirks::quirks_of(top, statuses)?;
    Ok((super::harness::harness_of(top, statuses)?, super::events::events_of(top, statuses)?, quirks))
}

pub(super) fn build(v: &Value) -> Res<Board> {
    let top = obj(v, "$")?;
    only(top, "$", TOP)?;
    if text(top, "schema", "$")? != SCHEMA {
        return Err(format!("$.schema: expected {SCHEMA:?}"));
    }
    let mut statuses = BTreeMap::new();
    let id = board_id(top)?;
    let mut group = |key: &str, allowed: &[&str]| -> Res<Obj> {
        let o = obj(req(top, key, "$")?, &format!("$.{key}"))?;
        only(o, &format!("$.{key}"), allowed)?;
        statuses.insert(key.to_owned(), status(o, &format!("$.{key}"))?);
        Ok(o.clone())
    };
    let identify = group("identify", &["status", "descriptor_offset", "partition_table_offset", "checks"])?;
    let flash = group("flash", &["status", "size", "present", "fill", "prefix_only"])?;
    let registers = group("registers", &["status", "table", "extra", "provenance"])?;
    let boot = group("boot", &["status", "reset", "stage2", "prefix", "app_entry", "app_entry_from_prefix"])?;
    let interrupt = group(
        "interrupt",
        &["status", "handler", "tick_word", "sr_mask", "instructions_per_tick", "return_address", "budget", "delivery"],
    )?;
    let hooks = group("hooks", HOOKS)?;
    let dma = group("dma", DMA)?;
    let fixed = group("fixed_reads", &["status", "entries", "add_entries"])?;
    let devices = devices(top, &mut statuses)?;
    let (harness, events, quirks) = optional_groups(top, &mut statuses)?;
    let (hooks_v, interrupt_v) = timed_of(&hooks, &interrupt)?;
    Ok(Board {
        id,
        name: text(top, "name", "$")?,
        family: text(top, "family", "$")?,
        soc: text(top, "soc", "$")?,
        monitor: text(top, "monitor", "$")?,
        identify: identify_of(&identify)?,
        flash: flash_of(&flash)?,
        registers: RegisterTable {
            file: text(&registers, "table", "$.registers")?,
            extra: strings(&registers, "extra", "$.registers")?,
            status: statuses.get("registers").copied(),
        },
        boot: boot_of(&boot)?,
        interrupt: interrupt_v,
        hooks: hooks_v,
        dma: dma_of(&dma)?,
        fixed_reads: fixed_of(&fixed)?,
        devices,
        memory_windows: windows_of(top)?,
        harness,
        events,
        quirks,
        stack: super::stacks::stacks_of(top, &mut statuses)?,
        statuses,
        extends: None,
        builds: Vec::new(),
        build_id: None,
        raw: Value::Null,
        embedded_table: None,
        base_dir: None,
        in_folder: false,
    })
}

fn board_id(top: &Obj) -> Res<String> {
    let id = text(top, "id", "$")?;
    if id.is_empty() || !id.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-') {
        return Err("$.id: lowercase letters, digits and '-' only".into());
    }
    Ok(id)
}

/// The `hooks` and `interrupt` groups, checked against each other.
fn timed_of(hooks: &Obj, interrupt: &Obj) -> Res<(Hooks, Interrupt)> {
    let (hooks, interrupt) = (hooks_of(hooks)?, interrupt_of(interrupt)?);
    tick_consistency(&hooks, &interrupt)?;
    Ok((hooks, interrupt))
}

fn tick_consistency(hooks: &Hooks, interrupt: &Interrupt) -> Res<()> {
    if hooks.delay_ms.is_some() && interrupt.tick_word.is_none() {
        return Err("$.hooks.delay_ms: needs $.interrupt.tick_word (the delay advances it)".into());
    }
    if hooks.pm_read.is_some() && hooks.pm_key_xdata.is_none() {
        return Err("$.hooks.pm_read: needs $.hooks.pm_key_xdata (the XDATA address the hook answers)".into());
    }
    if interrupt.handler.is_some() && interrupt.tick_word.is_none() {
        return Err("$.interrupt.handler: needs $.interrupt.tick_word".into());
    }
    Ok(())
}

fn identify_of(o: &Obj) -> Res<Identify> {
    let mut checks = Vec::new();
    for (i, c) in array(o, "checks", "$.identify")?.iter().enumerate() {
        let path = format!("$.identify.checks[{i}]");
        let c = obj(c, &path)?;
        only(c, &path, &["at", "hex"])?;
        checks.push(Check { at: req_num(c, "at", &path)?, bytes: hex_bytes(&text(c, "hex", &path)?, &path)? });
    }
    if checks.is_empty() && o.get("status").and_then(Value::as_str) != Some("guess") {
        return Err("$.identify.checks: at least one check".into());
    }
    Ok(Identify {
        descriptor_offset: req_num(o, "descriptor_offset", "$.identify")?,
        partition_table_offset: req_num(o, "partition_table_offset", "$.identify")?,
        checks,
    })
}

fn flash_of(o: &Obj) -> Res<FlashGeometry> {
    let g = FlashGeometry {
        size: req_num(o, "size", "$.flash")?,
        present: req_num(o, "present", "$.flash")?,
        fill: u8::try_from(req_num(o, "fill", "$.flash")?).map_err(|_| "$.flash.fill: one byte".to_owned())?,
        prefix_only: match o.get("prefix_only") {
            None | Some(Value::Null) => false,
            Some(Value::Bool(b)) => *b,
            Some(_) => return Err("$.flash.prefix_only: true or false".into()),
        },
    };
    if g.size != 0x0100_0000 {
        return Err("$.flash.size: the emulator's flash map is 16 MiB".into());
    }
    if g.present == 0 || g.present > g.size {
        return Err("$.flash.present: between 1 and size".into());
    }
    Ok(g)
}

fn boot_of(o: &Obj) -> Res<Boot> {
    Ok(Boot {
        reset: req_num(o, "reset", "$.boot")?,
        stage2: opt_num(o, "stage2", "$.boot")?,
        prefix: opt_num(o, "prefix", "$.boot")?,
        app_entry: opt_num(o, "app_entry", "$.boot")?,
        app_entry_from_prefix: opt_num(o, "app_entry_from_prefix", "$.boot")?,
    })
}

fn interrupt_of(o: &Obj) -> Res<Interrupt> {
    let i = Interrupt {
        handler: opt_num(o, "handler", "$.interrupt")?,
        tick_word: opt_num(o, "tick_word", "$.interrupt")?,
        sr_mask: req_num(o, "sr_mask", "$.interrupt")?,
        instructions_per_tick: u64::from(req_num(o, "instructions_per_tick", "$.interrupt")?),
        return_address: req_num(o, "return_address", "$.interrupt")?,
        budget: u64::from(req_num(o, "budget", "$.interrupt")?),
        delivery: Delivery::of(o)?,
    };
    if i.instructions_per_tick == 0 || i.budget == 0 {
        return Err("$.interrupt: instructions_per_tick and budget must be above 0".into());
    }
    Ok(i)
}

fn hooks_of(o: &Obj) -> Res<Hooks> {
    Ok(Hooks {
        delay_busy: opt_num(o, "delay_busy", "$.hooks")?,
        delay_ms: opt_num(o, "delay_ms", "$.hooks")?,
        assert_trap: opt_num(o, "assert", "$.hooks")?,
        flash_read: opt_num(o, "flash_read", "$.hooks")?,
        main_loop: opt_num(o, "main_loop", "$.hooks")?,
        standby: opt_num(o, "standby", "$.hooks")?,
        pm_read: opt_num(o, "pm_read", "$.hooks")?,
        pm_key_xdata: opt_num(o, "pm_key_xdata", "$.hooks")?,
        module_load: opt_num(o, "module_load", "$.hooks")?,
        key_release_wait: opt_num(o, "key_release_wait", "$.hooks")?,
        pm_xdata: super::pm_xdata::pm_xdata_of(o)?,
    })
}

fn devices(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Vec<Device>> {
    let mut out: Vec<Device> = Vec::new();
    for (i, d) in array(top, "devices", "$")?.iter().enumerate() {
        let path = format!("$.devices[{i}]");
        let d = obj(d, &path)?;
        only(d, &path, &["id", "kind", "base", "present", "component", "model", "status"])?;
        let id = text(d, "id", &path)?;
        if out.iter().any(|x| x.id == id) {
            return Err(format!("{path}.id: {id:?} listed twice"));
        }
        statuses.insert(format!("device:{id}"), status(d, &path)?);
        let present = match d.get("present") {
            None | Some(Value::Null) => None,
            Some(Value::Bool(b)) => Some(*b),
            Some(_) => return Err(format!("{path}.present: true, false or null")),
        };
        out.push(Device {
            id,
            kind: text(d, "kind", &path)?,
            base: opt_num(d, "base", &path)?,
            present,
            component: opt_text(d, "component", &path)?,
            model: opt_text(d, "model", &path)?.unwrap_or_default(),
        });
    }
    Ok(out)
}
