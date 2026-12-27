//! Vendor opcodes seen on the monitors in this repository. They come from the lint data (`mstarfw ddc lint`): this module only labels, it is not the safety lint.

use crate::report::{Finding, Severity};

/// Which firmware family a frame is judged against.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Family {
    /// Spec only: every opcode outside it is "of the maker, unknown".
    Standard,
    /// Dell UP2718Q: F0 writes, F1 reads (per sub-command), CC / C0 vendor groups.
    Dell,
    /// `MStar` boards with one vendor router (`KTC`, `GP27U`, `Dough`, `LG 28MQ780`): the commands come in `CC`.
    Mstar,
}

impl Family {
    /// Parses `standard`, `dell`, `mstar`.
    #[must_use]
    pub fn parse(s: &str) -> Option<Self> {
        match s {
            "standard" => Some(Self::Standard),
            "dell" => Some(Self::Dell),
            "mstar" => Some(Self::Mstar),
            _ => None,
        }
    }
}

/// Opcodes of the standard that a monitor may implement.
pub const STANDARD_REQUEST: &[u8] = &[0x01, 0x03, 0x07, 0x0C, 0xB1, 0xE2, 0xE7, 0xF1, 0xF3];
/// Reply opcodes of the standard.
pub const STANDARD_REPLY: &[u8] = &[0x02, 0x4E, 0xE1, 0xE3, 0xE4];

/// Labels a request opcode with what this repository knows about it (never a clearance to send it).
#[must_use]
pub fn label_request(family: Family, data: &[u8]) -> Option<Finding> {
    let op = *data.first()?;
    let sub = data.get(1).copied();
    let named = sub.map_or_else(|| "without a sub-command".into(), |s| format!("sub-command {s:02X}"));
    let (severity, text) = match (family, op) {
        (Family::Dell, 0xF0) => {
            (Severity::Warn, format!("Dell F0, {named}: a WRITE; it can reach power, the settings memory or the flash"))
        }
        (Family::Dell, 0xF1) => (
            Severity::Warn,
            format!(
                "Dell F1, {named}: the read form of F0, not the standard's identification request; \
                 sub-commands 02, 04 and 08 write all the same (04 resets the colours and saves)"
            ),
        ),
        (Family::Mstar, 0xF0 | 0xF1) => (
            Severity::Warn,
            format!("{op:02X}: does nothing on the KTC, GP27U and LG 28MQ780 (emulator); not confirmed on others"),
        ),
        (Family::Dell | Family::Mstar, 0xCC) => cc(family, sub, &named),
        (Family::Dell, 0xC0 | 0xC6 | 0xC8) => (Severity::Info, format!("Dell vendor group {op:02X}, {named}")),
        _ if !STANDARD_REQUEST.contains(&op) => (
            Severity::Info,
            format!(
                "opcode {op:02X} is not in the standard: a message of the maker, unknown here; it may write or save"
            ),
        ),
        _ => return None,
    };
    Some(Finding::new("vendor", severity, text))
}

/// The `CC` group. `D0` to `D2` count as harmful by caution: only the Dell's `D0` was read in full.
fn cc(family: Family, sub: Option<u8>, named: &str) -> (Severity, String) {
    let (severity, what) = match (family, sub) {
        (_, Some(0xA7)) => (Severity::Error, "writes any register"),
        (_, Some(0xD0..=0xD2)) => (Severity::Error, "drives the backlight or panel, not held to safe limits"),
        (Family::Mstar, Some(0xF2 | 0xF4 | 0xF6 | 0xF7 | 0xFA)) => {
            (Severity::Error, "part of erasing and writing the flash")
        }
        (Family::Mstar, Some(0xFB)) => (Severity::Error, "restarts the monitor"),
        (_, Some(0xA8)) => (Severity::Warn, "reads any register; one in a bank without a clock hangs the monitor"),
        _ => (Severity::Warn, "a factory command; many of them write"),
    };
    (severity, format!("CC, {named}: {what}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn labels() {
        assert_eq!(label_request(Family::Dell, &[0xF0, 1]).unwrap().severity, Severity::Warn);
        assert_eq!(label_request(Family::Dell, &[0xCC, 0xA7]).unwrap().severity, Severity::Error);
        assert!(label_request(Family::Dell, &[0x01, 0x10]).is_none());
        assert_eq!(Family::parse("dell"), Some(Family::Dell));
    }

    #[test]
    fn a_makers_message_never_goes_without_a_remark() {
        for op in [0xF0u8, 0xCC, 0x55] {
            let f = label_request(Family::Standard, &[op, 1]).unwrap();
            assert_eq!((f.rule, f.severity), ("vendor", Severity::Info));
        }
        assert!(STANDARD_REQUEST.iter().all(|op| label_request(Family::Standard, &[*op]).is_none()));
    }

    #[test]
    fn flash_and_reset_commands_come_in_cc_on_the_mstar_boards() {
        for sub in [0xA7u8, 0xD0, 0xF7, 0xFA, 0xFB] {
            assert_eq!(label_request(Family::Mstar, &[0xCC, sub]).unwrap().severity, Severity::Error, "{sub:02X}");
        }
        assert_eq!(label_request(Family::Mstar, &[0xCC, 0x30]).unwrap().severity, Severity::Warn);
        // The numbers mean something else on the Dell.
        assert_eq!(label_request(Family::Dell, &[0xCC, 0xF7]).unwrap().severity, Severity::Warn);
    }
}
