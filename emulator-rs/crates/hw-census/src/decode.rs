//! Panel timing decode of the last values a trace left in the transmitter blocks, plus the link arithmetic.

use crate::regs::Census;

/// Payload of one `DisplayPort` main link at HBR2 (5.4 Gbit/s per lane, 4 lanes, 8b/10b), in bit/s.
pub const HBR2_X4_PAYLOAD: f64 = 17.28e9;

/// One field of a transmitter block layout.
#[derive(Debug, Clone, Copy)]
pub struct Field {
    /// Field name.
    pub name: &'static str,
    /// Register (handle low byte) inside the block.
    pub reg: u32,
    /// Tag of the meaning: `C` when a function name or description in the repository states it, `I` when only the
    /// value suggests it.
    pub tag: &'static str,
}

/// A register layout of a DP transmitter block and the banks of its instances.
#[derive(Debug, Clone, Copy)]
pub struct Layout {
    /// Layout name.
    pub name: &'static str,
    /// Bank of instance 0.
    pub base_bank: u32,
    /// Banks between instances.
    pub stride: u32,
    /// Instances to look at.
    pub instances: u32,
    /// Fields.
    pub fields: &'static [Field],
}

const fn f(name: &'static str, reg: u32, tag: &'static str) -> Field {
    Field { name, reg, tag }
}

/// The Dell/KTC/GP27U/layout: main-stream timing at 0x113008.. (Dell `FUN_002190fe`, R2/62).
pub const SINGLE_BLOCK: Layout = Layout {
    name: "single_block_1130",
    base_bank: 0x1130,
    stride: 1,
    instances: 2,
    fields: &[
        f("htotal", 0x08, "C"),
        f("vtotal", 0x0a, "C"),
        f("w0c", 0x0c, "U"),
        f("w0e", 0x0e, "U"),
        f("hactive", 0x10, "C"),
        f("vactive", 0x12, "C"),
    ],
};

/// The Samsung layout: per-port blocks at 0x113454.. + n * 0x300 (static decode of the Samsung timing writer).
pub const PER_PORT: Layout = Layout {
    name: "per_port_1134",
    base_bank: 0x1134,
    stride: 3,
    instances: 4,
    fields: &[
        f("htotal", 0x54, "I"),
        f("w56", 0x56, "U"),
        f("w58", 0x58, "U"),
        f("vtotal", 0x5a, "I"),
        f("w5c", 0x5c, "U"),
        f("w5e", 0x5e, "U"),
        f("hactive", 0x60, "I"),
        f("vactive", 0x62, "I"),
    ],
};

/// The halfword at register `reg` of bank `bank`.
fn field_value(c: &Census, bank: u32, reg: u32) -> Option<u16> {
    let o = (reg >> 1) * 4 + (reg & 1);
    c.half(0xa000_0000 + bank * 0x200 + o)
}

/// Rows `family layout instance field value meaning_tag note` for every instance whose geometry words were all
/// written; the value tag is `C` (observed in a run), the meaning tag is the field's.
#[must_use]
pub fn decode_rows(family: &str, c: &Census, layout: &Layout) -> Vec<String> {
    let mut rows = Vec::new();
    for inst in 0..layout.instances {
        let bank = layout.base_bank + inst * layout.stride;
        let get = |name: &str| layout.fields.iter().find(|x| x.name == name).and_then(|x| field_value(c, bank, x.reg));
        let (Some(ha), Some(va)) = (get("hactive"), get("vactive")) else { continue };
        if ha == 0 || va == 0 {
            continue;
        }
        for fld in layout.fields {
            if let Some(v) = field_value(c, bank, fld.reg) {
                rows.push(format!(
                    "{family}\t{}\t{inst}\t{}\t{v}\tC\t{}\tbank 0x{bank:04x} register 0x{:02x}",
                    layout.name, fld.name, fld.tag, fld.reg
                ));
            }
        }
        if let (Some(ht), Some(vt)) = (get("htotal"), get("vtotal"))
            && ht != 0
            && vt != 0
        {
            rows.extend(arithmetic_rows(family, layout.name, inst, u32::from(ht), u32::from(vt)));
        }
    }
    rows
}

/// Derived rows (tag `A`, arithmetic on the totals): pixels per frame, and the highest refresh one HBR2 x4 link
/// carries at 24 and 30 bit per pixel.
#[must_use]
pub fn arithmetic_rows(family: &str, layout: &str, inst: u32, ht: u32, vt: u32) -> Vec<String> {
    let px = f64::from(ht) * f64::from(vt);
    let mut rows = vec![format!("{family}\t{layout}\t{inst}\tpixels_per_frame\t{}\tA\tA\thtotal*vtotal", ht * vt)];
    for bpp in [24.0, 30.0] {
        let hz = HBR2_X4_PAYLOAD / (bpp * px);
        rows.push(format!(
            "{family}\t{layout}\t{inst}\tmax_hz_hbr2x4_{}bpp\t{hz:.1}\tA\tA\tone link, per instance",
            bpp as u32
        ));
    }
    rows
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::bus::Access;

    fn put(c: &mut Census, bank: u32, reg: u32, v: u16) {
        let o = (reg >> 1) * 4;
        let base = 0xa000_0000 + bank * 0x200 + o;
        c.add(&Access { address: base, icount: 1, write: true, size: 2, value: u32::from(v) });
    }

    #[test]
    fn decodes_a_dell_like_block_and_the_link_arithmetic() {
        let mut c = Census::default();
        for (reg, v) in [(0x08, 4000), (0x0a, 2222), (0x10, 3840), (0x12, 2160)] {
            put(&mut c, 0x1130, reg, v);
        }
        let rows = decode_rows("dell", &c, &SINGLE_BLOCK);
        assert!(rows.iter().any(|r| r.starts_with("dell\tsingle_block_1130\t0\thtotal\t4000\t")));
        let hz = rows.iter().find(|r| r.contains("max_hz_hbr2x4_30bpp")).unwrap();
        assert!(hz.contains("\t64.8\t"), "{hz}");
        assert!(rows.iter().all(|r| !r.contains("\t1\thtotal")), "instance 1 was never written");
    }

    #[test]
    fn a_block_without_geometry_gives_no_rows() {
        let mut c = Census::default();
        put(&mut c, 0x1131, 0x08, 0);
        assert!(decode_rows("lg", &c, &SINGLE_BLOCK).is_empty());
    }
}
