//! One DDC/CI frame: addressing, length byte, checksum, opcode shape. Request = host to display, reply = display to host.

use crate::report::{Finding, Severity, hex};

/// I2C write address of the display (the 8-bit form of 7-bit 0x37).
pub const DISPLAY: u8 = 0x6E;
/// I2C read address of the display.
pub const READ: u8 = 0x6F;
/// Source byte of a host request (virtual host address).
pub const HOST_SRC: u8 = 0x51;
/// Seed of the reply checksum (virtual host address 0x50).
pub const REPLY_SEED: u8 = 0x50;
/// Largest data a frame can declare (7-bit length).
pub const MAX_DATA: usize = 0x7F;
/// Largest data of one capabilities or table fragment.
pub const FRAGMENT: usize = 32;

/// Which way a frame goes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dir {
    /// Host to display (`6E 51 LEN data CK`).
    Request,
    /// Display to host (`6E LEN data CK`).
    Reply,
}

/// A frame split into its parts (best effort: present even when a rule failed).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Parsed {
    /// Direction.
    pub dir: Dir,
    /// Data bytes (opcode first), as many as the frame really holds.
    pub data: Vec<u8>,
    /// Checksum byte received, if any.
    pub checksum: Option<u8>,
}

impl Parsed {
    /// The opcode (first data byte); `None` for a null message.
    #[must_use]
    pub fn opcode(&self) -> Option<u8> {
        self.data.first().copied()
    }
}

/// XOR checksum of a request: `0x6E ^ 0x51 ^ len ^ data`.
#[must_use]
pub fn request_checksum(len_byte: u8, data: &[u8]) -> u8 {
    data.iter().fold(DISPLAY ^ HOST_SRC ^ len_byte, |c, b| c ^ b)
}

/// XOR checksum of a reply: `0x50 ^ 0x6E ^ len ^ data`.
#[must_use]
pub fn reply_checksum(len_byte: u8, data: &[u8]) -> u8 {
    data.iter().fold(REPLY_SEED ^ DISPLAY ^ len_byte, |c, b| c ^ b)
}

/// A well-formed request for `data` (opcode first), with the leading `6E`.
#[must_use]
pub fn build_request(data: &[u8]) -> Vec<u8> {
    let len = 0x80 | (data.len() & 0x7F) as u8;
    let mut f = vec![DISPLAY, HOST_SRC, len];
    f.extend_from_slice(data);
    f.push(request_checksum(len, data));
    f
}

/// A well-formed reply for `data`, with the leading `6E`. Empty data is the null message `6E 80 BE`.
#[must_use]
pub fn build_reply(data: &[u8]) -> Vec<u8> {
    let len = 0x80 | (data.len() & 0x7F) as u8;
    let mut f = vec![DISPLAY, len];
    f.extend_from_slice(data);
    f.push(reply_checksum(len, data));
    f
}

/// Strips the optional leading address bytes: a request may start `6E 51` or `51`, a reply `6E` or its length byte. A logic
/// analyser also shows the read address `6F` in front of a reply.
fn strip(dir: Dir, raw: &[u8]) -> &[u8] {
    match raw {
        [READ, DISPLAY, rest @ ..] | [READ, rest @ ..] if dir == Dir::Reply => rest,
        [DISPLAY, rest @ ..] => rest,
        _ => raw,
    }
}

