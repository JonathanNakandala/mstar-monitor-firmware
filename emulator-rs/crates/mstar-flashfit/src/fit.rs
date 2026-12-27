//! Which tokens must change, which sectors to rewrite, and the search for windows that fit.

use crate::Error;
use crate::encode::Encoded;
use crate::stream::{Bound, Stream};

const SECTOR: i64 = 0x1000;

/// One rewritten window.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Window {
    /// First and last sector number.
    pub sectors: (i64, i64),
    /// Stream bits replaced.
    pub bits: usize,
    /// Spare bits before stretching.
    pub spare: usize,
}

/// The result of [`Fitter::fit`].
#[derive(Debug)]
pub struct Fit {
    /// The new stream, as long as the stock one.
    pub stream: Vec<u8>,
    /// Sector numbers that differ from the stock stream.
    pub changed: Vec<i64>,
    /// Sector numbers holding tokens that must change.
    pub must: Vec<i64>,
    /// How many stock tokens must change.
    pub tokens: usize,
    /// The windows, in the order found.
    pub windows: Vec<Window>,
}

/// A stock stream and the application it must inflate to afterwards.
pub struct Fitter {
    pub(crate) raw: Vec<u8>,
    old: Vec<u8>,
    pub(crate) app: Vec<u8>,
    base: i64,
    limit: i64,
    pub(crate) stream: Stream,
    pub(crate) bounds: Vec<Bound>,
}

type Range = (usize, usize);
type Found = (i64, i64, Encoded);

impl Fitter {
    /// `stream` at flash offset `base`, `old` what it inflates to, `app` the patched application of the same size;
    /// nothing at or after flash offset `limit` may change.
    ///
    /// # Errors
    /// `NoFit` for a stored block or sizes that differ.
    pub fn new(stream: Vec<u8>, old: Vec<u8>, app: Vec<u8>, base: i64, limit: i64) -> Result<Self, Error> {
        if old.len() != app.len() {
            return Err(Error::no_fit("the patched application must have the stock size"));
        }
        let parsed = Stream::parse(&stream)?;
        if parsed.size != app.len() {
            return Err(Error::Internal("the stream does not inflate to the given stock application".into()));
        }
        let bounds = parsed.boundaries();
        Ok(Self { raw: stream, old, app, base, limit, stream: parsed, bounds })
    }

    fn dirty(&self) -> Vec<Range> {
        let (new, old, s) = (&self.app, &self.old, &self.stream);
        let Some(lo) = new.iter().zip(old).position(|(a, b)| a != b) else { return Vec::new() };
        let hi = new.iter().zip(old).rposition(|(a, b)| a != b).unwrap_or(lo);
        let first = s.tokens.partition_point(|t| t.out as usize <= lo).saturating_sub(1);
        let last = s.tokens.partition_point(|t| t.out as usize <= hi + 32768);
        let mut out = Vec::new();
        for (i, t) in s.tokens.iter().enumerate().take(last).skip(first) {
            let (p, n, d) = (t.out as usize, usize::from(t.len), usize::from(t.dist));
            let ok = if d == 0 { new[p] == t.lit } else { p >= d && new[p..p + n] == new[p - d..p - d + n] };
            if !ok {
                out.push((t.bit as usize, s.token_end(i)));
            }
        }
        out
    }

    fn sector(&self, bit: usize) -> i64 {
        (self.base + (bit >> 3) as i64).div_euclid(SECTOR)
    }

    fn window(&self, first: i64, last: i64) -> Result<(usize, usize), Error> {
        let lo = (first * SECTOR - self.base) * 8;
        let hi = (((last + 1) * SECTOR - self.base) * 8).min((self.limit - self.base) * 8);
        let i = self.bounds.partition_point(|b| (b.bit as i64) < lo);
        let j = self.bounds.partition_point(|b| (b.bit as i64) <= hi);
        if j == 0 || i >= j - 1 {
            return Err(Error::no_fit("empty window"));
        }
        Ok((i, j - 1))
    }

    fn attempt(&self, g: (i64, i64), f: i64, last: i64, dirty: &[Range]) -> Result<Found, Error> {
        let (i, j) = self.window(f, last)?;
        let needed = |r: &Range| f <= self.sector(r.0) && self.sector(r.1 - 1) <= last;
        let (from, to) = (self.bounds[i].bit, self.bounds[j].bit);
        let crosses = dirty
            .iter()
            .any(|r| if needed(r) { r.0 < from || r.1 > to } else { (g.0..=g.1).contains(&self.sector(r.0)) });
        if crosses {
            return Err(Error::no_fit("a token that must change crosses the window edge"));
        }
        Ok((f, last, self.encode(i, j)?))
    }

