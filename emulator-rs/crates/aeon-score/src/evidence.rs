//! Recorded evidence: rung records read from a JSON file (`aeon.confidence_evidence/1`). Nothing is invented: a rung
//! with no record is `missing`, a `pass` needs an artefact whose SHA-256 is re-computed here.

use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use crate::classify::Class;
use crate::ctx::sha256_hex;
use crate::grade::{Flag, Gone, Rung};
use crate::subject::{self, Subject};

/// The toolchain identity.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Toolchain {
    /// `ours-llvm-<hash>`, `vendor-4.4.4` or `stock-gcc-4.1.2`.
    pub id: String,
    /// Flags of the build.
    pub flags: String,
    /// Container image id (vendor path only).
    pub image: Option<String>,
}

/// A parsed evidence file.
#[derive(Clone, Debug, Default)]
pub struct Evidence {
    /// Toolchain identity.
    pub toolchain: Option<Toolchain>,
    /// The tiers file hash the build used.
    pub tiers_hash: Option<String>,
    /// The unconfirmed flag the build used.
    pub flag: Option<Flag>,
    subject: Subject,
    defaults: Map<String, Value>,
    functions: Map<String, Value>,
    base: PathBuf,
}

/// One rung as it goes into the record.
#[derive(Clone, Debug)]
pub struct RungRecord {
    /// The resolved state.
    pub rung: Rung,
    /// The JSON object for the schema.
    pub json: Value,
}

impl RungRecord {
    /// The same record marked as the stock variant of the rung (`4S` or `7S`).
    #[must_use]
    pub fn with_variant(mut self, variant: &str) -> Self {
        if let Value::Object(m) = &mut self.json {
            m.insert("variant".to_owned(), json!(variant));
        }
        self
    }
}

fn state_name(r: Rung) -> &'static str {
    match r {
        Rung::Pass => "pass",
        Rung::Fail => "fail",
        Rung::NotRun => "not_run",
        Rung::Missing(_) => "missing",
        Rung::NotApplicable => "n/a",
    }
}

fn record(rung: Rung, mut extra: Map<String, Value>) -> RungRecord {
    extra.insert("state".to_owned(), json!(state_name(rung)));
    RungRecord { rung, json: Value::Object(extra) }
}

/// The record for a rung that is absent or unusable.
#[must_use]
pub fn missing(gone: Gone) -> RungRecord {
    record(Rung::Missing(gone), Map::new())
}

/// A rung that does not apply, with the reason.
#[must_use]
pub fn not_applicable(reason: &str) -> RungRecord {
    record(Rung::NotApplicable, Map::from_iter([("reason".to_owned(), json!(reason))]))
}

/// A rung the scorer computed itself, with the hash of the data it used.
#[must_use]
pub fn computed(pass: bool, artifact: &str, counts: (usize, usize)) -> RungRecord {
    let rung = if pass { Rung::Pass } else { Rung::Fail };
    let mut extra = Map::from_iter([("counts".to_owned(), json!({"pass": counts.0, "total": counts.1}))]);
    if pass {
        extra.insert("artifact".to_owned(), json!(artifact));
    }
    record(rung, extra)
}

/// Keep the writer's `reason` (for example `no-reference-semantics`) on a `fail` or `not_run` record.
fn with_reason(raw: &Value, mut extra: Map<String, Value>) -> Map<String, Value> {
    if let Some(r) = raw.get("reason").and_then(Value::as_str).filter(|r| !r.is_empty()) {
        extra.insert("reason".to_owned(), json!(r));
    }
    extra
}

/// The `subject` of a document or function object: `Ok(None)` when absent, an error when it is not `built` or `stock`.
fn subject_of(v: &Value) -> Result<Option<Subject>, String> {
    match v.get("subject").and_then(Value::as_str) {
        None => Ok(None),
        Some(t) => Subject::parse(t).map(Some).ok_or_else(|| format!("subject `{t}` is not built or stock")),
    }
}

impl Evidence {
    /// Parse an evidence file.
    ///
    /// # Errors
    /// Unreadable file, bad JSON or the wrong schema id.
    pub fn read(path: &Path) -> Result<Self, String> {
        let text = fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let doc: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        if doc.get("schema").and_then(Value::as_str) != Some("aeon.confidence_evidence/1") {
            return Err(format!("{}: schema is not aeon.confidence_evidence/1", path.display()));
        }
        let obj = |key: &str| doc.get(key).and_then(Value::as_object).cloned().unwrap_or_default();
        let text_of = |v: &Value, k: &str| v.get(k).and_then(Value::as_str).map(str::to_owned);
        let toolchain = doc.get("toolchain").and_then(|t| {
            Some(Toolchain {
                id: text_of(t, "id")?,
                flags: text_of(t, "flags")?,
                image: text_of(t, "container_image_id"),
            })
        });
        let flag = match doc.get("unconfirmed_flag").and_then(Value::as_str) {
            None => None,
            Some("off") => Some(Flag::Off),
            Some("T1") => Some(Flag::T1),
            Some("T2") => Some(Flag::T2),
            Some(other) => return Err(format!("unconfirmed_flag `{other}` is not off, T1 or T2")),
        };
        let subject = subject_of(&doc)?.unwrap_or_default();
        for (name, f) in doc.get("functions").and_then(Value::as_object).into_iter().flatten() {
            subject_of(f).map_err(|e| format!("function {name}: {e}"))?;
        }
        Ok(Self {
            toolchain,
            flag,
            subject,
            tiers_hash: text_of(&doc, "tiers_file_hash"),
            defaults: obj("rungs"),
            functions: obj("functions"),
            base: path.parent().map(Path::to_path_buf).unwrap_or_default(),
        })
    }

