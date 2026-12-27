//! The in-window menu: a bar along the top of the frame and drop-down lists drawn with the built-in font, over the
//! [`MenuTree`]. It is the fallback where there is no native bar (and the whole menu on other systems). The same geometry
//! ([`boxes`]) draws and hit-tests, so a click lands on what is shown. Keys: M opens and closes; Left and Right change menu or
//! open and close a sub-list; Up and Down choose; Enter runs; Escape goes back.

use crate::frame::Frame;
use crate::glyph;
use crate::input::Key;
use crate::menu::{Item, MenuTree};

const SCALE: i32 = 2;
const BAR_H: i32 = 20;
const ITEM_H: i32 = 20;
const SEP_H: i32 = 8;
const PAD: i32 = 10;
const MARK: i32 = 16;
const BAR_BG: u32 = 0x20_23_2a;
const LIST_BG: u32 = 0x2b_2f_38;
const HOVER: u32 = 0x5b_9b_d5;
const TEXT: u32 = 0xee_ee_ee;
const DIM: u32 = 0x80_80_88;

/// The drawn menu's state: whether the bar is always shown, whether a list is open, and the selected path (menu, item, sub-item).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct MenuUi {
    /// The bar is drawn even when no list is open (and a click on a title opens it).
    pub bar: bool,
    /// A list is open: keys and clicks go to the menu.
    pub open: bool,
    /// Selected menu, item and sub-item (as deep as the user got).
    pub cursor: Vec<usize>,
}

/// What a key or click on the menu asks for.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Nav {
    /// Only the menu's own state changed.
    Stay,
    /// This item id was chosen (the menu closed).
    Run(String),
}

type Rect = [i32; 4];

fn inside(r: Rect, x: i32, y: i32) -> bool {
    x >= r[0] && x < r[0] + r[2] && y >= r[1] && y < r[1] + r[3]
}

fn row_w(i: &Item) -> i32 {
    let key = i.shortcut.map_or(0, |k| glyph::width(k, SCALE) + 2 * PAD);
    glyph::width(&i.label, SCALE) + key + 2 * PAD + MARK
}

/// One list of items at `(x, y)`: the box of each selectable item, its path (`base` plus its index), and the list's width.
fn column(items: &[Item], base: &[usize], x: i32, y: i32, out: &mut Vec<(Vec<usize>, Rect)>) -> (i32, i32) {
    let w = items.iter().map(row_w).max().unwrap_or(0);
    let mut at = y;
    for (j, i) in items.iter().enumerate() {
        let h = if i.separator { SEP_H } else { ITEM_H };
        if !i.separator {
            out.push(([base, &[j]].concat(), [x, at, w, h]));
        }
        at += h;
    }
    (w, at - y)
}

/// Every box on screen, back to front: the titles, the open list, the open sub-list. Each with its path.
#[must_use]
pub fn boxes(tree: &MenuTree, ui: &MenuUi) -> Vec<(Vec<usize>, Rect)> {
    let mut out = Vec::new();
    let mut x = 0;
    let mut starts = Vec::new();
    for (i, m) in tree.menus.iter().enumerate() {
        let w = glyph::width(m.title, SCALE) + 2 * PAD;
        out.push((vec![i], [x, 0, w, BAR_H]));
        starts.push(x);
        x += w;
    }
    let Some(&m) = ui.cursor.first().filter(|_| ui.open) else { return out };
    let Some(menu) = tree.menus.get(m) else { return out };
    let (w, _) = column(&menu.items, &[m], starts[m], BAR_H, &mut out);
    if let Some(sub) = ui.cursor.get(1).and_then(|j| menu.items.get(*j)).filter(|i| !i.children.is_empty()) {
        let y = out.iter().find(|(p, _)| *p == ui.cursor[..2]).map_or(BAR_H, |(_, r)| r[1]);
        column(&sub.children, &ui.cursor[..2], starts[m] + w, y, &mut out);
    }
    out
}

fn item_at<'t>(tree: &'t MenuTree, path: &[usize]) -> Option<&'t Item> {
    let (m, rest) = path.split_first()?;
    let mut it = tree.menus.get(*m)?.items.get(*rest.first()?)?;
    for j in rest.iter().skip(1) {
        it = it.children.get(*j)?;
    }
    Some(it)
}

fn list_len(tree: &MenuTree, cursor: &[usize]) -> usize {
    match cursor.len() {
        0 | 1 => tree.menus.len(),
        2 => tree.menus.get(cursor[0]).map_or(0, |m| m.items.len()),
        _ => item_at(tree, &cursor[..2]).map_or(0, |i| i.children.len()),
    }
}

/// The first or next selectable index from `from` going `dir` (-1 or 1), or `from` if there is none.
fn seek(tree: &MenuTree, cursor: &[usize], from: usize, dir: i64) -> usize {
    let mut p = cursor.to_vec();
    let mut at = from as i64;
    loop {
        at += dir;
        if at < 0 || at >= list_len(tree, cursor) as i64 {
            return from;
        }
        p.pop();
        p.push(at as usize);
        if p.len() == 1 || item_at(tree, &p).is_some_and(|i| !i.separator) {
            return at as usize;
        }
    }
}

