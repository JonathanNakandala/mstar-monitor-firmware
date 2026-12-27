//! The made-up firmware of `interrupts.rs`, encoded instruction by instruction.

pub(crate) const BASE: u32 = 0x0020_3800;
pub(crate) const START_UP: u32 = 0x0020_0000;
/// The handler table and the clock word, in memory behind the program.
pub(crate) const TABLE: u32 = 0x0030_0000;
pub(crate) const CLOCK: u32 = 0x0031_0000;
pub(crate) const DISPATCHER: usize = 0x100;
pub(crate) const TIMER: usize = 0x200;
pub(crate) const OTHER: usize = 0x240;
pub(crate) const SAVER: usize = 0x300;
pub(crate) const SECOND: usize = 0x400;
pub(crate) const SLOT: u32 = 0x0032_0000;

#[derive(Default)]
pub(crate) struct Asm(pub Vec<u8>);

impl Asm {
    pub(crate) fn at(&mut self, at: usize) {
        assert!(self.0.len() <= at, "{at:#x} is taken");
        self.0.resize(at, 0);
    }
    pub(crate) fn short(&mut self, w: u32) {
        self.0.extend((w as u16).to_be_bytes());
    }
    pub(crate) fn medium(&mut self, w: u32) {
        self.0.extend(&w.to_be_bytes()[1..]);
    }
    pub(crate) fn long(&mut self, w: u32) {
        self.0.extend(w.to_be_bytes());
    }
    pub(crate) fn frame(&mut self, bytes: i32) {
        self.short(0x9c00 | 1 << 5 | (bytes as u32 & 0x1f));
    }
    pub(crate) fn ret(&mut self) {
        self.short(0x8529);
    }
    pub(crate) fn leave(&mut self) {
        self.frame(8);
        self.ret();
    }
    pub(crate) fn movi(&mut self, rd: u32, v: u32) {
        self.short(0x9800 | rd << 5 | v);
    }
    /// `bg.movhi rD,hi` and `bg.ori rD,rD,lo`.
    pub(crate) fn constant(&mut self, rd: u32, v: u32) {
        self.long(0xc000_0001 | rd << 21 | (v >> 16) << 5);
        self.long(0xc800_0000 | rd << 21 | rd << 16 | v & 0xffff);
    }
    pub(crate) fn lwz(&mut self, rd: u32, ra: u32, off: u32) {
        self.long(0xec00_0002 | rd << 21 | ra << 16 | off);
    }
    pub(crate) fn sw(&mut self, ra: u32, off: u32, rb: u32) {
        self.long(0xec00_0000 | rb << 21 | ra << 16 | off);
    }
    /// `bn.sw off(r1),rN`, as an exception entry saves a register.
    pub(crate) fn save(&mut self, r: u32) {
        self.medium(0x0c_0000 | r << 13 | 1 << 8 | (4 * r));
    }
    pub(crate) fn jump(&mut self, here: u32, to: u32, link: bool) {
        let off = to.wrapping_sub(here + self.0.len() as u32) & 0x01ff_ffff;
        self.long(0xe400_0000 | off << 1 | u32::from(!link));
    }
    pub(crate) fn call(&mut self, to: usize) {
        self.jump(BASE, BASE + to as u32, true);
    }
}

/// What differs between the made-up firmwares.
#[derive(Clone, Copy, Default)]
#[allow(clippy::struct_excessive_bools)] // one switch for each made-up firmware
pub(crate) struct Variant {
    /// A second function counts the clock word too.
    pub(crate) counted_elsewhere: bool,
    /// Nothing reads the clock word.
    pub(crate) never_read: bool,
    /// The timer function counts only after a branch: not on every call.
    pub(crate) conditional: bool,
    /// Two functions are attached to source 0.
    pub(crate) two_timers: bool,
    /// The function is attached to source 1, not 0.
    pub(crate) other_source: bool,
    /// The dispatcher does not set the timer up again.
    pub(crate) no_rearm: bool,
    /// The program sets the clock word to zero once.
    pub(crate) cleared: bool,
    /// The dispatcher's address is put in a word of memory, through which the exception entry calls it.
    pub(crate) installed: bool,
    /// A second function of the dispatcher's shape.
    pub(crate) two_dispatchers: bool,
    /// The routine calls through the table, but never asks which source is pending.
    pub(crate) no_status: bool,
}

