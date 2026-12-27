//! The scenario-port rules that `tests.rs` does not pin one by one:
//! write-1-to-clear packet flags and their per-frame return, the level event with an ignored acknowledge, the one-shot,
//! sticky and periodic variants, the capture h-total minus one, the HDR10 payload bytes, the paged DisplayPort window
//! with the overlay kept, and the FreeSync vtotal tolerance. Time is the scenario's own tick (`advance_to`), as the
//! Python `Clock`. Evidence tags stay [I]: the rows are `proposed`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use super::*;
use crate::inputsignal::{SignalOverlay, displayport_4k60};
use emu_bus::LatchView;
use std::collections::BTreeMap;

const FLAGS: u32 = 0xA02E_6004;
const EVENT: u32 = 0xA02E_04C8;

#[derive(Default)]
struct Latched(BTreeMap<u32, u8>);

impl LatchView for Latched {
    fn latched(&self, addr: u32, size: u32) -> u32 {
        (0..size).fold(0, |v, i| v | u32::from(self.0.get(&(addr + i)).copied().unwrap_or(0)) << (8 * i))
    }
    fn subbank(&self) -> u8 {
        0
    }
}

fn attached(row: &str, opts: &Options) -> ScenarioHandle {
    Scenario::from_embedded(&[row], opts).unwrap().start()
}

fn rd(h: &ScenarioHandle, addr: u32, size: u32) -> u32 {
    h.borrow_mut().read(addr, size, &Latched::default()).unwrap()
}

fn at(h: &ScenarioHandle, tick: u32) {
    h.borrow_mut().advance_to(tick);
}

#[test]
fn packet_flags_are_write_one_to_clear_and_come_back_each_frame() {
    let h = attached("hdmi_1080p60_rgb", &Options::default());
    assert_eq!(rd(&h, FLAGS, 2), 0x08);
    h.borrow_mut().write(FLAGS, 2, 0xFFFF);
    assert_eq!(rd(&h, FLAGS, 2), 0);
    at(&h, 5);
    assert_eq!(rd(&h, FLAGS, 2), 0, "within the frame");
    at(&h, 40);
    assert_eq!(rd(&h, FLAGS, 2), 0x08, "the next frame repeats the AVI InfoFrame");
}

#[test]
fn the_event_is_a_level_and_the_acknowledge_is_ignored() {
    let h = attached("hdmi_1080p60_rgb", &Options::default());
    assert_eq!((0..3).map(|_| rd(&h, EVENT, 2)).collect::<Vec<_>>(), [0x8888; 3]);
    h.borrow_mut().write(EVENT, 2, 0x4444);
    at(&h, 1000);
    assert_eq!(rd(&h, EVENT, 2), 0x8888);
}

#[test]
fn the_one_shot_variant_is_acknowledged_by_0x4444() {
    let opts = Options { level_event: false, rearm_ticks: None, ..Options::default() };
    let h = attached("hdmi_1080p60_rgb", &opts);
    assert_eq!(rd(&h, EVENT, 2), 0x8888);
    h.borrow_mut().write(EVENT, 2, 0x4444);
    at(&h, 1000);
    assert_eq!(rd(&h, EVENT, 2), 0, "nothing re-arms it");
}

#[test]
fn sticky_and_periodic_event_variants() {
    // Sticky: a level, so the acknowledge changes nothing.
    let h = attached("hdmi_1080p60_rgb", &Options { rearm_ticks: None, ..Options::default() });
    h.borrow_mut().write(EVENT, 2, 0x4444);
    assert_eq!(rd(&h, EVENT, 2), 0x8888);
    // Periodic: a one-shot re-armed every 17 ticks.
    let opts = Options { level_event: false, rearm_ticks: Some(17), rearm_events: true, ..Options::default() };
    let h = attached("hdmi_1080p60_rgb", &opts);
    h.borrow_mut().write(EVENT, 2, 0x4444);
    assert_eq!(rd(&h, EVENT, 2), 0);
    at(&h, 20);
    assert_eq!(rd(&h, EVENT, 2), 0x8888);
}

