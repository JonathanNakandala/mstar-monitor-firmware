//! The position loops of `pmbank.mirror`, `pmbank.analyse` and `pmbank._runs`.

/// What the comparison of two banks found (positions and counts only).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Common {
    /// End of the common prefix.
    pub end: usize,
    /// Unmasked offsets inside it.
    pub compared: usize,
    /// Unmasked offsets inside it that differ.
    pub differing: Vec<usize>,
    /// `(start, end)` of the runs of blocks whose unmasked offsets are mostly equal.
    pub agree: Vec<(usize, usize)>,
}

fn flag(mask: &[u8], i: usize) -> bool {
    mask.get(i).is_some_and(|&x| x != 0)
}

/// Compare `w0` and `w1` over `0..n` (clipped to both), skipping offsets set in `masked`.
#[must_use]
pub fn scan(w0: &[u8], w1: &[u8], masked: &[u8], n: usize, block: usize, equal_min: f64) -> Common {
    let n = n.min(w0.len()).min(w1.len());
    let block = block.max(1);
    let equal = |i: usize| w0.get(i) == w1.get(i);
    let mut out = Common::default();
    let (mut pos, mut prefix, mut last) = (0, true, 0);
    while pos < n {
        let end = pos.saturating_add(block).min(n);
        let (mut cmp, mut eq) = (0u32, 0u32);
        for i in (pos..end).filter(|&i| !flag(masked, i)) {
            cmp += 1;
            eq += u32::from(equal(i));
        }
        if cmp != 0 && f64::from(eq) / f64::from(cmp) < equal_min {
            prefix = false;
        } else if cmp != 0 {
            match out.agree.last_mut() {
                Some(run) if run.1 == pos => run.1 = end,
                _ => out.agree.push((pos, end)),
            }
        }
        if prefix {
            last = end;
        }
        pos = end;
    }
    pos = last;
    while pos < n && (flag(masked, pos) || equal(pos)) {
        pos += 1;
    }
    out.end = pos;
    for i in (0..pos).filter(|&i| !flag(masked, i)) {
        out.compared += 1;
        if !equal(i) {
            out.differing.push(i);
        }
    }
    out
}

/// One byte per offset `0..n`: 1 when the offset is not in a key mask and is reachable, a stub, or an agreeing byte equal
/// to bank 0 (`w0` empty when there is no bank 0).
#[must_use]
pub fn released(masked: &[u8], reached: &[u8], stub: &[u8], agree: &[u8], w0: &[u8], w1: &[u8], n: usize) -> Vec<u8> {
    (0..n)
        .map(|i| {
            let same = flag(agree, i) && w0.get(i).is_some_and(|a| w1.get(i) == Some(a));
            u8::from(!flag(masked, i) && (flag(reached, i) || flag(stub, i) || same))
        })
        .collect()
}

/// The `(start, end)` runs of bytes equal to `want` inside `lo..hi` (clipped to `mark`).
#[must_use]
pub fn runs(mark: &[u8], lo: usize, hi: usize, want: u8) -> Vec<(usize, usize)> {
    let mut out: Vec<(usize, usize)> = Vec::new();
    let part = mark.get(lo..hi.min(mark.len())).unwrap_or_default();
    for (i, _) in part.iter().enumerate().filter(|&(_, &x)| x == want) {
        let at = lo + i;
        match out.last_mut() {
            Some(run) if run.1 == at => run.1 = at + 1,
            _ => out.push((at, at + 1)),
        }
    }
    out
}