impl MenuUi {
    /// Opens the list of the first menu, or closes the menu.
    pub fn toggle(&mut self) {
        self.open = !self.open;
        self.cursor = if self.open { vec![0] } else { Vec::new() };
    }

    fn close(&mut self) {
        self.open = false;
        self.cursor.clear();
    }

    fn enter_list(&mut self, tree: &MenuTree) {
        let first = {
            let mut p = self.cursor.clone();
            p.push(0);
            if item_at(tree, &p).is_some_and(|i| i.separator) { seek(tree, &p, 0, 1) } else { 0 }
        };
        self.cursor.push(first);
    }

    fn choose(&mut self, tree: &MenuTree) -> Nav {
        match item_at(tree, &self.cursor) {
            None => self.enter_list(tree),
            Some(i) if !i.children.is_empty() => self.enter_list(tree),
            Some(i) if i.enabled && !i.id.is_empty() => {
                let id = i.id.clone();
                self.close();
                return Nav::Run(id);
            }
            Some(_) => {}
        }
        Nav::Stay
    }

    /// A key while the menu is open (every key is taken, so none reaches the monitor's buttons).
    pub fn key(&mut self, tree: &MenuTree, k: Key) -> Nav {
        let last = self.cursor.len().saturating_sub(1);
        match k {
            Key::Char('m') => self.close(),
            Key::Escape => {
                self.cursor.pop();
                self.open &= !self.cursor.is_empty();
            }
            Key::Down | Key::Up if self.cursor.len() == 1 && k == Key::Down => self.enter_list(tree),
            Key::Down | Key::Up if self.cursor.len() > 1 => {
                let at = self.cursor[last];
                self.cursor[last] = seek(tree, &self.cursor, at, if k == Key::Down { 1 } else { -1 });
            }
            Key::Enter | Key::Space => return self.choose(tree),
            Key::Right
                if self.cursor.len() == 2 && item_at(tree, &self.cursor).is_some_and(|i| !i.children.is_empty()) =>
            {
                self.enter_list(tree);
            }
            Key::Left if self.cursor.len() == 3 => {
                self.cursor.pop();
            }
            Key::Left | Key::Right => {
                let next = seek(tree, &self.cursor[..1], self.cursor[0], if k == Key::Left { -1 } else { 1 });
                let deep = self.cursor.len() > 1;
                self.cursor = vec![next];
                if deep {
                    self.enter_list(tree);
                }
            }
            _ => {}
        }
        Nav::Stay
    }

    /// The pointer moved: the box under it is selected while a list is open.
    pub fn hover(&mut self, tree: &MenuTree, x: i32, y: i32) {
        if self.open
            && let Some((p, _)) = boxes(tree, self).into_iter().rev().find(|(_, r)| inside(*r, x, y))
        {
            self.cursor = p;
        }
    }

    /// A click. `None`: not the menu's (the menu is closed and the click is not on a shown bar), pass it on.
    pub fn click(&mut self, tree: &MenuTree, x: i32, y: i32) -> Option<Nav> {
        if !(self.open || self.bar && y < BAR_H) {
            return None;
        }
        let hit = boxes(tree, self).into_iter().rev().find(|(_, r)| inside(*r, x, y)).map(|(p, _)| p);
        let Some(p) = hit else {
            self.close();
            return Some(Nav::Stay);
        };
        self.open = true;
        if p.len() == 1 && self.cursor == p {
            self.close();
            return Some(Nav::Stay);
        }
        self.cursor = p;
        Some(if self.cursor.len() > 1 { self.choose(tree) } else { Nav::Stay })
    }

    /// Draws the bar (if shown or open) and the open lists over `f`.
    pub fn draw(&self, tree: &MenuTree, f: &mut Frame) {
        if !self.bar && !self.open {
            return;
        }
        f.fill(0, 0, f.w as i32, BAR_H, BAR_BG);
        for (p, r) in boxes(tree, self) {
            let lit = self.open && self.cursor.starts_with(&p);
            let ty = r[1] + (r[3] - glyph::height(SCALE)) / 2;
            if p.len() == 1 {
                let title = tree.menus.get(p[0]).map_or("", |m| m.title);
                if lit {
                    f.fill(r[0], r[1], r[2], r[3], HOVER);
                }
                glyph::draw(f, r[0] + PAD, ty, SCALE, TEXT, title);
                continue;
            }
            let Some(i) = item_at(tree, &p) else { continue };
            f.fill(r[0], r[1], r[2], r[3], if lit { HOVER } else { LIST_BG });
            let c = if i.enabled || !i.children.is_empty() { TEXT } else { DIM };
            glyph::draw(f, r[0] + PAD + MARK, ty, SCALE, c, &i.label);
            if i.checked == Some(true) {
                f.fill(r[0] + PAD, ty + 2, 6, 6, c);
            }
            if let Some(k) = i.shortcut {
                glyph::draw(f, r[0] + r[2] - PAD - glyph::width(k, SCALE), ty, SCALE, c, k);
            } else if !i.children.is_empty() {
                glyph::draw(f, r[0] + r[2] - PAD - 6, ty, SCALE, c, "+");
            }
        }
    }
}
