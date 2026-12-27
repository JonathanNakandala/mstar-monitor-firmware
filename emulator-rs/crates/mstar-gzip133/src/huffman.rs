//! Building one Huffman tree. Altered from zlib 1.3.1 `trees.c` (`build_tree`, `gen_bitlen`, `gen_codes`,
//! `pqdownheap`), Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler; see `NOTICE`.

use crate::static_trees::{CtData, L_CODES, MAX_BITS, StaticTreeDesc, bi_reverse, next_codes};

/// Most nodes a tree can have, plus one: index 0 of the heap is not used.
pub(crate) const HEAP_SIZE: usize = 2 * L_CODES + 1;
/// Index in the heap of the node with the lowest frequency.
const SMALLEST: usize = 1;

/// Work space shared by the three trees, and the block lengths they add up to.
pub(crate) struct TreeBuilder {
    bl_count: [u16; MAX_BITS + 1],
    /// The sons of `heap[n]` are `heap[2n]` and `heap[2n + 1]`. From `heap_max` on: the nodes taken out, by frequency.
    heap: [u16; HEAP_SIZE],
    heap_len: usize,
    heap_max: usize,
    /// Depth of each subtree: decides between equal frequencies.
    depth: [u8; HEAP_SIZE],
    /// Length of the block in bits with the trees built for it, and with the fixed trees.
    pub(crate) opt_len: i64,
    pub(crate) static_len: i64,
}

impl TreeBuilder {
    pub(crate) fn new() -> Self {
        Self {
            bl_count: [0; MAX_BITS + 1],
            heap: [0; HEAP_SIZE],
            heap_len: 0,
            heap_max: HEAP_SIZE,
            depth: [0; HEAP_SIZE],
            opt_len: 0,
            static_len: 0,
        }
    }

    /// Turn the frequencies in `tree` into codes and lengths; returns the largest code in use.
    pub(crate) fn build_tree(&mut self, tree: &mut [CtData], desc: &StaticTreeDesc) -> usize {
        let max_code = self.init_heap(tree, desc);
        for n in (1..=self.heap_len / 2).rev() {
            self.pqdownheap(tree, n);
        }

        // Join the two nodes of lowest frequency until one is left.
        let mut node = desc.elems;
        loop {
            let n = usize::from(self.heap[SMALLEST]);
            self.heap[SMALLEST] = self.heap[self.heap_len];
            self.heap_len -= 1;
            self.pqdownheap(tree, SMALLEST);
            let m = usize::from(self.heap[SMALLEST]);

            self.heap_max -= 2;
            self.heap[self.heap_max + 1] = n as u16;
            self.heap[self.heap_max] = m as u16;

            tree[node].code = tree[n].code + tree[m].code;
            self.depth[node] = self.depth[n].max(self.depth[m]) + 1;
            tree[n].len = node as u16;
            tree[m].len = node as u16;

            self.heap[SMALLEST] = node as u16;
            node += 1;
            self.pqdownheap(tree, SMALLEST);
            if self.heap_len < 2 {
                break;
            }
        }
        self.heap_max -= 1;
        self.heap[self.heap_max] = self.heap[SMALLEST];

        self.gen_bitlen(tree, max_code, desc);
        gen_codes(tree, max_code, &self.bl_count);
        max_code
    }

    /// Put every code in use on the heap, not yet ordered. At least two codes are made to exist, as inflaters expect.
    fn init_heap(&mut self, tree: &mut [CtData], desc: &StaticTreeDesc) -> usize {
        self.heap_len = 0;
        self.heap_max = HEAP_SIZE;
        let mut max_code = None;
        for (n, element) in tree[..desc.elems].iter_mut().enumerate() {
            if element.code == 0 {
                element.len = 0;
            } else {
                max_code = Some(n);
                self.push(n);
            }
        }
        while self.heap_len < 2 {
            let node = match max_code {
                Some(max @ 0..2) => max + 1,
                _ => 0,
            };
            max_code = max_code.max(Some(node));
            self.push(node);
            tree[node].code = 1;
            self.opt_len -= 1;
            if let Some(stree) = desc.static_tree {
                self.static_len -= i64::from(stree[node].len);
            }
        }
        max_code.unwrap_or(0)
    }

