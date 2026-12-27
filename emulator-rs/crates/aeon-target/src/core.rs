//! The core layer (`aeon.target.core/1`): instruction-set shape, optional features, ABI variants.

use std::collections::BTreeMap;

use serde_json::Value;

use crate::TargetError;
use crate::json::{self, Obj, fail, object, only_keys};
use crate::known::{Known, Tag};
use crate::spr::{self, SprEntry};

/// An optional instruction set of a core, with its flag spelling when the toolchain has one.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FeatureDef {
    /// What the feature is.
    pub description: String,
    /// Compiler flag spelling, when known.
    pub compiler_flag: Known<String>,
    /// Assembler flag spelling, when known.
    pub assembler_flag: Known<String>,
}

/// An ABI variant: a reviewed data record, selected by a board by id.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Abi {
    /// Variant id, for example `aeon-r2-stock`.
    pub id: String,
    /// Argument registers in order.
    pub args: Vec<String>,
    /// Result register.
    pub result: String,
    /// Link register.
    pub link_register: String,
    /// Stack pointer.
    pub stack_pointer: String,
    /// Registers the allocator never uses.
    pub never_allocated: Vec<String>,
    /// Callee-saved registers.
    pub callee_saved: Vec<String>,
    /// Frame alignment: size is `residue` modulo `modulus`.
    pub frame_alignment: (u64, u64),
    /// Whether `-mno-subb` applies (a per-board fact; unknown when per-build).
    pub mno_subb: Known<bool>,
    /// Small-data addressing in use.
    pub small_data: bool,
    /// Symbol prefix.
    pub symbol_prefix: String,
    /// Red zone size in bytes.
    pub redzone_size: u64,
    /// Checker parameter-set id.
    pub checker: Known<String>,
    /// Evidence tag.
    pub tag: Tag,
    /// Code generator facts, when the variant carries them.
    pub codegen: Option<Codegen>,
}

/// Code generator facts of an ABI variant: how the compiler lays out frames and extends narrow values.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Codegen {
    /// Stack alignment in bytes.
    pub stack_alignment: u64,
    /// Largest function the compiler emits, in bytes (no far-branch relaxation yet).
    pub max_function_bytes: u64,
    /// Who extends narrow arguments: `caller-extends` or `callee-extends`.
    pub narrow_args: String,
    /// Who extends narrow results: `caller-extends` or `callee-extends`.
    pub narrow_results: String,
    /// Evidence tag.
    pub tag: Tag,
}

/// A core: the instruction-set shape a tool selects behaviour from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Core {
    /// Core id, equal to the file name.
    pub id: String,
    /// Instruction-set family: `aeon` or `mcs51`.
    pub kind: String,
    /// Instruction lengths in bytes.
    pub insn_lengths: Known<Vec<u64>>,
    /// Delay slots.
    pub delay_slots: Known<bool>,
    /// Optional feature sets by name.
    pub features: BTreeMap<String, FeatureDef>,
    /// ABI variants by id.
    pub abi_variants: BTreeMap<String, Abi>,
    /// Repository path of the per-form confidence JSON.
    pub confidence_file: Known<String>,
    /// The known SPRs with their access effects; unknown when the file lists none.
    pub sprs: Known<Vec<SprEntry>>,
}

const KEYS: &[&str] = &[
    "schema",
    "id",
    "kind",
    "name",
    "isa_id",
    "byte_order",
    "insn_bit_order",
    "insn_lengths",
    "delay_slots",
    "registers",
    "features",
    "abi_variants",
    "confidence_file",
    "forms_source",
    "notes",
];
const ABI_KEYS: &[&str] = &[
    "description",
    "args",
    "result",
    "result_wide",
    "link_register",
    "stack_pointer",
    "frame_pointer",
    "never_allocated",
    "callee_saved",
    "frame_alignment",
    "mno_subb",
    "small_data",
    "symbol_prefix",
    "redzone_size",
    "store_below_sp",
    "checker",
    "tag",
    "evidence",
    "codegen",
];
const CODEGEN_KEYS: &[&str] =
    &["stack_alignment", "max_function_bytes", "narrow_args", "narrow_results", "tag", "evidence"];

fn extender(obj: &Obj, key: &str, what: &str) -> Result<String, TargetError> {
    let v = json::req_str(obj, key, what)?;
    match v.as_str() {
        "caller-extends" | "callee-extends" => Ok(v),
        _ => fail(format!("{what}: bad `{key}` value `{v}`")),
    }
}

