//! The same tables by message, in RAM: kept one by one, named by the block, in force with its matrix and switches, and
//! gone with every end of a session. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_cube_support;
mod custom_menu_live_stored_support;
mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_cube_support::*;
use custom_menu_live_stored_support::*;
use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};
use safe_loader_support::RECORD;

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn tables_matrix_and_switches_by_message_together() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    let stock = stock_identity(&k);
    let ([reference, zoned], packed) = ours(&stock);
    let mut block = shaped(defaults(), 2, 5);
    block[32] = 1; // the six-colour block off
    let block = naming(block, [Some(&packed[0]), Some(&packed[1])]);
    let commit_of = |k: &mut Keys, to: &[u8]| {
        assert_eq!(begin_with(k, DEFAULTS, crc_of(to)), 0);
        for (at, part) in changes(&defaults(), to) {
            assert_eq!(command(k, DATA, &chunk(at, &part))[1], 0);
        }
        command(k, COMMIT, &crc_of(to).to_be_bytes())[1]
    };
    assert_eq!(cube(&mut k, KEEP, &[0]), 5, "nothing sent");
    assert_eq!(commit_of(&mut k, &block), 5, "no table was sent");
    let other_app = naming_for(shaped(defaults(), 2, 5), [Some(&packed[0]), None], APP_ID + 1, 0);
    assert_eq!(commit_of(&mut k, &other_app), 6, "another application");
    let mut stray = shaped(defaults(), 2, 5);
    stray[40] = 1;
    assert_eq!(commit_of(&mut k, &seal(stray)), 6, "a table's CRC without a table");
    let mut pleasing = shaped(defaults(), 2, 5);
    pleasing[28] = 4;
    assert_eq!(commit_of(&mut k, &seal(pleasing)), 6, "no table for Pleasing");
    send_table(&mut k, &reference);
    assert_eq!(cube(&mut k, KEEP, &[2]), 3, "no such entry");
    assert_eq!(cube(&mut k, KEEP, &[0]), 0);
    assert_eq!(commit_of(&mut k, &block), 5, "the zoned table is missing");
    assert_eq!(status(&mut k).source, SOURCE_NONE);
    holds(&k, &stock, "nothing in force");
    send_table(&mut k, &zoned);
    holds(&k, &stock, "sent is not in force");
    assert_eq!(commit_of(&mut k, &block), 0, "the kept one and the sent one");
    k.go("wait 8000");
    holds(&k, &reference, "with the data");
    let now = status(&mut k);
    assert_eq!((now.source, now.applied, now.stages & 1), (LIVE, true, 1), "{now:?}");
    assert_eq!(stored_page(&mut k).state, T_HELD);
    // Another transfer, also one set aside, does not touch what belongs to the data.
    send_table(&mut k, &mild(&stock, 50));
    assert_eq!(cube(&mut k, KEEP, &[0]), 0);
    for (mode, wanted) in [(3, &zoned), (4, &stock), (2, &reference)] {
        mode_to(&mut k, mode);
        holds(&k, wanted, "after another table was received");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_end_of_a_session_takes_lent_tables_away() {
    let monitor = skip_unless!(live_build());
    for (name, way) in ways() {
        let mut k = armed_in(&monitor, 2);
        let stock = stock_identity(&k);
        let (tables, packed) = ours(&stock);
        let block = naming(shaped(defaults(), 2, 5), [Some(&packed[0]), Some(&packed[1])]);
        send_with_tables(&mut k, &block, &tables);
        holds(&k, &tables[0], name);
        way(&mut k);
        k.go("wait 8000");
        if name == "manager's skip" {
            plug(&mut k, SDR, &[]);
            k.go("wait 20000");
            plug(&mut k, HDR10, &[]);
            k.go("wait 20000");
        }
        holds(&k, &stock, name);
    }
}
