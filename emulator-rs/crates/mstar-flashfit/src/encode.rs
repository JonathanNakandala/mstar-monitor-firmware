//! The replacement bits for one window of the stock stream.

use crate::Error;
use crate::bits::Writer;
use crate::block::{self, size};
use crate::fit::Fitter;
use crate::huffman::codes;
use crate::lz::{matches, parse};
use crate::optimal::{Block, costs, optimal};
use crate::stretch::stretch;

/// `(A, B, replacement bits, spare bits before stretching)`.
pub(crate) struct Encoded {
    pub(crate) a: usize,
    pub(crate) b: usize,
    pub(crate) bits: Writer,
    pub(crate) spare: usize,
}

fn exact(a: usize, b: usize, bits: Writer, spare: usize) -> Result<Encoded, Error> {
    if bits.n != b - a {
        return Err(Error::Internal(format!("window of {} bits encoded as {}", b - a, bits.n)));
    }
    Ok(Encoded { a, b, bits, spare })
}

impl Fitter {
    /// Inside one stock block: try its own tables first (no new header). `None` when that does not work out.
    fn inside(&self, i: usize, j: usize) -> Option<Result<Encoded, Error>> {
        let (x, y) = (self.bounds[i], self.bounds[j]);
        let (a, b, pa, pb) = (x.bit, y.bit, x.out, y.out);
        if !(x.block == y.block && x.mid && y.mid && pb - pa < 200_000) {
            return None;
        }
        let code = &self.stream.blocks[x.block].code;
        let absent = 1_000_000_000;
        let cand = matches(&self.app, pa, pb, 256);
        let toks = parse(&self.app, pa, pb, &cand, &costs(&code.lit, absent), &costs(&code.dist, absent));
        let mut p = pa;
        for t in &toks {
            if t.dist == 0 && code.lit[usize::from(self.app[p])] == 0 {
                return None;
            }
            p += usize::from(t.len);
        }
        let plain = block::encode(&self.app, pa, &toks, code, false, true).n;
        let spare = (b - a).checked_sub(plain)?;
        let block = Block { at: pa, toks, code: code.clone() };
        match stretch(&self.app, vec![block], spare) {
            Ok(v) => {
                let w = block::encode(&self.app, pa, &v[0].toks, &v[0].code, false, true);
                Some(exact(a, b, w, spare))
            }
            Err(Error::NoFit { .. }) => None,
            Err(e) => Some(Err(e)),
        }
    }

    /// The replacement for boundaries `i..j`.
    pub(crate) fn encode(&self, i: usize, j: usize) -> Result<Encoded, Error> {
        if let Some(done) = self.inside(i, j) {
            return done;
        }
        let (x, y) = (self.bounds[i], self.bounds[j]);
        let (a, b) = (x.bit, y.bit);
        let (mut head, mut tail) = (Writer::default(), Writer::default());
        if x.mid {
            let lit = &self.stream.blocks[x.block].code.lit;
            head.put(u64::from(codes(lit)[256]), u32::from(lit[256]));
        }
        if y.mid {
            let blk = &self.stream.blocks[y.block];
            tail.copy_from(&self.raw, blk.bit, blk.body - blk.bit);
        }
        let last = b == self.stream.bits;
        let blocks = optimal(&self.app, x.out, y.out);
        let need: usize =
            head.n + tail.n + blocks.iter().map(|k| size(&self.app, k.at, &k.toks, &k.code)).sum::<usize>();
        let Some(spare) = (b - a).checked_sub(need) else {
            let deficit = (need - (b - a)) as u64;
            return Err(Error::NoFit { message: format!("{deficit} bits too long"), deficit });
        };
        let blocks = stretch(&self.app, blocks, spare)?;
        let mut w = head;
        for (k, blk) in blocks.iter().enumerate() {
            let last = last && k == blocks.len() - 1;
            w.append(&block::encode(&self.app, blk.at, &blk.toks, &blk.code, last, false));
        }
        w.append(&tail);
        exact(a, b, w, spare)
    }
}
