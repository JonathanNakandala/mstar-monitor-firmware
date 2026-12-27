//! The rows that tell the Dell firmware a `DisplayPort` source on rx 1 sends `YCbCr` 4:2:0. DP 1.4 carries that
//! format only in the VSC SDP, announced by bit 6 of MSA MISC1. `dprx_colour_format_decode` (`0x213aa9`) reads MISC1,
//! then data bytes 16 to 18 of the VSC packet (`0x2155a6`, `0x21552a`); pixel encoding 3 in byte 16 gives the port record
//! format that sets the input's 4:2:0 flag [C: code and run]. The values are the public DP 1.4 ones [I].

use crate::dp::{Row, Tag};
use crate::signal::{Colorimetry, Format, Range, SignalState};

/// MSA MISC0/MISC1 and VSC DB16..DB18 of an RGB-free 4:2:0 source of `depth` bits per component.
pub(crate) fn dp_420_rows(depth: u8) -> Vec<Row> {
    let code = match depth {
        6 => 0,
        10 => 2,
        12 => 3,
        16 => 4,
        _ => 1,
    };
    [
        (0xA02C_3CB8, 0x00, "rx1 MSA MISC0"),
        (0xA02C_3CB9, 0x40, "rx1 MSA MISC1: colour format is in the VSC SDP"),
        (0xA02C_5060, 0x30, "rx1 VSC DB16: pixel encoding 3 (4:2:0), colorimetry 0"),
        (0xA02C_5061, 0x80 | code, "rx1 VSC DB17: CTA range, bit depth code"),
        (0xA02C_5064, 0x00, "rx1 VSC DB18: content type"),
    ]
    .into_iter()
    .map(|(address, value, what)| Row { address, value, tag: Tag::I, what })
    .collect()
}

/// MSA MISC0/MISC1 of a source that is not 4:2:0 and not the all-zero default (full-range RGB). The same decoder takes
/// the format from MISC0 bits 2:1 and the quantisation range from bit 3 (CTA). `DisplayPort` has no unstated range.
pub(crate) fn dp_msa_rows(signal: &SignalState) -> Vec<Row> {
    let format: u8 = match signal.format {
        Format::Ycbcr422 => 1,
        Format::Ycbcr444 => 2,
        Format::Rgb | Format::Ycbcr420 => 0,
    };
    let limited = signal.range == Range::Limited;
    if format == 0 && !limited {
        return Vec::new();
    }
    let depth: u8 = match signal.depth {
        6 => 0,
        10 => 2,
        12 => 3,
        16 => 4,
        _ => 1,
    };
    let bt709 = u8::from(format != 0 && signal.colorimetry == Colorimetry::Bt709);
    let misc0 = depth << 5 | bt709 << 4 | u8::from(limited) << 3 | format << 1;
    [(0xA02C_3CB8, misc0, "rx1 MSA MISC0: depth, colour format, range"), (0xA02C_3CB9, 0x00, "rx1 MSA MISC1")]
        .into_iter()
        .map(|(address, value, what)| Row { address, value, tag: Tag::I, what })
        .collect()
}
