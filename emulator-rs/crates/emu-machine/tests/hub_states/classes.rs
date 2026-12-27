//! The boot-failure classes of each is a list of byte edits applied to a COPY of the flash image in memory.
//! No file is written; only offsets, lengths and the SHA-256 of the damaged image reach the report.
#![allow(dead_code, unreachable_pub, clippy::indexing_slicing)]

/// One edit of a flash range.
#[derive(Clone, Copy)]
pub enum Edit {
    /// Flip bit 0 of the byte at the offset.
    Flip(usize),
    /// Fill `[from, to)` with a byte.
    Fill(usize, usize, u8),
}

/// A failure class: id, the class letter, a description and the edits.
pub struct Class {
    pub id: &'static str,
    pub group: &'static str,
    pub what: &'static str,
    pub edits: &'static [Edit],
}

pub const CLASSES: &[Class] = &[
    Class { id: "stock", group: "control", what: "unmodified image (control)", edits: &[] },
    Class {
        id: "app-crc-bit-flip",
        group: "a",
        what: "one bit flipped inside the boot-CRC range (prefix, 0x30200)",
        edits: &[Edit::Flip(0x30200)],
    },
    Class {
        id: "app-blank",
        group: "a",
        what: "application range [0x30080,0x15e474) erased to 0xFF",
        edits: &[Edit::Fill(0x30080, 0x15_E474, 0xFF)],
    },
    Class {
        id: "torn-sector-erased",
        group: "a",
        what: "power fail during the 0x30000 sector program: tail from 0x30800 left erased (0xFF)",
        edits: &[Edit::Fill(0x30800, 0x31000, 0xFF)],
    },
    Class {
        id: "torn-sector-zero",
        group: "a",
        what: "as torn-sector-erased with a zero-filled tail",
        edits: &[Edit::Fill(0x30800, 0x31000, 0x00)],
    },
    Class {
        id: "descriptor-crc-word",
        group: "a",
        what: "descriptor +0x14 (stored boot CRC) with one bit flipped",
        edits: &[Edit::Flip(0x10014)],
    },
    Class {
        id: "partition-body-bit-flip",
        group: "b",
        what: "one bit flipped in a partition body (0x180000, no loader check)",
        edits: &[Edit::Flip(0x18_0000)],
    },
    Class {
        id: "stage1-word-zeroed",
        group: "c",
        what: "four bytes of stage 1 zeroed (flash 0x2200); behaviour depends on the bytes",
        edits: &[Edit::Fill(0x2200, 0x2204, 0)],
    },
    Class {
        id: "stage2-word-zeroed",
        group: "c",
        what: "four bytes of stage 2 zeroed (flash 0x7238, the CRC compare area); behaviour depends on the bytes",
        edits: &[Edit::Fill(0x7238, 0x723C, 0)],
    },
    Class {
        id: "descriptor-sector-zeroed",
        group: "d",
        what: "descriptor fields 0x10000..0x10080 zeroed",
        edits: &[Edit::Fill(0x10000, 0x10080, 0)],
    },
    Class {
        id: "pm-vectors-zeroed",
        group: "d",
        what: "PM bank 0 vectors 0x10080..0x10100 zeroed",
        edits: &[Edit::Fill(0x10080, 0x10100, 0)],
    },
];

/// The damaged copy of `image`.
pub fn apply(image: &[u8], class: &Class) -> Vec<u8> {
    let mut out = image.to_vec();
    for e in class.edits {
        match *e {
            Edit::Flip(at) => out[at] ^= 1,
            Edit::Fill(from, to, v) => out[from..to].fill(v),
        }
    }
    out
}

/// `[from, to)` ranges edited, for the report.
pub fn ranges(class: &Class) -> Vec<(usize, usize)> {
    class
        .edits
        .iter()
        .map(|e| match *e {
            Edit::Flip(at) => (at, at + 1),
            Edit::Fill(from, to, _) => (from, to),
        })
        .collect()
}
