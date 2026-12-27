//! Bringing a Dough Spectrum One build to its main loop, for `tests/dough_walks.rs`.
//!
//! The one assisted step (the coprocessor ready wait) and the per-build hello words are in the board profile
//! (quirk `r2-ready-wait-timeout`); the rig only releases the keys.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::EmuResult;
use emu_machine::events::Schedule;
use emu_machine::{Machine, Session};
use std::path::{Path, PathBuf};

/// What differs between builds.
pub struct Build {
    pub id: &'static str,
    pub file: &'static str,
    /// UI state byte; the focus byte follows it.
    pub state: u32,
}

/// Every Dough build in the library.
pub const BUILDS: [Build; 13] = [
    Build {
        id: "es07d02-101",
        file: "dough-spectrum-one_es07d02-101_update-image_5f0a7bf92119.bin",
        state: 0x003f_e184,
    },
    Build {
        id: "es07d02-Beta01-rev1167",
        file: "dough-spectrum-one_es07d02-Beta01-rev1167_update-image_e319da9490df.bin",
        state: 0x003f_e184,
    },
    Build {
        id: "es07d03-102",
        file: "dough-spectrum-one_es07d03-102_update-image_d0fecef0580f.bin",
        state: 0x0045_8824,
    },
    Build {
        id: "es07d03-104",
        file: "dough-spectrum-one_es07d03-104_update-image_62027f7e2b1f.bin",
        state: 0x0045_2628,
    },
    Build {
        id: "es07d03-105",
        file: "dough-spectrum-one_es07d03-105_update-image_536d94f761d8.bin",
        state: 0x0045_269c,
    },
    Build {
        id: "es07d03-106",
        file: "dough-spectrum-one_es07d03-106_update-image_199bb51c3d31.bin",
        state: 0x0045_282c,
    },
    Build {
        id: "es07d03-107",
        file: "dough-spectrum-one_es07d03-107_update-image_ccf83898548c.bin",
        state: 0x0045_282c,
    },
    Build {
        id: "es07d03-108",
        file: "dough-spectrum-one_es07d03-108_update-image_136d982c65f8.bin",
        state: 0x0045_7894,
    },
    Build {
        id: "es07d03-Beta-03",
        file: "dough-spectrum-one_es07d03-Beta-03_update-image_d9be1e1c7aad.bin",
        state: 0x0045_7854,
    },
    Build {
        id: "es07d03-Beta01-rev1149",
        file: "dough-spectrum-one_es07d03-Beta01-rev1149_update-image_bf394e15b209.bin",
        state: 0x0045_7894,
    },
    Build {
        id: "es07d03-Beta02-rev1169",
        file: "dough-spectrum-one_es07d03-Beta02-rev1169_update-image_ac2299e193b0.bin",
        state: 0x0045_5864,
    },
    Build {
        id: "es07dc9-100",
        file: "dough-spectrum-one_es07dc9-100_update-image_435b473e32b2.bin",
        state: 0x0045_282c,
    },
    Build {
        id: "es07dc9-101",
        file: "dough-spectrum-one_es07dc9-101_update-image_0b5d8350af99.bin",
        state: 0x0045_7894,
    },
];

pub fn build(id: &str) -> Option<&'static Build> {
    BUILDS.iter().find(|b| b.id == id || b.id.trim_start_matches("es07") == id)
}

pub fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

pub fn image(b: &Build) -> Option<Vec<u8>> {
    emu_core::dump::read(repo().join("firmware-library/mstar/mst9u4/dough-spectrum-one").join(b.file)).ok()
}

/// Boots `image` to the first main-loop call with no key held.
pub fn boot(image: &[u8], learn: bool) -> Machine {
    let board = emu_machine::embedded("dough-spectrum-one").unwrap();
    let table = board.load_table().unwrap();
    let mut m = Machine::with_board(image, table, learn, board).unwrap();
    // The untouched ADC and GPIO bytes read 0, which the key decoder takes as two held keys.
    // An empty schedule (the recorded runs were made with one; `post_event` itself does not need it).
    m.attach_events(&Schedule::default()).unwrap();
    m.post_event("key_release_all").unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 1_200_000_000).unwrap();
    m
}

/// State and focus.
pub fn ui(m: &Machine, b: &Build) -> (u8, u8) {
    let v = m.read_memory(b.state, 2).unwrap();
    (v[0], v[1])
}

/// One press of `key` for `hold` ticks, then `settle` ticks released.
pub fn tap(s: &mut Session, m: &mut Machine, key: &str, hold: u32, settle: u32) -> EmuResult<()> {
    m.post_event(&format!("key_press_{key}"))?;
    s.run(m, hold)?;
    m.post_event("key_release_all")?;
    s.run(m, settle)?;
    Ok(())
}