/// Reads the pending source, calls its entry of the table and sets the timer up again.
fn dispatcher(a: &mut Asm, v: Variant) {
    a.frame(-8);
    a.long(0xc800_0000 | 7 << 21 | 0x4802); // bg.ori r7,r0,0x4802
    if !v.no_status {
        a.long(0xc000_000f | 7 << 21 | 7 << 16); // bg.mfspr r7,r7,0
    }
    a.medium(0x5c_0008 | 10 << 13 | 7 << 8); // bn.ff1 r10,r7
    a.medium(0x4c_0000 | 7 << 13 | 10 << 8 | 3 << 3);
    a.constant(6, TABLE);
    a.short(0x8c00 | 7 << 5 | 6);
    a.lwz(6, 7, 0);
    a.short(0x8408 | 6 << 5); // bt.jalr r6
    if !v.no_rearm {
        a.long(0xc800_0000 | 5 << 21 | 0x5000);
        a.long(0xc000_000d | 7 << 21 | 5 << 16); // bg.mtspr r5,r7,0
    }
    a.leave();
}

/// The timer function, and a second one that counts the same word.
fn timers(a: &mut Asm, v: Variant) {
    for (at, conditional) in [(TIMER, v.conditional), (OTHER, false)] {
        a.at(at);
        a.frame(-8);
        if at == TIMER || v.counted_elsewhere || v.two_timers {
            if conditional {
                a.medium(0x20_0000 | 3 << 13 | 8 << 2); // bn.beqi r3,0,+8
            }
            a.constant(16, CLOCK);
            a.lwz(7, 16, 0);
            a.short(0x9c00 | 7 << 5 | 1); // bt.addi r7,1
            a.sw(16, 0, 7);
        }
        a.leave();
    }
}

pub(crate) fn program(v: Variant) -> Vec<u8> {
    let mut a = Asm::default();
    // 0x00: attaches the timer function through a function that hands its arguments on.
    a.frame(-8);
    a.movi(3, u32::from(v.other_source));
    a.constant(4, BASE + TIMER as u32);
    a.call(0x80);
    if v.two_timers {
        a.movi(3, 0);
        a.constant(4, BASE + OTHER as u32);
        a.call(0x80);
    }
    if v.cleared {
        a.constant(7, CLOCK);
        a.sw(7, 0, 0);
    }
    if v.installed {
        a.constant(6, SLOT);
        a.constant(5, BASE + DISPATCHER as u32);
        a.sw(6, 0, 5);
    }
    if v.two_dispatchers {
        a.call(SECOND);
    }
    a.leave();
    // 0x60: stores its second argument in the entry that its first one names.
    a.at(0x60);
    a.constant(6, TABLE);
    a.medium(0x4c_0000 | 7 << 13 | 3 << 8 | 3 << 3); // bn.slli r7,r3,3
    a.short(0x8c00 | 7 << 5 | 6); // bt.add r7,r6
    a.sw(7, 0, 4);
    a.ret();
    a.at(0x80);
    a.frame(-8);
    a.call(0x60);
    a.movi(3, 1);
    a.leave();
    a.at(DISPATCHER);
    dispatcher(&mut a, v);
    timers(&mut a, v);
    others(&mut a, v);
    a.0
}

/// A reader of the clock, the function that saves many registers, and the second dispatcher.
fn others(a: &mut Asm, v: Variant) {
    // A reader of the clock, and a function that saves many registers and is no handler.
    a.at(0x280);
    a.frame(-8);
    if !v.never_read {
        a.constant(7, CLOCK);
        a.lwz(3, 7, 0);
    }
    a.leave();
    a.at(0x2c0);
    a.frame(-8);
    a.call(OTHER);
    a.call(0x280);
    a.call(SAVER);
    a.leave();
    a.at(SAVER);
    a.frame(-8);
    for r in 2..32 {
        a.save(r);
    }
    a.leave();
    if v.two_dispatchers {
        a.at(SECOND);
        dispatcher(a, v);
    }
}

/// Start-up code with exception entries 5 and 8, each saving registers and jumping to `to`.
pub(crate) fn entries(to: usize) -> Vec<u8> {
    let mut a = Asm::default();
    for vector in [5, 8] {
        a.at(vector * 0x100);
        for r in 2..32 {
            a.save(r);
        }
        a.jump(START_UP, BASE + to as u32, false);
    }
    a.at(0x1000);
    a.0
}
