//! The `DisplayPort` registers of a row: the paged packet window, MISC bytes, DPCD flags and the varying vtotal.

use super::builder::Builder;
use super::plan::{PagedDef, Varying};
use super::spec::RegSpec;
use super::specparts::{ScenarioSpec, SetSpec};
use super::value;
use crate::inputsignal::displayport_4k60;
use std::collections::BTreeMap;

/// Window size of the data bytes when no row names a length (the 28 bytes of the spec's `0xa02c5040..75`).
const WINDOW: usize = 28;

fn paged<'b>(b: &'b mut Builder<'_>, reg: &RegSpec, row: &ScenarioSpec, set: &SetSpec) -> &'b mut PagedDef {
    if b.plan.paged.is_none() {
        let rx = b.dp_rx();
        let at = |id: &str, k| b.spec.register(id).map_or(0, |r| b.spec.byte_of(r, rx, k));
        let (select, absent) = (at("dp.sdp_page", 0), at("dp.sdp_absent", 0));
        let origin = b.origin("dp.sdp_absent", &row.id, set.tag);
        b.origin("dp.sdp_data", &row.id, set.tag);
        let _ = reg;
        let def = PagedDef { select, absent, data: Vec::new(), pages: BTreeMap::new(), origin };
        b.plan.paged = Some(def);
    }
    b.plan.paged.get_or_insert_with(PagedDef::default)
}

/// The paged window exists for every `DisplayPort` row (a page no row names reads "no packet").
pub(super) fn ensure_paged(b: &mut Builder<'_>) {
    if b.plan.paged.is_none() {
        let row = b.plan.rows.first().cloned().unwrap_or_default();
        let rx = b.dp_rx();
        let at = |id: &str| b.spec.register(id).map_or(0, |r| b.spec.byte_of(r, rx, 0));
        let (select, absent) = (at("dp.sdp_page"), at("dp.sdp_absent"));
        let origin = b.origin("dp.sdp_absent", &row, crate::inputsignal::Tag::C);
        b.origin("dp.sdp_data", &row, crate::inputsignal::Tag::C);
        b.plan.paged = Some(PagedDef { select, absent, data: Vec::new(), pages: BTreeMap::new(), origin });
    }
    b.dp_window = b.dp_window.max(WINDOW);
}

/// A page clause of `dp.sdp_data`: `page 6: 28 byte DRM packet` or `page 5: DB16..18 = 0x00`.
fn clause(text: &str, drm: &[value::Edit]) -> Option<(u8, Vec<u8>)> {
    let rest = text.trim().strip_prefix("page ")?;
    let (page, body) = rest.split_once(':')?;
    let page: u8 = page.trim().parse().ok()?;
    let len = if let Some(db) = body.split_once("DB").map(|p| p.1) {
        let last = db
            .split_once("..")
            .map(|p| p.1)
            .and_then(|t| value::first_number(t.trim_start_matches(|c: char| !c.is_ascii_digit())));
        last? as usize + 1
    } else {
        let before = body.split_once(" byte")?.0;
        before.split_whitespace().last()?.parse().ok()?
    };
    let mut bytes = vec![0u8; len];
    if body.contains("DRM") {
        for e in drm {
            if let value::Edit::Set(i, v) = *e
                && let Some(slot) = bytes.get_mut(i as usize)
            {
                *slot = v;
            }
        }
    }
    Some((page, bytes))
}

pub(super) fn set(b: &mut Builder<'_>, reg: &RegSpec, row: &ScenarioSpec, set: &SetSpec) {
    match reg.id.as_str() {
        "dp.sdp_absent" => {
            // `0 only while dp.sdp_page low nibble is 6 (HDR) or 5 (VSC)`: the pages named after the first number.
            let pages: Vec<u8> = set
                .value
                .split_whitespace()
                .skip(1)
                .filter_map(|t| t.trim_matches(|c: char| !c.is_ascii_digit()).parse().ok())
                .filter(|p| *p < 16)
                .collect();
            let def = paged(b, reg, row, set);
            for p in pages {
                def.pages.entry(p).or_default();
            }
        }
        "dp.sdp_data" => {
            // The 28 byte DRM packet of the HDR10 InfoFrame row is the same payload (EOTF 2, type 1).
            let drm =
                b.spec.scenario("hdmi_hdr10_infoframe").and_then(|s| s.sets.iter().find(|x| x.reg == "hdmi.rx_drm"));
            let edits = drm.map(|d| value::packet_edits(&d.value)).unwrap_or_default();
            let parsed: Vec<(u8, Vec<u8>)> = set.value.split(';').filter_map(|c| clause(c, &edits)).collect();
            let longest = parsed.iter().map(|p| p.1.len()).max().unwrap_or(0);
            b.dp_window = b.dp_window.max(longest).max(WINDOW);
            let def = paged(b, reg, row, set);
            def.pages.extend(parsed);
        }
        "dp.msa_misc" => {
            let o = b.origin(&reg.id, &row.id, set.tag);
            let rx = b.rx_of(reg);
            for (label, k) in [("MISC0", 0), ("MISC1", 1)] {
                if let Some(v) = value::after_label(&set.value, label) {
                    b.plan.initial.bytes.push((b.spec.byte_of(reg, rx, k), v as u8, o));
                }
            }
        }
        "dp.timing_fields" => {
            // `vtotal varying`: the vtotal word is four bytes above the first timing field (the MSA vtotal row).
            let rx = b.rx_of(reg);
            let addr = b.spec.byte_of(reg, rx, 4);
            let rows = displayport_4k60();
            let byte = |a: u32| rows.iter().find(|r| r.address == a).map_or(0, |r| u16::from(r.value));
            let base = byte(addr) | byte(addr + 1) << 8;
            let origin = b.origin(&reg.id, &row.id, set.tag);
            let (half_period, delta) = (b.opts.varying_half_period, b.opts.varying_delta);
            b.plan.varying.push(Varying { addr, base, delta, half_period, origin });
        }
        _ => b.put_scalar(reg, row, set),
    }
}
