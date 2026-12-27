//! Walking `firmware-library/`: which files are scanned, how, and the whole document. Image identities are the
//! SHA-256 values the library already records, so no whole file is hashed here.

// Indexing a `serde_json::Value` by name gives null when the name is absent; it cannot panic.
#![allow(clippy::indexing_slicing)]

use crate::image::{self, Kind};
use crate::ports::{self, Assignment};
use crate::{SCHEMA, bytes::sha256_hex, edid, report, screened, timing, unread};
use anyhow::{Context, Result};
use serde_json::{Map, Value, json};
use std::fs;
use std::path::Path;

/// Images under `firmware-library/extracted/` that the monitor tracker does not list.
pub const EXTRAS: &str = include_str!("../../../data/display-modes/extra-images.json");

/// PNP ids of the monitor makers, to separate their EDIDs from samples of others.
const MAKERS: [(&str, &str); 7] = [
    ("KTC", "SKG"),
    ("Cooler Master", "CMT"),
    ("Dell", "DEL"),
    ("Samsung", "SAM"),
    ("HP", "HPN"),
    ("LG", "GSM"),
    ("Dough", "EVE"),
];

struct Image {
    monitor: String,
    maker: String,
    version: String,
    kind: String,
    path: String,
    sha256: Option<String>,
    scan: Kind,
}

#[derive(Default)]
struct Doc {
    edids: Map<String, Value>,
    tables: Map<String, Value>,
    firmwares: Vec<Value>,
    skipped: Vec<Value>,
}

fn origin(maker: &str, pnp: &str, product: u16) -> &'static str {
    if matches!(pnp, "MST" | "AMD") && product == 0x30 {
        "generic-sample"
    } else if MAKERS.iter().any(|(m, p)| *m == maker && *p == pnp) {
        "this-maker"
    } else {
        "other-maker"
    }
}

/// The released partitions of one image: their EDIDs go into `list`. Returns the `screened` and `not_read` entries.
fn released(file: &[u8], img: &Image, doc: &mut Doc, list: &mut Vec<Value>) -> Result<(Vec<Value>, Vec<Value>)> {
    let mut not_read = if img.scan == Kind::Mstar { unread::partitions(file, &img.monitor)? } else { Vec::new() };
    let mut done = Vec::new();
    let name = Path::new(&img.path).file_name().and_then(|n| n.to_str()).unwrap_or_default();
    for part in screened::partitions(file, name)? {
        not_read.retain(|n| n["partition"] != part.partition.as_str());
        for e in &part.edids {
            let (kind, basis) = e.declared_interface();
            list.push(json!({
                "sha256": e.sha256,
                "offset": e.offset,
                "partition": part.partition,
                "origin": origin(&img.maker, &e.base.manufacturer, e.base.product),
                "interface": {"type": kind, "basis": basis},
                "ports": [],
            }));
            doc.edids.entry(e.sha256.clone()).or_insert_with(|| report::edid(e));
        }
        done.push(json!({"partition": part.partition, "flash_offset": part.flash_offset, "length": part.length,
            "excluded": part.excluded, "edids_found": part.edids.len()}));
    }
    Ok((done, not_read))
}

fn scan(root: &Path, img: &Image, doc: &mut Doc) -> Result<()> {
    let file = emu_core::dump::read(root.join(&img.path)).with_context(|| img.path.clone())?;
    let region = image::region(&file, img.scan)?;
    let profile = ports::assignments(ports::PROFILES, &region.sha256, &region.data)?;
    let assigned: &[Assignment] = profile.as_ref().map_or(&[], |p| &p.1);
    let mut list = Vec::new();
    for e in edid::find_all(&region.data) {
        let (kind, basis) = e.declared_interface();
        let ports: Vec<Value> = assigned
            .iter()
            .filter(|a| a.edid_offset == e.offset)
            .map(|a| json!({"port": a.port, "variant": a.variant, "firmware_key": a.key, "confidence": a.confidence}))
            .collect();
        list.push(json!({
            "sha256": e.sha256,
            "offset": e.offset,
            "origin": origin(&img.maker, &e.base.manufacturer, e.base.product),
            "interface": {"type": kind, "basis": basis},
            "ports": ports,
        }));
        doc.edids.entry(e.sha256.clone()).or_insert_with(|| report::edid(&e));
    }
    let (released, not_read) = released(&file, img, doc, &mut list)?;
    let unplaced = assigned
        .iter()
        .filter(|a| {
            !list.iter().any(|e| e["partition"].is_null() && e["offset"].as_u64() == Some(a.edid_offset as u64))
        })
        .count();
    anyhow::ensure!(unplaced == 0, "{}: {unplaced} port assignments point at no EDID", img.path);
    let table = (img.scan == Kind::Mstar).then(|| timing::locate(&region.data)).flatten().map(|t| {
        let body = report::table(&t);
        let id = sha256_hex(body.to_string().as_bytes());
        let at = json!({"table": id, "offset": t.offset, "records": t.records.len()});
        doc.tables.entry(id).or_insert(body);
        at
    });
    doc.firmwares.push(json!({
        "monitor": img.monitor,
        "version": img.version,
        "kind": img.kind,
        "file": img.path,
        "image_sha256": img.sha256,
        "scanned": region.name,
        "scanned_sha256": region.sha256,
        "port_profile": profile.as_ref().map(|p| json!({"name": p.0["name"], "evidence": p.0["evidence"], "served_from": p.0["served_from"]})),
        "edids": list,
        "recognition_table": table,
        "screened": released,
        "not_read": not_read,
    }));
    Ok(())
}

