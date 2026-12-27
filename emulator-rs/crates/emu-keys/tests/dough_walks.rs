//! The Dough Spectrum One builds reach their main loop (past the coprocessor wait by the
//! profile's quirk) and a fixed walk of real button presses moves the menu state as recorded in
//! `data/keymap/dough-spectrum-one.walks.json`. Skips a build whose image is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

mod dough_rig;

use dough_rig::Build;
use emu_machine::Session;

const HOLD: u32 = 300;
const SETTLE: u32 = 1500;
const START: u32 = 5000;

fn walks() -> String {
    std::fs::read_to_string(dough_rig::repo().join("emulator-rs/data/keymap/dough-spectrum-one.walks.json")).unwrap()
}

/// The quoted strings of the one-line array that follows `"name": `.
fn list(text: &str, name: &str) -> Vec<String> {
    let line = text.lines().find(|l| l.starts_with(&format!("\"{name}\": ["))).expect(name);
    let array = &line[line.find('[').unwrap()..];
    array.split('"').skip(1).step_by(2).map(str::to_owned).collect()
}

fn check(b: &Build) {
    let Some(image) = dough_rig::image(b) else {
        eprintln!("skipped: no image of {}", b.id);
        return;
    };
    let text = walks();
    let (keys, expected) = (list(&text, "keys"), list(&text, b.id));
    let mut m = dough_rig::boot(&image, false);
    let mut s = Session::attach(&mut m, true).unwrap();
    let ui = |m: &emu_machine::Machine| {
        let (state, focus) = dough_rig::ui(m, b);
        format!("{state:x}.{focus:x}")
    };
    s.run(&mut m, START).unwrap();
    let mut seen = vec![ui(&m)];
    for key in &keys {
        dough_rig::tap(&mut s, &mut m, key, HOLD, SETTLE).unwrap_or_else(|e| panic!("{}: {key}: {e}", b.id));
        seen.push(ui(&m));
    }
    assert_eq!(seen, expected, "{}", b.id);
    // The loop is still going round.
    for pass in 0..40 {
        s.pass(&mut m).unwrap_or_else(|e| panic!("{}: main-loop pass {pass}: {e}", b.id));
    }
}

#[test]
fn dc9_101_walks_the_menu() {
    check(dough_rig::build("es07dc9-101").unwrap());
}

#[test]
fn d02_101_walks_the_menu() {
    check(dough_rig::build("es07d02-101").unwrap());
}

macro_rules! every_build {
    ($($name:ident = $id:literal),+ $(,)?) => {
        const WALKED: &[&str] = &[$($id),+];
        $(
            #[test]
            #[ignore = "boots one Dough build"]
            fn $name() {
                check(dough_rig::build($id).unwrap());
            }
        )+
    };
}

every_build!(
    every_build_es07d02_101_walks_the_menu = "es07d02-101",
    every_build_es07d02_beta01_rev1167_walks_the_menu = "es07d02-Beta01-rev1167",
    every_build_es07d03_102_walks_the_menu = "es07d03-102",
    every_build_es07d03_104_walks_the_menu = "es07d03-104",
    every_build_es07d03_105_walks_the_menu = "es07d03-105",
    every_build_es07d03_106_walks_the_menu = "es07d03-106",
    every_build_es07d03_107_walks_the_menu = "es07d03-107",
    every_build_es07d03_108_walks_the_menu = "es07d03-108",
    every_build_es07d03_beta_03_walks_the_menu = "es07d03-Beta-03",
    every_build_es07d03_beta01_rev1149_walks_the_menu = "es07d03-Beta01-rev1149",
    every_build_es07d03_beta02_rev1169_walks_the_menu = "es07d03-Beta02-rev1169",
    every_build_es07dc9_100_walks_the_menu = "es07dc9-100",
    every_build_es07dc9_101_walks_the_menu = "es07dc9-101",
);

#[test]
fn every_build_has_a_walk_test() {
    let builds: Vec<&str> = dough_rig::BUILDS.iter().map(|b| b.id).collect();
    assert_eq!(builds, WALKED);
}
