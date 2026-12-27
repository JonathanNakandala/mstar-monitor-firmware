//! Mutation corpus on a synthetic image: every kind of damage gives the same error text as the Python reference
//! (the texts are asserted literally; `tests/test_image_differential.py` runs the same mutations through both).
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_image::{
    ImageError, LOAD_ADDRESS, PREFIX_LENGTH, TABLE_MAGIC, TABLE_OFFSET_IN_PREFIX, descriptor_words, entries_lenient,
    find_descriptor, find_table, locate, parse_entries, second_slot_word,
};

const PREFIX: usize = 0x1_0800;
const DESC: usize = 0x1_0000;

fn image(count: u16) -> Vec<u8> {
    let mut d = vec![0u8; 0x3_0000];
    let t = PREFIX + TABLE_OFFSET_IN_PREFIX;
    d[t..t + 8].copy_from_slice(&TABLE_MAGIC);
    d[t + 12..t + 14].copy_from_slice(&count.to_be_bytes());
    for i in 0..usize::from(count) {
        let e = t + 14 + 11 * i;
        d[e..e + 2].copy_from_slice(&(0x0100 + i as u16).to_be_bytes());
        d[e + 2..e + 6].copy_from_slice(&(0x2_0000u32 + 0x100 * i as u32).to_be_bytes());
        d[e + 6..e + 10].copy_from_slice(&0x100u32.to_be_bytes());
        d[e + 10] = 4;
    }
    let words = [PREFIX as u32, LOAD_ADDRESS, 0x30_0000, 0x2_8000, 0, 0xdead_beef, 0, 0, 0x2_9000, DESC as u32, 0, 0];
    for (i, w) in words.iter().enumerate() {
        d[DESC + 4 * i..DESC + 4 * i + 4].copy_from_slice(&w.to_le_bytes());
    }
    d
}

fn text(r: Result<impl Sized, ImageError>) -> String {
    r.err().map(|e| e.to_string()).unwrap()
}

#[test]
fn good_image() {
    let l = locate(&image(3)).unwrap();
    assert_eq!((l.table_at, l.prefix, l.descriptor_at, l.entries.len()), (PREFIX + 0x2000, PREFIX, DESC, 3));
    assert_eq!(l.entries[1].ident, 0x0101);
    assert_eq!(l.entries[1].address, 0x2_0100);
}

#[test]
fn bad_magic_and_closeness() {
    let mut d = image(3);
    d[PREFIX + TABLE_OFFSET_IN_PREFIX] ^= 1;
    assert_eq!(text(locate(&d)), "partition table magic 54 45 4c 09 58 33 69 00 not found");
    let mut e = vec![0u8; 0x4000];
    e[0x1000..0x1008].copy_from_slice(&TABLE_MAGIC);
    assert_eq!(text(locate(&e)), "partition table too close to the start");
    assert_eq!(find_table(&e), Ok(0x1000));
}

#[test]
fn descriptor_problems() {
    let mut d = image(3);
    d[DESC + 4] ^= 1;
    assert_eq!(text(locate(&d)), "image descriptor not found");
    // an unaligned hit is skipped, an aligned one after it is found
    let mut u = image(3);
    let pat: Vec<u8> = u[DESC..DESC + 8].to_vec();
    u[DESC..DESC + 8].fill(0);
    u[0x8001..0x8009].copy_from_slice(&pat);
    assert_eq!(text(find_descriptor(&u, PREFIX)), "image descriptor not found");
    u[0x9000..0x9008].copy_from_slice(&pat);
    assert_eq!(find_descriptor(&u, PREFIX), Ok(0x9000));
    // truncated descriptor: twelve words do not fit (reachable through the reader, not through `locate`)
    assert_eq!(
        text(descriptor_words(&image(3), 0x2_FFF0, 12)),
        "read of 48 bytes at 0x2fff0 leaves the 0x30000-byte buffer"
    );
    assert_eq!(descriptor_words(&image(3), DESC, 12).unwrap().len(), 12);
    // end field out of range
    let mut e = image(3);
    e[DESC + 12..DESC + 16].copy_from_slice(&0xffff_ffffu32.to_le_bytes());
    assert_eq!(text(locate(&e)), "descriptor end is out of range");
    e[DESC + 12..DESC + 16].copy_from_slice(&((PREFIX + PREFIX_LENGTH) as u32).to_le_bytes());
    assert_eq!(text(locate(&e)), "descriptor end is out of range");
}

