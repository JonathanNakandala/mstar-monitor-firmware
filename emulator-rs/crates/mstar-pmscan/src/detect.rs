//! `pmdiscover.windows` and `pmdiscover.xrefs`.

/// Thresholds of the sliding-window detector.
#[derive(Clone, Copy, Debug)]
pub struct Thresholds {
    /// Window length in bytes.
    pub w: usize,
    /// Lowest accepted share of one bits.
    pub ones_lo: f64,
    /// Highest accepted share of one bits.
    pub ones_hi: f64,
    /// Highest accepted share of close neighbour pairs.
    pub close_max: f64,
    /// Fewest distinct byte values.
    pub dmin: usize,
}

/// Running counts of the bytes inside the window.
struct Window {
    count: [u32; 256],
    distinct: usize,
    ones: u32,
    close: u32,
}

impl Window {
    fn enter(&mut self, byte: u8) {
        self.ones += byte.count_ones();
        if let Some(c) = self.count.get_mut(usize::from(byte)) {
            self.distinct += usize::from(*c == 0);
            *c += 1;
        }
    }

    fn leave(&mut self, byte: u8) {
        self.ones -= byte.count_ones();
        if let Some(c) = self.count.get_mut(usize::from(byte)) {
            *c -= 1;
            self.distinct -= usize::from(*c == 0);
        }
    }
}

fn close_pair(a: u8, b: u8) -> u32 {
    u32::from(a.abs_diff(b) < 16)
}

/// Start offsets of every window of `t.w` bytes that passes the three filters (O(n) sliding counts).
/// Empty when `code` is shorter than the window or the window is shorter than 2 bytes.
#[must_use]
pub fn windows(code: &[u8], t: Thresholds) -> Vec<usize> {
    let w = t.w;
    let mut hits = Vec::new();
    let Some(head) = code.get(..w).filter(|_| w >= 2) else {
        return hits;
    };
    let mut win = Window { count: [0; 256], distinct: 0, ones: 0, close: 0 };
    for &b in head {
        win.enter(b);
    }
    for pair in head.windows(2) {
        if let &[a, b] = pair {
            win.close += close_pair(a, b);
        }
    }
    #[allow(clippy::cast_precision_loss)] // a window is a few hundred bytes
    let pairs = (w - 1) as f64;
    #[allow(clippy::cast_precision_loss)]
    let bits = (8 * w) as f64;
    let starts = code.len() - w + 1;
    for s in 0..starts {
        let cl = f64::from(win.close) / pairs;
        let on = f64::from(win.ones) / bits;
        if t.ones_lo <= on && on <= t.ones_hi && cl <= t.close_max && win.distinct >= t.dmin {
            hits.push(s);
        }
        // slide: byte s leaves, byte s + w enters
        let (Some(&out), Some(&next), Some(&last), Some(&into)) =
            (code.get(s), code.get(s + 1), code.get(s + w - 1), code.get(s + w))
        else {
            break;
        };
        win.enter(into);
        win.leave(out);
        win.close = win.close + close_pair(last, into) - close_pair(out, next);
    }
    hits
}

/// `(code offset, target address)` for every pointer-like immediate load.
#[allow(clippy::many_single_char_names)] // the six bytes of the pattern, in order
#[must_use]
pub fn xrefs(code: &[u8]) -> Vec<(usize, u16)> {
    let rn = 0x78..=0x7F;
    let mut out = Vec::new();
    for (i, six) in code.windows(6).enumerate() {
        let &[c, a, b, d, e, f] = six else { continue };
        if c == 0x90 {
            out.push((i, u16::from_be_bytes([a, b])));
        } else if c == 0x75 && d == 0x75 && a.abs_diff(e) == 1 {
            out.push((i, u16::from_be_bytes([b, f])));
        } else if rn.contains(&c) && rn.contains(&b) && c.abs_diff(b) == 1 {
            out.push((i, u16::from_be_bytes([a, d])));
        }
    }
    out
}
