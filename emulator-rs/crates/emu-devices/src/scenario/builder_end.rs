//! The last step of building a plan: packet windows, the defaults a locked receiver implies, capture rows, the paged
//! window's addresses, arms placed in time, the timeline and the source switch.

use super::builder::{Builder, When, ack_of};
use super::builder_dp;
use super::plan::{LatchDef, Phase, Plan};
use super::spec::RegSpec;
use super::{capture, modes};
use std::collections::BTreeSet;

fn packets(b: &mut Builder<'_>) {
    let windows = std::mem::take(&mut b.packets);
    for (id, packet) in windows {
        let Some(reg) = b.spec.register(&id) else { continue };
        let o = b.origin(&id, &packet.row, packet.tag);
        let rx = b.rx_of(reg);
        for (i, v) in &packet.bytes {
            b.plan.initial.bytes.push((b.spec.byte_of(reg, rx, *i), *v, o));
        }
        if id == "hdmi.rx_avi" {
            b.avi_vic = packet.bytes.get(&3).copied();
        }
    }
}

/// The bytes of [`super::documented::BOOT`] a run with an HDMI input selected touches: plain listed latches.
fn documented_boot(b: &mut Builder<'_>, taken: &mut BTreeSet<u32>) {
    let row = b.plan.rows.first().cloned().unwrap_or_default();
    for d in super::documented::BOOT {
        let o = b.origin(&format!("{} (documented, outside the spec)", d.what), &row, crate::inputsignal::Tag::U);
        for addr in d.first..=d.last {
            if taken.insert(addr) {
                b.plan.listed.push((addr, o));
            }
        }
    }
}

/// Which part of the spec a register belongs to: the HDMI receiver and its pins, or the `DisplayPort` receiver (only a
/// `dp_*` row or the source switch row owns those, and only receiver 1), or neither (the `DisplayPort` cable gate).
#[derive(Clone, Copy, PartialEq, Eq)]
enum Family {
    Hdmi,
    Dp,
    Other,
}

fn family(reg: &RegSpec) -> Family {
    if reg.id.starts_with("dp.") {
        Family::Dp
    } else if reg.id.starts_with("pm.cable_dp") {
        Family::Other
    } else {
        Family::Hdmi
    }
}

/// Every register of the spec the rows do not give a value is still the spec's: the Python port owns them all (so strict
/// mode accepts every register the spec lists, on every receiver), and so does this. By the spec's role:
/// * `latch_w1c`, `latch_event`: an idle latch (nothing pending, the firmware's acknowledge accepted);
/// * `input`: a constant, the spec default on the first byte of the receiver the row serves and 0 elsewhere; a register
///   the firmware also writes (`W` in the access column) fixes only the bits the spec names, a cable pin only bit 0, and
///   the rest read the latch (so the firmware's own writes to the other bits survive, as in the Python port);
/// * `latch` (or no role): a listed latch that reads the spec default (first byte, active receiver) until written;
/// * the paged `DisplayPort` window is built from the rows (`builder_dp`).
fn registers(b: &mut Builder<'_>) {
    let row = b.plan.rows.first().cloned().unwrap_or_default();
    let spec = b.spec;
    let mut taken: BTreeSet<u32> = b.plan.owned().into_iter().collect();
    if b.hdmi {
        documented_boot(b, &mut taken);
    }
    for reg in &spec.registers {
        match family(reg) {
            Family::Hdmi if b.hdmi => {}
            Family::Dp if b.dp => {}
            _ => continue,
        }
        if reg.role == "input_paged" {
            continue;
        }
        let dp = family(reg) == Family::Dp;
        let receivers: Vec<u32> = if dp { vec![b.dp_rx()] } else { spec.receivers(reg).collect() };
        for rx in receivers {
            let active = !reg.per_rx || rx == if dp { b.dp_rx() } else { b.opts.rx };
            own(b, &mut taken, &row, reg, rx, (active, dp));
        }
    }
}