fn codegen(value: &Value, what: &str) -> Result<Codegen, TargetError> {
    let what = format!("{what} codegen");
    let obj = object(value, &what)?;
    only_keys(obj, CODEGEN_KEYS, &what)?;
    let num = |k: &str| json::opt_count(obj, k, &what)?.require(k).copied();
    Ok(Codegen {
        stack_alignment: num("stack_alignment")?,
        max_function_bytes: num("max_function_bytes")?,
        narrow_args: extender(obj, "narrow_args", &what)?,
        narrow_results: extender(obj, "narrow_results", &what)?,
        tag: json::tag(obj, &what)?,
    })
}

fn abi(id: &str, value: &Value) -> Result<Abi, TargetError> {
    let what = format!("abi variant `{id}`");
    let obj = object(value, &what)?;
    only_keys(obj, ABI_KEYS, &what)?;
    let list = |key: &str| json::str_list(obj, key, &what)?.require(key).cloned();
    let fa = obj.get("frame_alignment").map(|v| object(v, &what)).transpose()?;
    let fa = fa.ok_or_else(|| TargetError(format!("{what}: missing frame_alignment")))?;
    only_keys(fa, &["modulus", "residue", "evidence"], &what)?;
    let num = |o: &Obj, k: &str| json::opt_count(o, k, &what)?.require(k).copied();
    Ok(Abi {
        id: id.to_owned(),
        args: list("args")?,
        result: json::req_str(obj, "result", &what)?,
        link_register: json::req_str(obj, "link_register", &what)?,
        stack_pointer: json::req_str(obj, "stack_pointer", &what)?,
        never_allocated: list("never_allocated")?,
        callee_saved: list("callee_saved")?,
        frame_alignment: (num(fa, "modulus")?, num(fa, "residue")?),
        mno_subb: json::opt_bool(obj, "mno_subb", &what)?,
        small_data: json::opt_bool(obj, "small_data", &what)?.require("small_data").copied()?,
        symbol_prefix: json::req_str(obj, "symbol_prefix", &what)?,
        redzone_size: num(obj, "redzone_size")?,
        checker: json::opt_str(obj, "checker", &what)?,
        tag: json::tag(obj, &what)?,
        codegen: obj.get("codegen").map(|v| codegen(v, &what)).transpose()?,
    })
}

/// Parse a core file. `file_id` is the file name without `.json`.
pub(crate) fn parse(value: &Value, file_id: &str) -> Result<Core, TargetError> {
    let what = format!("core `{file_id}`");
    let obj = object(value, &what)?;
    only_keys(obj, KEYS, &what)?;
    if json::req_str(obj, "schema", &what)? != "aeon.target.core/1" {
        return fail(format!("{what}: wrong schema"));
    }
    let id = json::req_id(obj, "id", &what)?;
    if id != file_id {
        return fail(format!("{what}: id `{id}` does not match the file name"));
    }
    let kind = json::req_str(obj, "kind", &what)?;
    if kind != "aeon" && kind != "mcs51" {
        return fail(format!("{what}: unknown kind `{kind}`"));
    }
    let mut features = BTreeMap::new();
    for (name, f) in obj.get("features").map(|v| object(v, &what)).transpose()?.into_iter().flatten() {
        let fo = object(f, &what)?;
        only_keys(fo, &["description", "compiler_flag", "assembler_flag"], &what)?;
        features.insert(
            name.clone(),
            FeatureDef {
                description: json::req_str(fo, "description", &what)?,
                compiler_flag: json::opt_str(fo, "compiler_flag", &what)?,
                assembler_flag: json::opt_str(fo, "assembler_flag", &what)?,
            },
        );
    }
    let mut abi_variants = BTreeMap::new();
    for (name, v) in obj.get("abi_variants").map(|v| object(v, &what)).transpose()?.into_iter().flatten() {
        abi_variants.insert(name.clone(), abi(name, v)?);
    }
    let insn_lengths = match obj.get("insn_lengths") {
        None | Some(Value::Null) => Known::Unknown,
        Some(Value::Array(a)) => Known::Known(
            a.iter()
                .map(|v| v.as_u64().filter(|n| *n > 0))
                .collect::<Option<Vec<_>>>()
                .ok_or_else(|| TargetError(format!("{what}: bad insn_lengths")))?,
        ),
        Some(_) => return fail(format!("{what}: bad insn_lengths")),
    };
    Ok(Core {
        id,
        kind,
        insn_lengths,
        delay_slots: json::opt_bool(obj, "delay_slots", &what)?,
        features,
        abi_variants,
        confidence_file: json::opt_str(obj, "confidence_file", &what)?,
        sprs: spr::parse(obj, &what)?,
    })
}
