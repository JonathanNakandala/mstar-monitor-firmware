//! The scenario files of the four coverage walks (`data/scenarios/dell_*.jsonl`): read-only DDC/CI, PIP/PBP with a
//! second source, OSD pages and languages, cable variants and input switching on the Dell UP2718Q.
//! Default tier (no boot, no dump): every file parses, has its header, expectations and a no-halt check, every `ddc` request is
//! on the read-only allow-list (Get VCP of a listed standard code, the timing report, a capabilities request; no `allow_writes`,
//! never `CC`, `F0`, `F1`, a set or a vendor code), no source document carries an HDR, HDCP or host-verb entry, and no request is
//! an op outside the walk set. Ignored tier: each file replays strictly through `emu test` on the stock dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod scenario_run;

use serde_json::Value;
use std::path::PathBuf;

const FILES: [&str; 23] = [
    "ddc_identity",
    "ddc_sources",
    "ddc_menu_values",
    "ddc_disabled",
    "pip_small",
    "pip_large",
    "pbp",
    "pbp_hdmi",
    "lang_es",
    "lang_fr",
    "lang_de",
    "lang_pt",
    "lang_ru",
    "lang_zh",
    "lang_ja",
    "menu_pages",
    "others_pages",
    "input_dp_hdmi",
    "input_hdmi_hdmi",
    "input_auto",
    "cable_dp",
    "cable_hdmi",
    "cable_absent",
];
/// Get VCP codes a walk may name (the standard MCCS reads of the Dell capabilities string, plus 0x11, which it does not list).
const GET_CODES: [u8; 18] =
    [0x02, 0x10, 0x11, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x52, 0x60, 0xAA, 0xAC, 0xAE, 0xB2, 0xB6, 0xD6, 0xDC, 0xDF];
const OPS: [&str; 6] = ["load", "source", "key", "run", "event", "ddc"];

fn dir() -> PathBuf {
    scenario_run::dir()
}

fn lines(name: &str) -> Vec<Value> {
    let text = std::fs::read_to_string(dir().join(format!("dell_{name}.jsonl"))).unwrap();
    text.lines().map(|l| serde_json::from_str(l).unwrap_or_else(|e| panic!("{name}: {e}"))).collect()
}

fn payload_ok(hex: &str) -> bool {
    let b: Vec<u8> = (0..hex.len() / 2).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).unwrap()).collect();
    match b.as_slice() {
        [0x01, c] => GET_CODES.contains(c),
        [0x07] | [0xF3, _, _] => true,
        _ => false,
    }
}

fn clean(v: &Value) -> bool {
    match v {
        Value::Object(m) => m.iter().all(|(k, v)| {
            !matches!(k.as_str(), "hdr" | "protected" | "allow_writes" | "ddc" | "host_read" | "edid_change")
                && clean(v)
        }),
        Value::Array(a) => a.iter().all(clean),
        Value::String(s) => !["hdr", "hdcp", "edid_change", "host_read"].iter().any(|w| s.contains(w)),
        _ => true,
    }
}

#[test]
fn every_file_has_a_header_expectations_and_a_no_halt_check() {
    for n in FILES {
        let l = lines(n);
        assert_eq!(l[0]["scenario"], format!("dell-{n}"), "{n}");
        assert!(l[0]["needs"][0].as_str().unwrap().ends_with("UP2718Q-full-1.bin"), "{n}");
        assert_eq!(l[1]["op"], "load", "{n}");
        assert_eq!(l[1]["board"], "dell-up2718q", "{n}");
        let expects = l.iter().filter(|v| v.get("expect").is_some()).count();
        assert!(expects >= 10, "{n}: {expects} expectations");
        assert!(l.iter().any(|v| v["expect"] == "no_halt"), "{n}");
    }
}

#[test]
fn only_walk_ops_and_only_read_only_ddc_requests() {
    let mut ddc = 0;
    for n in FILES {
        for v in lines(n).iter().skip(1) {
            if let Some(op) = v.get("op").and_then(Value::as_str) {
                assert!(OPS.contains(&op), "{n}: op {op}");
            }
            if v["op"] == "ddc" {
                ddc += 1;
                assert!(payload_ok(v["payload"].as_str().unwrap()), "{n}: {v}");
                assert!(v.get("allow_writes").is_none(), "{n}");
            }
        }
    }
    assert!(ddc >= 120, "{ddc} ddc requests in all");
}

#[test]
fn the_ddc_walks_check_each_reply_and_the_other_walks_send_none() {
    for n in FILES {
        let l = lines(n);
        let sent = l.iter().filter(|v| v["op"] == "ddc").count();
        let replies = l.iter().filter(|v| v["expect"] == "result" && v["path"] == "reply").count();
        assert_eq!(sent, replies, "{n}");
        assert_eq!(sent > 0, n.starts_with("ddc_"), "{n}");
    }
}

#[test]
fn source_documents_are_plain_plug_unplug_mode_and_hotplug_entries_without_hdr() {
    for n in FILES {
        for v in lines(n).iter().filter(|v| v["op"] == "source") {
            let doc = &v["file"];
            assert_eq!(doc["schema"], "emu.source/1", "{n}");
            assert!(clean(doc), "{n}: {doc}");
            for e in doc["timeline"].as_array().unwrap() {
                assert!(
                    ["plug", "unplug", "mode", "hotplug", "blank"].contains(&e["do"].as_str().unwrap()),
                    "{n}: {e}"
                );
            }
        }
    }
}

fn check(n: &str) {
    assert!(FILES.contains(&n), "{n} is not in FILES");
    let Some((code, report)) = scenario_run::run("sweep-test", &format!("dell_{n}")) else { return };
    let s = &report["scenarios"][0];
    assert_eq!(s["status"], "pass", "{n}: {s}");
    let ex = s["expectations"].as_array().unwrap();
    assert!(ex.iter().any(|e| e["name"].as_str().is_some_and(|x| x.contains("no halt")) && e["pass"] == true), "{n}");
    assert_eq!(code, Some(0), "{}", report["summary"]);
}

macro_rules! replay {
    ($name:ident) => {
        #[test]
        #[ignore = "boots the Dell stock dump and runs several hundred million instructions; needs the local dump"]
        fn $name() {
            check(stringify!($name));
        }
    };
}

replay!(ddc_identity);
replay!(ddc_sources);
replay!(ddc_menu_values);
replay!(ddc_disabled);
replay!(pip_small);
replay!(pip_large);
replay!(pbp);
replay!(pbp_hdmi);
replay!(lang_es);
replay!(lang_fr);
replay!(lang_de);
replay!(lang_pt);
replay!(lang_ru);
replay!(lang_zh);
replay!(lang_ja);
replay!(menu_pages);
replay!(others_pages);
replay!(input_dp_hdmi);
replay!(input_hdmi_hdmi);
replay!(input_auto);
replay!(cable_dp);
replay!(cable_hdmi);
replay!(cable_absent);

#[test]
fn every_listed_file_is_replayed() {
    let text = include_str!("sweep_scenarios.rs");
    for n in FILES {
        assert!(text.contains(&format!("\nreplay!({n});")), "{n} has no replay test");
    }
}