#[test]
fn table_counts() {
    assert_eq!(text(locate(&image(0))), "empty partition table");
    // count beyond the area: the 201st entry leaves the buffer
    let mut d = image(3);
    let t = PREFIX + TABLE_OFFSET_IN_PREFIX;
    d.truncate(t + 14 + 11 * 2 + 5);
    d[t + 12..t + 14].copy_from_slice(&3u16.to_be_bytes());
    assert_eq!(
        parse_entries(&d, t).unwrap_err().to_string(),
        format!("read of 11 bytes at {:#x} leaves the {:#x}-byte buffer", t + 36, d.len())
    );
    let lenient = entries_lenient(&d, t).unwrap();
    assert_eq!(lenient.len(), 2);
    // count field itself cut off
    d.truncate(t + 13);
    assert_eq!(
        text(parse_entries(&d, t)),
        format!("read of 2 bytes at {:#x} leaves the {:#x}-byte buffer", t + 12, d.len())
    );
    assert_eq!(entries_lenient(&d, t).unwrap().len(), 0);
    // huge count is capped for the lenient reader
    let mut h = image(3);
    h[t + 12..t + 14].copy_from_slice(&0xffffu16.to_be_bytes());
    assert_eq!(entries_lenient(&h, t).unwrap().len(), 512.min((h.len() - t - 14) / 11));
    assert!(entries_lenient(&h, t + 1).is_none());
}

#[test]
fn second_slot() {
    let mut d = image(3);
    assert_eq!(second_slot_word(&d, DESC), Some(0));
    d[DESC + 0x18..DESC + 0x1c].copy_from_slice(&0x1234_5678u32.to_le_bytes());
    assert_eq!(second_slot_word(&d, DESC), Some(0x1234_5678));
    assert_eq!(second_slot_word(&d, d.len() - 0x1b), None);
    assert_eq!(second_slot_word(&d, usize::MAX), None);
}

/// The reader `emu-machine`'s `board/partitions.rs` had before it used this crate, kept here as the reference.
fn previous_reader(image: &[u8], at: usize) -> Option<Vec<(u16, u32, u32)>> {
    let be16 = |at: usize| image.get(at..at + 2).map(|b| u16::from_be_bytes([b[0], b[1]]));
    let be32 = |at: usize| image.get(at..at + 4).map(|b| u32::from_be_bytes([b[0], b[1], b[2], b[3]]));
    if image.get(at..at + 8) != Some(&TABLE_MAGIC[..]) {
        return None;
    }
    let count = usize::from(be16(at + 12).unwrap_or(0)).min(512);
    let mut out = Vec::new();
    for i in 0..count {
        let e = at + 14 + 11 * i;
        let (Some(id), Some(addr), Some(len)) = (be16(e), be32(e + 2), be32(e + 6)) else { break };
        out.push((id, addr, len));
    }
    Some(out)
}

#[test]
fn lenient_reader_equals_the_previous_one_on_every_truncation_and_count() {
    let t = PREFIX + TABLE_OFFSET_IN_PREFIX;
    for count in [0u16, 1, 3, 40, 511, 512, 513, 0xffff] {
        let mut d = image(3);
        d[t + 12..t + 14].copy_from_slice(&count.to_be_bytes());
        for cut in (t..t + 14 + 11 * 6 + 3).chain([d.len()]) {
            let part = &d[..cut.min(d.len())];
            let new =
                entries_lenient(part, t).map(|v| v.iter().map(|e| (e.ident, e.address, e.length)).collect::<Vec<_>>());
            assert_eq!(new, previous_reader(part, t), "count {count} cut {cut}");
        }
    }
}