fn text(v: &Value) -> String {
    v.as_str().unwrap_or("unversioned").to_owned()
}

fn inventory(root: &Path, doc: &mut Doc) -> Result<Vec<Image>> {
    let tracker: Value =
        serde_json::from_str(&fs::read_to_string(root.join("monitors.json")).context("monitors.json")?)?;
    let mut out = Vec::new();
    for m in tracker["monitors"].as_array().context("monitors")? {
        let dir = text(&m["dir"]);
        let dir = dir.trim_start_matches("firmware-library/");
        let monitor = format!("{} {}", text(&m["vendor"]), text(&m["model"]));
        let mstar = text(&m["scaler_vendor"]).eq_ignore_ascii_case("mstar");
        let files: Vec<String> = fs::read_dir(root.join(dir))
            .map(|d| d.filter_map(|f| f.ok()?.file_name().into_string().ok()).collect())
            .unwrap_or_default();
        for v in m["versions"].as_array().context("versions")? {
            let (sha, kind, version) = (text(&v["sha256"]), text(&v["kind"]), text(&v["version"]));
            let tag = format!("_{}.", sha.get(..12).unwrap_or(&sha));
            let reason = match (kind.as_str(), files.iter().find(|f| f.contains(&tag))) {
                (_, None) => "not held in the library",
                ("full-dump" | "update-image" | "hub-image" | "pd-image" | "hid-image", Some(f)) => {
                    let scan = if mstar && matches!(kind.as_str(), "full-dump" | "update-image") {
                        Kind::Mstar
                    } else {
                        Kind::Whole
                    };
                    let path = format!("{dir}/{f}");
                    out.push(Image {
                        monitor: monitor.clone(),
                        maker: text(&m["vendor"]),
                        version,
                        kind,
                        path,
                        sha256: Some(sha),
                        scan,
                    });
                    continue;
                }
                _ => "package around images, not opened",
            };
            doc.skipped.push(
                json!({"monitor": monitor, "version": version, "kind": kind, "image_sha256": sha, "reason": reason}),
            );
        }
    }
    let extras: Value = serde_json::from_str(EXTRAS)?;
    for x in extras["images"].as_array().context("images")? {
        let path = text(&x["path"]);
        if root.join(&path).is_file() {
            let scan = if x["scan"] == "mstar" { Kind::Mstar } else { Kind::Whole };
            out.push(Image {
                monitor: text(&x["monitor"]),
                maker: text(&x["maker"]),
                version: text(&x["version"]),
                kind: text(&x["kind"]),
                path,
                sha256: None,
                scan,
            });
        } else {
            doc.skipped.push(json!({"monitor": x["monitor"], "reason": "not held in this checkout", "file": path}));
        }
    }
    Ok(out)
}

/// The whole document for the library at `root`. A file that cannot be scanned is listed, not fatal.
///
/// # Errors
/// An unreadable tracker.
pub fn build(root: &Path) -> Result<Value> {
    let mut doc = Doc::default();
    for img in inventory(root, &mut doc)? {
        if let Err(e) = scan(root, &img, &mut doc) {
            doc.skipped.push(
                json!({"monitor": img.monitor, "version": img.version, "file": img.path, "reason": format!("{e:#}")}),
            );
        }
    }
    Ok(json!({
        "schema": SCHEMA,
        "generator": concat!("edid-modes ", env!("CARGO_PKG_VERSION")),
        "firmwares": doc.firmwares,
        "edids": doc.edids,
        "recognition_tables": doc.tables,
        "not_scanned": doc.skipped,
    }))
}
