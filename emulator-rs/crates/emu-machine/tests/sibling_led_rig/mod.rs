//! Shared rig of the KTC M27P20 and Cooler Master GP27U local-dimming LED tests: the booted board with the
//! LDM-DMA and MSPI devices attached, the statistics scenes and the frame checks. Not a test target itself.
#![allow(
    dead_code,
    unreachable_pub,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::unreadable_literal
)]

use emu_devices::ldm_dma::{LdmDma, LdmDmaPort, Trigger};
use emu_devices::mspi::{Frame, Mspi, MspiPort, SharedWire, Wire};
use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::rc::Rc;

/// Run-time addresses found by decoding the booted application.
pub struct Spec {
    pub fragment: &'static str,
    pub board: &'static str,
    /// The LED tick (checks the tick flag, builds and starts one packet) and the byte it tests.
    pub ld_tick: u32,
    pub flag: u32,
    /// Getter of the DMA buffer address, of the two statistics buffers (left and right panel half), and
    /// `ld_config_to_registers` (programs the statistics engine, as the Dell rig does).
    pub dma_getter: u32,
    pub stats_getters: [u32; 2],
    pub config_to_registers: u32,
    /// Byte the packet builder tests: nonzero keeps `ld_tick` from computing a frame; `None` for KTC.
    pub off_byte: Option<u32>,
    /// DDC payload the firmware itself answers by clearing `off_byte`: a no-op LUT upload, `CC 32`, whose command
    /// bracket sets the byte 1 then 0 [C]. `None` for KTC, which clears the byte with its own counter block.
    pub release: Option<&'static [u8]>,
    /// What the packet carries in byte 4.
    pub param: u8,
}

pub const KTC: Spec = Spec {
    fragment: "ktc-m27p20p_M2720-2.0.3A",
    board: "ktc-m27p20p",
    ld_tick: 0x23bb4d,
    flag: 0x43b05f,
    dma_getter: 0x23a220,
    stats_getters: [0x23a3b0, 0x23a366],
    config_to_registers: 0x2B77C6 + 0x3800,
    off_byte: None,
    release: None,
    param: 0x53,
};
pub const GP27U: Spec = Spec {
    fragment: "cooler-master-gp27u_1.45",
    board: "cooler-master-gp27u",
    ld_tick: 0x23b1d5,
    flag: 0x449e1f,
    dma_getter: 0x2398e1,
    stats_getters: [0x239a71, 0x239a27],
    config_to_registers: 0x2bfa1e + 0x3800,
    off_byte: Some(0x449e1e),
    release: Some(&[0xCC, 0x32, 0x00, 0x00]),
    param: 0x23,
};

pub const ZONES: usize = 576;
pub const FRAME_LEN: usize = 582;

pub fn image(fragment: &str) -> Option<Vec<u8>> {
    let mut stack = vec![repo_file("firmware-library/mstar/mst9u4")?];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let p = e.path();
            let n = p.file_name().and_then(|n| n.to_str()).unwrap_or("").to_owned();
            if p.is_dir() {
                stack.push(p);
            } else if n.contains(fragment)
                && n.contains("update-image")
                && std::path::Path::new(&n).extension().is_some_and(|x| x == "bin")
            {
                return emu_core::dump::read(p).ok();
            }
        }
    }
    eprintln!("skip: no image {fragment}");
    None
}

pub struct Rig {
    pub m: Machine,
    pub wire: SharedWire,
    pub spec: &'static Spec,
    /// CPU addresses (uncached alias) of the left and right statistics buffers.
    pub stats: [u32; 2],
}

impl Rig {
    /// The booted board with both devices attached and the statistics engine programmed. On the GP27U the stock boot
    /// leaves the lock byte at 1, which skips every frame: use [`Rig::released`] for frames.
    pub fn new(spec: &'static Spec) -> Option<Self> {
        let mut m = cache::boot_cached(
            &image(spec.fragment)?,
            &embedded(spec.board).unwrap().without_pm_peer(), // the pre-peer timeline these tests pin
            &BootTarget::Steps(200_000_000),
        )
        .unwrap()
        .machine;
        let source = call_keep(&mut m, spec.dma_getter, &[]);
        let stats = spec.stats_getters.map(|g| 0x8000_0000 | call_keep(&mut m, g, &[]));
        let wire = Wire::shared();
        let ldm = Rc::new(RefCell::new(LdmDma::new(Rc::clone(&wire))));
        ldm.borrow_mut().trigger = Trigger::LengthWrite;
        ldm.borrow_mut().attach(m.map.dram(), source);
        m.add_port(Box::new(LdmDmaPort(ldm)));
        m.add_port(Box::new(MspiPort(Rc::new(RefCell::new(Mspi::new(Rc::clone(&wire)))))));
        call_keep(&mut m, spec.config_to_registers, &[]);
        Some(Self { m, wire, spec, stats })
    }

