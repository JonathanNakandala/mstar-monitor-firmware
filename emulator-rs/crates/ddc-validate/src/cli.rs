//! Command line options for the three programs. An option that is not known is refused, never ignored: a misspelt
//! `--family` would otherwise change what is checked without a word.

use std::collections::BTreeMap;

/// The options one command takes.
#[derive(Clone, Copy, Debug)]
pub struct Spec {
    /// Options followed by a value.
    pub valued: &'static [&'static str],
    /// Options without a value.
    pub switches: &'static [&'static str],
    /// Most bare arguments.
    pub max_bare: usize,
}

/// Split arguments.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Args {
    values: BTreeMap<&'static str, Vec<String>>,
    switches: Vec<&'static str>,
    /// Arguments that are not options.
    pub bare: Vec<String>,
}

/// True if help is asked for: `help` as the first word, or `-h` / `--help` anywhere.
#[must_use]
pub fn wants_help(args: &[String]) -> bool {
    args.first().is_some_and(|a| a == "help") || args.iter().any(|a| a == "-h" || a == "--help")
}

/// Splits `args` by `spec`. `--name value` and `--name=value` are the same.
///
/// # Errors
/// An unknown option (with the nearest known one), a missing or unwanted value, or too many bare arguments.
pub fn parse(args: &[String], spec: Spec) -> Result<Args, String> {
    let mut out = Args::default();
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        if !arg.starts_with('-') || arg == "-" {
            out.bare.push(arg.clone());
            continue;
        }
        let (name, joined) = arg.split_once('=').map_or((arg.as_str(), None), |(n, v)| (n, Some(v.to_owned())));
        if let Some(known) = spec.valued.iter().find(|k| **k == name) {
            let value = joined.or_else(|| it.next().cloned()).ok_or_else(|| format!("{name} needs a value"))?;
            out.values.entry(known).or_default().push(value);
        } else if let Some(known) = spec.switches.iter().find(|k| **k == name) {
            if joined.is_some() {
                return Err(format!("{name} takes no value"));
            }
            out.switches.push(known);
        } else {
            let known = spec.valued.iter().chain(spec.switches);
            let hint = nearest(name, known.copied()).map(|k| format!("; did you mean {k}?")).unwrap_or_default();
            return Err(format!("unknown option {name}{hint}"));
        }
    }
    match out.bare.get(spec.max_bare) {
        Some(extra) => Err(format!("unexpected argument {extra:?} (a text with spaces needs quotes)")),
        None => Ok(out),
    }
}

impl Args {
    /// The last value of an option.
    #[must_use]
    pub fn one(&self, name: &str) -> Option<&str> {
        self.all(name).last().map(String::as_str)
    }

    /// Every value of an option.
    #[must_use]
    pub fn all(&self, name: &str) -> &[String] {
        self.values.get(name).map_or(&[], Vec::as_slice)
    }

    /// Whether a switch was given.
    #[must_use]
    pub fn has(&self, name: &str) -> bool {
        self.switches.contains(&name)
    }

    /// The number after an option (decimal or `0x`).
    ///
    /// # Errors
    /// Not a number.
    pub fn number(&self, name: &str) -> Result<Option<u64>, String> {
        self.one(name).map(|v| number(v).map_err(|e| format!("{name}: {e}"))).transpose()
    }
}

/// A decimal or `0x` hexadecimal number.
///
/// # Errors
/// Not a number.
pub fn number(text: &str) -> Result<u64, String> {
    text.strip_prefix("0x")
        .map_or_else(|| text.parse(), |h| u64::from_str_radix(h, 16))
        .map_err(|_| format!("not a number: {text:?}"))
}

/// The known word nearest to `word`, if it is near enough to be a slip.
pub fn nearest<'a>(word: &str, known: impl Iterator<Item = &'a str>) -> Option<&'a str> {
    known.map(|k| (distance(word, k), k)).min().filter(|(d, k)| *d <= 1 + k.len() / 5).map(|(_, k)| k)
}

/// Edit distance (insert, delete, replace).
fn distance(a: &str, b: &str) -> usize {
    let b: Vec<char> = b.chars().collect();
    let mut row: Vec<usize> = (0..=b.len()).collect();
    for (i, ca) in a.chars().enumerate() {
        let mut next = vec![i + 1];
        for (j, cb) in b.iter().enumerate() {
            let at = |r: &[usize], k: usize| r.get(k).copied().unwrap_or(usize::MAX - 1);
            next.push((at(&row, j) + usize::from(ca != *cb)).min(at(&row, j + 1) + 1).min(at(&next, j) + 1));
        }
        row = next;
    }
    row.last().copied().unwrap_or(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    const SPEC: Spec = Spec { valued: &["--family", "--file"], switches: &["--reply", "-v"], max_bare: 1 };

    fn split(args: &[&str]) -> Result<Args, String> {
        parse(&args.iter().map(|a| (*a).to_owned()).collect::<Vec<_>>(), SPEC)
    }

    #[test]
    fn known_options_are_split() {
        let a = split(&["--family", "dell", "--reply", "x", "--family=mstar"]).unwrap();
        assert_eq!((a.one("--family"), a.all("--family").len()), (Some("mstar"), 2));
        assert!(a.has("--reply") && !a.has("-v"));
        assert_eq!(a.bare, ["x"]);
    }

    #[test]
    fn slips_are_refused_with_a_hint() {
        assert_eq!(split(&["--famly", "dell"]).unwrap_err(), "unknown option --famly; did you mean --family?");
        assert_eq!(split(&["--colour"]).unwrap_err(), "unknown option --colour");
        assert!(split(&["--family"]).unwrap_err().contains("needs a value"));
        assert!(split(&["--reply=1"]).unwrap_err().contains("takes no value"));
        assert!(split(&["a", "b"]).unwrap_err().contains("needs quotes"));
    }

    #[test]
    fn numbers() {
        assert_eq!((number("12"), number("0x1F")), (Ok(12), Ok(31)));
        assert!(number("1x").is_err());
    }
}
