//! `bootlogo`: info, decode, test card, apply and show. It reads and writes files only; it has no device access.
//! Anything holding vendor bytes (decoded frames, built images, screenshots) must go under a `.mstarfw` directory.

use anyhow::{Context, bail};
use boot_logo::container::Container;
use boot_logo::picture::{Picture, decode, replace_frames, test_card};
use boot_logo::show::{Sampling, Shot, boot, passes};
use boot_logo::{Error, manifest, partition};
use clap::{Parser, Subcommand};
use emu_devices::ge::gradient::APPROXIMATE;
use emu_osd::render::dump;
use std::path::{Path, PathBuf};

#[derive(Parser)]
#[command(name = "bootlogo", about = "The Dell UP2718Q boot-logo animation (partition 0880). Offline, files only.")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Frame table, stream size and room (no pictures).
    Info {
        /// A full 16 MiB flash dump.
        image: PathBuf,
    },
    /// Write every frame as a PNG (under `.mstarfw`).
    Decode { image: PathBuf, out: PathBuf },
    /// Write the original test picture.
    TestCard { out: PathBuf },
    /// Put a picture into a scratch copy of the image (under `.mstarfw`).
    Apply {
        image: PathBuf,
        /// One PNG (faded in over the stock frames) or a folder of exactly 24 PNGs, taken in name order.
        picture: PathBuf,
        out: PathBuf,
        /// Also write the new partition content and a `fwtool` patch list next to the image.
        #[arg(long)]
        manifest: bool,
    },
    /// Boot and write the centre of the screen after each pass of the logo loop (under `.mstarfw`).
    Animation {
        image: PathBuf,
        out: PathBuf,
        /// Side of the centre square that is kept.
        #[arg(long, default_value_t = 443)]
        size: usize,
    },
    /// Boot in the emulator and write each distinct screen (under `.mstarfw`).
    Show {
        image: PathBuf,
        out: PathBuf,
        /// Emulated instructions to run before the screen is first looked at.
        #[arg(long, default_value_t = 0)]
        from: u64,
        /// Emulated instructions to run in all.
        #[arg(long, default_value_t = 260_000_000)]
        instructions: u64,
        /// Emulated instructions between two looks at the screen.
        #[arg(long, default_value_t = 2_000_000)]
        slice: u64,
    },
}

fn read(path: &Path) -> anyhow::Result<Vec<u8>> {
    emu_core::dump::read(path).with_context(|| format!("reading {}", path.display()))
}

/// Vendor bytes go only where git ignores them.
fn private(path: &Path) -> anyhow::Result<()> {
    if !path.components().any(|c| c.as_os_str() == ".mstarfw") {
        bail!("{} holds vendor data: put it under a .mstarfw directory", path.display());
    }
    if path.exists() {
        bail!("{} exists; nothing is overwritten", path.display());
    }
    Ok(())
}

fn pictures(path: &Path) -> anyhow::Result<Vec<Picture>> {
    let mut files = if path.is_dir() {
        std::fs::read_dir(path)?.map(|e| e.map(|e| e.path())).collect::<Result<Vec<_>, _>>()?
    } else {
        vec![path.to_path_buf()]
    };
    files.retain(|p| p.extension().is_some_and(|e| e.eq_ignore_ascii_case("png")));
    files.sort();
    files.iter().map(|f| Ok(Picture::from_png(&read(f)?)?)).collect()
}

fn info(image: &Path) -> anyhow::Result<()> {
    let logo = partition::read(&read(image)?)?;
    let c = Container::parse(&logo.content)?;
    let e = &logo.entry;
    println!("partition 0880 at {:#x}, {} bytes; stream {}, room {}", e.address, e.length, logo.stream_len, logo.room);
    println!("content {} bytes, {} frames", logo.content.len(), c.bitmaps.len());
    for (i, b) in c.bitmaps.iter().enumerate() {
        let p = decode(b);
        let n = (p.width * p.height).max(1) as u64;
        let sums = p.rgba.as_chunks::<4>().0.iter().fold([0u64; 2], |[c, a], &[r, g, blue, alpha]| {
            [c + u64::from(r) + u64::from(g) + u64::from(blue), a + u64::from(alpha)]
        });
        let [colour, alpha] = [sums[0] / (3 * n), sums[1] / n];
        println!("{i:2} {}x{} {:?} mean colour {colour} mean alpha {alpha}", b.width, b.height, b.format);
    }
    Ok(())
}

