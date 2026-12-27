//! Unit and golden tests of the scenario module: rows resolve to the bytes the spec's addressing gives, latches behave as
//! the firmware expects, the timeline steps, every row builds and stays `proposed`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use super::*;
use emu_bus::LatchView;
use std::collections::BTreeMap;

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

pub(super) fn run(ids: &[&str], opts: &Options) -> (Spec, ScenarioHandle) {
    let spec = Spec::embedded().unwrap();
    let handle = Scenario::new(&spec, ids, opts).unwrap().start();
    (spec, handle)
}

fn reg_byte(spec: &Spec, id: &str, rx: u32, k: u32) -> u32 {
    spec.byte_of(spec.register(id).unwrap(), rx, k)
}

pub(super) fn read(h: &ScenarioHandle, addr: u32, size: u32) -> u32 {
    h.borrow_mut().read(addr, size, &Latched::default()).unwrap()
}

#[test]
fn the_1080p60_row_serves_the_spec_values_at_the_spec_addresses() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_clk_count", 0, 0), 2), 0x0630);
    assert_eq!(read(&h, 0xA02E_04F0, 2), 0x0630, "handle 0x170278 is byte 0xA02E04F0");
    assert_eq!(read(&h, reg_byte(&spec, "pm.cable_hdmi0", 0, 0), 1), 0);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.phy_lock", 0, 0), 1), 0x40);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.phy_171202", 0, 0), 1), 1);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_timing0", 0, 0), 2), 0x780);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 3), 1), 0x10, "PB4 carries VIC 16");
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_ratio40", 0, 0), 1), 0);
    // The receiver defaults the pair check needs.
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.phy_171066", 0, 0), 1) & 0x40, 0x40);
}

#[test]
fn the_avi_flag_and_the_event_are_one_shot_until_acknowledged() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options { level_event: false, ..Options::default() });
    let flags = reg_byte(&spec, "hdmi.rx_pkt_flags", 0, 0);
    assert_eq!(read(&h, flags, 2), 0x0008);
    assert_eq!(read(&h, flags, 2), 0x0008, "a read does not clear");
    h.borrow_mut().write(flags, 2, 0xFFFF);
    assert_eq!(read(&h, flags, 2), 0);
    let event = reg_byte(&spec, "hdmi.rx_ev_264", 0, 0);
    assert_eq!(read(&h, event, 2) & 0x8888, 0x8888);
    h.borrow_mut().write(event, 2, 0x4444);
    assert_eq!(read(&h, event, 2), 0);
}

#[test]
fn by_default_a_source_repeats_its_packets_every_frame() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let flags = reg_byte(&spec, "hdmi.rx_pkt_flags", 0, 0);
    h.borrow_mut().write(flags, 2, 0xFFFF);
    assert_eq!(read(&h, flags, 2), 0);
    h.borrow_mut().advance_to(16);
    assert_eq!(read(&h, flags, 2), 0, "not before the frame is over");
    h.borrow_mut().advance_to(17);
    assert_eq!(read(&h, flags, 2), 8, "the AVI InfoFrame of the next frame (spec timing_model frame_ticks 17)");
}

#[test]
fn rearming_repeats_the_packet_flags_but_not_the_event() {
    let opts = Options { rearm_ticks: Some(10), level_event: false, ..Options::default() };
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &opts);
    let (flags, event) = (reg_byte(&spec, "hdmi.rx_pkt_flags", 0, 0), reg_byte(&spec, "hdmi.rx_ev_264", 0, 0));
    h.borrow_mut().write(flags, 2, 0xFFFF);
    h.borrow_mut().write(event, 2, 0x4444);
    for _ in 0..10 {
        h.borrow_mut().on_tick();
    }
    assert_eq!(read(&h, flags, 2), 8);
    assert_eq!(read(&h, event, 2), 0);
}

