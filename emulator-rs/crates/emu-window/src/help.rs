//! The keyboard help overlay (key H): the mapping lines drawn over the OSD frame in the built-in font.

use crate::frame::Frame;
use crate::glyph;

/// Keys the loop itself handles (not the monitor's buttons).
pub const LOOP_KEYS: [&str; 16] = [
    "H: THIS HELP",
    "X: DDC SEND BOX (HEX, EMULATOR ONLY)",
    "T: PAUSE OR RESUME VIRTUAL TIME",
    "F12: SCREENSHOT (UNDER .MSTARFW ONLY)",
    "M: EMULATOR MENU, NOT THE MONITOR'S (OK OPENS THAT)",
    "  ITS KEYS: ARROWS, ENTER, ESC; ALSO THE SYSTEM BAR ON MACOS",
    "+ - ZOOM  0 FIT TO WINDOW  Z SMOOTH (VIEW MENU)",
    "A BUTTON IS DOWN 300 TICKS AT ANY SPEED (ONE STEP); HELD: SLOW REPEAT",
    "MENU: PAUSE STEP SPEED RESET SLOTS REWIND FIRMWARE IMAGE REPORT",
    "F5 SAVE STATE  F9 LOAD  F6 F7 SLOT - + (1 TO 9)",
    "R: REWIND ONE AUTOMATIC CHECKPOINT (AGAIN: FURTHER)",
    "E: 2D ENGINE PICTURE  I: MODEL FINDINGS (OPT-IN MODELS)",
    "F8: FLIGHT RECORDER REPORT (A HALT WRITES ONE)",
    "FILES: .MSTARFW/WINDOW/ (NEVER COMMIT)",
    "HEADLESS: EMU RESTORE FLASH FILE.EMST --STEPS N",
    "THE MENU HIDES BY ITSELF AFTER IDLE VIRTUAL TIME",
];

/// Draws `lines` (the controls' description first, then [`LOOP_KEYS`]) on a dark box over the top left of `f`.
pub fn overlay(f: &mut Frame, lines: &[String]) {
    let scale = 2;
    let step = glyph::height(scale) + 6;
    let w = lines.iter().map(|l| glyph::width(l, scale)).max().unwrap_or(0) + 16;
    let h = lines.len() as i32 * step + 12;
    f.fill(8, 8, w, h, 0x00_00_00);
    for (i, l) in lines.iter().enumerate() {
        glyph::draw(f, 16, 14 + i as i32 * step, scale, 0xF0_F0_F0, l);
    }
}
