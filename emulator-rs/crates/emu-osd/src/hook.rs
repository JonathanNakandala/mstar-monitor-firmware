//! The read-only hooks: the draw primitive, `ShowWindow`, and where the map has them `MoveWindow`, the dirty-rectangle
//! copy and the buffer fills. Each reads the registers of the call and the memory they
//! point at (side-effect-free reads) and lets the firmware run on; nothing is written.

use crate::log::{Draw, Entry, OsdLog};
use crate::map::OsdMap;
use emu_aeon_exec::{CpuMemory, HookAction};
use emu_core::{Addr, EmuResult};
use emu_machine::Machine;

/// The UTF-16 text at `ptr` (up to 128 units), or `None` for a pointer that is not memory.
fn utf16(mem: &mut dyn CpuMemory, ptr: u32) -> Option<String> {
    let mut units = Vec::new();
    for chunk in 0..4u32 {
        let mut buf = [0u8; 64];
        mem.fetch(Addr::new(ptr.wrapping_add(chunk * 64)), &mut buf).ok()?;
        for p in buf.chunks_exact(2) {
            let u = u16::from_le_bytes([p[0], p[1]]);
            if u == 0 {
                return Some(String::from_utf16_lossy(&units));
            }
            units.push(u);
        }
    }
    Some(String::from_utf16_lossy(&units))
}

fn s16(v: u16) -> i32 {
    i32::from(v as i16)
}

/// The last descendant id of window `hwnd` from the page's position table (`WINDOWPOSDATA`: parent u16, last successor u16, x, y,
/// w, h; one table per page, a pointer array at `table`): the windows `hwnd` hides when it is hidden. Side-effect-free reads.
fn last_successor(mem: &mut dyn CpuMemory, table: u32, page: u32, hwnd: u32) -> Option<u32> {
    if page >= 7 || hwnd > 0xffff {
        return None;
    }
    let ptr = mem.load(Addr::new(table + 4 * page), emu_core::Width::Word).ok().filter(|p| *p != 0)?;
    let mut rec = [0u8; 4];
    mem.fetch(Addr::new(ptr.checked_add(12 * hwnd)?), &mut rec).ok()?;
    Some(u32::from(u16::from_le_bytes([rec[2], rec[3]])))
}

/// Most windows one `ShowWindow` logs position records for.
const MAX_RANGE: u32 = 400;

/// The position record of window `hwnd` (parent id, x, y, w, h), same table.
fn pos_record(mem: &mut dyn CpuMemory, table: u32, page: u32, hwnd: u32) -> Option<(u32, [i32; 4])> {
    if page >= 7 || hwnd > 0xffff {
        return None;
    }
    let ptr = mem.load(Addr::new(table + 4 * page), emu_core::Width::Word).ok().filter(|p| *p != 0)?;
    let mut rec = [0u8; 12];
    mem.fetch(Addr::new(ptr.checked_add(12 * hwnd)?), &mut rec).ok()?;
    let h = |i: usize| s16(u16::from_le_bytes([rec[2 * i], rec[2 * i + 1]]));
    Some((u32::from(u16::from_le_bytes([rec[0], rec[1]])), [h(2), h(3), h(4), h(5)]))
}

/// The rectangle of the root window of the page whose position records the word at `current` points at: the size of the
/// page's plane. `None` while there is no page (a null pointer) or the record is not a size.
fn root_rect(mem: &mut dyn CpuMemory, current: u32, canvas: (u32, u32)) -> Option<[i32; 4]> {
    let ptr = mem.load(Addr::new(current), emu_core::Width::Word).ok().filter(|p| *p != 0)?;
    let mut rec = [0u8; 12];
    mem.fetch(Addr::new(ptr), &mut rec).ok()?;
    let h = |i: usize| s16(u16::from_le_bytes([rec[2 * i], rec[2 * i + 1]]));
    let (w, hh) = (h(4), h(5));
    (w > 0 && hh > 0 && w as u32 <= canvas.0 && hh as u32 <= canvas.1).then_some([0, 0, w, hh])
}