#[test]
fn plan_46_the_event_is_a_level_and_the_capture_serves_its_htotal() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let event = reg_byte(&spec, "hdmi.rx_ev_264", 0, 0);
    for _ in 0..3 {
        assert_eq!(read(&h, event, 2) & 0x8888, 0x8888, "every poller sees it");
        h.borrow_mut().write(event, 2, 0x4444);
    }
    assert_eq!(read(&h, 0xA026_14A0, 2), 2199, "capture h-total register of HDMI 1");
    let (_, h2) = run(&["hdmi_1080p60_rgb"], &Options { rx: 1, ..Options::default() });
    assert_eq!(read(&h2, 0xA026_18A0, 2), 2199, "HDMI 2 at its capture base");
}

#[test]
fn the_4k60_row_sets_the_ratio_bit_and_moves_the_capture_rows() {
    let (spec, h) = run(&["hdmi_4k60_ycbcr444"], &Options::default());
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_ratio40", 0, 0), 1), 8);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 0), 1), 0x40);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 1), 1), 0x80);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 3), 1), 0x61);
    // The DP 4K rows at 0xA026087C (vtotal 2250) reappear at the HDMI 1 capture base.
    assert_eq!(read(&h, 0xA026_087C + 0xC00, 2), 2250);
    assert_eq!(read(&h, 0xA026_0840 + 0xC00, 1), 0x02);
    // A ratio-40 link has the firmware's pixel factor 2 (rec+0x5d), so h end = 3840 / 2 - 1 and the h total register
    // is 4400 / 2 - 1: the firmware reads width 3840 and htotal 4399.
    assert_eq!(read(&h, 0xA026_0854 + 0xC00, 2), 1919);
    assert_eq!(read(&h, 0xA026_14A0, 2), 2199);
}

#[test]
fn hdmi_2_shifts_the_registers_by_the_spec_offsets() {
    let opts = Options { rx: 1, ..Options::default() };
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &opts);
    let a = reg_byte(&spec, "hdmi.rx_clk_count", 1, 0);
    assert_eq!(a, 0xA02E_04F0 + 0x400);
    assert_eq!(read(&h, a, 2), 0x0630);
    assert_eq!(read(&h, 0xA000_090C, 1), 0, "pin of HDMI 2");
    assert_eq!(read(&h, 0xA026_087C + 0x1000, 2), 1125, "capture base 0xA0261800");
    assert!(h.borrow().plan().owned().contains(&0xA000_090C));
}

#[test]
fn the_overlays_compose_on_the_base_row() {
    let (spec, h) = run(&["hdmi_hdr10_infoframe", "hdmi_freesync"], &Options::default());
    assert_eq!(h.borrow().plan().rows, ["hdmi_1080p60_rgb", "hdmi_hdr10_infoframe", "hdmi_freesync"]);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 1), 1), 0xC0, "C = 3 or-ed into PB2");
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_avi", 0, 2), 1), 0x60, "EC = 6 or-ed into PB3");
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_pkt_flags2", 0, 0), 2), 0x4000);
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_pkt_flags", 0, 0), 2), 0x000C);
    let spd: Vec<u32> = (0..6).map(|k| read(&h, reg_byte(&spec, "hdmi.rx_spd", 0, k), 1)).collect();
    assert_eq!(spd, [0x1A, 0, 0, 0, 0, 1]);
    let drm: Vec<u32> = (0..2).map(|k| read(&h, reg_byte(&spec, "hdmi.rx_drm", 0, k), 1)).collect();
    assert_eq!(
        drm,
        [2, 0],
        "EOTF 2, descriptor id 0 (static metadata type 1); the descriptor bytes are [U], not served"
    );
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_drm", 0, 5), 1), 0);
}

