//! Devices, one module per device. Each device implements [`emu_bus::Region`] through the crate's [`Device`] trait
//! (which adds a base address and `snapshot`/`restore`) and is registered in [`all()`] by name, so adding a device
//! touches its own file plus one line here and one `pub mod`.
//!
//! What exists here mirrors what the Python bus models (the reference emulator's `devices` and friends), nothing more:
//! there is no UART model in Python, so there is none here [C: `devices.py` read]. Pieces that are not a contiguous
//! register window (fixed status reads, the self-clearing mask, the input-signal overlay, DDC framing, the wire
//! engine) are plain modules with functions for the register layer and the machine to call.
//!
//! Evidence tags in docs: [C] confirmed, [I] inferred, [U] unknown, as in the Python modules.

pub use emu_bus::Region;
use emu_core::{Addr, EmuError, EmuResult};

pub mod bdma;
pub mod boot_stubs;
pub mod capture_window;
pub mod codec;
pub mod crc;
pub mod ddc;
pub mod ddc_eeprom;
pub mod ddcwire;
pub mod edid_sram;
pub mod eeprom;
pub mod front_end;
pub mod ge;
pub mod gop;
pub mod gpio_i2c;
pub mod hdmi_edid;
pub mod i2c_bus;
pub mod i2c_decode;
pub mod i2c_master;
pub mod i2c_pins;
pub mod i2c_slaves;
pub mod inputsignal;
pub mod ldm_dma;
pub mod mspi;
pub mod picture_stats;
pub mod pwm;
pub mod release_log;
pub mod remap;
pub mod sar_adc;
pub mod scenario;
pub mod spi_flash;
pub mod spi_nor;
pub mod status;
pub mod stub_r2;
pub mod timer_block;
pub mod watchdog_block;

/// A [`Region`] that has a fixed base address and can be saved and restored (machine snapshots).
///
/// `snapshot`/`restore` have default bodies for stateless devices: an empty snapshot, and a restore that accepts only
/// an empty one. Stateful devices override both; the byte layout is private to the device and versioned by its length
/// checks (a wrong-sized or truncated snapshot is [`EmuError::InvalidImage`], never a panic).
pub trait Device: Region {
    /// Where the machine maps this device (the CPU address of its first register).
    fn base(&self) -> Addr;

    /// The device's state as bytes. Empty for a device with none.
    fn snapshot(&self) -> Vec<u8> {
        Vec::new()
    }

    /// Puts back state produced by [`Device::snapshot`] of the same device type.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] if `data` is not a snapshot of this device.
    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        if data.is_empty() { Ok(()) } else { Err(EmuError::InvalidImage("stateless device given a snapshot".into())) }
    }
}

/// A device factory: name and constructor (default configuration: erased EEPROM, empty flash image, no signal).
pub type Factory = (&'static str, fn() -> Box<dyn Device>);

/// Every known device, in registration order.
#[must_use]
pub fn all() -> Vec<Factory> {
    vec![
        ("bdma", || Box::new(bdma::Bdma::new())),
        ("remap-control", || Box::new(remap::RemapControl::new())),
        ("flash-window-base", || Box::new(remap::FlashWindowBase::new())),
        ("gpio-i2c-eeprom", || Box::new(gpio_i2c::GpioI2c::default())),
        ("spi-flash", || Box::new(spi_flash::SpiFlashController::default())),
        ("i2c-master", || Box::new(i2c_master::I2cMaster::new(i2c_master::BASE, i2c_bus::I2cBus::new(), 2))),
        ("pwm", || Box::new(pwm::Pwm::default())),
        ("sar-adc", || Box::new(sar_adc::SarAdc::default())),
        ("mspi-cs", || Box::new(mspi::Mspi::default())),
        ("ldm-dma", || Box::new(ldm_dma::LdmDma::new(mspi::Wire::shared()))),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_factory_builds_a_device_with_a_unique_name_and_a_round_tripping_snapshot() {
        let mut names = std::collections::BTreeSet::new();
        for (name, make) in all() {
            assert!(names.insert(name), "duplicate device name {name}");
            let mut device = make();
            let snap = device.snapshot();
            assert_eq!(device.restore(&snap), Ok(()), "{name}");
            assert_eq!(device.snapshot(), snap, "{name}");
        }
    }
}
