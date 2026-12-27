//! A small inflater written from RFC 1951 (stored, fixed and dynamic blocks; strict about incomplete codes and distances):
//! it checks the encoder, and [`inflate_zlib`] unpacks the compressed partitions of an image.

use crate::tables::{CL_ORDER, DIST_BASE, DIST_EXTRA, LEN_BASE, LEN_EXTRA};
use std::fmt;

/// Why a stream is not valid DEFLATE.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InflateError {
    /// The input ended inside a block.
    Truncated,
    /// A code, length, distance or header field is invalid.
    Invalid(&'static str),
}

impl fmt::Display for InflateError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Truncated => write!(f, "stream ends inside a block"),
            Self::Invalid(why) => write!(f, "invalid DEFLATE: {why}"),
        }
    }
}

impl std::error::Error for InflateError {}

/// What a stream uses: block counts and the largest code length, distance and block size in symbols.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct StreamInfo {
    /// Number of blocks.
    pub blocks: usize,
    /// How many of them are dynamic Huffman blocks.
    pub dynamic: usize,
    /// Longest code (literal/length, distance or code-length) in any dynamic block.
    pub max_code_len: u8,
    /// Largest match distance.
    pub max_dist: usize,
    /// Most symbols (literals and matches, without the end of block) in one block.
    pub max_block_symbols: usize,
    /// Fewest symbols in any block (0 when there is no block).
    pub min_block_symbols: usize,
    /// Literal symbols in the whole stream.
    pub literals: usize,
    /// Match symbols in the whole stream.
    pub matches: usize,
    /// Bytes produced by matches.
    pub match_bytes: usize,
    /// Matches of length 3 or 4.
    pub short_matches: usize,
}

struct Reader<'a> {
    d: &'a [u8],
    pos: usize,
    /// Also take what zlib takes: a literal/length or distance code with no code longer than one bit.
    zlib: bool,
    /// Most bytes to produce.
    limit: usize,
}

impl Reader<'_> {
    fn bit(&mut self) -> Result<u32, InflateError> {
        let b = *self.d.get(self.pos >> 3).ok_or(InflateError::Truncated)?;
        self.pos += 1;
        Ok(u32::from(b >> ((self.pos - 1) & 7)) & 1)
    }
    fn bits(&mut self, n: u32) -> Result<u32, InflateError> {
        (0..n).try_fold(0, |v, k| Ok(v | self.bit()? << k))
    }
}

/// Longest code DEFLATE allows.
const MAX_BITS: usize = 15;

/// The codes of one alphabet, as RFC 1951 section 3.2.2 numbers them: within a length the codes are consecutive, in
/// symbol order.
struct Table {
    /// Per length: the first code, and which symbols have a code of that length.
    lengths: [(u32, Vec<u16>); MAX_BITS + 1],
}

fn table(lengths: &[u8], need_complete: bool) -> Result<Table, InflateError> {
    let mut t = Table { lengths: Default::default() };
    for (symbol, &l) in (0u16..).zip(lengths) {
        if l > 0 {
            t.lengths[usize::from(l)].1.push(symbol);
        }
    }
    // The share of the code space in use, in units of the longest code.
    let mut used = 0usize;
    let mut next = 0u32;
    for (len, (first, symbols)) in t.lengths.iter_mut().enumerate().skip(1) {
        next <<= 1;
        *first = next;
        next += symbols.len() as u32;
        used += symbols.len() << (MAX_BITS - len);
    }
    if used > 1 << MAX_BITS {
        return Err(InflateError::Invalid("over-subscribed code"));
    }
    if need_complete && used < 1 << MAX_BITS {
        return Err(InflateError::Invalid("incomplete code"));
    }
    Ok(t)
}

fn decode(r: &mut Reader, t: &Table) -> Result<usize, InflateError> {
    let mut code = 0u32;
    for (first, symbols) in &t.lengths[1..] {
        code = code << 1 | r.bit()?;
        let known = code.checked_sub(*first).and_then(|i| symbols.get(i as usize));
        if let Some(&s) = known {
            return Ok(usize::from(s));
        }
    }
    Err(InflateError::Invalid("bad code"))
}

fn read_lengths(r: &mut Reader, cl: &Table, total: usize) -> Result<Vec<u8>, InflateError> {
    let mut lens: Vec<u8> = Vec::with_capacity(total);
    while lens.len() < total {
        let s = decode(r, cl)?;
        let (value, rep) = match s {
            0..=15 => (s as u8, 1),
            16 => (*lens.last().ok_or(InflateError::Invalid("repeat with no previous"))?, 3 + r.bits(2)?),
            17 => (0, 3 + r.bits(3)?),
            _ => (0, 11 + r.bits(7)?),
        };
        lens.extend(std::iter::repeat_n(value, rep as usize));
    }
    if lens.len() > total {
        return Err(InflateError::Invalid("code lengths overrun"));
    }
    Ok(lens)
}