#[test]
fn unplug_and_replug_follow_the_timeline() {
    let (spec, h) = run(&["hdmi_unplug_replug"], &Options::default());
    let (pin, lock) = (reg_byte(&spec, "pm.cable_hdmi0", 0, 0), reg_byte(&spec, "hdmi.phy_lock", 0, 0));
    let (st, ev) = (reg_byte(&spec, "hdmi.rx_status_380", 0, 0), reg_byte(&spec, "hdmi.rx_ev_264", 0, 0));
    assert_eq!((read(&h, pin, 1), read(&h, lock, 1)), (0, 0x40), "plugged at the start");
    h.borrow_mut().advance_to(8000);
    assert_eq!((read(&h, pin, 1), read(&h, lock, 1)), (1, 0), "unplugged");
    assert_eq!(read(&h, st, 1), 8, "status bit 3 pulses at the transition");
    assert_eq!(read(&h, ev, 2), 0, "packets and events are gone");
    h.borrow_mut().write(0xA02E_0705, 1, 0x08);
    assert_eq!(read(&h, st, 1), 0, "acknowledged through 0x170383");
    h.borrow_mut().advance_to(12_000);
    assert_eq!((read(&h, pin, 1), read(&h, lock, 1)), (0, 0x40), "replugged");
    assert_eq!(read(&h, ev, 2) & 0x8888, 0x8888, "event again at replug");
    assert_eq!(read(&h, reg_byte(&spec, "hdmi.rx_pkt_flags", 0, 0), 2), 8, "new AVI after replug");
}

#[test]
fn the_source_switch_detaches_the_dp_overlay_at_its_tick() {
    let (_, h) = run(&["source_switch_dp_to_hdmi"], &Options::default());
    assert!(!h.borrow_mut().advance_to(11_999).detach_dp);
    assert!(h.borrow_mut().advance_to(12_000).detach_dp);
    assert_eq!(read(&h, 0xA02E_04F0, 2), 0x0630, "the HDMI row is plugged at the switch");
}

#[test]
fn the_dp_hdr_row_pages_the_packet_window() {
    let (spec, h) = run(&["dp_hdr10"], &Options::default());
    assert!(h.borrow().plan().paged.is_some());
    let (page, absent, data0) = (0xA02C_5020, 0xA02C_5038, 0xA02C_5040);
    let at = |p: u8| {
        let mut l = Latched::default();
        l.0.insert(page, p);
        let mut c = h.borrow_mut();
        (c.read(absent, 1, &l).unwrap(), c.read(data0, 1, &l).unwrap(), c.read(data0 + 1, 1, &l).unwrap())
    };
    assert_eq!(at(6), (0, 2, 0), "page 6 holds the DRM packet: EOTF 2, descriptor id 0");
    assert_eq!(at(5).0, 0, "page 5 holds the VSC");
    assert_eq!(at(9), (1, 0, 0), "page 9 (SPD) has no packet");
    assert_eq!(at(0x16).0, 0, "only the low nibble selects");
    assert_eq!(read(&h, reg_byte(&spec, "dp.msa_misc", 1, 0), 1), 0x21);
    assert_eq!(read(&h, 0xA02C_3CB8, 1), 0x21);
    assert_eq!(read(&h, 0xA02C_3CB9, 1), 0);
}

#[test]
fn the_dp_freesync_row_flags_dpcd_and_varies_the_vtotal() {
    let opts = Options { varying_half_period: 20, varying_delta: 2, ..Options::default() };
    let (_, h) = run(&["dp_freesync"], &opts);
    assert_eq!(read(&h, 0xA000_52C0, 1), 0x80, "DPCD 0x107 of receiver 1");
    assert_eq!(read(&h, 0xA02C_3CD4, 2), 2250);
    for _ in 0..20 {
        h.borrow_mut().on_tick();
    }
    assert_eq!(read(&h, 0xA02C_3CD4, 2), 2252);
    for _ in 0..20 {
        h.borrow_mut().on_tick();
    }
    assert_eq!(read(&h, 0xA02C_3CD4, 2), 2250);
}

#[test]
fn every_row_builds_and_names_what_it_does_not_serve() {
    let spec = Spec::embedded().unwrap();
    for row in &spec.scenarios {
        let s = Scenario::new(&spec, &[row.id.as_str()], &Options::default()).unwrap();
        assert_eq!(s.status(), "proposed", "{}", row.id);
        assert!(!s.plan().owned().is_empty(), "{}", row.id);
        for note in &s.plan().ignored {
            assert!(
                note.contains("not a register") || note.contains("nothing is served") || note.contains("no number"),
                "{note}"
            );
        }
    }
    assert!(Scenario::new(&spec, &["no_such_row"], &Options::default()).is_err());
}

