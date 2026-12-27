//! Sleep and wake, and pulled power, with the Custom menu block loaded and in use. Set `MENU_IMAGES`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_keys::{Driver, Probe, parse};
use emu_testkit::skip_unless;
use menu_keys_support::FOCUS;
use safe_loader_sleep_support::{How, Wake, live, wake};

const SLEEPS: [How; 4] = [How::PowerKey, How::Ddc(5, 0), How::Ddc(4, 0), How::Unplug];

#[derive(Clone, Copy, Debug)]
enum Busy {
    Features,
    CustomMenu,
    Pattern,
    SelfTest,
}

/// Brings a booted monitor into the state it is to be put to sleep (or cut) in.
fn busy(k: &mut Keys, how: Busy) {
    enter(k);
    select(k, MASTER);
    open_screen(k, HDR_SCREEN);
    select(k, TONE);
    select(k, HLG);
    leave_screen(k, HDR_SCREEN);
    match how {
        Busy::Features => {
            select(k, LATENCY);
            live_list::first(k);
            k.go("wait 5000");
            k.tap("back", 4);
            k.go("wait 8000");
        }
        Busy::CustomMenu => {}
        Busy::Pattern | Busy::SelfTest => {
            select(k, PATTERNS);
            if matches!(how, Busy::SelfTest) {
                k.tap("down", 3);
            }
            k.tap("ok", 1);
            k.go("wait 500");
        }
    }
}

struct Woken {
    run: Run,
    driver: Driver,
}

impl Woken {
    fn go(&mut self, script: &str) {
        for cmd in parse(script).unwrap() {
            self.driver.exec(&mut self.run.m, &cmd, &mut |_| {}).unwrap();
        }
    }

    fn focus(&self) -> u32 {
        u32::from(u16::from_le_bytes(self.run.m.read_memory(FOCUS, 2).unwrap().try_into().unwrap()))
    }
}

/// What the start that follows must look like: the wake the standby CPU gives (a cold start after the power key would
/// go straight back to standby, as stock), everything Stock, only the menu's hooks written, the menu usable.
fn comes_back_stock(mon: &Monitor, what: &str) {
    let (mut run, boot) = wake(mon, Wake::by(0xC));
    assert!(boot.crc && boot.patcher && !boot.off_in_boot, "{what}: {boot:?}");
    let driver = Driver::start(&mut run.m, Probe::default(), 250).unwrap();
    let mut w = Woken { run, driver };
    w.go("plug\nwait 95000");
    assert_eq!((w.run.phase(), w.run.manager_phase()), (PHASE_RUN, ACTIVE), "{what}");
    for h in info()["hooks"].as_array().unwrap() {
        let at = u32::try_from(h["address"].as_u64().unwrap()).unwrap();
        let new = h["new"].as_str().unwrap();
        let now = w.run.m.read_memory(at, new.len() / 2).unwrap();
        let ours = (0..new.len() / 2).map(|i| u8::from_str_radix(&new[2 * i..2 * i + 2], 16).unwrap());
        let written = now.iter().copied().eq(ours);
        // The menu and the HDR range fix; the other fixes are hooked only where the application lacks them.
        let group = h["group"].as_u64().unwrap();
        if group & (FIXES & !FIX_RANGE) == 0 {
            assert_eq!(written, group == 1 || group == FIX_RANGE, "{what}: {}", h["name"]);
        }
    }
    let state = symbol("state");
    let byte = |w: &Woken, at: u32| w.run.m.read_memory(at, 1).unwrap()[0];
    let words = [0, 4, 8].map(|at| w.run.word(symbol("backlight") + at));
    assert_eq!(
        (
            w.run.word(symbol("master_on")),
            byte(&w, state + 4),
            byte(&w, state + 6),
            words,
            w.run.word(symbol("lag_on"))
        ),
        (0, 0, 0, [0; 3], 0),
        "{what}: features"
    );
    w.go("tap ok\ntap ok");
    for _ in 0..9 {
        if w.focus() == 117 {
            break;
        }
        w.go("tap up");
    }
    w.go("tap ok\ntap up\ntap ok");
    assert_eq!(w.focus(), row(0), "{what}: the Custom screen");
    w.go("tap ok\nwait 500");
    assert_eq!(w.run.word(symbol("master_on")), 1, "{what}");
    assert!(w.run.answers_ddc() && w.run.passes(30), "{what}");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_kind_of_sleep_with_the_block_in_use() {
    let mut failed = Vec::new();
    for state in [Busy::Features, Busy::CustomMenu, Busy::Pattern, Busy::SelfTest] {
        for how in SLEEPS {
            let mut mon = skip_unless!(good("fixes"));
            let mut k = booted(&mon);
            busy(&mut k, state);
            let ui = k.byte(menu_keys_support::UI);
            let mut run = k.run;
            // A running pattern holds standby back by about a minute (see the last test below).
            let ended = live(&mut run, how, 2_000, 150_000);
            mon.power_off(&run);
            let what = format!("{state:?} {how:?}");
            eprintln!(
                "{what}: ui {ui:#x}; standby after {:?} ticks, attempts left {}, page_mode {}",
                ended.standby_at,
                ended.record[4],
                run.word(symbol("page_mode"))
            );
            // The self test is made to run without a source, so only its standby on Unplug is not asked for.
            let stays_on = matches!((state, how), (Busy::SelfTest, How::Unplug));
            if (ended.standby_at.is_none() && !stays_on) || ended.record[4] != 3 {
                failed.push(what.clone());
            }
            comes_back_stock(&mon, &what);
        }
    }
    assert!(failed.is_empty(), "no standby, or a try lost: {failed:?}");
}

/// The same sleeps without any of our code, for comparison with what the block's run reaches.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_application_alone_reaches_standby_in_the_same_ways() {
    for how in SLEEPS {
        let plain = monitor(app("fixes").unwrap());
        let mut k = booted(&plain);
        k.tap("back", 2);
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 40_000);
        eprintln!("no block, {how:?}: standby after {:?} ticks", ended.standby_at);
    }
}

