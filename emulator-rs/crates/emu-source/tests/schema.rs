//! `emu.source/1` parsing, validation errors, timeline states and the DDC write policy.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_source::{Action, Clock, PortState, SourceFile};

const BASE: &str = r#"{"schema":"emu.source/1","board":"dell-up2718q",
 "devices":{"pc_dp":{"kind":"pc","link":"dp","dp":{"version":"1.2","rate":"hbr2","lanes":4},"edid_read":true,"protected":true},
            "tv":{"kind":"console","link":"hdmi","hdmi":{"version":"2.0","scrambling":true}}},
 "ports":{"dp1":"pc_dp","hdmi1":"tv"},
 "signals":{"uhd60_rgb":{"timing":"cta:97","format":"rgb","depth":8,"colorimetry":"bt709","refresh_hz":60},
            "fhd60":{"timing":"cta:16"},
            "qhd_vrr":{"timing":{"hactive":2560,"vactive":1440,"htotal":2720,"vtotal":1481,"pixel_clock_khz":241500},
                       "depth":10,"vrr":{"kind":"freesync","min_hz":48,"max_hz":60}}},
 "timeline":[
  {"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd60_rgb"},
  {"at":{"ticks":9000},"do":"mode","port":"dp1","signal":"fhd60"},
  {"at":{"ticks":9100},"do":"host_read","port":"dp1","what":"edid","blocks":[0,1]},
  {"at":{"ticks":20000},"do":"ddc","port":"dp1","payload":["0x01","0x10"]},
  {"at":{"ticks":30000},"do":"hotplug","port":"dp1","gap_ticks":400},
  {"at":{"ticks":40000},"do":"unplug","port":"dp1"},
  {"at":{"ticks":50000},"do":"usb","host":"A","state":"attach"}]}"#;

fn with(replace: &str, by: &str) -> String {
    assert!(BASE.contains(replace), "{replace}");
    BASE.replacen(replace, by, 1)
}

fn error_of(text: &str) -> String {
    SourceFile::parse(text).unwrap_err().to_string()
}

#[test]
fn the_example_parses_and_is_deterministic() {
    let a = SourceFile::parse(BASE).unwrap();
    assert_eq!(a, SourceFile::parse(BASE).unwrap());
    assert_eq!(a.timeline.entries().len(), 7);
    assert_eq!(a.timeline.resolved().len(), 8, "the hotplug is expanded to an unplug and a plug");
    let plug = a.timeline.resolved().iter().find(|e| e.at == 30_400).unwrap();
    assert!(matches!(&plug.action, Action::Plug { signal, .. } if signal == "fhd60"), "the signal then on the port");
    assert!(a.protected_flag("dp1", "fhd60"), "the device flag is shown with the signal");
    assert!(!a.protected_flag("hdmi1", "fhd60"));
}

#[test]
fn states_follow_the_timeline() {
    let f = SourceFile::parse(BASE).unwrap();
    let at = |t| f.timeline.states_at(Clock::Ticks, t, &f.signals).get("dp1").cloned();
    let plugged = |s: &str| Some(PortState::Plugged { signal: s.to_owned(), blanked: false });
    assert_eq!(at(0), plugged("uhd60_rgb"));
    assert_eq!(at(8_999), plugged("uhd60_rgb"));
    assert_eq!(at(9_000), plugged("fhd60"));
    assert_eq!(at(30_000), Some(PortState::Unplugged));
    assert_eq!(at(30_399), Some(PortState::Unplugged));
    assert_eq!(at(30_400), plugged("fhd60"));
    assert_eq!(at(40_000), Some(PortState::Unplugged));
}

#[test]
fn errors_name_the_path() {
    assert!(
        error_of(&with("\"board\":\"dell-up2718q\",", "\"board\":\"dell-up2718q\",\"colour\":1,"))
            .starts_with("$.colour: unknown key")
    );
    assert!(error_of(&with("\"depth\":8", "\"depth\":9")).starts_with("$.signals.uhd60_rgb.depth:"));
    assert!(error_of(&with("\"do\":\"mode\"", "\"do\":\"morph\"")).starts_with("$.timeline[1].do: unknown verb"));
    assert!(
        error_of(&with("\"signal\":\"fhd60\"", "\"signal\":\"nope\"")).starts_with("$.timeline[1]: unknown signal")
    );
    assert!(
        error_of(&with("\"port\":\"dp1\",\"what\"", "\"port\":\"dp9\",\"what\""))
            .starts_with("$.timeline[2].port: port \"dp9\"")
    );
    assert!(error_of(&with("\"gap_ticks\":400", "\"gap_insns\":400")).starts_with("$.timeline[4].gap_ticks"));
    assert!(error_of(&with("\"hdmi1\":\"tv\"", "\"dp2\":\"tv\"")).starts_with("$.ports.dp2:"));
    assert!(error_of(&with("\"schema\":\"emu.source/1\"", "\"schema\":\"emu.source/2\"")).starts_with("$.schema"));
    assert!(
        error_of(&with("\"vrr\":{\"kind\":\"freesync\",\"min_hz\":48,\"max_hz\":60}", "\"vrr\":\"freesync\""))
            .starts_with("$.signals.qhd_vrr.vrr")
    );
    assert!(error_of(&with("\"timing\":\"cta:16\"", "\"timing\":\"cta:99\"")).contains("not in the cta table"));
    assert!(error_of(&with("\"ticks\":9000", "\"ticks\":9000,\"insns\":1")).contains("exactly one"));
}

