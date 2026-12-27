//! `emu source edid`, rows on plug events through the CLI, the host verbs (S5) and, in the ignored tier, a Dell run
//! that changes mode, reads EDID blocks and sends a DDC/CI read through the emulator's own `DdcHost`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, scratch, stderr_of, stdout};
use emu_source::{build_edid, preset};

fn write(name: &str, text: &str) -> std::path::PathBuf {
    let path = scratch(name).join("source.json");
    std::fs::write(&path, text).unwrap();
    path
}

const MODE: &str = r#"{"schema":"emu.source/1","board":"dell-up2718q",
 "devices":{"pc":{"kind":"pc","link":"dp"},"tv":{"kind":"console","link":"hdmi"}},"ports":{"dp1":"pc","hdmi1":"tv"},
 "signals":{"uhd":{"timing":"cta:97"},"fhd":{"timing":"cta:16","depth":10}},
 "timeline":[{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},
  {"at":{"ticks":500},"do":"mode","port":"dp1","signal":"fhd"},
  {"at":{"ticks":600},"do":"plug","port":"hdmi1","signal":"fhd"},
  {"at":{"ticks":700},"do":"host_read","port":"hdmi1","what":"edid","blocks":[0,1]},
  {"at":{"ticks":800},"do":"edid_change","port":"dp1","preset":"synthetic_fhd","pulse_ticks":40},
  {"at":{"ticks":900},"do":"ddc","port":"dp1","payload":["0x01","0x10"]}]}"#;

#[test]
fn edid_command_prints_counts_and_checksums_and_no_vendor_strings() {
    let o = emu(&["source", "edid", "--preset", "synthetic_uhd60"]);
    assert_eq!(code(&o), 0, "{}", stderr_of(&o));
    let text = stdout(&o);
    for want in ["256 bytes, 2 blocks", "checksums [ok, ok]", "3840x2160 60.00 Hz", "CTA VICs [97, 16, 4]", "valid"] {
        assert!(text.contains(want), "{want} in {text}");
    }
    assert!(!text.contains("SYN") && !text.to_ascii_lowercase().contains("serial"), "{text}");
    let o = emu(&["source", "edid", "--preset", "nope"]);
    assert!(code(&o) == 2 && stderr_of(&o).contains("synthetic_fhd"), "{}", stderr_of(&o));
    assert_eq!(code(&emu(&["source", "edid"])), 2);
}

#[test]
fn edid_command_validates_a_file_and_exits_2_when_it_is_damaged() {
    let mut bytes = build_edid(&preset("synthetic_fhd").unwrap()).unwrap();
    let dir = scratch("src3_edid");
    let good = dir.join("good.bin");
    std::fs::write(&good, &bytes).unwrap();
    assert_eq!(code(&emu(&["source", "edid", good.to_str().unwrap()])), 0);
    bytes[5] ^= 0x40;
    let bad = dir.join("bad.bin");
    std::fs::write(&bad, &bytes).unwrap();
    let o = emu(&["source", "edid", bad.to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(stdout(&o).contains("checksums [bad, ok]") && stderr_of(&o).contains("not a valid EDID"), "{}", stdout(&o));
}

#[test]
fn edid_command_serves_blocks_through_the_models() {
    for (port, model) in [("dp1", "SoC EDID SRAM"), ("hdmi2", "I2C bus model")] {
        let o =
            emu(&["source", "edid", "--preset", "synthetic_uhd60", "--port", port, "--blocks", "0", "--blocks", "1"]);
        assert_eq!(code(&o), 0, "{}", stderr_of(&o));
        let text = stdout(&o);
        assert!(text.contains(model) && text.contains("256 bytes served, identical"), "{text}");
    }
    let o = emu(&["source", "edid", "--preset", "synthetic_uhd60", "--port", "hdmi1", "--blocks", "2"]);
    assert_eq!(code(&o), 2, "block 2 is beyond a 24C02 part");
    assert!(stderr_of(&o).contains("beyond the 256 byte part"), "{}", stderr_of(&o));
}

#[test]
fn lowering_prints_rows_on_the_entries_and_the_receiver_rows_of_an_hdmi_port() {
    let file = write("src3_lower", MODE);
    let f = file.to_str().unwrap();
    let o = emu(&["source", "lower", f]);
    assert_eq!(code(&o), 0, "{}", stderr_of(&o));
    let json: serde_json::Value = serde_json::from_str(stdout(&o).trim()).unwrap();
    let events = json["events"].as_array().unwrap();
    let names: Vec<(u64, &str, bool)> = events
        .iter()
        .map(|e| (e["at"]["ticks"].as_u64().unwrap(), e["event"].as_str().unwrap(), e.get("rows").is_some()))
        .collect();
    assert_eq!(
        names,
        [
            (0, "source_plug_dp1", true),
            (500, "source_plug_dp1", true),
            (600, "source_plug_dp1", true),
            (800, "cable_unplug_dp1", false),
            (840, "cable_plug_dp1", false)
        ]
    );
    let hdmi = stdout(&emu(&["source", "lower", f, "--at", "650", "--port", "hdmi1"]));
    assert!(hdmi.contains("0xa02e6055 0x05") && hdmi.contains("general control packet"), "{hdmi}");
    assert!(hdmi.lines().count() > 30, "{hdmi}");
}

#[test]
fn host_verbs_are_listed_in_explain_and_ddc_writes_stay_refused() {
    let file = write("src3_explain", MODE);
    let text = stdout(&emu(&["source", "explain", file.to_str().unwrap()]));
    assert!(text.contains("host_read hdmi1") && text.contains("ddc dp1"), "{text}");
    let write_msg = MODE.replace(r#"["0x01","0x10"]"#, r#"["0x03","0x10",0,50]"#);
    let o = emu(&["source", "check", write("src3_write", &write_msg).to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(stderr_of(&o).contains("allow_writes"), "{}", stderr_of(&o));
    let insns = MODE.replace(r#"{"at":{"ticks":900},"do":"ddc""#, r#"{"at":{"insns":900},"do":"ddc""#);
    let o = emu(&["source", "check", write("src3_insns", &insns).to_str().unwrap()]);
    assert_eq!(code(&o), 2, "{}", stderr_of(&o));
}

mod firmware {
    use super::{MODE, code, emu, scratch, stderr_of};

    #[test]
    #[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
    fn a_dell_run_does_mode_changes_edid_reads_and_a_ddc_read() {
        let Some(image) = emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin") else { return };
        let dir = scratch("src3_run");
        let file = dir.join("source.json");
        std::fs::write(&file, MODE).unwrap();
        let o =
            emu(&["run", image.to_str().unwrap(), "--cache", "--ticks", "3000", "--source", file.to_str().unwrap()]);
        assert_eq!(code(&o), 0, "{}", stderr_of(&o));
        let err = stderr_of(&o);
        assert!(
            err.contains("host_read hdmi1 at 700 ticks: blocks [0, 1]") && err.contains("checksums [ok, ok]"),
            "{err}"
        );
        assert!(err.contains("edid_change dp1 at 800 ticks: now presenting synthetic_fhd"), "{err}");
        assert!(err.contains("ddc dp1 at 900 ticks: sent [01, 10] ended replied"), "{err}");
    }
}
