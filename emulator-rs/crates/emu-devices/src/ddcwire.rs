//! The DDC/CI slave shift-out engine of the reference emulator's `ddcwire` (`WireEngine`), with its configuration.
//!
//! A pure model of what a host clocks in for a reply the firmware made available, in two feeding modes
//! ("preloaded" 64-byte transmit window, "byte fed" one CPU write per byte). Nothing here is measured: the latency
//! distribution of the real firmware is [U], so a rate it gives follows from the configured latency, not the firmware.
//! The Python `drive_service_routine` (CPU hooks on the service routine) stays in the machine layer.
//!
//! Randomness: Python uses its `Mersenne Twister`, which is not reproduced; this crate uses `SplitMix64`. Results are
//! therefore identical to Python whenever `jitter_us == 0` (no random value matters) and statistically equal otherwise.

/// Transmit window size in bytes.
pub const WINDOW: usize = 64;

/// How the real port is fed (the documents leave it open).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WireMode {
    /// The reply builder copies the whole reply into the window; the engine shifts it out without the CPU.
    Preloaded,
    /// The CPU writes the transmit data register once per byte; a late byte repeats the previous one.
    ByteFed,
}

/// The timing parameters.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WireConfig {
    /// Feeding mode.
    pub mode: WireMode,
    /// 10 bits at the bus clock: 22.5 us at 400 kHz, 90.0 at 100 kHz.
    pub byte_time_us: f64,
    /// Mean delay of a CPU supply (byte or block).
    pub latency_us: f64,
    /// Uniform plus or minus around the mean.
    pub jitter_us: f64,
    /// [U] bytes of the window left when the refill is due.
    pub refill_margin_bytes: u32,
    /// Random seed.
    pub seed: u64,
}

impl Default for WireConfig {
    fn default() -> Self {
        Self {
            mode: WireMode::Preloaded,
            byte_time_us: 22.5,
            latency_us: 0.0,
            jitter_us: 0.0,
            refill_margin_bytes: 8,
            seed: 0,
        }
    }
}

#[derive(Clone, Debug)]
struct SplitMix64(u64);

impl SplitMix64 {
    #[allow(clippy::cast_precision_loss)] // a 53-bit integer scaled by 2^-53: exact
    fn next_f64(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }
}

/// The engine. The window persists across replies (stale bytes follow a short reply).
#[derive(Clone, Debug)]
pub struct WireEngine {
    config: WireConfig,
    /// The 64-byte transmit window.
    pub window: [u8; WINDOW],
    rng: SplitMix64,
}

impl WireEngine {
    /// An engine with a zeroed window.
    #[must_use]
    pub fn new(config: WireConfig) -> Self {
        Self { config, window: [0; WINDOW], rng: SplitMix64(config.seed) }
    }

    fn late(&mut self, allowed_us: f64) -> bool {
        let c = self.config;
        let delay = c.latency_us + (-c.jitter_us + 2.0 * c.jitter_us * self.rng.next_f64());
        delay > allowed_us
    }

    /// What the reply builder does: the first `min(len, 63)` bytes into the window, the rest stays old [C: the
    /// builder's loop stops at 0x3f bytes, 0x210590].
    pub fn load(&mut self, reply: &[u8]) {
        let n = reply.len().min(WINDOW - 1);
        if let (Some(dst), Some(src)) = (self.window.get_mut(..n), reply.get(..n)) {
            dst.copy_from_slice(src);
        }
    }