#[test]
fn state_errors_are_precise() {
    let only = |entries: &str| {
        format!(
            r#"{{"schema":"emu.source/1","board":"b","devices":{{"d":{{"kind":"pc","link":"dp"}}}},"ports":{{"dp1":"d"}},"signals":{{"s":{{"timing":"cta:16"}},"v":{{"timing":"cta:16","vrr":{{"kind":"freesync","min_hz":48,"max_hz":60}}}}}},"timeline":[{entries}]}}"#
        )
    };
    let plug = r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"s"}"#;
    let e = error_of(&only(r#"{"at":{"ticks":5},"do":"unplug","port":"dp1"}"#));
    assert!(e.starts_with("$.timeline[0]: unplug: the port has no cable"), "{e}");
    let e = error_of(&only(&format!("{plug},{plug}")));
    assert!(e.contains("already plugged"), "{e}");
    let e = error_of(&only(&format!(
        r#"{plug},{{"at":{{"ticks":5}},"do":"blank","port":"dp1"}},{{"at":{{"ticks":6}},"do":"mode","port":"dp1","signal":"s"}}"#
    )));
    assert!(e.starts_with("$.timeline[2]: mode:"), "{e}");
    let e = error_of(&only(&format!(r#"{plug},{{"at":{{"ticks":5}},"do":"vrr_rate","port":"dp1","hz":50}}"#)));
    assert!(e.contains("outside the VRR range"), "{e}");
    let ok = only(&format!(
        r#"{plug},{{"at":{{"ticks":5}},"do":"blank","port":"dp1"}},{plug_again}"#,
        plug_again = r#"{"at":{"ticks":9},"do":"plug","port":"dp1","signal":"s"}"#
    ));
    SourceFile::parse(&ok).unwrap();
    let e = error_of(&only(&format!(r#"{plug},{{"at":{{"insns":5}},"do":"unplug","port":"dp1"}}"#)));
    assert!(e.contains("two clocks"), "{e}");
    let e = error_of(&only(r#"{"at":{"ticks":0},"do":"usb","host":"A","state":"detach"}"#));
    assert!(e.contains("already detached"), "{e}");
}

#[test]
fn ddc_writes_are_refused_unless_allowed() {
    let msg = |payload: &str, allow: &str| {
        format!(
            r#"{{"schema":"emu.source/1","board":"b",{allow}"devices":{{"d":{{"kind":"pc","link":"dp"}}}},"ports":{{"dp1":"d"}},"signals":{{"s":{{"timing":"cta:16"}}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"dp1","signal":"s"}},{{"at":{{"ticks":9}},"do":"ddc","port":"dp1","payload":{payload}}}]}}"#
        )
    };
    for read in ["[1,16]", "[\"0x07\"]", "[\"0xF3\",0,0]", "[\"0xf5\"]"] {
        SourceFile::parse(&msg(read, "")).unwrap();
    }
    for write in ["[3,16,0,50]", "[\"0xF0\",1]", "[\"0xf1\",1]", "[\"0xCC\",\"0xA8\"]", "[9]", "[\"0x99\"]"] {
        let e = error_of(&msg(write, ""));
        assert!(e.starts_with("$.timeline[1].payload: opcode") && e.contains("allow_writes"), "{e}");
        let f = SourceFile::parse(&msg(write, "\"allow_writes\":true,")).unwrap();
        assert!(f.allow_writes);
    }
    assert!(error_of(&msg("[]", "")).contains("1 to 32 bytes"));
    assert!(error_of(&msg("[300]", "")).contains("a byte"));
}

#[test]
fn signal_combinations_are_checked() {
    let sig = |body: &str| {
        format!(
            r#"{{"schema":"emu.source/1","board":"b","devices":{{}},"ports":{{}},"signals":{{"s":{{"timing":"cta:97",{body}}}}}}}"#
        )
    };
    assert!(error_of(&sig(r#""format":"ycbcr422","depth":16"#)).contains("4:2:2"));
    assert!(error_of(&sig(r#""format":"ycbcr444","depth":6"#)).contains("6 bit"));
    let f = SourceFile::parse(&sig(r#""hdr":"hdr10","refresh_hz":50"#)).unwrap();
    assert_eq!(f.warnings.len(), 2, "{:?}", f.warnings);
    assert!(f.warnings.iter().any(|w| w.contains("0.5 %")) && f.warnings.iter().any(|w| w.contains("8 bit")));
}