#[test]
fn capture_engine_rows_come_from_the_spec_and_serve_htotal_minus_one() {
    // The h-total bytes 0xA02614A0/A1 (HDMI 2: 0xA02618A0/A1) read htotal - 1; the rest is the shape.
    let h = attached("hdmi_1080p60_rgb", &Options::default());
    assert_eq!(rd(&h, 0xA026_14A0, 2), 2199);
    assert_eq!((rd(&h, 0xA026_147C, 2), rd(&h, 0xA026_1450, 2)), (1125, 1079));
    assert_eq!(rd(&h, 0xA026_1454, 2), 1919, "factor 1: the HDMI factor is the ratio flag, not 0xA02C4164");
    assert_eq!(rd(&h, 0xA026_1480, 2), 0x8200, "h period as the DisplayPort row, not scaled");
    assert_eq!(h.borrow_mut().read(0xA02C_4164, 1, &Latched::default()).unwrap_or(0) & 0x60, 0);
    let h = attached("hdmi_1080p60_rgb", &Options { rx: 1, ..Options::default() });
    assert_eq!(rd(&h, 0xA026_18A0, 2), 2199);
    let h = attached("hdmi_4k60_ycbcr444", &Options::default());
    assert_eq!((rd(&h, 0xA026_14A0, 2), rd(&h, 0xA026_1454, 2)), (2199, 1919), "ratio 1/40: factor 2");
}

#[test]
fn hdr10_row_serves_what_the_spec_states_of_the_payload() {
    let h = attached("hdmi_hdr10_infoframe", &Options::default());
    let bytes: Vec<u32> = [0, 1, 4, 5].iter().map(|i| rd(&h, 0xA02E_6380 + i, 1)).collect();
    assert_eq!(bytes, [2, 0, 0, 0], "EOTF 2, descriptor id 0, the rest [U]");
    let h = attached("dp_hdr10", &Options::default());
    let mut page6 = Latched::default();
    page6.0.insert(0xA02C_5020, 6);
    // A byte the page does not serve falls through to the latch (zero here), as Python's third byte reads 0.
    let drm: Vec<u32> = (0..3).map(|i| h.borrow_mut().read(0xA02C_5040 + i, 1, &page6).unwrap_or(0)).collect();
    assert_eq!(drm, [2, 0, 0]);
    assert_eq!((rd(&h, 0xA02C_3CB8, 1), rd(&h, 0xA02C_3CB9, 1)), (0x21, 0x00));
}

#[test]
fn the_dp_packet_window_is_paged_and_keeps_the_dp_overlay() {
    let h = attached("dp_hdr10", &Options::default());
    let (page, absent, data) = (0xA02C_5020, 0xA02C_5038, 0xA02C_5040);
    let read_at = |p: u8, addr: u32| {
        let mut l = Latched::default();
        l.0.insert(page, p);
        h.borrow_mut().read(addr, 1, &l).unwrap()
    };
    assert_eq!((read_at(6, absent), read_at(6, data)), (0, 2));
    assert_eq!((read_at(9, absent), read_at(9, data)), (1, 0), "page 9 has no packet");
    assert_eq!(read_at(5, absent), 0);
    // The overlay row is not the scenario's: the scenario leaves it alone and the signal overlay keeps serving it.
    assert_eq!(h.borrow_mut().read(0xA02C_3CD0, 2, &Latched::default()), None);
    let mut overlay = SignalOverlay::new();
    overlay.attach(&displayport_4k60());
    assert_eq!(overlay.apply(0xA02C_3CD0, 2, 0), 4400);
    overlay.detach();
    assert!(overlay.iter().next().is_none(), "detach leaves no overlay byte");
}

#[test]
fn dp_freesync_sets_the_dpcd_bit_and_varies_vtotal_inside_the_tolerance() {
    let h = attached("dp_freesync", &Options::default());
    assert_eq!(rd(&h, 0xA000_52C0, 1), 0x80);
    let mut seen = std::collections::BTreeSet::new();
    for t in [0, 25, 45] {
        at(&h, t);
        seen.insert(rd(&h, 0xA02C_3CD4, 2));
    }
    assert_eq!(seen, [2250, 2252].into());
    assert!(seen.iter().all(|v| v.abs_diff(2250) <= 4), "the firmware's watcher tolerates 4 lines");
}