    /// As [`Rig::new`], then the firmware-executed release event of the spec (no-op for KTC).
    pub fn released(spec: &'static Spec) -> Option<Self> {
        let mut rig = Self::new(spec)?;
        rig.release();
        Some(rig)
    }

    /// Sends the spec's release payload once through the DDC host (the stock code runs the command bracket) and
    /// asserts that the lock byte reads 0 afterwards. The machine goes on from the top of the main loop.
    pub fn release(&mut self) {
        let (Some(payload), Some(lock)) = (self.spec.release, self.spec.off_byte) else { return };
        let path = repo_file(&format!("emulator-rs/data/ddc/{}.json", self.spec.board)).unwrap();
        let map = DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap();
        // The host expects the top of the main loop (the machine of `new` stands anywhere after 200 M instructions).
        self.m.run_until(&[map.main_loop], 600_000_000).unwrap();
        let reply = DdcHost::with_map(&mut self.m, &[], map).send(payload, 0, 2).unwrap();
        assert_eq!(reply.ended, "replied", "{payload:02x?}");
        assert_eq!(self.m.read_memory(lock, 1).unwrap(), [0], "the DDC bracket released the lock");
    }

    /// One LED interrupt: the tick flag, `ld_tick`, then 6000 instructions of the normal program flow (three 1 kHz
    /// ticks of the machine, enough for the timer side to release the chip select).
    pub fn tick(&mut self) {
        self.m.write_memory(self.spec.flag, &[1]).unwrap();
        call_keep(&mut self.m, self.spec.ld_tick, &[]);
        self.m.step(6000).unwrap();
    }

    /// Updates with the statistics of `scene` rewritten before each tick; returns the frames put on the wire.
    pub fn run(&mut self, scene: &Scene, ticks: usize) -> usize {
        let before = self.wire.borrow().frames.len();
        let (west, east) = scene.buffers();
        for _ in 0..ticks {
            self.m.write_memory(self.stats[0], &west).unwrap();
            self.m.write_memory(self.stats[1], &east).unwrap();
            self.tick();
        }
        self.wire.borrow().frames.len() - before
    }

    pub fn last(&self) -> Frame {
        self.wire.borrow().frames.last().unwrap().clone()
    }
}

/// Calls a function and puts the registers and the flag back, so the program flow goes on where it was.
pub fn call_keep(m: &mut Machine, addr: u32, args: &[u32]) -> u32 {
    let (r, f, pc) = (m.cpu.r, m.cpu.f, m.cpu.pc);
    m.call(addr, args, &[], 60_000_000).unwrap();
    let ret = m.cpu.r[3];
    m.cpu.f = f;
    m.set_registers(&r, Some(pc));
    ret
}

/// Statistics of a scene: (average, maximum) of every zone of the 32 x 18 grid.
pub struct Scene(Box<dyn Fn(usize, usize) -> (u8, u8)>);

impl Scene {
    /// Two 16-zone halves, 32 bytes per zone row each, (avg, max) per zone [C: layout read from the copy routine at
    /// 0x2b8df1, which packs left row then right row into 64 bytes; 2E:3F bit 0 selects this 2-byte format].
    pub fn buffers(&self) -> (Vec<u8>, Vec<u8>) {
        let (mut west, mut east) = (vec![0u8; 18 * 32], vec![0u8; 18 * 32]);
        for z in 0..ZONES {
            let (x, y) = (z % 32, z / 32);
            let (a, m) = (self.0)(x, y);
            let (half, hx) = if x < 16 { (&mut west, x) } else { (&mut east, x - 16) };
            half[y * 32 + hx * 2] = a;
            half[y * 32 + hx * 2 + 1] = m;
        }
        (west, east)
    }
}

pub fn level(v: u8) -> Scene {
    Scene(Box::new(move |_, _| (v, v)))
}

pub fn spot(sx: usize, sy: usize) -> Scene {
    Scene(Box::new(move |x, y| if (x, y) == (sx, sy) { (255, 255) } else { (0, 0) }))
}

/// Packet layout [C]: `AA 05 01 00 P` + 575 zone bytes + `00` + XOR of bytes 2..=580. Zone k (raster order, x + 32 y)
/// is byte 4 + k, so zone 0 shares byte 4 with the parameter byte `P`, which wins (zone 0's own value is never sent).
pub fn zone_bytes(f: &Frame) -> &[u8] {
    &f.bytes[5..580]
}

pub fn check_frame(spec: &Spec, f: &Frame) {
    assert_eq!(f.bytes.len(), FRAME_LEN, "frame {}", f.seq);
    assert_eq!(f.bytes[..5], [0xAA, 0x05, 0x01, 0x00, spec.param], "frame {} header", f.seq);
    assert_eq!(f.bytes[580], 0, "padding byte");
    let xor = f.bytes[2..=580].iter().fold(0, |a, b| a ^ b);
    assert_eq!(f.bytes[581], xor, "frame {} checksum", f.seq);
    assert!(f.cs_low, "frame {} starts with chip select asserted", f.seq);
}
