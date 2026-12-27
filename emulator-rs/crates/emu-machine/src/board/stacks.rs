//! The optional `stack` group of a profile: the firmware's stacks, for the stack monitor (`emulator-rs/docs/stack_monitor.md`).
//!
//! The bounds and the instruction that takes a stack up belong to one build of the program, so an `extends` child does not
//! inherit the group (`extends`), and a build may bring its own (`builds`).

use super::Status;
use super::json::{Obj, Res, array, obj, only, opt_num, req, req_num, status, text};
use crate::stack::{StackConfig, StackRegion};
use std::collections::BTreeMap;

/// Where stacks can be: the 256 MiB of RAM and the 64 KiB SRAM.
const MEMORY: [(u32, u32); 2] = [(0, 0x1000_0000), (0xb000_0000, 0xb001_0000)];
/// Largest interrupt frame accepted: a stub saves registers, it does not hold data.
const MAX_FRAME: u32 = 0x1000;

fn in_memory(low: u32, high: u32) -> bool {
    MEMORY.iter().any(|&(lo, hi)| lo <= low && high <= hi)
}

pub(super) fn stacks_of(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Option<StackConfig>> {
    let Some(v) = top.get("stack").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let o = obj(v, "$.stack")?;
    only(o, "$.stack", &["status", "interrupt_frame", "regions"])?;
    statuses.insert("stack".to_owned(), status(o, "$.stack")?);
    let stub_frame = req_num(o, "interrupt_frame", "$.stack")?;
    if !stub_frame.is_multiple_of(4) || stub_frame > MAX_FRAME {
        return Err(format!("$.stack.interrupt_frame: a multiple of 4, at most {MAX_FRAME:#x}"));
    }
    let mut regions: Vec<StackRegion> = Vec::new();
    for (i, r) in array(o, "regions", "$.stack")?.iter().enumerate() {
        let path = format!("$.stack.regions[{i}]");
        let r = region_of(obj(r, &path)?, &path)?;
        if let Some(other) = regions.iter().find(|x| x.name == r.name || (r.low < x.high && x.low < r.high)) {
            return Err(format!("{path}: same name as, or overlaps, {:?}", other.name));
        }
        regions.push(r);
    }
    if regions.is_empty() {
        return Err("$.stack.regions: at least one stack (leave the group out if none is known)".into());
    }
    Ok(Some(StackConfig { regions, ranges: Vec::new(), stub_frame }))
}

fn region_of(o: &Obj, path: &str) -> Res<StackRegion> {
    only(o, path, &["name", "low", "high", "exclusive", "arm_pc"])?;
    let (name, low, high) = (text(o, "name", path)?, req_num(o, "low", path)?, req_num(o, "high", path)?);
    if name.is_empty() {
        return Err(format!("{path}.name: empty"));
    }
    if low >= high {
        return Err(format!("{path}: low ({low:#x}) must be below high ({high:#x})"));
    }
    if !low.is_multiple_of(4) || !high.is_multiple_of(4) || !in_memory(low, high) {
        return Err(format!("{path}: {low:#x}..{high:#x} must be multiples of 4, inside the RAM or the SRAM"));
    }
    let exclusive = req(o, "exclusive", path)?.as_bool().ok_or_else(|| format!("{path}.exclusive: true or false"))?;
    let arm_pc = opt_num(o, "arm_pc", path)?;
    if arm_pc.is_some_and(|pc| !in_memory(pc, pc)) {
        return Err(format!("{path}.arm_pc: inside the RAM or the SRAM"));
    }
    Ok(StackRegion { name, low, high, exclusive, arm_pc })
}