/// Checks the shape of one frame (addresses, length flag, declared versus real length, checksum).
///
/// A request is `[6E] 51 LEN data CK`, a reply `[6E] LEN data CK`; the leading `6E` (or `6F 6E` of
/// a reply) is optional in the input.
#[must_use]
pub fn check(dir: Dir, raw: &[u8]) -> (Parsed, Vec<Finding>) {
    let mut out = Vec::new();
    let mut body = strip(dir, raw);
    if dir == Dir::Request {
        match body.split_first() {
            Some((&HOST_SRC, rest)) => body = rest,
            Some((&b, _)) if b < 0x80 => {
                out.push(Finding::new("addressing", Severity::Error, format!("source byte {b:#04X}, expected 0x51")));
                body = body.get(1..).unwrap_or(&[]);
            }
            _ => out.push(Finding::new("addressing", Severity::Error, "missing source byte 0x51")),
        }
    }
    let mut parsed = Parsed { dir, data: Vec::new(), checksum: None };
    let Some((&len, rest)) = body.split_first() else {
        out.push(Finding::new("truncated", Severity::Error, "no length byte"));
        return (parsed, out);
    };
    if len & 0x80 == 0 {
        out.push(Finding::new("length-flag", Severity::Error, format!("length byte {len:#04X} lacks the 0x80 flag")));
    }
    let n = usize::from(len & 0x7F);
    if rest.len() < n + 1 {
        out.push(Finding::new(
            "length-mismatch",
            Severity::Error,
            format!("declares {n} data bytes, {} follow incl. checksum", rest.len()),
        ));
    } else if rest.len() > n + 1 {
        out.push(Finding::new(
            "length-mismatch",
            Severity::Error,
            format!("declares {n} data bytes but {} extra byte(s) follow the checksum", rest.len() - n - 1),
        ));
    }
    parsed.data = rest.get(..n.min(rest.len().saturating_sub(1))).unwrap_or(&[]).to_vec();
    parsed.checksum = rest.get(n).copied();
    if let Some(ck) = rest.get(n).copied() {
        let want = match dir {
            Dir::Request => request_checksum(len, &parsed.data),
            Dir::Reply => reply_checksum(len, &parsed.data),
        };
        if ck != want {
            out.push(Finding::new(
                "checksum",
                Severity::Error,
                format!("checksum {ck:#04X}, expected {want:#04X} for {}", hex(raw)),
            ));
        }
    }
    (parsed, out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_vectors() {
        assert_eq!(build_request(&[0x01, 0x10]), [0x6E, 0x51, 0x82, 0x01, 0x10, 0xAC]);
        assert_eq!(build_reply(&[]), [0x6E, 0x80, 0xBE]);
        assert_eq!(build_request(&[0xF3, 0x00, 0x00]), [0x6E, 0x51, 0x83, 0xF3, 0, 0, 0x4F]);
    }

    #[test]
    fn good_frames_are_clean() {
        for f in [build_request(&[3, 0x10, 0, 50]), build_request(&[1, 2])] {
            assert!(check(Dir::Request, &f).1.is_empty());
            assert!(check(Dir::Request, f.get(1..).unwrap()).1.is_empty());
        }
        let r = build_reply(&[2, 0, 0x10, 0, 0, 100, 0, 50]);
        assert!(check(Dir::Reply, &r).1.is_empty());
        assert!(check(Dir::Reply, r.get(1..).unwrap()).1.is_empty());
    }

    #[test]
    fn a_read_address_in_front_of_a_reply_is_no_length_error() {
        let mut r = build_reply(&[2, 0, 0x10, 0, 0, 100, 0, 50]);
        r.insert(0, READ);
        assert_eq!(check(Dir::Reply, &r).1, []);
        r.remove(1);
        assert_eq!(check(Dir::Reply, &r).1, []);
        // In front of a request it is a wrong address.
        assert_eq!(
            check(Dir::Request, &[0x6F, 0x51, 0x82, 1, 0x10, 0xAC]).1.first().map(|f| f.rule),
            Some("addressing")
        );
    }

    #[test]
    fn each_rule_fires() {
        let rule = |dir, f: &[u8]| check(dir, f).1.iter().map(|x| x.rule).collect::<Vec<_>>();
        assert_eq!(rule(Dir::Request, &[0x6E, 0x51, 0x82, 1, 0x10, 0xAD]), ["checksum"]);
        assert_eq!(rule(Dir::Request, &[0x6E, 0x50, 0x82, 1, 0x10, 0xAD]), ["addressing", "checksum"]);
        assert!(rule(Dir::Request, &[0x6E, 0x51, 0x02, 1, 0x10, 0x2C]).contains(&"length-flag"));
        assert!(rule(Dir::Request, &[0x6E, 0x51, 0x85, 1, 0x10, 0xAC]).contains(&"length-mismatch"));
        assert!(rule(Dir::Reply, &[0x6E, 0x80, 0xBE, 0]).contains(&"length-mismatch"));
        assert_eq!(rule(Dir::Reply, &[0x6E, 0x80, 0x00]), ["checksum"]);
        assert_eq!(rule(Dir::Reply, &[]), ["truncated"]);
    }
}
