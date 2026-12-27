//! Snapshots in memory, cut into content-defined chunks: a snapshot is about 27 MB and two of them differ in little,
//! also when a longer executed set has moved everything behind it.

use std::collections::HashMap;
use std::collections::hash_map::DefaultHasher;
use std::hash::Hasher;
use std::rc::Rc;

const MIN: usize = 1024;
const MAX: usize = 32 * 1024;
const MASK: u64 = (1 << 12) - 1;

/// The chunks of all states.
pub(crate) struct Store {
    gear: [u64; 256],
    chunks: HashMap<(u64, usize), Rc<[u8]>>,
    pub(crate) bytes: usize,
}

/// One state: its chunks in order.
pub(crate) type State = Vec<Rc<[u8]>>;

impl Store {
    pub(crate) fn new() -> Self {
        let mut r = crate::rng::Rng::new(17);
        let mut gear = [0; 256];
        for g in &mut gear {
            *g = r.next();
        }
        Self { gear, chunks: HashMap::new(), bytes: 0 }
    }

    fn cut(&self, data: &[u8]) -> usize {
        let mut h = 0u64;
        for (i, b) in data.iter().enumerate().take(MAX) {
            h = (h << 1).wrapping_add(self.gear.get(usize::from(*b)).copied().unwrap_or(0));
            if i >= MIN && (h >> 40) & MASK == 0 {
                return i + 1;
            }
        }
        data.len().min(MAX)
    }

    pub(crate) fn put(&mut self, mut data: &[u8]) -> State {
        let mut out = Vec::new();
        while !data.is_empty() {
            let (chunk, rest) = data.split_at(self.cut(data));
            data = rest;
            let mut h = DefaultHasher::new();
            h.write(chunk);
            let bytes = &mut self.bytes;
            let kept = self.chunks.entry((h.finish(), chunk.len())).or_insert_with(|| {
                *bytes += chunk.len();
                Rc::from(chunk)
            });
            out.push(Rc::clone(kept));
        }
        out
    }
}

pub(crate) fn join(state: &State) -> Vec<u8> {
    let mut out = Vec::with_capacity(state.iter().map(|c| c.len()).sum());
    for c in state {
        out.extend_from_slice(c);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_shifted_copy_costs_little_and_comes_back_whole() {
        let mut r = crate::rng::Rng::new(3);
        let first: Vec<u8> = (0..300_000).map(|_| r.next() as u8).collect();
        let mut second = vec![1, 2, 3];
        second.extend_from_slice(&first);
        let mut store = Store::new();
        let a = store.put(&first);
        let one = store.bytes;
        let b = store.put(&second);
        assert_eq!((join(&a), join(&b)), (first, second));
        assert!(store.bytes - one < 70_000, "{} new bytes", store.bytes - one);
    }
}