#[test]
fn reads_that_touch_no_scenario_byte_fall_through() {
    let (_, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    assert_eq!(h.borrow_mut().read(0xA000_0000, 4, &Latched::default()), None);
}

#[test]
fn a_wide_read_mixes_scenario_bytes_with_latched_ones() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let a = reg_byte(&spec, "hdmi.rx_clk_count", 0, 0);
    let mut l = Latched::default();
    l.0.insert(a + 2, 0xAB);
    assert_eq!(h.borrow_mut().read(a, 4, &l), Some(0x00AB_0630));
}

#[test]
fn the_log_records_each_served_byte_with_its_row_and_tag() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let a = reg_byte(&spec, "hdmi.rx_clk_count", 0, 0);
    read(&h, a, 2);
    read(&h, a, 2);
    let c = h.borrow();
    let e = &c.log().entries()[&a];
    assert_eq!((e.origin.register.as_str(), e.origin.row.as_str()), ("hdmi.rx_clk_count", "hdmi_1080p60_rgb"));
    assert_eq!((e.reads, e.status), (2, "proposed"));
    assert!(c.log().report().contains("hdmi.rx_clk_count (hdmi_1080p60_rgb)"));
}

#[test]
fn spec_listed_registers_without_a_row_value_read_the_latch_and_are_logged_as_such() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let signal_chk = reg_byte(&spec, "hdmi.phy_misc", 0, 0);
    assert!(h.borrow().owned().contains(&signal_chk), "accepted by strict mode");
    let mut l = Latched::default();
    l.0.insert(signal_chk, 0x5A);
    assert_eq!(h.borrow_mut().read(signal_chk, 1, &l), Some(0x5A));
    let c = h.borrow();
    assert_eq!(c.log().entries()[&signal_chk].status, STATUS_LISTED);
    assert!(!c.never_read().iter().any(|(a, _)| *a == signal_chk));
}

#[test]
fn input_registers_without_a_row_value_are_constants_and_a_latch_with_a_default_reads_it_until_written() {
    let (spec, h) = run(&["hdmi_1080p60_rgb"], &Options::default());
    let chk = reg_byte(&spec, "hdmi.phy_17104e", 0, 0);
    let mut l = Latched::default();
    l.0.insert(chk, 0x5A);
    assert_eq!(h.borrow_mut().read(chk, 1, &l), Some(0), "an input register is the receiver's, not the latch");
    let ctl = reg_byte(&spec, "hdmi.phy_ctl", 0, 0);
    assert_eq!(h.borrow_mut().read(ctl, 1, &Latched::default()), Some(1), "spec default 1");
    h.borrow_mut().write(ctl, 1, 0x80);
    l.0.insert(ctl, 0x80);
    assert_eq!(h.borrow_mut().read(ctl, 1, &l), Some(0x80), "after a write it is the latch");
    // The other receivers and the masked register of the active one.
    let rx1 = reg_byte(&spec, "hdmi.phy_lock", 1, 0);
    assert_eq!(read(&h, rx1, 1), 0, "a receiver with no source reads 0");
    let k = reg_byte(&spec, "hdmi.phy_17107e", 0, 0);
    l.0.insert(k, 0x0F);
    assert_eq!(h.borrow_mut().read(k, 1, &l), Some(0x4F), "default 0x40 on the named bits 6:4, the latch on the rest");
}

#[test]
fn a_packet_window_is_owned_whole_with_zero_for_the_bytes_a_row_leaves_out() {
    let (spec, h) = run(&["hdmi_4k30_rgb"], &Options::default());
    let avi = |k| reg_byte(&spec, "hdmi.rx_avi", 0, k);
    assert_eq!(read(&h, avi(3), 1), 0x5F, "PB4: VIC 95");
    assert!(h.borrow().owned().contains(&avi(1)), "PB2 is not in the row but is in the window");
    assert_eq!(read(&h, avi(1), 1), 0);
    assert_eq!(read(&h, avi(12), 1), 0, "the 13th payload byte");
    assert!(!h.borrow().owned().contains(&avi(13)), "one past the window");
}
