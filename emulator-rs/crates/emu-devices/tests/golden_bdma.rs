//! Replays the Python BDMA trace (`golden/bdma.txt`): register writes, reads, DRAM digests, errors.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing, clippy::needless_pass_by_value)]
mod common;

use common::{golden, num};
use emu_bus::Region;
use emu_core::{EmuError, EmuResult, Width};
use emu_devices::Device;
use emu_devices::bdma::{Bdma, DmaKind, DmaMemory, DmaSpace};
use std::cell::RefCell;
use std::rc::Rc;

struct Mem {
    flash: Vec<u8>,
    dram: Vec<u8>,
}

#[derive(Clone)]
struct Shared(Rc<RefCell<Mem>>);

impl DmaMemory for Shared {
    fn len(&self, space: DmaSpace) -> u64 {
        let m = self.0.borrow();
        (if space == DmaSpace::Flash { m.flash.len() } else { m.dram.len().max(0x1000_0000) }) as u64
    }

    fn read(&self, space: DmaSpace, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        let m = self.0.borrow();
        let src = if space == DmaSpace::Flash { &m.flash } else { &m.dram };
        out.copy_from_slice(src.get(offset as usize..offset as usize + out.len()).unwrap());
        Ok(())
    }

    fn write_dram(&mut self, offset: u32, data: &[u8]) -> EmuResult<()> {
        let mut m = self.0.borrow_mut();
        m.dram.get_mut(offset as usize..offset as usize + data.len()).unwrap().copy_from_slice(data);
        Ok(())
    }
}

fn zlib_crc(data: &[u8]) -> u32 {
    let mut c = 0xFFFF_FFFFu32;
    for &b in data {
        c ^= u32::from(b);
        for _ in 0..8 {
            c = if c & 1 != 0 { (c >> 1) ^ 0xEDB8_8320 } else { c >> 1 };
        }
    }
    !c
}

fn fresh() -> (Bdma, Shared) {
    let flash = (0..0x20_0000u32).map(|i| (i * 13 + 1) as u8).collect();
    let mem = Shared(Rc::new(RefCell::new(Mem { flash, dram: vec![0x5a; 0x30_0000] })));
    (Bdma::with_memory(Box::new(mem.clone())), mem)
}

fn width(n: &str) -> Width {
    Width::from_bytes(n.parse().unwrap()).unwrap()
}

fn kind(k: &str) -> DmaKind {
    match k {
        "copy" => DmaKind::Copy,
        "crc" => DmaKind::Crc,
        _ => DmaKind::Withheld,
    }
}

#[test]
fn bdma_trace_matches_python() {
    let (mut dev, mut mem) = fresh();
    for line in golden("bdma.txt").lines() {
        let f: Vec<&str> = line.split(' ').collect();
        match f[0] {
            "reset" => {
                (dev, mem) = fresh();
                dev.set_stage2(f.get(1) == Some(&"stage2"));
            }
            "w" => dev.write(num(f[1], 16), width(f[2]), num(f[3], 16)).unwrap(),
            "r" => assert_eq!(dev.read(num(f[1], 16), width(f[2])).unwrap(), num(f[3], 16), "{line}"),
            "start" => {
                let got = dev.write(0, Width::Word, 1);
                match (f[1], got) {
                    ("ok", Ok(()))
                    | ("UnknownRegister", Err(EmuError::UnknownRegister(_)))
                    | ("CrcLoop", Err(EmuError::Stuck(_))) => {}
                    (want, got) => panic!("{line}: got {got:?}, want {want}"),
                }
            }
            "dram" => {
                let (lo, n) = (num(f[1], 16) as usize, num(f[2], 16) as usize);
                assert_eq!(zlib_crc(mem.0.borrow().dram.get(lo..lo + n).unwrap()), num(f[3], 16), "{line}");
            }
            "log" => {
                let want: Vec<(DmaKind, u32, u32, u32)> = f[1]
                    .split(';')
                    .map(|e| {
                        let p: Vec<&str> = e.split(',').collect();
                        (kind(p[0]), num(p[1], 16), num(p[2], 16), num(p[3], 16))
                    })
                    .collect();
                let got: Vec<_> = dev.log().iter().map(|e| (e.kind, e.source, e.value, e.length)).collect();
                assert_eq!(got, want);
            }
            other => panic!("unknown trace line {other}"),
        }
    }
}

#[test]
fn pending_mode_defers_to_the_machine_and_snapshots_round_trip() {
    let (_, mem) = fresh();
    let mut dev = Bdma::new();
    for (off, v) in [(0x08, 0x0345), (0x20, 0x100), (0x28, 0x1db7), (0x2c, 0x04c1)] {
        dev.write(off, Width::Half, v).unwrap();
    }
    dev.write(0, Width::Word, 1).unwrap();
    assert_eq!(dev.read(4, Width::Half), Ok(0), "nothing ran yet");
    assert!(dev.take_pending());
    assert!(!dev.take_pending());
    dev.execute(&mut mem.clone()).unwrap();
    assert_eq!(dev.read(4, Width::Half), Ok(8));
    let snap = dev.snapshot();
    let mut other = Bdma::new();
    other.restore(&snap).unwrap();
    assert_eq!(other.snapshot(), snap);
    assert_eq!(other.read(0x30, Width::Half), dev.read(0x30, Width::Half));
    assert!(other.restore(&snap[..snap.len() - 1]).is_err());
}
