//! Loops of `mstarfw` that were slow in Python. The Python functions stay as the reference.
//!
//! * [`font::find`] is `formats.menutext.find_prop_font`
//! * [`pixels`]: `codecs.resources.Bitmap.pixels_rgba` / `from_rgba`
//! * [`runs::shared`] is `image.compare_runs.shared_runs`

pub mod font;
pub mod pixels;
pub mod runs;

#[cfg(test)]
mod tests;
