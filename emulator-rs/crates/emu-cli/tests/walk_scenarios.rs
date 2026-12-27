//! Ignored tier: the three scenario files of the HDR and picture walks replay strictly on the Dell stock dump
//! (`firmware-library/UP2718Q-full-1.bin`; skips with a message when it is absent): no halt, the recorded UI state and OSD
//! picture digest at every key step, and the HDR state byte of the firmware (`0x473650`) where the HDR branch is taken.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod scenario_run;

fn check(name: &str, min_digests: usize) {
    let Some((code, report)) = scenario_run::run("walk-test", name) else { return };
    let s = &report["scenarios"][0];
    assert_eq!(s["status"], "pass", "{name}: {s}");
    let ex = s["expectations"].as_array().unwrap();
    assert!(ex.iter().any(|e| e["name"].as_str().is_some_and(|n| n.contains("no halt")) && e["pass"] == true));
    let digests = ex
        .iter()
        .filter(|e| e["name"].as_str().is_some_and(|n| n.starts_with("step") || n.contains("picture")))
        .count();
    assert!(digests >= min_digests, "{name}: {digests} picture expectations");
    assert_eq!(code, Some(0), "{}", report["summary"]);
}

macro_rules! replay {
    ($name:ident, $min:literal) => {
        #[test]
        #[ignore = "boots the Dell stock dump and runs several hundred million instructions; needs the local dump"]
        fn $name() {
            check(concat!("dell_", stringify!($name)), $min);
        }
    };
}

replay!(hdr_dp, 10);
replay!(hdr_hdmi, 3);
replay!(picture, 60);
