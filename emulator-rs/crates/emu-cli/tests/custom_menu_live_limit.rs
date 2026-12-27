//! How far a 3D table may go from stock's (`cube_point_good` in `firmware/livecal/cube.c`): bright points may come down as far as
//! PQ 0.5, all others 20 %, by message and from flash alike. Set `MENU_IMAGES` to the folder holding `fixes.bin`.
//! Emulator only: "loaded" means stock's download records hold the words.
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

/// The greys of a table: (entry, brightness word).
fn greys(stock: &Table) -> Vec<(usize, u16)> {
    let grey = |p: &[u16; 3]| p[1] == 0x8000 && p[2] == 0x8000;
    stock.iter().enumerate().filter(|(_, p)| grey(p)).map(|(i, p)| (i, p[0])).collect()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn bright_points_may_come_down_further_by_message_and_from_flash() {
    let stock = skip_unless!(identity_of_stock());
    let greys = greys(&stock);
    let mut lower = stock.clone();
    let bright: Vec<_> = greys.iter().filter(|(_, y)| *y >= 52_700).collect();
    assert!(bright.len() >= 3);
    for (i, y) in &bright {
        lower[*i][0] = y - 0x5000; // white by 36 %; still above PQ 0.5, which is 32,128 here
    }
    let (middle, y) = *greys.iter().find(|(_, y)| (30_000..34_000).contains(y)).unwrap();
    let mut dark = lower.clone();
    dark[middle][0] = y - 0x3210;
    let mut brighter = lower.clone();
    brighter[middle][0] = y + 0x3210;

    let mut k = ready(&skip_unless!(live_build()));
    send_table(&mut k, &lower);
    choose(&mut k, SENT, 0);
    assert_eq!(differs(&downloaded(&k), &lower), 0, "taken by message");
    for (what, bad) in [("a middle grey darker", &dark), ("a middle grey brighter", &brighter)] {
        let data = bytes(bad);
        assert_eq!(begin_cube(&mut k, 0, &data), 0);
        put_chunks(&mut k, &chunks(&bytes(&stock), &data));
        assert_eq!(commit(&mut k, &data), 3, "{what}");
    }
    assert_eq!(differs(&downloaded(&k), &lower), 0, "the refused ones changed nothing");

    for (what, table, wanted) in [("from flash", &lower, &lower), ("refused from flash", &dark, &stock)] {
        let packed = pack_table(table, &stock);
        let block = naming(shaped(defaults(), 2, 5), [Some(&packed), None]);
        let mut k = custom_with(&skip_unless!(with_copies(&[(0, &block, [&packed, &packed])])), HDR10, &[]);
        mode_to(&mut k, 2);
        holds(&k, wanted, what);
    }
}
