// Prose names (DisplayPort, HDMI) are not code.
#![allow(clippy::doc_markdown)]

//! Lowering the ports whose receiver rows are computed (`rows` in the source map): a plug or mode attaches the rows of
//! every such port that is plugged, as one union, through the board's plug event with `rows` on the entry (S3). That
//! holds for the DP port at 4K60 too: its computed capture h period is not the constant of the event's fixed rows.

use crate::dp::{DP_RX1_CAPTURE, DpLink, DpRate, Row, dp_rows_on};
use crate::error::{Result, err};
use crate::hdmi::{HdmiRows, gcp_depth_address, hdmi_rows, latch_rows};
use crate::lower::Run;
use crate::map::{PortMap, SourceEvents};
use crate::signal::SignalState;
use crate::timeline::{Action, Entry};

/// The rows a port serves for a state, as `emu run` attaches them.
fn port_rows(link: DpLink, src: &SourceEvents, pm: &PortMap, state: &SignalState, at: &str) -> Result<Vec<Row>> {
    let wrap = |e: crate::SourceError| err(at, e.message);
    if src.rows.as_deref() == Some("hdmi") {
        let rx = u8::try_from(pm.rx).unwrap_or(u8::MAX);
        let HdmiRows { rows: all, arms } = hdmi_rows(state, rx).map_err(wrap)?;
        let gcp = gcp_depth_address(rx);
        return Ok(match src.attach.as_deref() {
            Some("gcp_depth") => all.into_iter().filter(|r| Some(r.address) == gcp).collect(),
            Some("lock") => {
                let mut rows = all;
                rows.extend(latch_rows(rx, &arms));
                rows
            }
            _ => all,
        });
    }
    dp_rows_on(state, &link, pm.rx, pm.capture_base.unwrap_or(DP_RX1_CAPTURE)).map_err(wrap)
}

impl Run<'_> {
    /// A plug or mode on a port with computed rows.
    pub(crate) fn rows_plug(&mut self, e: &Entry, at: &str, name: &str, pm: &PortMap, signal: &str) -> Result<()> {
        let Some(src) = pm.source.as_ref() else { return Ok(()) };
        let state = self.file.signals.get(signal).ok_or_else(|| err(at, format!("unknown signal {signal:?}")))?;
        let link = self.file.device_on(name).map_or(DpLink { rate: DpRate::Hbr2, lanes: 4 }, |d| d.dp);
        let rows = port_rows(link, src, pm, state, at)?;
        // `lock` attaches a row for every field (AVI, DRM, SPD, audio, GCP): the firmware reads them, so no warning.
        let (gcp_only, lock) = (src.attach.as_deref() == Some("gcp_depth"), src.attach.as_deref() == Some("lock"));
        for (field, value) in state.non_default_fields() {
            // A PQ or HLG flag has a consumer on every port with computed rows (the DRM packet rows).
            let drm = !gcp_only && field == "hdr" && (value == "hdr10" || value == "hlg");
            // 4:2:0 has one too (the VSC rows of a DP source, the AVI packet of an HDMI one).
            let yuv420 = !gcp_only && field == "format" && value == "ycbcr420";
            if !(lock || drm || yuv420 || gcp_only && field == "depth") {
                let status = pm.status.word();
                self.warn(at, format!("{field} {value}: no register consumer on port {name} ({status}), no effect"));
            }
        }
        let was_blanked = self.blanked.insert(name.to_owned(), false) == Some(true);
        if was_blanked && matches!(e.action, Action::Plug { .. }) {
            let lock = pm.lock.as_ref().ok_or_else(|| err(at, "no lock events"))?;
            self.post(e, &lock[1]);
            return Ok(());
        }
        if self.active.get(name) == Some(&rows) {
            return Ok(());
        }
        self.active.insert(name.to_owned(), rows);
        self.post_union(e, &src.plug);
        Ok(())
    }

    /// An unplug on a port with computed rows: the remaining ports' rows stay attached, or the unplug event posts.
    pub(crate) fn rows_unplug(&mut self, e: &Entry, name: &str, unplug: &str) {
        self.active.remove(name);
        if self.active.is_empty() {
            self.post(e, unplug);
        } else {
            self.post_union(e, &self.plug_event());
        }
    }

    fn plug_event(&self) -> String {
        let named = self.map.ports.values().filter_map(|p| p.source.as_ref()).find(|s| s.rows.is_some());
        named.map(|s| s.plug.clone()).unwrap_or_default()
    }

    /// Posts the plug event with the union of the active ports' rows.
    fn post_union(&mut self, e: &Entry, plug: &str) {
        let mut union: Vec<Row> = self.active.values().flatten().copied().collect();
        union.sort_by_key(|r| r.address);
        union.dedup_by_key(|r| r.address);
        self.post_rows(e, plug, Some(union.iter().map(|r| (r.address, r.value)).collect()));
    }

    /// An EDID change: the serving is a host-side effect of `emu run --source`; with a pulse the cable events pulse the
    /// hot-plug line (unplug at the entry, plug `pulse` counts later).
    pub(crate) fn edid_change(&mut self, e: &Entry, at: &str, name: &str, pm: &PortMap, pulse: Option<u64>) {
        let Some(gap) = pulse else { return };
        let Some([unplug, plug]) = pm.cable.clone() else {
            self.warn(
                at,
                format!("port {name} has no cable events on {}: the hot-plug pulse has no effect", self.map.board),
            );
            return;
        };
        self.post(e, &unplug);
        let later = Entry { at: e.at + gap, ..e.clone() };
        self.post(&later, &plug);
    }
}