/// The bytes of `reg` on receiver `rx` as described at [`registers`]; `(active, dp)`: the receiver the row serves, and a
/// `DisplayPort` register (its overlay bytes stay the overlay's).
fn own(b: &mut Builder<'_>, taken: &mut BTreeSet<u32>, row: &str, reg: &RegSpec, rx: u32, (active, dp): (bool, bool)) {
    let spec = b.spec;
    let bytes = spec.bytes_of(reg, rx);
    let input = reg.role == "input";
    let what = if input { "spec default" } else { "spec-listed" };
    let o = b.origin(&format!("{} ({what})", reg.id), row, reg.tag);
    if matches!(reg.role.as_str(), "latch_w1c" | "latch_event") {
        let addr = bytes.first().copied().unwrap_or(0);
        if !taken.contains(&addr) {
            let ack_addr = reg.write_handles.first().map(|h| spec.byte_of_handle(reg, rx, *h));
            let origin = b.origin(&format!("{} (idle)", reg.id), row, reg.tag);
            let ack = ack_of(reg, b.opts);
            b.plan.latches.push(LatchDef { addr, size: reg.bytes, ack, ack_addr, origin });
            taken.extend((0..u32::from(reg.bytes)).map(|k| addr + k));
            taken.extend(ack_addr);
        }
        return;
    }
    let overlay: BTreeSet<u32> = crate::inputsignal::displayport_4k60().into_iter().map(|r| r.address).collect();
    let mask = if reg.id.starts_with("pm.cable_hdmi") {
        0x01
    } else if reg.access.contains('W') && reg.field_mask != 0 {
        reg.field_mask
    } else {
        0xFF
    };
    for (i, addr) in bytes.into_iter().enumerate() {
        if taken.contains(&addr) || (input && overlay.contains(&addr)) {
            continue; // already owned, or the signal overlay serves it
        }
        let default = if active && i == 0 { reg.default.unwrap_or(0) as u8 } else { 0 };
        if input {
            b.plan.initial.bytes.push((addr, default, o));
            if dp {
                b.plan.dp_bytes.push(addr);
            }
            if mask != 0xFF {
                b.plan.masks.push((addr, mask));
            }
        } else if default != 0 {
            b.plan.seeds.push((addr, default, o));
        } else {
            b.plan.listed.push((addr, o));
        }
        taken.insert(addr);
    }
}

/// The pixels per capture clock of an HDMI port, as the firmware derives it: 1, doubled when the row sets the
/// 1/40 clock-ratio flag and again for a 4:2:0 AVI (an older spec: what the pixel-mode register reads). `Options::pixel_factor` overrides it.
fn pixel_factor(b: &Builder<'_>) -> u32 {
    let spec = &b.spec.capture;
    if let Some(h) = &spec.hdmi {
        let flag = b.spec.register(&h.selector).is_some_and(|r| {
            let addr = b.spec.byte_of(r, b.opts.rx, 0);
            b.plan.initial.bytes.iter().any(|x| x.0 == addr && x.1 & h.mask != 0)
        });
        let double = h.ycbcr420.as_ref().map_or(1, |(id, byte, mask, value, times)| {
            let hit = b.spec.register(id).is_some_and(|r| {
                let addr = b.spec.byte_of(r, b.opts.rx, *byte);
                b.plan.initial.bytes.iter().any(|x| x.0 == addr && x.1 & mask == *value)
            });
            if hit { *times } else { 1 }
        });
        return b.opts.pixel_factor.unwrap_or(h.map.get(usize::from(flag)).copied().unwrap_or(1) * double);
    }
    let code = b.spec.register(&spec.pixel_register).and_then(|r| r.default).unwrap_or(0) >> 5 & 3;
    b.opts.pixel_factor.unwrap_or_else(|| spec.pixel_map.get(code as usize).copied().unwrap_or(1))
}

