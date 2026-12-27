//! Simulated I2C slaves for [`crate::i2c_master::I2cBus`]: nothing here touches a real bus. Three small models: an
//! always-ACK slave that records what it was sent, an EEPROM-like register slave (one pointer byte, auto-increment),
//! and a slave that ACKs its address but NACKs data after a set number of bytes. Addresses are 7-bit.

/// A slave on the simulated bus. The bus handles the address byte; a slave sees the direction in `start` and then
/// data bytes.
pub trait I2cSlave {
    /// The 7-bit address this slave answers to.
    fn address(&self) -> u8;
    /// Asked once per address byte that matches [`I2cSlave::address`]; false leaves the byte unanswered (a part that is
    /// busy with an internal write cycle does not acknowledge). The default is always ready.
    fn ready(&mut self) -> bool {
        true
    }
    /// An address match for a write (`read` false) or read; also called on a repeated start.
    fn start(&mut self, read: bool);
    /// A data byte from the master; returns true to ACK, false to NACK.
    fn write(&mut self, byte: u8) -> bool;
    /// The next byte the slave sends.
    fn read(&mut self) -> u8;
    /// A stop condition.
    fn stop(&mut self);
    /// The slave's state as bytes (for machine snapshots).
    fn save(&self) -> Vec<u8>;
    /// Puts back a [`I2cSlave::save`]; false if `data` is not this slave's state.
    fn load(&mut self, data: &[u8]) -> bool;
}

/// ACKs everything, records written bytes, and sends `fill` when read.
#[derive(Clone, Debug)]
pub struct AckSlave {
    addr: u8,
    fill: u8,
    /// Every byte written to it, across transactions.
    pub written: Vec<u8>,
}

impl AckSlave {
    /// A slave at `addr` that sends `fill` on reads.
    #[must_use]
    pub fn new(addr: u8, fill: u8) -> Self {
        Self { addr, fill, written: Vec::new() }
    }
}

impl I2cSlave for AckSlave {
    fn address(&self) -> u8 {
        self.addr
    }
    fn start(&mut self, _read: bool) {}
    fn write(&mut self, byte: u8) -> bool {
        self.written.push(byte);
        true
    }
    fn read(&mut self) -> u8 {
        self.fill
    }
    fn stop(&mut self) {}
    fn save(&self) -> Vec<u8> {
        self.written.clone()
    }
    fn load(&mut self, data: &[u8]) -> bool {
        self.written = data.to_vec();
        true
    }
}

/// ACKs its address, then ACKs `limit` data bytes and NACKs the rest (a write that the slave cuts off).
#[derive(Clone, Debug)]
pub struct NackAfter {
    addr: u8,
    limit: u32,
    count: u32,
}

impl NackAfter {
    /// A slave at `addr` that accepts `limit` bytes per transaction.
    #[must_use]
    pub fn new(addr: u8, limit: u32) -> Self {
        Self { addr, limit, count: 0 }
    }
}

impl I2cSlave for NackAfter {
    fn address(&self) -> u8 {
        self.addr
    }
    fn start(&mut self, _read: bool) {
        self.count = 0;
    }
    fn write(&mut self, _byte: u8) -> bool {
        self.count += 1;
        self.count <= self.limit
    }
    fn read(&mut self) -> u8 {
        0xFF
    }
    fn stop(&mut self) {}
    fn save(&self) -> Vec<u8> {
        self.count.to_le_bytes().to_vec()
    }
    fn load(&mut self, data: &[u8]) -> bool {
        data.try_into().map(u32::from_le_bytes).map(|c| self.count = c).is_ok()
    }
}

/// An EEPROM-like slave: the first one or two bytes of a write set the pointer (high byte first for two), later bytes
/// store at it, reads return from it; the pointer wraps at the memory size. A repeated start keeps the pointer (write
/// pointer, repeated start, read).
#[derive(Clone, Debug)]
pub struct RegSlave {
    addr: u8,
    /// The memory (erased to 0xFF).
    pub mem: Vec<u8>,
    ptr_bytes: u8,
    got: u8,
    ptr: usize,
}

impl RegSlave {
    /// A 256-byte slave at `addr` with a one-byte pointer.
    #[must_use]
    pub fn new(addr: u8) -> Self {
        Self::with_pointer(addr, 256, 1)
    }

    /// A slave with `size` bytes and a pointer of `ptr_bytes` (1 or 2) bytes, as a 24Cxx-style EEPROM.
    #[must_use]
    pub fn with_pointer(addr: u8, size: usize, ptr_bytes: u8) -> Self {
        Self { addr, mem: vec![0xFF; size.max(1)], ptr_bytes, got: 0, ptr: 0 }
    }

    fn wrap(&self, n: usize) -> usize {
        n % self.mem.len()
    }
}

impl I2cSlave for RegSlave {
    fn address(&self) -> u8 {
        self.addr
    }
    fn start(&mut self, read: bool) {
        if !read {
            self.got = 0;
        }
    }
    fn write(&mut self, byte: u8) -> bool {
        if self.got < self.ptr_bytes {
            self.ptr = if self.got == 0 { 0 } else { self.ptr << 8 } | usize::from(byte);
            self.got += 1;
            self.ptr = self.wrap(self.ptr);
        } else {
            if let Some(cell) = self.mem.get_mut(self.ptr) {
                *cell = byte;
            }
            self.ptr = self.wrap(self.ptr + 1);
        }
        true
    }
    fn read(&mut self) -> u8 {
        let byte = self.mem.get(self.ptr).copied().unwrap_or(0xFF);
        self.ptr = self.wrap(self.ptr + 1);
        byte
    }
    fn stop(&mut self) {}
    fn save(&self) -> Vec<u8> {
        let mut v = self.mem.clone();
        v.extend((self.ptr as u32).to_le_bytes());
        v.push(self.got);
        v
    }
    fn load(&mut self, data: &[u8]) -> bool {
        let Some((mem, tail)) = data.len().checked_sub(5).and_then(|n| data.split_at_checked(n)) else { return false };
        let [a, b, c, d, got] = *tail else { return false };
        if mem.len() != self.mem.len() {
            return false;
        }
        self.mem.copy_from_slice(mem);
        self.ptr = self.wrap(u32::from_le_bytes([a, b, c, d]) as usize);
        self.got = got;
        true
    }
}
