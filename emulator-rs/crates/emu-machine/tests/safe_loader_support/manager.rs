//! The manager (`firmware/loader/manager.s`, `manager_safety.s`) as the loader's module, with code in the two slots
//! above 8 MiB. The code is the loader's test modules (position independent), packed as slot code.

use super::*;

pub const COPY_A: u32 = 0x00A1_0000;
pub const COPY_B: u32 = 0x00A2_0000;
pub const SLOT_SIZE: usize = 0x1_0000;
/// Where the code runs, and the most it may be.
pub const FEATURE: u32 = 0x0053_4000;
pub const FEATURE_MAX: usize = 58_608;
/// The manager's state at the start of its body.
pub const MANAGER: u32 = 0x0053_2520;
pub const ACTIVE: u8 = 3;
pub const FAILED: u8 = 4;
pub const SKIPPED: u8 = 5;
/// Flags the manager passes to the code.
pub const SAFE: u8 = 1;
pub const ASIDE: u8 = 2;
/// The manager's record of the copy it set aside.
pub const BAN: usize = 0x1_FF10;

fn crc32(data: &[u8]) -> u32 {
    !data.iter().fold(!0_u32, |mut c, &b| {
        c ^= u32::from(b);
        (0..8).fold(c, |c, _| (c >> 1) ^ (0xEDB8_8320 & (c & 1).wrapping_neg()))
    })
}

fn manager_module() -> Vec<u8> {
    emu_core::dump::read(
        repo_file("firmware/loader/out/manager/manager-ab.module").expect("run firmware/loader/build_manager.py"),
    )
    .unwrap()
}

fn app_id() -> u32 {
    u32::from_le_bytes(manager_module()[8..12].try_into().unwrap())
}

/// The body of the test module `name`.
pub fn code(name: &str) -> Vec<u8> {
    module(name)[32..].to_vec()
}

/// Slot header and body as they sit at flash `at`.
pub fn pack(body: &[u8], at: u32, sequence: u32) -> Vec<u8> {
    let mut rest = Vec::new();
    for word in [app_id(), FEATURE, u32::try_from(body.len()).unwrap(), 0, sequence] {
        rest.extend(word.to_le_bytes());
    }
    rest.extend([(at >> 16) as u8, 1]);
    rest.extend(u16::try_from(body.len().div_ceil(16)).unwrap().to_le_bytes());
    rest.extend(body);
    let mut out = b"AESL".to_vec();
    out.extend(crc32(&rest).to_le_bytes());
    out.extend(rest);
    out
}

/// Sets a header field and recomputes the slot's CRC, so that only that check can refuse it.
pub fn patched(mut packed: Vec<u8>, offset: usize, value: &[u8]) -> Vec<u8> {
    packed[offset..offset + value.len()].copy_from_slice(value);
    let crc = crc32(&packed[8..]);
    packed[4..8].copy_from_slice(&crc.to_le_bytes());
    packed
}

/// Replaces a slot's 64 KB block (empty: erased).
pub fn put_slot(image: &mut ScratchFlash, at: u32, packed: &[u8]) {
    let mut block = vec![0xFF; SLOT_SIZE];
    block[..packed.len()].copy_from_slice(packed);
    image.put(at, &block).unwrap();
}

/// The loader `variant`, the manager in its module area and the two slots.
pub fn image(stock: &ScratchFlash, variant: &str, a: &[u8], b: &[u8]) -> ScratchFlash {
    let mut out = with_variant(stock, variant);
    out.place_high(MODULE_AT, &manager_module()).unwrap();
    put_slot(&mut out, COPY_A, a);
    put_slot(&mut out, COPY_B, b);
    out
}

/// A monitor with test module `a` as the newer code (slot A, sequence 2) and `b` as the older one. An empty name
/// leaves a slot erased.
pub fn with_codes(stock: &ScratchFlash, a: &str, b: &str) -> Monitor {
    let slot = |name: &str, at, seq| if name.is_empty() { Vec::new() } else { pack(&code(name), at, seq) };
    monitor(image(stock, "safe_loader", &slot(a, COPY_A, 2), &slot(b, COPY_B, 1)))
}

impl Run {
    fn byte(&self, offset: u32) -> u8 {
        self.m.read_memory(MANAGER + offset, 1).unwrap()[0]
    }
    pub fn manager_phase(&self) -> u8 {
        self.byte(0)
    }
    /// The copy the manager is on: 'A' or 'B'.
    pub fn which(&self) -> char {
        if self.byte(1) == 0 { 'A' } else { 'B' }
    }
    pub fn errors(&self) -> [u8; 2] {
        [self.byte(3), self.byte(4)]
    }
    pub fn flags(&self) -> u8 {
        self.byte(40)
    }
}

impl Monitor {
    pub fn ban(&self) -> [u8; 8] {
        self.eeprom[BAN..BAN + 8].try_into().unwrap()
    }
}

/// The CRC the manager records for a packed slot.
pub fn identity(packed: &[u8]) -> [u8; 4] {
    packed[4..8].try_into().unwrap()
}

/// What one power-on came to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Saw {
    /// The main loop stopped while the manager was on this copy.
    Dead(char),
    /// This copy runs.
    Runs(char),
    /// The application and the manager run, with no code.
    NoCode,
    /// The loader has the manager off.
    Stock,
}

/// Runs a powered-on monitor past the load and the trial, and the passes the manager needs to read the longest body
/// (58 KB, 1 KB a pass).
pub fn live_on(run: &mut Run) -> Saw {
    let alive = run.load_time() && run.passes(8) && run.trial_end() && run.passes(60) && run.answers_ddc();
    match (alive, run.phase()) {
        (false, _) => Saw::Dead(run.which()),
        (true, PHASE_RUN) if run.manager_phase() == ACTIVE => Saw::Runs(run.which()),
        (true, PHASE_RUN) => Saw::NoCode,
        (true, _) => Saw::Stock,
    }
}

/// One whole power-on. Returns what it came to, the flags and the loader's record's attempts left at its end.
pub fn boot(monitor: &mut Monitor) -> (Saw, u8, u8) {
    let mut run = monitor.power_on();
    let saw = live_on(&mut run);
    let flags = run.flags();
    monitor.power_off(&run);
    (saw, flags, monitor.record()[4])
}

pub fn boots(monitor: &mut Monitor, n: usize) -> Vec<Saw> {
    (0..n).map(|_| boot(monitor).0).collect()
}
