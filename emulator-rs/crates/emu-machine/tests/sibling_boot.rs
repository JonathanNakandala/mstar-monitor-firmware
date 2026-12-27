//! The sibling families boot past their former stops (Samsung G5, KTC M27P20P, Cooler Master GP27U).
//!
//! Each board enables a board-scoped `boot-stub` device (profile `devices` list, evidence tag [I]). The negative
//! controls remove that device and see the old stop again, so the fix is the stub and nothing else. Images are read
//! from the firmware library (git-ignored); tests skip with a message when an image is absent. The Dell boards have no
//! stub: their gates are the existing differential suites.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;

fn image(fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file("firmware-library/mstar/mst9u4")?;
    let mut stack = vec![root];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let path = e.path();
            let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_owned();
            if path.is_dir() {
                stack.push(path);
            } else if name.contains(fragment)
                && name.contains("update-image")
                && path.extension().is_some_and(|x| x == "bin")
            {
                return emu_core::dump::read(path).ok();
            }
        }
    }
    eprintln!("skip: no image {fragment}");
    None
}

fn machine(img: &[u8], board: &str, without_stub: bool) -> Machine {
    let b = embedded(board).unwrap().without_pm_peer(); // these tests pin the boot stub
    assert!(b.devices.iter().any(|d| d.kind == "boot-stub"), "{board} declares its boot stub");
    if !without_stub {
        return Machine::from_board(img, b).unwrap();
    }
    // The control: the same profile file with its boot-stub entry switched off (`present: false`).
    let text = std::fs::read_to_string(repo_file(&format!("emulator-rs/data/boards/{board}.json")).unwrap()).unwrap();
    let mut v: serde_json::Value = serde_json::from_str(&text).unwrap();
    for d in v["devices"].as_array_mut().unwrap() {
        if d["kind"] == "boot-stub" {
            d["present"] = serde_json::Value::Bool(false);
        }
    }
    let path = std::env::temp_dir().join(format!("em01_{board}_{}.json", std::process::id()));
    std::fs::write(&path, v.to_string()).unwrap();
    let off = Board::load_file(&path).unwrap();
    let _ = std::fs::remove_file(&path);
    Machine::from_board(img, off.without_pm_peer()).unwrap()
}

fn run(m: &mut Machine, n: u64) -> Result<(), String> {
    m.step(n).map_err(|e| e.to_string())
}

#[test]
fn ktc_gets_past_the_mailbox_hello_wait_and_runs_on() {
    let Some(img) = image("ktc-m27p20p_M2720-2.0.3A") else { return };
    // Control: without the stub the mailbox registers are unowned (the stub claims them; the old fixed reads that made the
    // application time out into its self-loop at 0x23da84, 141.8M instructions, are gone from the profile).
    let mut m = machine(&img, "ktc-m27p20p", true);
    let err = run(&mut m, 160_000_000).unwrap_err();
    assert!(err.contains("unknown register 0xa02067e1"), "{err}");
    // With the stub: the self-loop is never reached and the run goes on without a fault.
    let mut m = machine(&img, "ktc-m27p20p", false);
    for _ in 0..4 {
        run(&mut m, 75_000_000).unwrap();
        assert_ne!(m.cpu.pc, 0x23_da84);
    }
    assert!(m.cpu.icount >= 300_000_000);
}

#[test]
fn gp27u_gets_past_the_mailbox_hello_wait_and_runs_on() {
    let Some(img) = image("cooler-master-gp27u_1.45") else { return };
    let mut m = machine(&img, "cooler-master-gp27u", true);
    let err = run(&mut m, 110_000_000).unwrap_err();
    assert!(err.contains("unknown register 0xa02067e1"), "{err}");
    let mut m = machine(&img, "cooler-master-gp27u", false);
    for _ in 0..4 {
        run(&mut m, 60_000_000).unwrap();
        assert_ne!(m.cpu.pc, 0x23_d16b);
    }
}

#[test]
fn samsung_g5_1005_3_leaves_the_null_getter_and_reaches_its_main_loop_then_standby() {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t_1005.3") else { return };
    // Control: the getter at 0x2bf3ff reads through the unassigned global 0x4ebfb4 and fails at 120,192,554.
    let mut m = machine(&img, "samsung-odyssey-g5", true);
    let err = run(&mut m, 200_000_000).unwrap_err();
    assert!(err.contains("0x5a5a5c62") || err.contains("5a5a5c62") || err.contains("1515870306"), "{err}");
    assert_eq!(m.cpu.pc, 0x2b_f3ff);
    // With the stub: 300M instructions in the init/main loop (0x26b6c0..0x26b702 calls the per-pass work), no fault.
    let mut m = cache::booted(&img, "samsung-odyssey-g5", &BootTarget::Steps(300_000_000)).unwrap();
    assert!(m.cpu.icount >= 300_000_000);
    // Later the application sets its power state to 1 (icount 435.5M) and parks in the standby routine's own
    // self-loop at 0x2138d2 [I: a no-signal power-saving transition; the trigger was not decoded].
    run(&mut m, 400_000_000).unwrap();
    assert_eq!(m.cpu.pc, 0x21_38d2);
}

#[test]
fn samsung_g5_1012_1_runs_to_the_same_standby_park() {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t_1012.1") else { return };
    let m = cache::booted(&img, "samsung-odyssey-g5", &BootTarget::Steps(700_000_000)).unwrap();
    assert_eq!(m.cpu.pc, 0x21_38d2);
}

#[test]
fn hp_u28_without_its_quirk_parks_at_the_signature_step() {
    let Some(img) = image("hp-u28-4k-hdr_1.0.4.0") else { return };
    let mut m = Machine::from_board(&img, embedded("hp-u28").unwrap().without_quirks()).unwrap();
    run(&mut m, 100_000_000).unwrap();
    assert_eq!(m.cpu.pc, 0x0100_0316, "the second-failure park of the RSA step, unchanged");
}