fn capture_rows(b: &mut Builder<'_>, name: &str) {
    let width = b.spec.register("hdmi.rx_timing0").and_then(|r| {
        let at =
            |k| b.plan.initial.bytes.iter().find(|x| x.0 == b.spec.byte_of(r, b.opts.rx, k)).map(|x| u32::from(x.1));
        Some(at(0)? | at(1).unwrap_or(0) << 8)
    });
    let Some(mode) = b.avi_vic.and_then(modes::mode_of_vic) else {
        b.plan.ignored.push(format!("{name}: no known VIC in the AVI bytes, capture rows not served"));
        return;
    };
    let mode = modes::Mode { width: width.unwrap_or(mode.width), ..mode };
    let Some(base) = b.spec.ports.iter().find(|p| p.class == "HDMI" && p.rx_index == b.opts.rx).map(|p| p.capture_base)
    else {
        return;
    };
    let row = b.plan.rows.first().cloned().unwrap_or_default();
    let o = b.origin(name, &row, crate::inputsignal::Tag::I);
    for (addr, value) in capture::rows(&b.spec.capture, mode, base, pixel_factor(b)) {
        b.plan.initial.bytes.push((addr, value, o));
    }
    let listed = b.origin(&format!("{name} (spec-listed)"), &row, crate::inputsignal::Tag::C);
    for addr in capture::latch_bytes(&b.spec.capture, "HDMI", base) {
        b.plan.listed.push((addr, listed));
    }
}

/// The capture-block bytes of the `DisplayPort` port that a `dp_*` row reaches and the signal overlay does not serve
/// (spec 1.2.0: the frame-sync mode bytes): listed latches.
fn dp_capture_latches(b: &mut Builder<'_>) {
    let rx = b.dp_rx();
    let Some(base) = b.spec.ports.iter().find(|p| p.class == "DP" && p.rx_index == rx).map(|p| p.capture_base) else {
        return;
    };
    let row = b.plan.rows.first().cloned().unwrap_or_default();
    let o = b.origin("capture.dp_port1 (spec-listed)", &row, crate::inputsignal::Tag::C);
    let overlay: BTreeSet<u32> = crate::inputsignal::displayport_4k60().into_iter().map(|r| r.address).collect();
    let mut taken: BTreeSet<u32> = b.plan.owned().into_iter().collect();
    for addr in capture::latch_bytes(&b.spec.capture, "DP", base) {
        if !overlay.contains(&addr) && taken.insert(addr) {
            b.plan.listed.push((addr, o));
        }
    }
}

fn arms(b: &mut Builder<'_>) {
    let placed = std::mem::take(&mut b.arms);
    for (arm, when) in placed {
        let step = match when {
            When::Start => None,
            When::FirstStep => b.steps.first_mut(),
            When::LastStep => b.steps.last_mut(),
        };
        match step {
            Some(p) => p.arms.push(arm),
            None => b.plan.initial.arms.push(arm),
        }
    }
}

fn timeline(b: &mut Builder<'_>) {
    let steps = std::mem::take(&mut b.steps);
    let replay = b.plan.initial.arms.clone();
    let count = steps.len();
    let mut at = 0;
    for (i, mut step) in steps.into_iter().enumerate() {
        step.clear_latches = i == 0;
        if i + 1 == count && count > 1 {
            step.arms.extend(replay.iter().copied());
        }
        at = b.opts.phase_ticks.get(i).copied().unwrap_or(at + 3000);
        b.plan.schedule.push((at, step));
    }
}

pub(super) fn finish(mut b: Builder<'_>) -> Plan {
    packets(&mut b);
    if let Some(name) = b.capture.take() {
        capture_rows(&mut b, &name);
    }
    if b.dp {
        builder_dp::ensure_paged(&mut b);
    }
    if let Some(reg) = b.spec.register("dp.sdp_data") {
        let rx = b.dp_rx();
        let window = b.dp_window;
        let addrs = (0..window as u32).map(|i| b.spec.byte_of(reg, rx, i)).collect();
        if let Some(p) = b.plan.paged.as_mut() {
            p.data = addrs;
        }
    }
    registers(&mut b);
    if b.dp {
        dp_capture_latches(&mut b);
    }
    arms(&mut b);
    timeline(&mut b);
    if b.detach {
        // The DisplayPort receiver's own constants stay until the switch and are dropped with it; the HDMI side starts then.
        let dp: BTreeSet<u32> = b.plan.dp_bytes.iter().copied().collect();
        let all = std::mem::take(&mut b.plan.initial);
        let (stay, later): (Vec<_>, Vec<_>) = all.bytes.into_iter().partition(|x| dp.contains(&x.0));
        b.plan.initial = Phase { bytes: stay, ..Phase::default() };
        let phase = Phase { bytes: later, arms: all.arms, clear_latches: all.clear_latches, detach_dp: true };
        b.plan.schedule.insert(0, (b.opts.switch_at, phase));
    }
    b.plan
}
