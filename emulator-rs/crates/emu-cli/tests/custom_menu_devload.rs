//! Developer mode in the developer build of the Custom menu: how it is armed and disarmed, what a sent program does,
//! every refusal, and that neither the normal build nor a disarmed developer build answers. Set `MENU_IMAGES` to the
//! folder holding `fixes.bin`. Emulator only; what the chip does is not shown here.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_dev_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_dev_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;
use std::cell::Cell;
use std::rc::Rc;

const RET: u32 = 0x0000_8067;
const FOREVER: u32 = 0x0000_006F;

/// Every command, well formed and not, as a host that guesses would send them.
fn probes() -> Vec<Vec<u8>> {
    let mut out: Vec<Vec<u8>> = (0..7).map(|c| vec![OPCODE, c]).collect();
    out.push([vec![OPCODE, BEGIN], begin(4, crc32(&words(&[RET])), 1, VALUE)].concat());
    out.push([vec![OPCODE, DATA], chunk(0, &words(&[RET]))].concat());
    out.push(vec![OPCODE, LOG, 0]);
    out.push(vec![OPCODE, 0xFF, 1, 2, 3, 4, 5]);
    out
}

fn monitor_of_app(name: &str) -> Monitor {
    monitor(app(name).unwrap())
}

fn answers(k: &mut Keys) -> Vec<Vec<u8>> {
    probes().iter().map(|p| send(k, p)).collect()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_normal_build_has_no_developer_mode() {
    let monitor = skip_unless!(good("fixes"));
    let plain = monitor_of_app("fixes");
    let mut stock_run = booted(&plain);
    let mut k = booted(&monitor);
    enter(&mut k);
    select(&mut k, MASTER);
    open_screen(&mut k, DEV_ROW); // "Signal >" there
    hold(&mut k, "ok", 6000);
    stock_run.go("wait 7000");
    assert_eq!(answers(&mut k), answers(&mut stock_run), "B5 is stock's unknown opcode");
    assert!(answers(&mut k).iter().all(Vec::is_empty));
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn disarmed_it_answers_nothing_and_only_a_long_select_on_the_row_arms() {
    let monitor = skip_unless!(developer());
    let mut k = booted(&monitor);
    assert!(answers(&mut k).iter().all(Vec::is_empty), "nothing before the menu is used");
    enter(&mut k);
    // Master off: the row does nothing however long it is held.
    open_dev(&mut k);
    hold(&mut k, "ok", 6000);
    assert_eq!(state(&k), DISARMED, "master off");
    leave_screen(&mut k, DEV_ROW);
    hold(&mut k, "ok", 1);
    select(&mut k, MASTER);
    open_dev(&mut k);
    hold(&mut k, "ok", 2500);
    assert_eq!(state(&k), DISARMED, "short");
    hold(&mut k, "button1", 4000);
    assert_eq!(state(&k), DISARMED, "button 1");
    k.tap("down", 1);
    assert_eq!(k.focus(), row(1));
    hold(&mut k, "ok", 6000);
    assert_eq!(state(&k), DISARMED, "another row");
    assert!(answers(&mut k).iter().all(Vec::is_empty), "B5 and no message arms");
    set(&mut k, 0xE7, 1);
    set(&mut k, 0xEF, 1);
    assert_eq!(state(&k), DISARMED);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn holding_select_arms_shows_it_and_disarms_again() {
    let monitor = skip_unless!(developer());
    let mut k = on_arm_row(&monitor);
    let title = symbol("dev_title");
    let calls = Rc::new(Cell::new(0_u32));
    let seen = Rc::clone(&calls);
    k.run.m.cpu.add_hook(
        title,
        Box::new(move |_, _| {
            seen.set(seen.get() + 1);
            Ok(emu_aeon_exec::HookAction::Run)
        }),
    );
    hold(&mut k, "ok", 3500);
    k.go("wait 500");
    assert_eq!(state(&k), ARMED);
    assert!(calls.get() > 0, "the title was painted again");
    k.run.m.cpu.remove_hook(title);
    assert_eq!(k.focus(), row(0), "the screen stays");
    assert_eq!(command(&mut k, STATUS_CMD, &[])[..3], [OPCODE, 0, 1]);
    hold(&mut k, "ok", 3500);
    assert_eq!(state(&k), DISARMED);
    assert!(command(&mut k, STATUS_CMD, &[]).is_empty());
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_sent_program_runs_and_every_bad_message_is_refused() {
    let monitor = skip_unless!(developer());
    let mut k = armed(&monitor);
    upload(&mut k, &example("signal_values"), VALUE);
    k.go("wait 2000");
    let status = command(&mut k, STATUS_CMD, &[]);
    let value = u32::from_be_bytes(status[8..12].try_into().unwrap());
    eprintln!("the example's value: {value}; status {status:02x?}");
    assert_eq!(value, field(&k, VALUE_AT));
    // The port record the example reads: line period in 12 MHz counts, total lines.
    let source = 0x003b_ef14 + 0x60 * u32::from(k.byte(0x004e_d994) & 3);
    let half = |at: u32| u32::from(u16::from_le_bytes(k.run.m.read_memory(at, 2).unwrap().try_into().unwrap()));
    assert_eq!(value, 120_000_000 / (half(source + 0x1e) * half(source + 0x20)), "the refresh in 0.1 Hz");
    assert_eq!(command(&mut k, LOG, &[0]).len(), 12);
    // A second program takes its place: 1234.
    let image = words(&[0x4D20_0513, RET]); // li a0, 1234; ret
    upload(&mut k, &image, VALUE);
    k.go("wait 1500");
    assert_eq!(field(&k, VALUE_AT), 1234);
    assert_eq!(command(&mut k, STOP, &[])[1..3], [0, 1]);
    assert_eq!(field(&k, VALUE_AT), 0);

    // Refusals. Nothing below leaves a program loaded.
    for (length, abi, hook, error) in
        [(2052, 1, VALUE, 3), (0, 1, VALUE, 3), (6, 1, VALUE, 3), (8, 2, VALUE, 4), (8, 1, 0, 4), (8, 1, 4, 4)]
    {
        assert_eq!(command(&mut k, BEGIN, &begin(length, 0, abi, hook))[1], error, "{length} {abi} {hook}");
    }
    assert_eq!(command(&mut k, DATA, &chunk(0, &image))[1], 1, "data without a begin");
    command(&mut k, BEGIN, &begin(8, crc32(&image) ^ 1, 1, VALUE));
    assert_eq!(command(&mut k, DATA, &chunk(4, &image[4..]))[1], 5, "out of order");
    assert_eq!(command(&mut k, COMMIT, &[])[1], 1, "commit before the end");
    assert_eq!(command(&mut k, DATA, &chunk(0, &[image.clone(), image.clone()].concat()))[1], 3, "too much");
    assert_eq!(command(&mut k, DATA, &chunk(0, &image))[1], 0);
    assert_eq!(command(&mut k, COMMIT, &[])[1], 6, "CRC");
    assert_eq!(command(&mut k, 9, &[])[1], 7, "unknown command");
    // A wrong message checksum: stock would not look, we do.
    let mut message = vec![0x82, OPCODE, STOP];
    message.push(message.iter().fold(0x6E ^ 0x51, |s, &b| s ^ b) ^ 0x01);
    let reply = DdcHost::new(&mut k.run.m, &[]).send_frame(&message, &[OPCODE, STOP], 0, 2).unwrap();
    assert_eq!(reply.data()[1], 2, "checksum");
    assert_eq!((state(&k), field(&k, HOOK)), (ARMED, 0));
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_faulty_program_is_removed_and_the_third_disarms() {
    let monitor = skip_unless!(developer());
    let mut k = armed(&monitor);
    let bad: [(&str, Vec<u8>, u8, u32); 3] = [
        ("endless loop", words(&[FOREVER]), VALUE, 4),
        ("store to a register", words(&[0xA000_0537, 0x0005_2023, RET]), TICK, 2),
        ("call into the firmware", words(&[0x0020_0537, 0x0005_0067]), VALUE, 2),
    ];
    for (i, (what, image, hook, result)) in bad.iter().enumerate() {
        upload(&mut k, image, *hook);
        k.go("wait 1500");
        assert_eq!(field(&k, LAST_RUN), *result, "{what}");
        if i < 2 {
            assert_eq!((state(&k), field(&k, FAULTS)), (ARMED, i as u32 + 1), "{what}");
        }
    }
    assert_eq!(state(&k), DISARMED, "third fault");
    assert!(command(&mut k, STATUS_CMD, &[]).is_empty());
    assert_eq!(k.run.manager_phase(), ACTIVE);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_other_way_out_disarms() {
    let mut monitor = skip_unless!(developer());
    let mut k = armed(&monitor);
    // Idle: as if the last message were 30 minutes ago.
    let at = symbol("dev") + LAST_COMMAND;
    let stamp = k.word_at(at);
    poke(&mut k, at, stamp.wrapping_sub(1_800_000));
    k.go("wait 500");
    assert_eq!(state(&k), DISARMED, "idle");
    // Eight hours, whatever is sent.
    hold(&mut k, "ok", 3500);
    assert_eq!(state(&k), ARMED);
    let at = symbol("dev") + ARMED_AT;
    let stamp = k.word_at(at);
    poke(&mut k, at, stamp.wrapping_sub(28_800_000));
    k.go("wait 500");
    assert_eq!(state(&k), DISARMED, "eight hours");
    // Master off.
    hold(&mut k, "ok", 3500);
    leave_screen(&mut k, DEV_ROW);
    hold(&mut k, "ok", 1);
    k.go("wait 500");
    select(&mut k, MASTER);
    k.go("wait 500");
    assert_eq!(state(&k), DISARMED, "master off");
    // Back to stock.
    select(&mut k, MASTER);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    leave_screen(&mut k, DEV_ROW);
    select(&mut k, BACK_TO_STOCK);
    k.go("wait 500");
    assert_eq!(state(&k), DISARMED, "back to stock");
    // Screen off by DDC, which the application keeps running through.
    select(&mut k, MASTER);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    assert_eq!(state(&k), ARMED);
    DdcHost::new(&mut k.run.m, &[]).set_vcp(0xD6, 4, 0).unwrap();
    assert_eq!(state(&k), DISARMED, "D6 4");
    // Power off and on: the block is read from flash again.
    let mut k = armed(&monitor);
    monitor.power_off(&k.run);
    k = Keys::power_on(&monitor);
    k.go("plug\nwait 95000");
    assert_eq!(state(&k), DISARMED, "after a power cycle");
    assert!(command(&mut k, STATUS_CMD, &[]).is_empty());
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn fe40_disarms() {
    let monitor = skip_unless!(developer());
    let mut k = armed(&monitor);
    set(&mut k, 0xEA, 0xFE40);
    assert_eq!(state(&k), DISARMED);
    assert!(command(&mut k, STATUS_CMD, &[]).is_empty());
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_curve_program_lowers_the_hdr_table_only_on_the_developer_screen() {
    let monitor = skip_unless!(developer());
    let mut k = custom_with(&monitor, HDR10, &[]);
    select(&mut k, HDR); // Reference; stock then turns Smart HDR Normal on and closes the menu
    k.go("wait 5000");
    reopen(&mut k);
    open_dev(&mut k);
    let before = lut(&mut k);
    if !k.shown(row(0)) {
        reopen(&mut k);
        open_dev(&mut k);
    }
    hold(&mut k, "ok", 3500);
    assert_eq!(state(&k), ARMED);
    upload(&mut k, &example("soft_highlights"), CURVE);
    let soft = lut(&mut k);
    assert_eq!(field(&k, LAST_RUN), 0);
    assert!(field(&k, RUNS) >= 33);
    assert!(never_above(&soft, &before), "a program cannot raise an entry");
    assert!(soft.windows(2).all(|w| w[0] <= w[1]), "still rising");
    let (top, was) = (*soft.last().unwrap(), *before.last().unwrap());
    eprintln!("table top {was:#x} -> {top:#x}");
    assert!(top < was - was / 5, "a quarter off the top");
    assert!(k.shown(row(0)), "the screen stays up while the curve is on");
    // Leaving the screen takes the curve off.
    k.tap("back", 1);
    assert_eq!(lut(&mut k), before);
    // A gain of 0xffffffff is 1000: nothing changes.
    open_dev(&mut k);
    upload(&mut k, &words(&[0xFFF0_0513, RET]), CURVE); // li a0, -1; ret
    assert_eq!(lut(&mut k), before);
    // A fault in the middle of a table leaves it as it was and removes the program.
    upload(&mut k, &words(&[FOREVER]), CURVE);
    assert_eq!(lut(&mut k), before);
    assert_eq!((state(&k), field(&k, FAULTS)), (ARMED, 1));
}