/// The `MoveWindow` hook of a map that has one: logs window id, x and y.
fn install_move(m: &mut Machine, map: &OsdMap, tick: u32, log: &OsdLog) -> EmuResult<()> {
    let Some((pc, regs)) = map.move_window else { return Ok(()) };
    if m.has_hook(pc) {
        return Err(emu_core::EmuError::InvalidArgument(format!("a hook is already installed at {pc:#x}")));
    }
    let l = log.clone();
    m.cpu.add_hook(
        pc,
        Box::new(move |c, mem| {
            let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
            l.push(Entry::Move { hwnd: c.r[regs[0]], x: c.r[regs[1]] as i32, y: c.r[regs[2]] as i32, tick: stamp });
            Ok(HookAction::Run)
        }),
    );
    Ok(())
}

/// The hook at the dirty-rectangle copy of a map that has one: logs the rectangle the firmware presents.
fn install_present(m: &mut Machine, map: &OsdMap, tick: u32, log: &OsdLog) {
    let Some((pc, reg)) = map.present else { return };
    let l = log.clone();
    m.cpu.add_hook(
        pc,
        Box::new(move |c, mem| {
            let mut r = [0u8; 8];
            if mem.fetch(Addr::new(c.r[reg]), &mut r).is_ok() {
                let h = |i: usize| s16(u16::from_le_bytes([r[2 * i], r[2 * i + 1]]));
                let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
                l.push(Entry::Present { rect: [h(0), h(1), h(2), h(3)], tick: stamp });
            }
            Ok(HookAction::Run)
        }),
    );
}

/// The buffer id behind a device-context pointer (its first byte).
fn buffer_id(mem: &mut dyn CpuMemory, dc: u32) -> Option<u32> {
    let mut b = [0u8; 1];
    mem.fetch(Addr::new(dc), &mut b).ok().map(|()| u32::from(b[0]))
}

/// The hooks at the two buffer fills of a map that has them: the firmware's erase, which the draw primitive does not see.
fn install_fills(m: &mut Machine, map: &OsdMap, tick: u32, log: &OsdLog) {
    if let Some((pc, regs)) = map.fill {
        let l = log.clone();
        m.cpu.add_hook(
            pc,
            Box::new(move |c, mem| {
                let mut r = [0u8; 8];
                let read = mem.fetch(Addr::new(c.r[regs[2]]), &mut r).is_ok();
                if let Some(buffer) = buffer_id(mem, c.r[regs[0]]).filter(|_| read) {
                    let h = |i: usize| s16(u16::from_le_bytes([r[2 * i], r[2 * i + 1]]));
                    let rect = [h(0), h(1), h(2), h(3)];
                    let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
                    l.push(Entry::Clear { buffer, argb: c.r[regs[1]], rect, tick: stamp });
                }
                Ok(HookAction::Run)
            }),
        );
    }
    if let Some((pc, regs)) = map.fill_all {
        let (l, rect) = (log.clone(), [0, 0, map.canvas.0 as i32, map.canvas.1 as i32]);
        m.cpu.add_hook(
            pc,
            Box::new(move |c, mem| {
                if let Some(buffer) = buffer_id(mem, c.r[regs[0]]) {
                    let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
                    l.push(Entry::Clear { buffer, argb: c.r[regs[1]], rect, tick: stamp });
                }
                Ok(HookAction::Run)
            }),
        );
    }
}

/// The addresses of the map's optional copy and fill hooks.
fn screen_pcs(map: &OsdMap) -> [Option<u32>; 3] {
    [map.present.map(|p| p.0), map.fill.map(|f| f.0), map.fill_all.map(|f| f.0)]
}

