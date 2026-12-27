//! The candidate index for [`crate::form::find`]: for each pair of leading bytes, the forms that can match them, in
//! priority order (most fixed bits first, ties in table order), so a lookup scans only the few forms the first two
//! bytes leave possible instead of every form the first byte leaves possible. Identical lists are stored once.

use std::collections::HashMap;

/// What the index needs of one form: the fixed-bit mask and value (the instruction word, big-endian) and the length.
#[derive(Clone, Copy)]
pub(crate) struct Shape {
    pub(crate) mask: u32,
    pub(crate) value: u32,
    pub(crate) len: usize,
}

/// A candidate: the form's position in the priority-ordered form list, with its mask and value inline.
#[derive(Clone, Copy)]
pub(crate) struct Cand {
    pub(crate) mask: u32,
    pub(crate) value: u32,
    pub(crate) index: usize,
}

pub(crate) struct Index {
    /// Length announced by a first byte, 0 if no form starts with it.
    len: [u8; 256],
    /// List number for each `first << 8 | second`.
    slot: Vec<u32>,
    lists: Vec<Box<[Cand]>>,
}

/// The result of looking up the start of a buffer.
pub(crate) enum Lookup<'a> {
    /// No form starts with the first byte, or none fits the first two bytes.
    Miss,
    /// A form starts with the first byte but the buffer is shorter than its length.
    Short,
    /// The candidates and the length they share.
    Cands(&'a [Cand], usize),
}

impl Index {
    pub(crate) fn build(shapes: &[Shape]) -> Self {
        let mut len = [0u8; 256];
        let mut slot = vec![0u32; 1 << 16];
        let mut lists: Vec<Box<[Cand]>> = vec![Box::new([])];
        let mut seen: HashMap<Vec<usize>, u32> = HashMap::new();
        seen.insert(Vec::new(), 0);
        for (first, announced) in len.iter_mut().enumerate() {
            let on_first = |s: &Shape| (first as u32) & (s.mask >> (8 * (s.len - 1))) == s.value >> (8 * (s.len - 1));
            let cands: Vec<(usize, &Shape)> = shapes.iter().enumerate().filter(|(_, s)| on_first(s)).collect();
            if let Some((_, s)) = cands.first() {
                *announced = u8::try_from(s.len).unwrap_or(0);
            }
            for second in 0..256usize {
                let key: Vec<usize> = cands
                    .iter()
                    .filter(|(_, s)| {
                        let at = 8 * (s.len - 2);
                        (second as u32) & (s.mask >> at) & 0xff == (s.value >> at) & 0xff & (s.mask >> at)
                    })
                    .map(|(i, _)| *i)
                    .collect();
                let next = lists.len() as u32;
                let id = *seen.entry(key.clone()).or_insert(next);
                if id == next {
                    lists.push(
                        key.iter()
                            .filter_map(|i| shapes.get(*i).map(|s| Cand { mask: s.mask, value: s.value, index: *i }))
                            .collect(),
                    );
                }
                if let Some(cell) = slot.get_mut(first << 8 | second) {
                    *cell = id;
                }
            }
        }
        Self { len, slot, lists }
    }

    /// Candidate forms for the start of `bytes`.
    pub(crate) fn lookup(&self, bytes: &[u8]) -> Lookup<'_> {
        let (Some(first), Some(len)) = (bytes.first(), bytes.first().and_then(|f| self.len.get(usize::from(*f))))
        else {
            return Lookup::Short;
        };
        let len = usize::from(*len);
        if len == 0 {
            return Lookup::Miss;
        }
        let Some(second) = bytes.get(1).filter(|_| bytes.len() >= len) else { return Lookup::Short };
        let id = self.slot.get(usize::from(*first) << 8 | usize::from(*second)).copied().unwrap_or(0);
        self.lists.get(id as usize).map_or(Lookup::Miss, |l| Lookup::Cands(l, len))
    }

    /// The length announced by a first byte (0 if none), for the tests.
    #[cfg(test)]
    pub(crate) fn first_len(&self, first: u8) -> usize {
        usize::from(self.len.get(usize::from(first)).copied().unwrap_or(0))
    }
}
