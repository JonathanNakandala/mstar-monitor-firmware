//! String container (partition 0820): language tables of UTF-16LE strings; `U+0008 N` means "same as language N".

/// The parsed container: per language, per string id, the raw UTF-16LE bytes.
pub struct StringBin {
    langs: Vec<Vec<Vec<u8>>>,
}

fn be32(d: &[u8], at: usize) -> Option<usize> {
    Some(u32::from_be_bytes(d.get(at..at + 4)?.try_into().ok()?) as usize)
}

impl StringBin {
    /// Parses a decompressed 0820.
    ///
    /// # Errors
    /// A text naming the broken field.
    pub fn parse(d: &[u8]) -> Result<Self, String> {
        let bad = || "string container: table out of range".to_owned();
        if d.get(..4) != Some(b"MST\0") {
            return Err("string container: no MST magic".into());
        }
        let hsize = be32(d, 4).ok_or_else(bad)?;
        let nl = be32(d, 64).ok_or_else(bad)?;
        let mut langs = Vec::new();
        for l in 0..nl {
            let t = be32(d, 68 + 4 * l).ok_or_else(bad)?;
            let n = be32(d, t).ok_or_else(bad)?;
            let offs: Vec<usize> = (0..=n).map(|i| be32(d, t + 4 + 4 * i).ok_or_else(bad)).collect::<Result<_, _>>()?;
            let strs = offs
                .windows(2)
                .map(|w| d.get(hsize + w[0]..hsize + w[1]).map(<[u8]>::to_vec).ok_or_else(bad))
                .collect::<Result<_, _>>()?;
            langs.push(strs);
        }
        Ok(Self { langs })
    }

    /// Languages in the container.
    #[must_use]
    pub fn languages(&self) -> usize {
        self.langs.len()
    }

    /// The text of string `sid` in language `lang`, aliases followed, trailing NULs removed.
    #[must_use]
    pub fn text(&self, lang: usize, sid: usize) -> Option<String> {
        let raw = self.langs.get(lang)?.get(sid)?;
        let units: Vec<u16> = raw.chunks_exact(2).map(|p| u16::from_le_bytes([p[0], p[1]])).collect();
        if units.len() >= 2 && units.first() == Some(&8) {
            let target = usize::from(*units.get(1)?);
            return (target != lang).then(|| self.text(target, sid)).flatten();
        }
        Some(String::from_utf16_lossy(&units).trim_end_matches('\0').to_owned())
    }
}