/// The `ShowWindow` hook: the call, the position records of the window it shows, and with planes the page's root window.
fn install_show(m: &mut Machine, map: &OsdMap, tick: u32, log: &OsdLog) {
    let (l, regs, pos_table, page_var) = (log.clone(), map.show_regs, map.pos_ptrs, map.page_var);
    let (current, canvas) = (map.pos_current, map.canvas);
    m.cpu.add_hook(
        map.show,
        Box::new(move |c, mem| {
            let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
            let hwnd = c.r[regs[0]];
            let page = page_var.and_then(|a| mem.load(Addr::new(a), emu_core::Width::Word).ok());
            let last = pos_table.zip(page).and_then(|(table, page)| last_successor(mem, table, page, hwnd));
            if let (true, Some((t, p)), Some(end)) = (c.r[regs[1]] != 0, pos_table.zip(page), last) {
                for id in hwnd..=end.min(hwnd + MAX_RANGE) {
                    if let Some((parent, rect)) = pos_record(mem, t, p, id) {
                        l.push(Entry::Geom { hwnd: id, parent, rect });
                    }
                }
            }
            if let Some(rect) = current.filter(|_| hwnd == 0).and_then(|at| root_rect(mem, at, canvas)) {
                l.push(Entry::Geom { hwnd: 0, parent: 0, rect });
            }
            l.push(Entry::Show { hwnd, on: c.r[regs[1]], tick: stamp, last });
            Ok(HookAction::Run)
        }),
    );
}

/// Installs the hooks of `map` on the machine and returns the log they fill.
///
/// # Errors
/// A board with no tick word (the log's time stamps) or a hook already installed at one of the addresses.
pub fn install(m: &mut Machine, map: &OsdMap) -> EmuResult<OsdLog> {
    let tick = m.board().interrupt.tick_word.ok_or_else(|| {
        emu_core::EmuError::InvalidArgument(format!("board {}: no $.interrupt.tick_word", m.board().id))
    })?;
    for pc in [Some(map.draw), Some(map.show)].into_iter().chain(screen_pcs(map)).flatten() {
        if m.has_hook(pc) {
            return Err(emu_core::EmuError::InvalidArgument(format!("a hook is already installed at {pc:#x}")));
        }
    }
    let log = OsdLog::new();
    let (l, regs, n) = (log.clone(), map.draw_regs, map.record_bytes);
    m.cpu.add_hook(
        map.draw,
        Box::new(move |c, mem| {
            let stamp = mem.load(Addr::new(tick), emu_core::Width::Word).unwrap_or(0);
            let mut r = [0u8; 8];
            let rect = if mem.fetch(Addr::new(c.r[regs[3]]), &mut r).is_ok() {
                let h = |i: usize| s16(u16::from_le_bytes([r[2 * i], r[2 * i + 1]]));
                [h(0), h(1), h(2), h(3)]
            } else {
                [0; 4]
            };
            let mut rec = vec![0u8; n];
            if mem.fetch(Addr::new(c.r[regs[1]]), &mut rec).is_err() {
                rec.clear();
            }
            let kind = c.r[regs[0]];
            let text = match (kind, rec.get(4..8)) {
                (6, Some(p)) => utf16(mem, u32::from_le_bytes([p[0], p[1], p[2], p[3]])),
                _ => None,
            };
            l.push(Entry::Draw(Draw { kind, rect, rec, dc: c.r[regs[2]], tick: stamp, text }));
            Ok(HookAction::Run)
        }),
    );
    install_show(m, map, tick, &log);
    install_move(m, map, tick, &log)?;
    install_present(m, map, tick, &log);
    install_fills(m, map, tick, &log);
    Ok(log)
}

/// Removes the hooks.
pub fn remove(m: &mut Machine, map: &OsdMap) {
    m.remove_hook(map.draw);
    m.remove_hook(map.show);
    if let Some((pc, _)) = map.move_window {
        m.remove_hook(pc);
    }
    for pc in screen_pcs(map).into_iter().flatten() {
        m.remove_hook(pc);
    }
}
