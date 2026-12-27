//! The live build's test switches and the saturation and hue it sets in the Reference modes (`firmware/livecal/stages.c`): which
//! scaler registers change, that the values are stock's own, and that every way out gives stock's back. Set `MENU_IMAGES`
//! to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;

/// Switches and state in the status byte.
const SIX_OFF: u8 = 1;
const CURVE_OFF: u8 = 2;
const MATCHED: u8 = 4;
const STRENGTH: u8 = 8;
const REPLACED: u8 = 32;
/// Stock's own setters, run-time addresses: (window, on), (window, on), (window, v), (window, value, colour), (window, value, colour).
const SIX_ENABLE: u32 = 0x20_9AB5;
const CURVE_ENABLE: u32 = 0x20_9565;
const ACE_SATURATION: u32 = 0x2B_41D9;
const SIX_SATURATION: u32 = 0x20_A2A9;
const HUE: u32 = 0x20_91D0;
const SDR: &str = r#"{"timing":"cta:97"}"#;
const SDR_STEP: u8 = 0x10;
const SKIP_STEP: u8 = 0x11;
/// Six-colour block, brightness curve, return conversion, hue.
const BANKS: [u8; 4] = [0x2B, 0x1A, 0x10, 0x1C];

/// Window 0 is on pipe 1 alone, whose base is the scaler window: the one case the block handles.
fn one_pipe(k: &Keys) {
    assert_eq!(k.word_at(0x4E_D96C + 0x28) >> 16, 2, "pipes of window 0");
    assert_eq!(k.word_at(0x48_7C90 + 0x7C + 4), 0x10_2F00, "base of pipe 1");
}

/// Every sub-bank.
fn all(k: &mut Keys) -> Vec<Vec<u8>> {
    (0..=255).map(|bank| scaler(k, bank)).collect()
}

fn some(k: &mut Keys) -> Vec<Vec<u8>> {
    BANKS.iter().map(|&bank| scaler(k, bank)).collect()
}

fn differ(a: &[Vec<u8>], b: &[Vec<u8>]) -> Vec<(u8, u8)> {
    let of = |bank: usize| (0..256).filter(move |&i| a[bank][i] != b[bank][i]).map(move |i| (bank as u8, i as u8));
    (0..a.len()).flat_map(of).collect()
}

fn stock(k: &mut Keys, routine: u32, args: &[u32]) {
    let at = k.run.m.main_loop().unwrap();
    k.run.m.run_until(&[at], 400_000_000).unwrap();
    let saved = (k.run.m.cpu.r, k.run.m.cpu.f, k.run.m.cpu.pc);
    k.run.m.call(routine, args, &[], 50_000_000).unwrap();
    (k.run.m.cpu.r, k.run.m.cpu.f, k.run.m.cpu.pc) = saved;
}