    /// The bytes a host reading `length` bytes (default `reply.len()`) receives for `reply`.
    pub fn transmit(&mut self, reply: &[u8], length: Option<usize>) -> Vec<u8> {
        let length = length.unwrap_or(reply.len());
        let mut out: Vec<u8> = Vec::with_capacity(length);
        if self.config.mode == WireMode::ByteFed {
            for i in 0..length {
                let want = reply.get(i).copied().unwrap_or(0xFF);
                let byte_time = self.config.byte_time_us;
                match out.last().copied() {
                    Some(prev) if self.late(byte_time) => out.push(prev),
                    _ => out.push(want),
                }
            }
            return out;
        }
        self.load(reply);
        if reply.len() >= WINDOW - 1 {
            let n = reply.len().min(WINDOW);
            if let (Some(dst), Some(src)) = (self.window.get_mut(..n), reply.get(..n)) {
                dst.copy_from_slice(src);
            }
        }
        for i in 0..length {
            if i >= WINDOW && i % WINDOW == 0 && i < reply.len() {
                let allowed = f64::from(self.config.refill_margin_bytes) * self.config.byte_time_us;
                if !self.late(allowed) {
                    let block = reply.get(i..(i + WINDOW).min(reply.len())).unwrap_or(&[]);
                    if let Some(dst) = self.window.get_mut(..block.len()) {
                        dst.copy_from_slice(block);
                    }
                }
            }
            out.push(self.window.get(i % WINDOW).copied().unwrap_or(0));
        }
        out
    }
}

/// Fraction of `trials` transmissions that differ from `reply` (a repeat shifts every later byte).
#[must_use]
#[allow(clippy::cast_precision_loss)] // trial counts are small
pub fn repeat_rate(config: WireConfig, reply: &[u8], trials: u32) -> f64 {
    let bad = (0..trials)
        .filter(|k| {
            let mut e = WireEngine::new(WireConfig { seed: config.seed.wrapping_add(u64::from(*k)), ..config });
            e.transmit(reply, None) != reply
        })
        .count();
    bad as f64 / f64::from(trials.max(1))
}

/// When a bad reply passes the checksum: the true reply is `data` plus `seed ^ xor(data)`;
/// the host reads that many bytes but `data[index]` is sent twice, so the last byte it gets is `data[-1]`. Returns
/// whether the receiver's check then passes. `None` if `index` is out of range or `data` is empty.
#[must_use]
pub fn repeat_passes_checksum(seed: u8, data: &[u8], index: usize) -> Option<bool> {
    let head = data.get(..=index)?;
    let tail = data.get(index..)?;
    let received: Vec<u8> = head.iter().chain(tail).copied().collect();
    let (last, body) = received.split_last()?;
    Some(body.iter().fold(seed, |c, b| c ^ b) == *last)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preloaded_with_no_latency_is_exact_and_stale_bytes_follow() {
        let mut e = WireEngine::new(WireConfig::default());
        assert_eq!(e.transmit(&[1, 2, 3], None), vec![1, 2, 3]);
        assert_eq!(e.transmit(&[9], Some(3)), vec![9, 2, 3]);
        let long: Vec<u8> = (0..150).map(|i| i as u8).collect();
        assert_eq!(e.transmit(&long, None), long);
    }

    #[test]
    fn late_refill_and_byte_fed_repeat() {
        let long: Vec<u8> = (0..150).map(|i| i as u8).collect();
        let slow = WireConfig { latency_us: 1000.0, ..WireConfig::default() };
        let got = WireEngine::new(slow).transmit(&long, None);
        assert_ne!(got, long);
        assert_eq!(got.get(64), Some(&0));
        let fed = WireConfig { mode: WireMode::ByteFed, latency_us: 1000.0, ..WireConfig::default() };
        assert_eq!(WireEngine::new(fed).transmit(&[1, 2, 3], Some(5)), vec![1, 1, 1, 1, 1]);
        assert!(repeat_rate(fed, &[1, 2, 3], 10) > 0.99);
        assert!(repeat_rate(WireConfig::default(), &[1, 2, 3], 10) < 0.01);
    }

    #[test]
    fn checksum_repeat_cases() {
        assert_eq!(repeat_passes_checksum(0x50, &[], 0), None);
        assert_eq!(repeat_passes_checksum(0, &[1, 1], 1), Some(false));
        assert_eq!(repeat_passes_checksum(0, &[5], 0), Some(true));
    }
}