    fn push(&mut self, node: usize) {
        self.heap_len += 1;
        self.heap[self.heap_len] = node as u16;
        self.depth[node] = 0;
    }

    /// Lower frequency first, then lower depth.
    #[inline]
    fn smaller(&self, tree: &[CtData], n: u16, m: u16) -> bool {
        let (n, m) = (usize::from(n), usize::from(m));
        tree[n].code < tree[m].code || (tree[n].code == tree[m].code && self.depth[n] <= self.depth[m])
    }

    /// Move the node at `k` down until it is smaller than both its sons.
    fn pqdownheap(&mut self, tree: &[CtData], mut k: usize) {
        let v = self.heap[k];
        let mut j = k << 1;
        while j <= self.heap_len {
            if j < self.heap_len && self.smaller(tree, self.heap[j + 1], self.heap[j]) {
                j += 1;
            }
            if self.smaller(tree, v, self.heap[j]) {
                break;
            }
            self.heap[k] = self.heap[j];
            k = j;
            j <<= 1;
        }
        self.heap[k] = v;
    }

    /// Bit lengths from the finished tree, limited to `max_length`; adds the block's length to both totals.
    fn gen_bitlen(&mut self, tree: &mut [CtData], max_code: usize, desc: &StaticTreeDesc) {
        self.bl_count = [0; MAX_BITS + 1];
        let mut overflow = 0i32;
        tree[usize::from(self.heap[self.heap_max])].len = 0; // the root
        for h in self.heap_max + 1..HEAP_SIZE {
            let n = usize::from(self.heap[h]);
            let mut bits = usize::from(tree[usize::from(tree[n].len)].len) + 1;
            if bits > desc.max_length {
                bits = desc.max_length;
                overflow += 1;
            }
            tree[n].len = bits as u16;
            if n > max_code {
                continue; // not a leaf
            }
            self.bl_count[bits] += 1;
            let xbits = if n >= desc.extra_base { i64::from(desc.extra_bits[n - desc.extra_base]) } else { 0 };
            let freq = i64::from(tree[n].code);
            self.opt_len += freq * (bits as i64 + xbits);
            if let Some(stree) = desc.static_tree {
                self.static_len += freq * (i64::from(stree[n].len) + xbits);
            }
        }
        if overflow > 0 {
            self.shorten(tree, max_code, desc.max_length, overflow);
        }
    }

    /// Some codes came out too long: find lengths that fit, then hand them out again by frequency.
    fn shorten(&mut self, tree: &mut [CtData], max_code: usize, max_length: usize, mut overflow: i32) {
        while overflow > 0 {
            let mut bits = max_length - 1;
            while self.bl_count[bits] == 0 {
                bits -= 1;
            }
            self.bl_count[bits] -= 1; // one leaf moves down the tree
            self.bl_count[bits + 1] += 2; // and one code that was too long becomes its brother
            self.bl_count[max_length] -= 1;
            overflow -= 2;
        }
        let mut h = HEAP_SIZE;
        for bits in (1..=max_length).rev() {
            let mut n = self.bl_count[bits];
            while n != 0 {
                h -= 1;
                let m = usize::from(self.heap[h]);
                if m > max_code {
                    continue;
                }
                self.opt_len += (bits as i64 - i64::from(tree[m].len)) * i64::from(tree[m].code);
                tree[m].len = bits as u16;
                n -= 1;
            }
        }
    }
}

/// Give every element of nonzero length its code, bit-reversed for output.
fn gen_codes(tree: &mut [CtData], max_code: usize, bl_count: &[u16; MAX_BITS + 1]) {
    let mut next_code = next_codes(bl_count);
    for element in &mut tree[..=max_code] {
        if element.len != 0 {
            let next = &mut next_code[usize::from(element.len)];
            element.code = bi_reverse(*next, element.len);
            *next += 1;
        }
    }
}
