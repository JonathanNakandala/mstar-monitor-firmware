//! What the display does with malformed requests. A conforming display ignores them (no action, no data).

use super::session::{Session, frame, shown};
use ddc_validate::report::hex;

/// Brightness value used to see whether a malformed Set was acted on.
const PROBE: u8 = 30;

/// Sends `message` (a broken Set of brightness) and reports whether brightness stayed.
fn set_ignored(s: &mut Session, check: &str, message: &[u8]) -> Result<(), String> {
    s.reset()?;
    s.set(0x10, 60)?;
    let Some(before) = s.current(0x10)? else {
        s.verdict(check, "SKIP", "Get 10 does not answer in this state");
        return Ok(());
    };
    s.raw(message, 0)?;
    let after = s.current(0x10)?;
    s.judge(check, after == Some(before), &format!("{} brightness {before} -> {}", hex(message), shown(after)));
    Ok(())
}

pub(crate) fn checks(s: &mut Session) -> Result<(), String> {
    let good = frame(&[3, 0x10, 0, PROBE]);
    let mut bad_ck = good.clone();
    if let Some(last) = bad_ck.last_mut() {
        *last ^= 0x5A;
    }
    set_ignored(s, "rx-bad-checksum", &bad_ck)?;
    let mut no_flag = good.clone();
    if let Some(len) = no_flag.first_mut() {
        *len &= 0x7F;
    }
    if let Some(last) = no_flag.last_mut() {
        *last ^= 0x80;
    }
    set_ignored(s, "rx-no-length-flag", &no_flag)?;
    let mut long = good.clone();
    if let Some(len) = long.first_mut() {
        *len = 0x80 | 6;
    }
    set_ignored(s, "rx-length-too-long", &long)?;
    let mut short = good.clone();
    if let Some(len) = short.first_mut() {
        *len = 0x80 | 2;
    }
    set_ignored(s, "rx-length-too-short", &short)?;
    set_ignored(s, "rx-set-without-value", &frame(&[3, 0x10]))?;
    set_ignored(s, "rx-set-half-value", &frame(&[3, 0x10, 0]))?;
    for (check, stale, payload) in [
        ("rx-get-without-code", &[1u8, 0x12][..], &[1u8][..]),
        ("rx-caps-without-offset", &[0xF3, 0, 0x20], &[0xF3]),
        ("rx-unknown-opcode", &[1, 0x12], &[0x55, 0x10]),
    ] {
        s.reset()?;
        s.send(stale)?;
        let reply = s.send(payload)?;
        let empty = reply.as_ref().is_none_or(Vec::is_empty);
        let answer = reply.map_or_else(|| "no reply".into(), |d| hex(&d));
        s.judge(check, empty, &format!("{} -> {answer}", hex(payload)));
    }
    Ok(())
}
