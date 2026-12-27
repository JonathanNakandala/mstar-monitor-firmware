//! Named DDC/CI messages for the `ddc` op and `emu test` scenarios, and the raw receiver frames for bad lengths and
//! checksums. Nothing here can reach a device: the result is only bytes for the emulator's own `DdcHost`.

use crate::proto::parse_hex;

/// A message: the payload (the bytes after the length byte) and the port it arrives on by default.
#[derive(Debug, PartialEq, Eq)]
pub struct Named {
    /// Bytes after the length byte.
    pub payload: Vec<u8>,
    /// 0 for DDC/CI, 3 for the vendor HID bridge.
    pub port: u32,
}

/// The session token the `sdk_*` names and the `session` state use.
pub const TOKEN: [u8; 2] = [0x12, 0x34];

/// Parses `NAME[:HEX[:HEX...]]`: `get:CC`, `set:CC:VVVV`, `dell_get:PAGE:CODE`, `dell_set:PAGE:CODE:VVVV`,
/// `cc:SUB[:DATA]`, `f0:SUB[:DATA]`, `f1:SUB[:DATA]`, `c0:SUB[:DATA]`, `save`, `timing`, `caps[:OFFSET]`,
/// `sdk_get:CMD[:DATA]`, `sdk_set:CMD[:DATA]`, `sdk_session`, `sdk_poll`.
///
/// # Errors
/// An unknown name, a missing field or text that is not hex.
pub fn named(text: &str) -> Result<Named, String> {
    let mut parts = text.split(':');
    let name = parts.next().unwrap_or_default();
    let fields: Vec<Vec<u8>> = parts.map(parse_hex).collect::<Result<_, _>>()?;
    let field = |i: usize| fields.get(i).filter(|f| !f.is_empty()).ok_or_else(|| format!("{name}: field {i} missing"));
    let rest = |from: usize| fields.iter().skip(from).flatten().copied().collect::<Vec<u8>>();
    let with = |head: &[u8], from: usize| {
        let mut v = head.to_vec();
        v.extend(rest(from));
        v
    };
    let sdk = |op: u8| -> Result<Vec<u8>, String> {
        let mut v = vec![op];
        v.extend_from_slice(field(0)?);
        v.extend_from_slice(&TOKEN);
        v.extend(rest(1));
        Ok(v)
    };
    let (payload, port) = match name {
        "get" => (with(&[0x01], 0), 0),
        "set" => (with(&[0x03], 0), 0),
        "dell_get" => (with(&[0xC6], 0), 0),
        "dell_set" => (with(&[0xC8], 0), 0),
        "cc" => (with(&[0xCC], 0), 0),
        "f0" => (with(&[0xF0], 0), 0),
        "f1" => (with(&[0xF1], 0), 0),
        "c0" => (with(&[0xC0], 0), 0),
        "save" => (vec![0x0C], 0),
        "timing" => (vec![0x07], 0),
        "caps" => (with(&[0xF3], 0), 0),
        "sdk_get" => (sdk(0xEB)?, 3),
        "sdk_set" => (sdk(0xEA)?, 3),
        "sdk_session" => (vec![0xEA, 0x0D, TOKEN[0], TOKEN[1]], 3),
        "sdk_poll" => (vec![0xEB, 0x0D, TOKEN[0], TOKEN[1]], 3),
        o => return Err(format!("unknown message name {o:?}")),
    };
    if matches!(name, "get" | "set" | "dell_get" | "dell_set" | "cc" | "f0" | "f1" | "c0") {
        field(0)?;
    }
    Ok(Named { payload, port })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_build_the_documented_frames() {
        assert_eq!(named("get:10").unwrap().payload, [0x01, 0x10]);
        assert_eq!(named("set:10:0032").unwrap().payload, [0x03, 0x10, 0x00, 0x32]);
        assert_eq!(named("dell_set:00:14:0005").unwrap().payload, [0xC8, 0x00, 0x14, 0x00, 0x05]);
        assert_eq!(named("sdk_get:30").unwrap(), Named { payload: vec![0xEB, 0x30, 0x12, 0x34], port: 3 });
        assert!(named("get").is_err());
        assert!(named("nope:1").is_err());
    }
}