fn apply(image: &Path, picture: &Path, out: &Path, manifest: bool) -> anyhow::Result<()> {
    private(out)?;
    // The one whole read: the output is a flash image and its manifest names the whole dump.
    let flash = emu_core::dump::read_whole(image).with_context(|| format!("reading {}", image.display()))?;
    let logo = partition::read(&flash)?;
    let stock = Container::parse(&logo.content)?;
    let source = pictures(picture)?;
    // Lower the colour depth one bit at a time until the stream fits.
    let mut drop = 0;
    let (content, built, length) = loop {
        let content = replace_frames(&stock, &source, drop)?.serialise();
        match partition::replace(&flash, &content) {
            Ok((built, length)) => break (content, built, length),
            Err(Error::TooLarge { needed, room }) if drop < 6 => {
                println!("depth -{drop} bits: {needed} bytes, room {room}; lowering");
                drop += 1;
            }
            Err(e) => return Err(e.into()),
        }
    };
    std::fs::write(out, &built)?;
    let sectors = partition::changed_sectors(&flash, &built);
    println!("stream {length} of {} bytes, colour bits dropped {drop}", logo.room);
    println!("{} sectors differ: {:#x?}", sectors.len(), sectors);
    println!("trailer CRC-32 and signature are unchanged and no longer match: a scratch image, not for flashing");
    if manifest {
        write_manifest(out, &flash, &logo.content, &content)?;
    }
    Ok(())
}

fn write_manifest(out: &Path, flash: &[u8], old: &[u8], new: &[u8]) -> anyhow::Result<()> {
    let json = manifest::manifest(flash, old, new).context("nothing changed")?;
    let path = out.with_extension("manifest.json");
    std::fs::write(&path, serde_json::to_vec(&json)?)?;
    println!("wrote {}", path.display());
    Ok(())
}

fn animation(image: &Path, out: &Path, size: usize) -> anyhow::Result<()> {
    private(out)?;
    let shots = passes(&read(image)?, 600_000_000)?;
    std::fs::create_dir_all(out)?;
    let mut distinct = 0;
    let mut last = Vec::new();
    for (i, s) in shots.iter().enumerate() {
        let square = s.centre(size);
        distinct += usize::from(square != last);
        std::fs::write(out.join(format!("pass_{i:02}.png")), dump::png(&square, size, size))?;
        last = square;
    }
    println!("{} passes, {distinct} distinct pictures", shots.len());
    gradients(&shots);
    Ok(())
}

/// Says so if the pictures hold colour gradients, which the engine model draws approximately.
fn gradients(shots: &[Shot]) {
    if let Some(n) = shots.last().map(|s| s.gradients).filter(|n| *n > 0) {
        println!("gradients: {n} drawn, {APPROXIMATE}");
    }
}

fn show(image: &Path, out: &Path, at: Sampling) -> anyhow::Result<()> {
    private(out)?;
    let shots = boot(&read(image)?, at)?;
    std::fs::create_dir_all(out)?;
    for (i, s) in shots.iter().enumerate() {
        let (w, h) = (s.screen.width as usize, s.screen.height as usize);
        std::fs::write(out.join(format!("screen_{i:03}.png")), dump::png(&s.screen.rgba, w, h))?;
        println!("screen_{i:03}: instruction {}, {w}x{h}", s.icount);
    }
    println!("{} distinct screens", shots.len());
    gradients(&shots);
    Ok(())
}

fn main() -> anyhow::Result<()> {
    match Cli::parse().command {
        Command::Info { image } => info(&image),
        Command::Decode { image, out } => {
            private(&out)?;
            let c = Container::parse(&partition::read(&read(&image)?)?.content)?;
            std::fs::create_dir_all(&out)?;
            for (i, b) in c.bitmaps.iter().enumerate() {
                let p = decode(b);
                std::fs::write(out.join(format!("frame_{i:02}.png")), dump::png(&p.rgba, p.width, p.height))?;
            }
            Ok(())
        }
        Command::TestCard { out } => {
            let p = test_card(443);
            Ok(std::fs::write(out, dump::png(&p.rgba, p.width, p.height))?)
        }
        Command::Apply { image, picture, out, manifest } => apply(&image, &picture, &out, manifest),
        Command::Animation { image, out, size } => animation(&image, &out, size),
        Command::Show { image, out, from, instructions, slice } => {
            show(&image, &out, Sampling { from, limit: instructions, slice })
        }
    }
}