fn dynamic_tables(r: &mut Reader, info: &mut StreamInfo) -> Result<(Table, Table), InflateError> {
    let (hlit, hdist, hclen) = (r.bits(5)? as usize + 257, r.bits(5)? as usize + 1, r.bits(4)? as usize + 4);
    if hlit > 286 || hdist > 30 {
        return Err(InflateError::Invalid("too many codes"));
    }
    let mut cl = [0u8; 19];
    for &s in &CL_ORDER[..hclen] {
        cl[s] = r.bits(3)? as u8;
    }
    let cl_table = table(&cl, true)?;
    let lens = read_lengths(r, &cl_table, hlit + hdist)?;
    info.max_code_len =
        info.max_code_len.max(lens.iter().copied().max().unwrap_or(0)).max(cl.iter().copied().max().unwrap_or(0));
    if lens[256] == 0 {
        return Err(InflateError::Invalid("no end of block code"));
    }
    let need = |part: &[u8]| !(r.zlib && part.iter().all(|&l| l <= 1));
    Ok((table(&lens[..hlit], need(&lens[..hlit]))?, table(&lens[hlit..], need(&lens[hlit..]))?))
}

fn codes(
    r: &mut Reader,
    out: &mut Vec<u8>,
    lit: &Table,
    dist: &Table,
    info: &mut StreamInfo,
) -> Result<(), InflateError> {
    let mut symbols = 0;
    loop {
        let s = decode(r, lit)?;
        match s {
            0..=255 => {
                room(r, out, 1)?;
                info.literals += 1;
                out.push(s as u8);
            }
            256 => {
                info.max_block_symbols = info.max_block_symbols.max(symbols);
                info.min_block_symbols = if info.blocks == 1 { symbols } else { info.min_block_symbols.min(symbols) };
                return Ok(());
            }
            _ => copy_match(r, out, s - 257, dist, info)?,
        }
        symbols += 1;
    }
}

fn copy_match(
    r: &mut Reader,
    out: &mut Vec<u8>,
    k: usize,
    dist: &Table,
    info: &mut StreamInfo,
) -> Result<(), InflateError> {
    let len = usize::from(*LEN_BASE.get(k).ok_or(InflateError::Invalid("bad length symbol"))?)
        + r.bits(u32::from(LEN_EXTRA[k]))? as usize;
    let dc = decode(r, dist)?;
    let d = usize::from(*DIST_BASE.get(dc).ok_or(InflateError::Invalid("bad distance symbol"))?)
        + r.bits(u32::from(DIST_EXTRA[dc]))? as usize;
    info.max_dist = info.max_dist.max(d);
    info.matches += 1;
    info.match_bytes += len;
    info.short_matches += usize::from(len <= 4);
    if d > out.len() {
        return Err(InflateError::Invalid("distance before the start"));
    }
    room(r, out, len)?;
    for _ in 0..len {
        out.push(out[out.len() - d]);
    }
    Ok(())
}

fn room(r: &Reader, out: &[u8], more: usize) -> Result<(), InflateError> {
    if more > r.limit.saturating_sub(out.len()) {
        return Err(InflateError::Invalid("output over the limit"));
    }
    Ok(())
}

fn fixed() -> Result<(Table, Table), InflateError> {
    let mut lit = vec![8u8; 288];
    lit[144..256].fill(9);
    lit[256..280].fill(7);
    Ok((table(&lit, true)?, table(&[5u8; 30], false)?))
}

/// Inflate a raw DEFLATE stream; returns the data and the number of input bytes the stream occupies.
///
/// # Errors
/// [`InflateError`] when the stream is truncated or not valid DEFLATE.
pub fn inflate(data: &[u8]) -> Result<(Vec<u8>, usize), InflateError> {
    inflate_with(&mut Reader { d: data, pos: 0, zlib: false, limit: usize::MAX }, &mut StreamInfo::default())
}

/// What a valid stream uses (see [`StreamInfo`]).
///
/// # Errors
/// [`InflateError`] when the stream is truncated or not valid DEFLATE.
pub fn describe(data: &[u8]) -> Result<StreamInfo, InflateError> {
    let mut info = StreamInfo::default();
    inflate_with(&mut Reader { d: data, pos: 0, zlib: false, limit: usize::MAX }, &mut info)?;
    Ok(info)
}

/// [`inflate`] taking the streams zlib takes (window 15), up to `limit` bytes of output.
///
/// # Errors
/// As [`inflate`], and when the output would pass `limit`.
pub fn inflate_zlib(data: &[u8], limit: usize) -> Result<(Vec<u8>, usize), InflateError> {
    inflate_with(&mut Reader { d: data, pos: 0, zlib: true, limit }, &mut StreamInfo::default())
}

fn inflate_with(r: &mut Reader, info: &mut StreamInfo) -> Result<(Vec<u8>, usize), InflateError> {
    let mut out = Vec::new();
    loop {
        let (last, kind) = (r.bit()?, r.bits(2)?);
        info.blocks += 1;
        match kind {
            0 => stored(r, &mut out)?,
            1 => {
                let (l, d) = fixed()?;
                codes(r, &mut out, &l, &d, info)?;
            }
            2 => {
                info.dynamic += 1;
                let (l, d) = dynamic_tables(r, info)?;
                codes(r, &mut out, &l, &d, info)?;
            }
            _ => return Err(InflateError::Invalid("block type 3")),
        }
        if last == 1 {
            return Ok((out, r.pos.div_ceil(8)));
        }
    }
}

fn stored(r: &mut Reader, out: &mut Vec<u8>) -> Result<(), InflateError> {
    r.pos = r.pos.div_ceil(8) * 8;
    let (n, nn) = (r.bits(16)?, r.bits(16)?);
    if n != !nn & 0xFFFF {
        return Err(InflateError::Invalid("stored length check"));
    }
    room(r, out, n as usize)?;
    for _ in 0..n {
        out.push(r.bits(8)? as u8);
    }
    Ok(())
}