/// Mains pulled after the trial, in each state: nothing of ours is saved, and no try is lost.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pulled_power_in_use_comes_back_stock() {
    for state in [Busy::Features, Busy::CustomMenu, Busy::Pattern, Busy::SelfTest] {
        let mut mon = skip_unless!(good("fixes"));
        let mut k = booted(&mon);
        let start = k.run.m.eeprom_data().unwrap();
        busy(&mut k, state);
        mon.power_off(&k.run);
        let changed: Vec<usize> = (0..start.len()).filter(|&i| start[i] != mon.eeprom[i]).collect();
        eprintln!("{state:?}: EEPROM bytes changed in use {changed:x?}");
        assert_eq!(mon.record()[4], 3, "{state:?}");
        comes_back_stock(&mon, &format!("{state:?}"));
    }
}

/// The first HDR choice makes stock save Smart HDR. Mains pulled after each EEPROM write of that step.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pulled_power_between_the_writes_of_the_first_hdr_choice() {
    let mon = skip_unless!(good("fixes"));
    let mut k = booted(&mon);
    enter(&mut k);
    select(&mut k, MASTER);
    if live_menu() {
        live_list::open(&mut k);
    }
    k.tap("down", 1);
    assert_eq!(k.focus(), row(1), "HDR, or Reference in the live build's list");
    let mut states = vec![k.run.m.eeprom_data().unwrap()];
    k.go("press ok");
    for i in 0..1200 {
        k.go(if i == 30 { "release" } else { "wait 10" });
        let now = k.run.m.eeprom_data().unwrap();
        if states.last() != Some(&now) {
            states.push(now);
        }
    }
    assert_eq!(features(&k).hdr, 2, "Reference");
    eprintln!("{} EEPROM states during the choice", states.len());
    let image = mon.image.clone();
    for (n, eeprom) in states.into_iter().enumerate() {
        comes_back_stock(&Monitor { image: image.clone(), eeprom }, &format!("cut after write {n}"));
    }
}

/// Mains pulled inside the loader's 90 s (30 s delay, then the 60 s trial), with the block in use: counted like any
/// failed start. Reports what the following starts run.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pulled_power_inside_the_trial_three_times() {
    let mut mon = skip_unless!(good("fixes"));
    let mut seen = Vec::new();
    for n in 0..5 {
        let mut run = mon.power_on();
        assert!(run.load_time() && run.passes(3));
        let state = (run.phase(), run.manager_phase(), run.which(), run.flags());
        mon.power_off(&run);
        seen.push((state, mon.record()[4]));
        eprintln!("cut {n} at 30 s: (loader, manager, copy, flags) {state:?}, tries left {}", mon.record()[4]);
    }
    let k = booted(&mon);
    eprintln!("then a full start: loader {}, tries {}, hooked {}", k.run.phase(), mon.record()[4], hooked(&k));
}

/// A pattern keeps the menu time-out reloaded. With the source gone or DPMS suspend, when does standby come, and is
/// the pattern over by then?
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_running_pattern_only_delays_standby() {
    let mut late = Vec::new();
    for how in [How::Ddc(4, 0), How::Unplug] {
        let mon = skip_unless!(good("fixes"));
        let mut k = booted(&mon);
        busy(&mut k, Busy::Pattern);
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        let mode = run.word(symbol("page_mode"));
        eprintln!("pattern, {how:?}: standby after {:?} ticks, page_mode {mode}", ended.standby_at);
        if ended.standby_at.is_none_or(|t| t > 100_000) {
            late.push((how, ended.standby_at, mode));
        }
    }
    assert!(late.is_empty(), "no standby: {late:?}");
}