    /// The smallest window found around the sectors `g`: step by the size of the deficit, then bisect.
    fn search(
        &self,
        g: (i64, i64),
        dirty: &[Range],
        max_grow: i64,
        say: &mut dyn FnMut(&str),
    ) -> Result<Option<Found>, Error> {
        let (lowest, highest) = (self.sector(0), (self.limit - 1).div_euclid(SECTOR));
        let (mut grow, mut failed, mut found, mut size) = (0i64, -1i64, None, None);
        loop {
            let mut lefts: Vec<i64> = if grow <= 3 { (0..=grow).collect() } else { vec![grow.div_euclid(2), grow, 0] };
            if grow <= 3 {
                lefts.sort_by_key(|v| (2 * v - grow).abs());
            }
            let mut deficit = 0u64;
            for left in lefts {
                let f = lowest.max(g.0 - left);
                let last = highest.min(g.1 + grow - left);
                match self.attempt(g, f, last, dirty) {
                    Ok(x) => {
                        (found, size) = (Some(x), Some(grow));
                        break;
                    }
                    Err(Error::NoFit { message, deficit: d }) => {
                        say(&format!("sectors {f:#x}..{last:#x}: {message}"));
                        deficit = match (deficit, d) {
                            (0, x) | (x, 0) => x,
                            (x, y) => x.min(y),
                        };
                    }
                    Err(e) => return Err(e),
                }
            }
            if size == Some(grow) {
                if grow - failed <= 1 {
                    return Ok(found);
                }
                grow = (grow + failed).div_euclid(2);
                continue;
            }
            failed = grow;
            if let Some(s) = size {
                if s - failed <= 1 {
                    return Ok(found);
                }
                grow = (s + failed).div_euclid(2);
            } else if grow >= max_grow {
                return Ok(None);
            } else {
                grow = max_grow.min(grow + 1.max((deficit / 1800) as i64));
            }
        }
    }

    /// Find the windows and write the new stream. The caller checks that it inflates to the patched application.
    ///
    /// # Errors
    /// `NoFit` when the change cannot be made within the rules.
    pub fn fit(&self, max_grow: i64, say: &mut dyn FnMut(&str)) -> Result<Fit, Error> {
        let dirty = self.dirty();
        let frozen = (self.limit - self.base) * 8;
        if dirty.iter().any(|r| r.1 as i64 > frozen) {
            return Err(Error::no_fit("a token that must change lies in the frozen last sector"));
        }
        let mut must: Vec<i64> = Vec::new();
        for r in &dirty {
            let from = must.last().map_or(i64::MIN, |&m| m + 1).max(self.sector(r.0));
            must.extend(from..=self.sector(r.1 - 1));
        }
        let mut groups: Vec<(i64, i64)> = Vec::new();
        for &x in &must {
            match groups.last_mut() {
                Some(g) if x <= g.1 + 1 => g.1 = x,
                _ => groups.push((x, x)),
            }
        }
        let done = self.windows(groups, &dirty, max_grow, say)?;
        let mut stream = self.raw.clone();
        for (_, _, e) in &done {
            e.bits.splice(&mut stream, e.a);
        }
        let mut changed: Vec<i64> = Vec::new();
        for (i, _) in stream.iter().zip(&self.raw).enumerate().filter(|(_, (x, y))| x != y) {
            let sector = (self.base + i as i64).div_euclid(SECTOR);
            if changed.last() != Some(&sector) {
                changed.push(sector);
            }
        }
        let windows =
            done.iter().map(|(f, last, e)| Window { sectors: (*f, *last), bits: e.b - e.a, spare: e.spare }).collect();
        Ok(Fit { stream, changed, must, tokens: dirty.len(), windows })
    }

    /// One window per group of sectors; windows that share a sector are redone as one.
    fn windows(
        &self,
        mut groups: Vec<(i64, i64)>,
        dirty: &[Range],
        max_grow: i64,
        say: &mut dyn FnMut(&str),
    ) -> Result<Vec<Found>, Error> {
        let mut done: Vec<Found> = Vec::new();
        while !groups.is_empty() {
            let (g0, g1) = groups.remove(0);
            let Some((f, last, e)) = self.search((g0, g1), dirty, max_grow, say)? else {
                return Err(Error::no_fit(format!(
                    "no window of up to {max_grow} extra sectors around {g0:#x}..{g1:#x}"
                )));
            };
            let clashes = |w: &Found| !(w.1 < f || w.0 > last);
            let spans: Vec<(i64, i64)> = done
                .iter()
                .filter(|w| clashes(w))
                .map(|w| (w.0, w.1))
                .chain(groups.iter().copied().filter(|g| g.0 <= last))
                .collect();
            if !spans.is_empty() {
                done.retain(|w| !clashes(w));
                groups.retain(|g| g.0 > last);
                let lo = spans.iter().fold(g0.min(f), |a, c| a.min(c.0));
                let hi = spans.iter().fold(g1.max(last), |a, c| a.max(c.1));
                groups.insert(0, (lo, hi));
                continue;
            }
            say(&format!("sectors {f:#x}..{last:#x}: fits, {} spare bits", e.spare));
            done.push((f, last, e));
        }
        Ok(done)
    }
}
