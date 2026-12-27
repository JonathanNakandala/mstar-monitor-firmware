//! Timing rules between frames of a trace. Values are the ones the public DDC/CI descriptions and `ddcutil` documentation
//! give (40 ms before reading a reply, 50 ms between host messages); the VESA text is not held offline, so each
//! violation is a warning to verify, not an error.

use crate::report::{Finding, Severity};

/// Least wait between a request and the read of its reply.
pub const MIN_REPLY_WAIT_MS: f64 = 40.0;
/// Least gap between two host messages.
pub const MIN_HOST_GAP_MS: f64 = 50.0;

/// Least wait after "save current settings" (`ddcutil` waits as long).
pub const MIN_SAVE_WAIT_MS: f64 = 200.0;

/// The next message after "save current settings" (`0C`) came too early.
#[must_use]
pub fn after_save(dt_ms: f64) -> Option<Finding> {
    (dt_ms < MIN_SAVE_WAIT_MS).then(|| {
        Finding::new(
            "timing-save",
            Severity::Warn,
            format!("next request {dt_ms:.1} ms after \"save settings\" (< {MIN_SAVE_WAIT_MS} ms)"),
        )
    })
}

/// A host read that came too early after its request (`dt_ms` = reply time minus request time).
#[must_use]
pub fn reply_wait(dt_ms: f64) -> Option<Finding> {
    (dt_ms < MIN_REPLY_WAIT_MS).then(|| {
        Finding::new(
            "timing-early-read",
            Severity::Warn,
            format!("reply read {dt_ms:.1} ms after the request (< {MIN_REPLY_WAIT_MS} ms)"),
        )
    })
}

/// Two requests too close together (`dt_ms` between their start times).
#[must_use]
pub fn host_gap(dt_ms: f64) -> Option<Finding> {
    (dt_ms < MIN_HOST_GAP_MS).then(|| {
        Finding::new(
            "timing-gap",
            Severity::Warn,
            format!("next request {dt_ms:.1} ms after the previous one (< {MIN_HOST_GAP_MS} ms)"),
        )
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limits() {
        assert!(reply_wait(39.9).is_some() && reply_wait(40.0).is_none());
        assert!(after_save(199.0).is_some() && after_save(200.0).is_none());
        assert!(host_gap(49.0).is_some() && host_gap(50.0).is_none());
    }
}
