//! Blocks and tokens of a raw DEFLATE stream with their bit positions (stored blocks are not supported).

use crate::Error;
use crate::bits::peek;
use crate::block::Code;
use crate::huffman::codes;
use crate::tables::{DBASE, DEXTRA, LBASE, LEXTRA, ORDER};

pub(crate) struct Block {
    pub(crate) bit: usize,
    pub(crate) body: usize,
    pub(crate) out: usize,
    pub(crate) first: usize,
    pub(crate) stop: usize,
    pub(crate) eob: usize,
    pub(crate) out_end: usize,
    /// 288 literal/length and 30 distance code lengths.
    pub(crate) code: Code,
}

#[derive(Clone, Copy)]
pub(crate) struct Token {
    pub(crate) bit: u32,
    pub(crate) out: u32,
    pub(crate) len: u16,
    /// 0: literal `lit`, `len` then 1.
    pub(crate) dist: u16,
    pub(crate) lit: u8,
}

/// Where a window may start or end.
#[derive(Clone, Copy)]
pub(crate) struct Bound {
    pub(crate) bit: usize,
    pub(crate) out: usize,
    pub(crate) block: usize,
    pub(crate) mid: bool,
}

pub(crate) struct Stream {
    pub(crate) blocks: Vec<Block>,
    pub(crate) tokens: Vec<Token>,
    pub(crate) bits: usize,
    pub(crate) size: usize,
}

/// Decode table: `1 << top` entries `symbol << 4 | length`, 0 for no code.
struct Table {
    entries: Vec<u16>,
    top: u32,
}

impl Table {
    fn new(lengths: &[u8]) -> Self {
        let top = u32::from(lengths.iter().copied().max().unwrap_or(0));
        let mut entries = vec![0u16; 1 << top];
        for (s, (c, &n)) in codes(lengths).into_iter().zip(lengths).enumerate() {
            if n != 0 {
                for k in (usize::from(c)..1 << top).step_by(1 << n) {
                    entries[k] = (s as u16) << 4 | u16::from(n);
                }
            }
        }
        Self { entries, top }
    }
}

struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
}

impl Reader<'_> {
    fn peek(&self, n: u32) -> u32 {
        (peek(self.data, self.pos) & ((1u64 << n) - 1)) as u32
    }
    fn take(&mut self, n: u32) -> u32 {
        let v = self.peek(n);
        self.pos += n as usize;
        v
    }
    fn symbol(&mut self, t: &Table) -> Result<usize, Error> {
        let e = t.entries[self.peek(t.top) as usize];
        if e == 0 || self.pos > self.data.len() * 8 {
            return Err(Error::Internal("invalid code in the stock stream".into()));
        }
        self.pos += usize::from(e & 15);
        Ok(usize::from(e >> 4))
    }
}

fn dynamic_lengths(r: &mut Reader<'_>) -> Result<(Vec<u8>, Vec<u8>), Error> {
    let (nlit, ndist, ncode) = (r.take(5) as usize + 257, r.take(5) as usize + 1, r.take(4) as usize + 4);
    let mut meta = [0u8; 19];
    for &k in ORDER.iter().take(ncode) {
        meta[k] = r.take(3) as u8;
    }
    let mt = Table::new(&meta);
    let mut lengths: Vec<u8> = Vec::with_capacity(nlit + ndist);
    while lengths.len() < nlit + ndist {
        let s = r.symbol(&mt)?;
        let (value, count) = match s {
            0..16 => (s as u8, 1),
            16 => {
                let last = lengths.last().copied().ok_or_else(|| Error::Internal("repeat of nothing".into()))?;
                (last, 3 + r.take(2))
            }
            17 => (0, 3 + r.take(3)),
            _ => (0, 11 + r.take(7)),
        };
        lengths.extend(core::iter::repeat_n(value, count as usize));
    }
    let dist = lengths.split_off(nlit);
    Ok((lengths, dist))
}

fn fixed_lengths() -> (Vec<u8>, Vec<u8>) {
    let lit = [(144, 8u8), (112, 9), (24, 7), (8, 8)];
    (lit.iter().flat_map(|&(n, v)| core::iter::repeat_n(v, n)).collect(), vec![5; 30])
}

impl Stream {
    pub(crate) fn parse(data: &[u8]) -> Result<Self, Error> {
        let mut r = Reader { data, pos: 0 };
        let (mut blocks, mut tokens) = (Vec::new(), Vec::<Token>::with_capacity(data.len() / 2));
        let (mut out, mut last) = (0usize, false);
        while !last {
            let bit = r.pos;
            last = r.take(1) != 0;
            let (lit, dist) = match r.take(2) {
                2 => dynamic_lengths(&mut r)?,
                1 => fixed_lengths(),
                _ => return Err(Error::no_fit("stored block in the stock stream")),
            };
            let (lt, dt) = (Table::new(&lit), Table::new(&dist));
            let (body, start, first) = (r.pos, out, tokens.len());
            let mut code = Code { lit, dist };
            code.lit.resize(288, 0);
            code.dist.resize(30, 0);
            let eob = loop {
                let at = r.pos;
                let s = r.symbol(&lt)?;
                if s == 256 {
                    break at;
                }
                let mut t = Token { bit: at as u32, out: out as u32, len: 1, dist: 0, lit: 0 };
                if s < 256 {
                    t.lit = s as u8;
                } else {
                    let s = s - 257;
                    t.len = (LBASE[s] + r.take(LEXTRA[s])) as u16;
                    let d = r.symbol(&dt)?;
                    t.dist = (DBASE[d] + r.take(DEXTRA[d])) as u16;
                }
                out += usize::from(t.len);
                tokens.push(t);
            };
            blocks.push(Block { bit, body, out: start, first, stop: tokens.len(), eob, out_end: out, code });
        }
        Ok(Self { blocks, tokens, bits: r.pos, size: out })
    }

    /// The bit after token `i` (before an end-of-block code, not after it).
    pub(crate) fn token_end(&self, i: usize) -> usize {
        let last_eob = self.blocks.last().map_or(0, |b| b.eob);
        let Some(next) = self.tokens.get(i + 1) else { return last_eob };
        let b = self.blocks.partition_point(|x| x.first <= i).saturating_sub(1);
        if i + 1 < self.blocks[b].stop { next.bit as usize } else { self.blocks[b].eob }
    }

    pub(crate) fn boundaries(&self) -> Vec<Bound> {
        let mut out = Vec::with_capacity(self.tokens.len() + 2 * self.blocks.len() + 1);
        for (k, b) in self.blocks.iter().enumerate() {
            out.push(Bound { bit: b.bit, out: b.out, block: k, mid: false });
            let inner = self.tokens.get(b.first + 1..b.stop).unwrap_or_default();
            out.extend(inner.iter().map(|t| Bound { bit: t.bit as usize, out: t.out as usize, block: k, mid: true }));
            out.push(Bound { bit: b.eob, out: b.out_end, block: k, mid: true });
        }
        out.push(Bound { bit: self.bits, out: self.size, block: self.blocks.len() - 1, mid: false });
        out
    }
}
