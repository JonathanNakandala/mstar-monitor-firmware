//! Text files of the results.

/// One hexadecimal address per line.
pub(crate) fn addresses(pcs: &[u32]) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    for p in pcs {
        let _ = writeln!(out, "{p:06x}");
    }
    out
}
