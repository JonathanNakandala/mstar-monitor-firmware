//! `emu source`, `emu run --source`, and the equivalence goldens of the source lowering. The default tier needs no
//! firmware; the ignored tier boots the Dell stock dump (`firmware-library/UP2718Q-full-1.bin`, skipped when absent).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, emu_dell, have_registers, scratch, stderr_of, stdout, synthetic_flash};
use emu_devices::inputsignal::displayport_4k60;
use emu_devices::scenario::{Options, Scenario};
use emu_source::{DpLink, DpRate, SignalState, Timing, dp_rows};

const PLUG_UNPLUG: &str = r#"{"schema":"emu.source/1","board":"dell-up2718q",
 "devices":{"pc":{"kind":"pc","link":"dp"}},"ports":{"dp1":"pc"},"signals":{"uhd":{"timing":"cta:97"}},
 "timeline":[{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":8000},"do":"unplug","port":"dp1"}]}"#;

const H_PERIOD: u32 = 0xA026_0880;

fn h_period_of(rows: impl Iterator<Item = (u32, u8)>) -> u16 {
    rows.filter(|r| r.0 & !1 == H_PERIOD).fold(0, |v, r| v | u16::from(r.1) << (8 * (r.0 & 1)))
}

fn write(name: &str, text: &str) -> std::path::PathBuf {
    let path = scratch(name).join("source.json");
    std::fs::write(&path, text).unwrap();
    path
}

#[test]
fn the_dp_4k60_state_lowers_to_the_rows_of_the_existing_overlay_except_the_h_period() {
    let want = displayport_4k60();
    let state = SignalState::new(Timing::named("cta:97", "t").unwrap());
    let got = dp_rows(&state, &DpLink { rate: DpRate::Hbr2, lanes: 4 }).unwrap();
    assert_eq!(got.len(), want.len());
    for (g, w) in got.iter().zip(&want) {
        assert_eq!(g.address, w.address);
        if g.address & !1 != H_PERIOD {
            assert_eq!((g.value, format!("{:?}", g.tag)), (w.value, format!("{:?}", w.tag)), "{:#x}", g.address);
        }
    }
    // The overlay's constant 0x8200 reads 83 Hz on the info page; the lowering computes it from the line rate.
    assert_eq!(h_period_of(got.iter().map(|r| (r.address, r.value))), 0x82C7);
}

#[test]
fn the_cli_prints_the_same_rows_as_the_overlay() {
    let file = write("src_rows", PLUG_UNPLUG);
    let o = emu(&["source", "lower", file.to_str().unwrap(), "--at", "100", "--port", "dp1"]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(lines.len(), displayport_4k60().len());
    for (line, row) in lines.iter().zip(displayport_4k60()).filter(|(_, r)| r.address & !1 != H_PERIOD) {
        assert!(line.starts_with(&format!("{:#010x} {:#04x} {:?} ", row.address, row.value, row.tag)), "{line}");
    }
    let after = stdout(&emu(&["source", "lower", file.to_str().unwrap(), "--at", "8000", "--port", "dp1"]));
    assert!(after.contains("serves no rows"), "{after}");
}

/// FNV-1a 64 over the Debug text of a plan: a fingerprint of everything a row serves, pinned below.
fn fingerprint(text: &str) -> u64 {
    text.bytes().fold(0xcbf2_9ce4_8422_2325, |h, b| (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3))
}

#[test]
fn the_twelve_scenario_rows_keep_identical_bytes() {
    let ids = [
        "hdmi_1080p60_rgb",
        "hdmi_4k60_ycbcr444",
        "hdmi_4k60_ycbcr420",
        "hdmi_4k30_rgb",
        "hdmi_hdr10_infoframe",
        "hdmi_freesync",
        "hdmi_unplug_replug",
        "source_switch_dp_to_hdmi",
        "dp_hdr10",
        "dp_freesync",
        "hdmi_audio_lpcm",
        "hdmi_audio_nonpcm",
    ];
    let got: Vec<(usize, u64)> = ids
        .iter()
        .map(|id| {
            let s = Scenario::from_embedded(&[id], &Options::default()).unwrap();
            (s.plan().owned().len(), fingerprint(&format!("{:?}", s.plan())))
        })
        .collect();
    assert_eq!(got, PINNED, "a scenario row changed: (owned bytes, plan fingerprint) per row in the order of `ids`");
}

/// Recorded values: a change here means that a scenario now serves something else.
const PINNED: [(usize, u64); 12] = [
    (965, 14_480_940_754_975_423_361),
    (965, 9_358_157_438_518_536_937),
    (965, 7_798_497_273_733_320_405),
    (965, 14_800_918_987_677_693_582),
    (965, 13_028_905_785_199_115_557),
    (965, 1_236_519_719_241_109_293),
    (965, 5_057_955_981_843_967_216),
    (1003, 7_671_943_314_130_351_108),
    (47, 8_543_545_620_579_341_144),
    (48, 15_193_645_802_645_184_020),
    (965, 6_086_244_663_248_223_375),
    (965, 1_855_588_719_829_518_948),
];

#[test]
fn check_explain_and_list_name_the_events_and_the_gaps() {
    let file = write("src_check", PLUG_UNPLUG);
    let f = file.to_str().unwrap();
    let check = stdout(&emu(&["source", "check", f]));
    assert!(check.contains("2 board events to post on dell-up2718q") && check.contains("source_plug_dp1"), "{check}");
    let lowered = stdout(&emu(&["source", "lower", f]));
    assert!(lowered.contains(r#""event":"source_unplug_dp1""#) && lowered.contains("emu.events/1"), "{lowered}");
    let explain = stdout(&emu(&["source", "explain", f]));
    assert!(
        explain.contains("port dp1 (the firmware's mDP): located")
            && explain.contains("port hdmi1 (the firmware's HDMI 1): located"),
        "{explain}"
    );
    let list = stdout(&emu(&["source", "list"]));
    assert!(list.contains("source map ktc-m27p20p: dp1 located") && list.contains("synthetic_uhd60_hdr"), "{list}");
}

#[test]
fn errors_exit_2_and_name_the_path() {
    let bad = write("src_bad", &PLUG_UNPLUG.replace("\"ticks\":8000", "\"ticks\":8000,\"x\":1"));
    let o = emu(&["source", "check", bad.to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(stderr_of(&o).contains("$.timeline[1].at") || stderr_of(&o).contains("$.timeline[1]"), "{}", stderr_of(&o));
    let ddc = PLUG_UNPLUG.replace(
        r#"{"at":{"ticks":8000},"do":"unplug","port":"dp1"}"#,
        r#"{"at":{"ticks":8000},"do":"ddc","port":"dp1","payload":[3,16,0,50]}"#,
    );
    let o = emu(&["source", "check", write("src_ddc", &ddc).to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(stderr_of(&o).contains("allow_writes"), "{}", stderr_of(&o));
    let other = PLUG_UNPLUG.replace("dell-up2718q", "hp-u28");
    let o = emu(&["source", "check", write("src_hp", &other).to_str().unwrap()]);
    assert!(code(&o) == 2 && stderr_of(&o).contains("has no source map"), "{}", stderr_of(&o));
}

#[test]
fn run_source_is_refused_with_signal_or_events_and_without_ticks() {
    for extra in [vec!["--signal", "dp4k60"], vec!["--events", "e.json"]] {
        let mut args = vec!["run", "x.bin", "--ticks", "10", "--source", "s.json"];
        args.extend(extra);
        assert_eq!(code(&emu(&args)), 2);
    }
    assert_eq!(code(&emu(&["run", "x.bin", "--steps", "10", "--source", "s.json"])), 2);
}

#[test]
fn a_bad_source_file_is_refused_before_the_boot() {
    if !have_registers() {
        return;
    }
    let dir = scratch("src_run_bad");
    let flash = synthetic_flash(&dir);
    let file = dir.join("s.json");
    std::fs::write(&file, PLUG_UNPLUG.replace(r#""timing":"cta:97""#, r#""timing":"cta:97","depth":16"#)).unwrap();
    let o = emu_dell(&[
        "run",
        flash.to_str().unwrap(),
        "--ticks",
        "10",
        "--limit",
        "1000",
        "--source",
        file.to_str().unwrap(),
    ]);
    assert_eq!(code(&o), 2, "{}", stderr_of(&o));
    assert!(stderr_of(&o).contains("Gbit/s"), "{}", stderr_of(&o));
}

mod firmware {
    use emu_machine::cache::{self, BootTarget};
    use emu_machine::events::Schedule;
    use emu_machine::{Machine, RunEnd, Session};
    use emu_source::{SourceFile, embedded_map, lower_events};

    const UI: u32 = 0x46_E088;

    fn image() -> Option<Vec<u8>> {
        emu_core::dump::read(emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
    }

    fn run(m: &mut Machine, snap: &[u8], file: &str, ticks: u32) -> (RunEnd, Option<u32>, u64, u8) {
        m.restore(snap).unwrap();
        let f = SourceFile::parse(file).unwrap();
        let map = embedded_map(&f.board).unwrap().unwrap();
        let json = lower_events(&f, &map).unwrap().events_json(&map.board);
        m.attach_events(&Schedule::parse(&json, &m.board().id, &m.board().events).unwrap()).unwrap();
        let mut s = Session::attach(m, false).unwrap();
        let end = s.run(m, ticks).unwrap();
        let ui = m.read_memory(UI, 1).unwrap()[0];
        (end, s.standby_calls().first().copied(), m.cpu.icount, ui)
    }

    fn timeline(entries: &str) -> String {
        format!(
            r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"pc":{{"kind":"pc","link":"dp"}}}},"ports":{{"dp1":"pc"}},
            "signals":{{"uhd":{{"timing":"cta:97"}}}},"timeline":[{entries}]}}"#
        )
    }

    #[test]
    #[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
    fn a_plugged_dp_4k60_source_reaches_the_evt2_numbers() {
        let Some(image) = image() else { return };
        let mut m = cache::booted(&image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
        let snap = m.snapshot();
        let plug = r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"}"#;
        // held source: the picture state (UI 0x10) and no standby
        let (end, standby, _, ui) = run(&mut m, &snap, &timeline(plug), 20_000);
        assert_eq!((end, standby, ui), (RunEnd::Time, None, 0x10));
        // plug 0 / unplug 8,000: the recorded numbers (standby at tick 27,208, icount 340,754,960)
        let both = format!(r#"{plug},{{"at":{{"ticks":8000}},"do":"unplug","port":"dp1"}}"#);
        let (end, standby, icount, _) = run(&mut m, &snap, &timeline(&both), 48_000);
        assert_eq!((end, standby, icount), (RunEnd::Standby, Some(27_134), 340_566_960));
        // lock lost at 9,000 and regained at 9,100: no standby
        let blip = format!(
            r#"{plug},{{"at":{{"ticks":9000}},"do":"blank","port":"dp1"}},{{"at":{{"ticks":9100}},"do":"plug","port":"dp1","signal":"uhd"}}"#
        );
        let (end, standby, _, ui) = run(&mut m, &snap, &timeline(&blip), 45_000);
        assert_eq!((end, standby, ui), (RunEnd::Time, None, 0x10));
        // a hot-plug shorter than the no-signal countdown: no standby either
        let hot = format!(r#"{plug},{{"at":{{"ticks":9000}},"do":"hotplug","port":"dp1","gap_ticks":400}}"#);
        let (end, standby, _, _) = run(&mut m, &snap, &timeline(&hot), 45_000);
        assert_eq!((end, standby), (RunEnd::Time, None), "a 400 tick hot-plug is shorter than the no-signal countdown");
    }
}
