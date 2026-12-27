//! Raw message-buffer injection: frames the emulator host would never build (wrong checksum, wrong length flag, a
//! declared length that disagrees with the bytes). The buffer holds `LEN data CK` (the source byte is not stored).
//! The addresses come from the `DdcMap` of the board.

use ddc_validate::report::hex;
use emu_machine::{DdcHost, DdcMap, Machine};

/// `LEN data CK` with a correct checksum for `data` (opcode first) and the given length byte.
fn frame(len: u8, data: &[u8]) -> Vec<u8> {
    let mut f = vec![len];
    f.extend_from_slice(data);
    f.push(data.iter().fold(0x6E ^ 0x51 ^ len, |c, b| c ^ b));
    f
}

pub(crate) fn probe(m: &mut Machine, map: &DdcMap, code: u8) -> Result<(), String> {
    let good = frame(0x82, &[1, code]);
    let mut bad_ck = good.clone();
    bad_ck.pop();
    bad_ck.push(good.last().copied().unwrap_or(0) ^ 0xFF);
    let cases: Vec<(&str, Vec<u8>)> = vec![
        ("valid Get VCP", good.clone()),
        ("wrong checksum", bad_ck),
        ("length byte without the 0x80 flag", frame(0x02, &[1, code])),
        ("length byte 1 but 2 data bytes follow", frame(0x81, &[1, code])),
        ("length byte 0x84 but 2 data bytes follow", frame(0x84, &[1, code])),
        ("length byte 0x00 (empty, no flag)", frame(0x00, &[])),
        ("length byte 0x80, no data: null request", frame(0x80, &[])),
    ];
    let snapshot = m.snapshot();
    for (name, buffer) in cases {
        m.restore(&snapshot).map_err(|e| e.to_string())?;
        let r = DdcHost::with_map(m, &[], map.clone()).send_frame(&buffer, &buffer, 0, 2).map_err(|e| e.to_string())?;
        let parsed = r.ended != "the main loop did not take the message";
        println!("{name}: sent {} -> parsed {parsed}, reply {}", hex(&buffer), hex(&r.reply));
    }
    Ok(())
}
