//! `flash`: reads of flash partitions that are OSD resources, through the allow-lists the OSD loaders already use.
//!
//! * Dell UP2718Q: the OSD fonts, 0810 and 0820. UP3218K (both firmware copies): the fonts, 0811 and 0821. The lists are
//!   `emu_osd::res::OSD_PARTITIONS` and `emu_osd::res::allowed_containers`, not copies.
//! * KTC M27P20P, Cooler Master GP27U, Dough: 0817 and 0827; LG 28MQ780: 0827 only. These ids held key material on some images,
//!   so they open only through the released fingerprint of `emu_osd_discover`: the table row must have the released length and the compressed flag before anything is read, and the inflated container must pass the
//!   structure check. A partition that does not match is refused as if it were not there.
//! * Everything else is refused (Samsung, HP, the other Dell ids, the Secure R2 id, unknown boards): unknown means protected.
//!
//! The reply is a window of the partition after inflating it (the bytes the OSD loader sees), at most 1,024 bytes.

use crate::loaded::Loaded;
use crate::policy::MAX_READ;
use crate::proto::{Args, Failure, Reply, hex};
use emu_osd::res::{OSD_PARTITIONS, allowed_containers, partition_in};
use emu_osd_discover::{fingerprint, parts};
use serde_json::json;

/// The ids a board opens by id alone and the ones that need the fingerprint.
fn ids(board: &str) -> (Vec<u16>, Vec<u16>) {
    match board {
        "dell-up2718q" | "dell-up2718q-update" | "dell-up3218k" | "dell-up3218k-m2t102" => {
            let mut v: Vec<u16> = OSD_PARTITIONS.iter().copied().filter(|id| *id < 0x0800).collect();
            v.extend(allowed_containers(board).iter().flat_map(|c| [c.bitmaps, c.strings]));
            (v, Vec::new())
        }
        "ktc-m27p20p" | "cooler-master-gp27u" | "dough-spectrum-one" => (Vec::new(), vec![0x0817, 0x0827]),
        "lg-28mq780" => (Vec::new(), vec![0x0827]),
        _ => (Vec::new(), Vec::new()),
    }
}

fn parse_id(a: &Args) -> Result<u16, Failure> {
    let s = a.str("partition")?;
    u16::from_str_radix(s.trim_start_matches("0x"), 16)
        .map_err(|_| Failure::bad("partition: a hex id such as \"0810\""))
}

impl Loaded {
    /// The flash ranges (offset, end) of the partitions `flash` would open on this image: the ids of [`ids`], the table-row gate
    /// and the fingerprint for the gated ones. This is what the DMA guard allows after `write_mem` (one list for both).
    pub(crate) fn allowed_flash_ranges(&self) -> Vec<(u32, u32)> {
        let (plain, gated) = ids(&self.m.board().id);
        let Ok(layout) = mstar_image::locate(&self.flash) else { return Vec::new() };
        let mut out = Vec::new();
        for e in &layout.entries {
            let open = plain.contains(&e.ident)
                || (gated.contains(&e.ident)
                    && parts::may_open_row(e.ident, e.length, e.flags)
                    && partition_in(&self.flash, e.ident, &[e.ident])
                        .is_ok_and(|d| !fingerprint::applies(e.ident) || fingerprint::verify(e.ident, &d)));
            if open {
                out.push((e.address, e.address.saturating_add(e.length)));
            }
        }
        out
    }

    fn refused(id: u16) -> Failure {
        Failure::new(
            "refused",
            format!(
                "partition {id:04x} is not an OSD partition this board opens (allow-list; unknown means protected)"
            ),
        )
    }

    /// `flash`: `partition` (hex id), `offset` (default 0), `length` (1 to 1,024, default 64). Without `partition`: the ids
    /// this board may open that its image has.
    pub fn flash(&mut self, a: &Args) -> Reply {
        let board = self.m.board().id.clone();
        let (plain, gated) = ids(&board);
        let ask = a.opt_str("partition")?.map(|_| parse_id(a)).transpose()?;
        if let Some(id) = ask
            && !plain.contains(&id)
            && !gated.contains(&id)
        {
            return Err(Self::refused(id));
        }
        let layout =
            mstar_image::locate(&self.flash).map_err(|e| Failure::new("emulator", format!("partition table: {e}")))?;
        let open = |id: u16| {
            layout
                .entries
                .iter()
                .find(|e| e.ident == id)
                .filter(|e| plain.contains(&id) || parts::may_open_row(id, e.length, e.flags))
        };
        let Some(id) = ask else {
            let have: Vec<_> = plain.iter().chain(&gated).filter_map(|id| open(*id)).collect();
            let list: Vec<_> = have
                .iter()
                .map(|e| json!({"partition": format!("{:04x}", e.ident), "table_length": e.length, "flags": e.flags}))
                .collect();
            return Ok(json!({"board": board, "partitions": list}));
        };
        let Some(row) = open(id) else { return Err(Self::refused(id)) };
        let data = partition_in(&self.flash, id, &[id]).map_err(|e| Failure::new("emulator", e))?;
        if fingerprint::applies(id) && !fingerprint::verify(id, &data) {
            return Err(Self::refused(id));
        }
        let (offset, length) =
            (a.opt_u32("offset")?.unwrap_or(0) as usize, a.opt_u32("length")?.unwrap_or(64) as usize);
        if length == 0 || length > MAX_READ || offset.checked_add(length).is_none_or(|e| e > data.len()) {
            return Err(Failure::bad(format!(
                "a window of 1 to {MAX_READ} bytes inside the partition ({} bytes inflated)",
                data.len()
            )));
        }
        let window = data.get(offset..offset + length).unwrap_or(&[]);
        Ok(json!({"partition": format!("{id:04x}"), "table_length": row.length, "flags": row.flags, "size": data.len(),
            "offset": offset, "length": length, "hex": hex(window)}))
    }
}
