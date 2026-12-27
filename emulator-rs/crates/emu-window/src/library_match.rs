//! Which board profile an image file is, from its size and the profiles' identity byte ranges only. Std only. This
//! reads exactly the ranges `Board::check_image` compares (all inside the header and partition table), never a whole
//! image and never a partition; the verdict is only a reason to offer the image, loading still goes through the loaders.

use emu_machine::Board;
use std::collections::{BTreeMap, HashMap};
use std::fs::File;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

/// What the identity rule says about one file.
#[derive(Debug)]
pub(crate) struct Verdict {
    /// Ids of the profiles that matched.
    pub hits: Vec<String>,
    /// Why nothing matched (empty when something did).
    pub why: String,
    /// Hash of the identity ranges read (zero when none was read).
    pub fingerprint: u64,
}

fn read_at(f: &mut File, at: u32, len: usize) -> Option<Vec<u8>> {
    f.seek(SeekFrom::Start(u64::from(at))).ok()?;
    let mut v = vec![0; len];
    f.read_exact(&mut v).ok()?;
    Some(v)
}

fn size_ok(b: &Board, size: u64) -> bool {
    let (present, full) = (u64::from(b.flash.present), u64::from(b.flash.size));
    size >= present && !(b.flash.prefix_only && size >= full) && !b.identify.checks.is_empty()
}

fn size_reason(size: u64, boards: &[Board]) -> String {
    let min = boards.iter().map(|b| u64::from(b.flash.present)).min().unwrap_or(0);
    let max = boards.iter().map(|b| u64::from(b.flash.size)).max().unwrap_or(0);
    if size < min {
        format!("size not accepted: {size} bytes is below the smallest dump any profile takes ({min})")
    } else if size > max {
        format!("size not accepted: {size} bytes is above the largest flash any profile has ({max})")
    } else {
        format!("size not accepted: {size} bytes fits no profile (dump and update-image sizes differ per board)")
    }
}

/// What the library's layout (folder and file names, `firmware-library/README.md`) says an image is, when that is the
/// real reason no profile takes it. Nothing is read from the file.
fn known_kind(file: &Path) -> Option<&'static str> {
    let name = file.file_name()?.to_str()?;
    let in_dir = |d: &str| file.components().any(|c| c.as_os_str() == d);
    if ["_hub-image_", "_pd-image_", "_hid-image_"].iter().any(|k| name.contains(k)) {
        Some("hub, USB-PD or HID image, not a scaler firmware")
    } else if in_dir("xps2720") {
        Some("8051 firmware, not an AEON board")
    } else if in_dir("mst9u3") {
        Some("MST9U3, no profile for this board")
    } else {
        None
    }
}

/// The profiles `file` is, or the precise reason it is none.
#[must_use]
pub(crate) fn judge(file: &Path, size: u64, boards: &[Board]) -> Verdict {
    let mut v = identify(file, size, boards);
    if let (true, Some(why)) = (v.hits.is_empty(), known_kind(file)) {
        why.clone_into(&mut v.why);
    }
    v
}

fn identify(file: &Path, size: u64, boards: &[Board]) -> Verdict {
    let none = |why: String| Verdict { hits: Vec::new(), why, fingerprint: 0 };
    let fits: Vec<&Board> = boards.iter().filter(|b| size_ok(b, size)).collect();
    if fits.is_empty() {
        return none(size_reason(size, boards));
    }
    let Ok(mut f) = File::open(file) else { return none("cannot open the file".into()) };
    let mut cache: HashMap<(u32, usize), Option<Vec<u8>>> = HashMap::new();
    let mut hits = Vec::new();
    for b in &fits {
        let ok = b.identify.checks.iter().all(|c| {
            let got = cache.entry((c.at, c.bytes.len())).or_insert_with(|| read_at(&mut f, c.at, c.bytes.len()));
            got.as_deref() == Some(c.bytes.as_slice())
        });
        if ok {
            hits.push(b.id.clone());
        }
    }
    let sorted: BTreeMap<_, _> = cache.iter().collect();
    let mut h = DefaultHasher::new();
    sorted.hash(&mut h);
    let why = if hits.is_empty() {
        let ids: Vec<&str> = fits.iter().map(|b| b.id.as_str()).collect();
        format!("identity range mismatch: no profile for this board (checked {})", ids.join(", "))
    } else {
        String::new()
    };
    Verdict { hits, why, fingerprint: h.finish() }
}
