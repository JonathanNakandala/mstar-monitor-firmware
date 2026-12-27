//! Is the load address right? The code builds absolute addresses. With the right load address many of them land exactly on
//! the first character of a text; with a wrong one only a few do, by chance.

use crate::texts::Text;
use crate::{Ref, RefKind};

/// Load addresses below this are tried. The program runs from memory that begins at zero and is far smaller.
const TRIED: usize = 0x0100_0000;

/// How often built addresses land on the start of a text.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Fit {
    /// Different addresses that the code builds.
    pub built: usize,
    /// Texts they could land on.
    pub texts: usize,
    /// Landings with the given load address.
    pub given: u32,
    /// The other load address with the most landings (the lowest one if several have as many).
    pub other: u32,
    /// Landings with `other`.
    pub other_hits: u32,
}

/// Counts the landings for `base` and for every other load address below 16 MiB.
#[must_use]
pub fn check(refs: &[Ref], texts: &[Text], base: u32) -> Fit {
    let mut built: Vec<u32> = refs.iter().filter(|r| r.kind == RefKind::Built).map(|r| r.value).collect();
    built.sort_unstable();
    built.dedup();
    let mut hits = vec![0u32; TRIED];
    let mut given = 0;
    for &value in &built {
        for text in texts {
            let Some(load) = (value as usize).checked_sub(text.start) else { break };
            given += u32::from(load == base as usize);
            if let Some(n) = hits.get_mut(load) {
                *n += 1;
            }
        }
    }
    if let Some(n) = hits.get_mut(base as usize) {
        *n = 0;
    }
    let mut best = (0, 0);
    for (load, &n) in hits.iter().enumerate() {
        if n > best.1 {
            best = (load as u32, n);
        }
    }
    Fit { built: built.len(), texts: texts.len(), given, other: best.0, other_hits: best.1 }
}