    /// The key under which this function's evidence is filed: its record key, or else `name@0xADDR` (the form the writers
    /// use for a shared name) when only that is present. A plain name never stands in for an `@` key, so two functions
    /// that share a name cannot take each other's evidence.
    #[must_use]
    pub fn key_for(&self, name: &str, addr: u32) -> String {
        let alt = format!("{name}@{addr:#x}");
        if !self.functions.contains_key(name) && !name.contains('@') && self.functions.contains_key(&alt) {
            alt
        } else {
            name.to_owned()
        }
    }

    /// The subject of a function's evidence: its own `subject`, else the file's, else `built`.
    #[must_use]
    pub fn subject(&self, name: &str) -> Subject {
        self.function(name).and_then(|f| subject_of(f).ok()).flatten().unwrap_or(self.subject)
    }

    fn function(&self, name: &str) -> Option<&Value> {
        self.functions.get(name)
    }

    /// The declared class of a function.
    #[must_use]
    pub fn declared_class(&self, name: &str) -> Option<Class> {
        self.function(name)?.get("class")?.as_str().and_then(Class::parse)
    }

    /// Whether the manager calls the function.
    #[must_use]
    pub fn manager_callable(&self, name: &str) -> bool {
        self.function(name).and_then(|f| f.get("manager_callable")).and_then(Value::as_bool).unwrap_or(false)
    }

    /// The recorded silicon record (HW-D) of a function, `none` when absent.
    #[must_use]
    pub fn silicon(&self, name: &str) -> Value {
        let rec = self.function(name).and_then(|f| f.get("silicon_record"));
        match rec.and_then(|r| r.get("ledger_ref")).and_then(Value::as_str) {
            Some(r) => json!({"state": "recorded", "ledger_ref": r}),
            None => json!({"state": "none"}),
        }
    }

    /// Resolve rung `n` for a function: the function's own record, else the build-wide one, else `None`.
    #[must_use]
    pub fn rung(&self, name: &str, n: usize) -> Option<RungRecord> {
        let subject = self.subject(name);
        let (key, variant) = subject.slot(n);
        let raw = self
            .function(name)
            .and_then(|f| f.get("rungs"))
            .and_then(|r| r.get(&key))
            .or_else(|| self.defaults.get(&key))?;
        Some(self.resolve(raw, subject, n, variant))
    }

    fn resolve(&self, raw: &Value, subject: Subject, n: usize, variant: Option<&str>) -> RungRecord {
        let counts = raw.get("counts").cloned();
        let mut extra = Map::new();
        if let Some(c) = counts.filter(|c| c.get("pass").is_some() && c.get("total").is_some()) {
            extra.insert("counts".to_owned(), c);
        }
        match raw.get("state").and_then(Value::as_str) {
            Some("pass") if variant == Some("7S") && !subject::observed_cleanly(extra.get("counts")) => {
                missing(Gone::Input)
            }
            Some("pass") => self.verify(raw, extra),
            Some("fail") => record(Rung::Fail, with_reason(raw, extra)),
            Some("not_run") => record(Rung::NotRun, with_reason(raw, extra)),
            Some("n/a") => match raw.get("reason").and_then(Value::as_str).filter(|r| !r.is_empty()) {
                Some(reason) if subject.accepts_n_a(n, reason) => not_applicable(reason),
                _ => missing(Gone::Input),
            },
            _ => missing(Gone::Input),
        }
    }

    fn verify(&self, raw: &Value, mut extra: Map<String, Value>) -> RungRecord {
        let (Some(path), Some(want)) =
            (raw.get("artifact_path").and_then(Value::as_str), raw.get("artifact").and_then(Value::as_str))
        else {
            return missing(Gone::Input);
        };
        let Ok(bytes) = emu_core::dump::read(self.base.join(path)) else { return missing(Gone::Input) };
        if sha256_hex(&bytes) != want {
            return missing(Gone::Hash);
        }
        extra.insert("artifact".to_owned(), json!(want));
        record(Rung::Pass, extra)
    }
}
