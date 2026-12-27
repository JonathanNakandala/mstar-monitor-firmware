//! The XPS One 2720 scaler image (a raw six-bank 8051 image, library record 7762d235e50a) on the serial model: the
//! debug text it prints and when. Needs the extracted image (`firmware-library/extracted/xps2720/PIRELLI.BIN`, git-ignored,
//! or the path in `XPS2720_IMAGE`); skips cleanly without it. Only counts, sums and instruction counts of the output are
//! pinned, no vendor text. Release is advised: about 745 million instructions.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_bus::{Bus, Ram, Region};
use emu_core::{Addr, EmuResult, Width};
use emu_i8051::{Cpu8051, Port, SerialConfig};
use emu_testkit::{repo_file, skip_unless};

/// XDATA 0x12E1 as the probe stubbed it: a memory-interface "done" flag, bit 7 reads set [I].
struct Done(u8);

impl Region for Done {
    fn size(&self) -> u32 {
        1
    }
    fn read(&mut self, _o: u32, _w: Width) -> EmuResult<u32> {
        Ok(u32::from(self.0 | 0x80))
    }
    fn write(&mut self, _o: u32, _w: Width, v: u32) -> EmuResult<()> {
        self.0 = v as u8;
        Ok(())
    }
}

fn image() -> Option<Vec<u8>> {
    let path = std::env::var_os("XPS2720_IMAGE")
        .map(std::path::PathBuf::from)
        .or_else(|| repo_file("firmware-library/extracted/xps2720/PIRELLI.BIN"))?;
    let data = emu_core::dump::read(path).ok()?;
    (data.len() == 393_216).then_some(data)
}

fn cpu(data: &[u8]) -> Cpu8051 {
    let mut bus = Bus::new();
    bus.add_mapped(Box::new(Ram::new(0x12E1, 0)), Addr::new(0)).unwrap();
    bus.add_mapped(Box::new(Done(0)), Addr::new(0x12E1)).unwrap();
    bus.add_mapped(Box::new(Ram::new(0x1_0000 - 0x12E2, 0)), Addr::new(0x12E2)).unwrap();
    let images = data.chunks(0x1_0000).map(<[u8]>::to_vec).collect();
    let mut c = Cpu8051::with_xdata(images, bus);
    c.enable_serial(SerialConfig::default());
    c
}

#[test]
#[ignore = "runs about 745 million instructions; needs the extracted XPS 2720 image"]
fn xps2720_prints_its_boot_log_through_the_uart_model() {
    let data = skip_unless!(image());
    let mut c = cpu(&data);
    c.run(750_000_000).unwrap();
    let tx = c.serial_take_tx(Port::Uart0);
    assert!(c.serial_tx(Port::Uart1).is_empty());
    // the init code of the image: mode 1 with receiver, SMOD, the internal baud generator with reload 0x1D7
    let sfr = |a: usize| c.sfr[a - 0x80];
    assert_eq!((sfr(0x98) & 0xF0, sfr(0x87), sfr(0xD8) & 0x80, sfr(0xBA) & 3, sfr(0xAA)), (0x50, 0x80, 0x80, 1, 0xD7));
    let bytes: Vec<u8> = tx.iter().map(|r| r.byte).collect();
    let sum: u32 = bytes.iter().map(|b| u32::from(*b)).sum();
    assert_eq!(bytes.len(), 245);
    assert_eq!(tx.iter().filter(|r| r.byte == b'\n').count(), 18);
    assert_eq!((tx[0].start, tx.last().unwrap().start), (151_314_882, 743_896_518));
    assert_eq!(sum, 17_176);
    // every byte took the 9600 baud frame of the reload: 10 bits of 17696 clocks at 12 clocks per instruction
    assert!(tx.windows(2).all(|w| w[1].start >= w[0].start + 14_746));
}
