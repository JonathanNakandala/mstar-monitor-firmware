//! The live build's list of HDR modes, which its HDR row opens.

use super::*;

/// The mode of each row.
pub const LISTED: [u8; 4] = [0, 2, 3, 4];

pub fn mode_row(mode: u8) -> u32 {
    u32::try_from(LISTED.iter().position(|&m| m == mode).unwrap()).unwrap()
}

/// From the home screen into the list: it opens on the mode in use.
pub fn open(k: &mut Keys) {
    let now = features(k).hdr;
    select(k, HDR);
    assert_eq!(k.focus(), row(mode_row(now)), "the list opens on the mode in use");
}

/// The first HDR choice, Reference: one press on the HDR row, or its row in the list. Stock may close the menu.
pub fn first(k: &mut Keys) {
    if live_menu() {
        open(k);
        select(k, mode_row(2));
    } else {
        select(k, HDR);
    }
}

/// Takes `mode` from the list (master on, on the home screen or with the menu closed) and is on the home screen again.
pub fn take(k: &mut Keys, mode: u8) {
    if features(k).hdr == mode {
        return;
    }
    if !on_screen(k) {
        reopen(k);
    }
    open(k);
    select(k, mode_row(mode));
    k.go("wait 3000");
    if k.focus() == row(mode_row(mode)) {
        leave_screen(k, HDR);
    } else {
        reopen(k); // stock changed its Smart HDR and closed the menu
    }
    assert_eq!(features(k).hdr, mode, "HDR mode");
}
