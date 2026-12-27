//! Extension points: what the PM peripherals plug into.

/// Sees every XDATA access made by an instruction (`MOVX`). The Python `Core.xwrite` / the read hook of `pm.py`.
/// The value read or stored is the XDATA bus's; an observer records, it does not change values.
pub trait XdataObserver {
    /// An XDATA read at `addr` (before the bus is asked).
    fn on_read(&mut self, _addr: u16) {}
    /// An XDATA write of `value` at `addr`, after the bus took it; `in_service` is true inside an interrupt.
    fn on_write(&mut self, _addr: u16, _value: u8, _in_service: bool) {}
}

/// Peripheral behaviour behind the SFR space. Called only for SFR accesses made by instructions (direct and bit
/// addressing at 0x80 and above); the core's own registers (`ACC`, `PSW`, `SP`, ...) are always kept in the core.
pub trait SfrDevice {
    /// A read of SFR `addr` whose stored value is `stored`; returns the value the program sees.
    fn read(&mut self, _addr: u8, stored: u8) -> u8 {
        stored
    }
    /// A write of `value` to SFR `addr` (the core stores it as well).
    fn write(&mut self, _addr: u8, _value: u8) {}
}
