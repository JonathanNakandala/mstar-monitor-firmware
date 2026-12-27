//! The `MStar` scaler overdrive table of the Dell UP2718Q: stored bytes, the SRAMs the loader fills, table edits and a
//! blend model. Nothing here talks to a device.
//!
//! What is read from the code: the stored format ([`table`]) and the register writes that fill the SRAMs ([`sram`]).
//! What is assumed: everything in [`model`] (interpolation, weight scale, threshold). The model says which code the
//! scaler would send to the panel; it says nothing about what the panel then does.

pub mod edit;
pub mod model;
pub mod sram;
pub mod table;
