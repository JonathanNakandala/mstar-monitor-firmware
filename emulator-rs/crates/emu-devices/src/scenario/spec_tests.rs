//! Tests of the spec parser.

use super::spec::Spec;

#[test]
fn the_embedded_spec_parses_and_every_row_is_proposed() {
    let spec = Spec::embedded().unwrap();
    assert_eq!(
        spec.registers.len(),
        97,
        "spec 1.5.0: 76 + 14 registers of overlay 005 + 7 EDID base registers of overlay 006"
    );
    assert_eq!(spec.scenarios.len(), 12, "10 rows + 2 audio gate rows");
    assert!(spec.scenarios.iter().all(|s| s.status == "proposed"));
}

#[test]
fn the_option_defaults_are_the_specs_timing_model() {
    let spec = Spec::embedded().unwrap();
    let t = |k: &str| spec.timing[k];
    let o = super::Options::default();
    assert_eq!(o.rearm_ticks, Some(t("frame_ticks")));
    assert_eq!(o.phase_ticks, [t("unplug_tick"), t("replug_tick")]);
    assert_eq!(o.switch_at, t("source_switch_tick"));
    assert_eq!(
        (o.varying_half_period, u32::from(o.varying_delta)),
        (t("varying_half_period_ticks"), t("varying_delta_lines"))
    );
}

#[test]
fn receiver_addresses_follow_the_offset_functions() {
    let spec = Spec::embedded().unwrap();
    let flags = spec.register("hdmi.rx_pkt_flags").unwrap();
    assert_eq!(spec.byte_of(flags, 0, 0), 0xA02E_6004);
    assert_eq!(spec.byte_of(flags, 1, 0), 0xA02E_6404);
    let absent = spec.register("dp.sdp_absent").unwrap();
    assert_eq!(spec.byte_of(absent, 1, 0), 0xA02C_5038);
    let avi = spec.register("hdmi.rx_avi").unwrap();
    assert_eq!(spec.byte_of(avi, 0, 2), 0xA02E_6104);
    let lock = spec.register("hdmi.phy_lock").unwrap();
    assert_eq!(spec.byte_of(lock, 1, 0), spec.byte_of(lock, 0, 0) + 0x600);
}

#[test]
fn acknowledge_ports_come_from_the_written_by_notes() {
    let spec = Spec::embedded().unwrap();
    let ev = spec.register("hdmi.rx_ev_264").unwrap();
    assert_eq!(ev.write_mask, Some(0x4444));
    let st = spec.register("hdmi.rx_status_380").unwrap();
    assert_eq!(spec.byte_of_handle(st, 0, st.write_handles[0]), 0xA02E_0705);
}