fn stages(k: &mut Keys, which: u8, strength: u8) -> u8 {
    command(k, STAGES, &[which, strength])[1]
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn each_switch_changes_its_own_registers_to_stocks_values_and_back() {
    let monitor = skip_unless!(live_build());
    for mode in [2, 4] {
        let mut k = armed_in(&monitor, mode);
        one_pipe(&k);
        let before = all(&mut k);
        assert_eq!(status(&mut k).stages, NEUTRAL, "all off");
        assert!(differ(&before, &all(&mut k)).is_empty(), "nothing moves by itself");
        for (which, strength, bank, registers) in [
            (SIX_OFF, 0, 0x2B, 0xC0..0xC1),
            (CURVE_OFF, 0, 0x1A, 0x08..0x09),
            (MATCHED, 0, 0x10, 0x4C..0x5E),
            (STRENGTH, 40, 0x10, 0x4C..0x5E),
        ] {
            assert_eq!(stages(&mut k, which, strength), 0);
            let now = status(&mut k);
            assert_eq!((now.stages, now.strength), (which | NEUTRAL, if which == STRENGTH { 40 } else { 50 }));
            let on = all(&mut k);
            let changed = differ(&before, &on);
            eprintln!("mode {mode}, switch {which}: {changed:02x?} {:02x?}", &on[bank][registers.clone()]);
            assert!(changed.iter().all(|&(b, r)| usize::from(b) == bank && registers.contains(&usize::from(r))));
            assert!(!changed.is_empty());
            assert_eq!(stages(&mut k, 0, 0), 0);
            assert!(differ(&before, &all(&mut k)).is_empty(), "off again");
            match which {
                SIX_OFF => stock(&mut k, SIX_ENABLE, &[0, 0]),
                MATCHED => stock(&mut k, ACE_SATURATION, &[0, 128]),
                STRENGTH => stock(&mut k, ACE_SATURATION, &[0, (40 * 128 + 25) / 50]),
                _ => stock(&mut k, CURVE_ENABLE, &[0, 0]),
            }
            assert_eq!(on[bank][registers.clone()], scaler(&mut k, bank as u8)[registers], "stock's own values");
            if which == CURVE_OFF {
                stock(&mut k, CURVE_ENABLE, &[0, 1]); // which it does only when HDR starts
            } else {
                again(&mut k, mode);
            }
            assert!(differ(&before, &all(&mut k)).is_empty(), "stock's own way back");
        }
        assert_eq!(stages(&mut k, 15, 40), 0, "all on");
        assert_eq!(stages(&mut k, SIX_OFF, 0), 0);
        assert_eq!(differ(&before, &all(&mut k)), [(0x2B, 0xC0)], "from all on to one");
        for (which, strength) in [(16, 0), (STRENGTH, 34), (STRENGTH, 51)] {
            assert_eq!(stages(&mut k, which, strength), 1, "refused");
        }
    }
    let mut k = armed_in(&monitor, 0);
    assert_eq!(stages(&mut k, SIX_OFF, 0), 1, "only on a picture of ours");
}

type Way = (&'static str, fn(&mut Keys));

/// The way out is taken twice, with all switches on and with none: the registers must end the same.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_way_out_ends_the_switches() {
    let monitor = skip_unless!(live_build());
    let ways: [Way; 9] = [
        ("metadata", |k| plug(k, HDR10, &metadata(P3, 1000, 1000, 400))),
        ("new data", |k| {
            update(k, DEFAULTS, &defaults(), &shaped(defaults(), 2, 5));
        }),
        ("drop", |k| {
            command(k, DROP, &[]);
        }),
        ("Pleasing", |k| mode_to(k, 4)),
        ("Reference", |k| mode_to(k, 2)),
        ("stock", |k| {
            command(k, TO_STOCK, &[]);
        }),
        ("SDR", |k| plug(k, SDR, &[])),
        ("disarmed", |k| {
            home(k);
            open_dev(k);
            hold(k, "ok", 3500);
        }),
        ("manager's skip", |k| set(k, 0xEA, 0xFE40)),
    ];
    for (name, way) in ways {
        let end = |which: u8| {
            let mut k = armed_in(&monitor, if name == "Reference" { 4 } else { 2 });
            assert_eq!(stages(&mut k, which, 40), 0);
            way(&mut k);
            k.go("wait 20000");
            assert_eq!(k.word_at(symbol("live_stages")), 0, "{name}");
            some(&mut k)
        };
        let changed = differ(&end(0), &end(15));
        assert!(changed.is_empty(), "{name}: {changed:02x?}");
    }
}

/// Saturation of green, magenta and yellow, their fifth bits, and the six hues.
fn leftovers(k: &mut Keys) -> Vec<u8> {
    let (six, hue) = (scaler(k, 0x2B), scaler(k, 0x1C));
    [&[six[0xC4], six[0xC7], six[0xC8], six[0xD2] & 0x64], &hue[0x4B..0x51]].concat()
}

/// What Custom Color leaves behind, made with stock's own setters. When a Reference mode is left, the registers must hold
/// that again. Pleasing makes stock set them itself, so there they must be what they are with the plain menu. (The plain
/// menu's HDR row passes Pleasing on the way to the other modes; the live menu's list does not.)
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_reference_modes_never_inherit_saturation_and_hue_and_give_them_back() {
    let run = |live: bool| -> Option<Vec<(u8, Vec<u8>)>> {
        let monitor = if live { live_build()? } else { good("fixes")? };
        let mut out = Vec::new();
        for steps in [&[2_u8, 3, 2, 0][..], &[2, 4], &[2, SDR_STEP, 2, 0], &[3, SKIP_STEP]] {
            let mut k = custom_with(&monitor, HDR10, &[]);
            mode_to(&mut k, 2);
            mode_to(&mut k, 0);
            for colour in 1..=6 {
                stock(&mut k, HUE, &[0, 10 + colour, colour]);
                if [2, 5, 6].contains(&colour) {
                    stock(&mut k, SIX_SATURATION, &[0, 15 + colour, colour]);
                }
            }
            out.push((0, leftovers(&mut k)));
            assert!(out[out.len() - 1].1.iter().all(|&b| b != 0), "all of them are left over");
            for &step in steps {
                match step {
                    SDR_STEP => plug(&mut k, SDR, &[]),
                    SKIP_STEP => set(&mut k, 0xEA, 0xFE40),
                    mode => {
                        plug(&mut k, HDR10, &[]);
                        mode_to(&mut k, mode);
                    }
                }
                k.go("wait 20000");
                out.push((step, leftovers(&mut k)));
            }
        }
        Some(out)
    };
    let plain = skip_unless!(run(false));
    let ours = skip_unless!(run(true));
    eprintln!("plain {plain:02x?}\nours {ours:02x?}");
    let left_over = &ours[0].1;
    for ((step, ours), (_, plain)) in ours.iter().zip(&plain) {
        let wanted = match step {
            2 | 3 => &vec![0; 10],
            4 => plain,
            _ => left_over,
        };
        assert_eq!(ours, wanted, "after step {step}");
    }
}

/// The status tells it.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_status_tells_whose_saturation_and_hue_are_in_force() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    assert_eq!(status(&mut k).stages, NEUTRAL);
    stock(&mut k, HUE, &[0, 12, 2]);
    assert_eq!(status(&mut k).stages, 0, "changed behind our back");
    plug(&mut k, HDR10, &metadata(P3, 1000, 1000, 400));
    k.go("wait 20000");
    assert_eq!(status(&mut k).stages, NEUTRAL | REPLACED, "the next load sets it again");
}
