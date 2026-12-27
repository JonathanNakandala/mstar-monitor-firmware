//! Opcode tables: one row per vendor form, generated.
//!
//! **Where they come from.** Names, bit patterns and operands of the 508 forms are taken from `vendor_forms.json` of
//! the Binary Ninja plugin <https://github.com/xusheng6/aeon-r2-architecture> (MIT, Copyright (c) 2026 Xusheng Li; the
//! notice is in `THIRD_PARTY_NOTICES.md`). That project read them out of the chip vendor's disassembler, a build of GNU
//! `objdump`. Added here: the scale and sign of each operand, found by comparing with the vendor's listing of one
//! firmware (a guess for forms that do not occur in it), and the reserved bits the vendor's decoder ignores (`.`).
//!
//! 108 of the forms were seen in the 20 firmware programs examined. The other 400 are known only from the vendor's
//! tool: whether a chip executes them is not known.

/// `(name, bit pattern, operand spec)`; the pattern characters are documented in `form.rs`.
pub(crate) type Row = (&'static str, &'static str, &'static str);

mod bg_0;
mod bg_1;
mod bg_2;
mod bn_0;
mod bn_1;
mod bt_0;
mod mv_0;

/// Every table, in the vendor's order within each prefix.
pub(crate) const ALL: &[&[Row]] = &[bt_0::ROWS, bn_0::ROWS, bn_1::ROWS, bg_0::ROWS, bg_1::ROWS, bg_2::ROWS, mv_0::ROWS];
