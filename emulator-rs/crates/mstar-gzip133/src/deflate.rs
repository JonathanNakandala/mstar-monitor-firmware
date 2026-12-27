//! Finding matches. Altered from zlib 1.3.1 `deflate.c` (`deflate_slow`, `longest_match`, `fill_window`) and
//! `deflate.h`, Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler; see `NOTICE`.
//!
//! The one difference in behaviour is in the last 258 bytes of the input. zlib lowers its "long enough" length to the
//! number of bytes left, so the nearest match that reaches the end of the input wins. The stock streams show a search
//! that goes on: it compares up to 258 bytes even where the input has ended, with what earlier input left in the
//! window, and takes the match that is longest that way. Only then is the length cut to the bytes that are left. So
//! the length is the same as zlib's but the distance can differ, and it depends on the exact contents of the window:
//!
//! * where nothing was written yet, it holds zeros;
//! * when it slides, its upper half is copied down and also stays where it is until new input is written over it;
//! * it does not slide any more once all input has been read. Near its end a comparison can then run past it, and finds
//!   zeros there. This last point only matters if the input ends within 258 bytes of the end of the window. No stock
//!   stream shows it: the zeros are what this project's earlier compressor had, whose output this one keeps.

use crate::static_trees::{MAX_MATCH, MIN_MATCH};
use crate::trees::Trees;

const W_SIZE: usize = 0x8000;
const W_MASK: usize = W_SIZE - 1;
const WINDOW_SIZE: usize = 2 * W_SIZE;
const HASH_SIZE: usize = 1 << 15;
const HASH_SHIFT: usize = 5;
/// End of a hash chain. Also a valid position: a match with the string at window index 0 is never found.
const NIL: u16 = 0;
/// Bytes wanted ahead of the current position, except at the end of the input.
const MIN_LOOKAHEAD: usize = MAX_MATCH + MIN_MATCH + 1;
const MAX_DIST: usize = W_SIZE - MIN_LOOKAHEAD;
/// Matches of length 3 are not worth it beyond this distance.
const TOO_FAR: usize = 4096;

/// What a compression level means.
#[derive(Clone, Copy)]
pub(crate) struct Config {
    /// Search a quarter of the chain if the previous match is at least this long.
    good_length: usize,
    /// Do not look for a better match if the previous one is at least this long.
    max_lazy: usize,
    /// Stop searching at a match of this length.
    nice_length: usize,
    max_chain: usize,
}

/// The parameters of `level`, or `None` outside 4 to 9 (zlib's levels without lazy matching are left out).
pub(crate) fn configuration(level: u32) -> Option<Config> {
    let (good_length, max_lazy, nice_length, max_chain) = match level {
        4 => (4, 4, 16, 16),
        5 => (8, 16, 32, 32),
        6 => (8, 16, 128, 128),
        7 => (8, 32, 128, 256),
        8 => (32, 128, 258, 1024),
        9 => (32, 258, 258, 4096),
        _ => return None,
    };
    Some(Config { good_length, max_lazy, nice_length, max_chain })
}

pub(crate) struct DeflateState<'a> {
    config: Config,
    /// Input not yet in the window.
    next_in: &'a [u8],
    /// The window, and behind it zeros for comparisons that run past it.
    window: Vec<u8>,
    /// For each of the last 32 Ki positions, the previous one with the same hash.
    prev: Vec<u16>,
    /// The latest position of every hash.
    head: Vec<u16>,
    /// Where the current block starts; negative once that has left the window.
    block_start: isize,
    strstart: usize,
    match_start: usize,
    /// Number of input bytes in the window from `strstart` on.
    lookahead: usize,
    trees: Trees,
}

impl<'a> DeflateState<'a> {
    pub(crate) fn new(data: &'a [u8], config: Config) -> Self {
        Self {
            config,
            next_in: data,
            window: vec![0; WINDOW_SIZE + MAX_MATCH],
            prev: vec![NIL; W_SIZE],
            head: vec![NIL; HASH_SIZE],
            block_start: 0,
            strstart: 0,
            match_start: 0,
            lookahead: 0,
            trees: Trees::new(),
        }
    }

    /// Compress everything. A match is only used if the next position has no longer one.
    pub(crate) fn deflate_slow(mut self) -> Vec<u8> {
        let mut match_available = false;
        let mut match_length = MIN_MATCH - 1;
        loop {
            if self.lookahead < MIN_LOOKAHEAD {
                self.fill_window();
                if self.lookahead == 0 {
                    break;
                }
            }
            let hash_head = if self.lookahead >= MIN_MATCH { self.insert_string(self.strstart) } else { NIL };

            let prev_length = match_length;
            let prev_match = self.match_start;
            match_length = MIN_MATCH - 1;
            if hash_head != NIL
                && prev_length < self.config.max_lazy
                && self.strstart - usize::from(hash_head) <= MAX_DIST
            {
                match_length = self.longest_match(usize::from(hash_head), prev_length);
                if match_length == MIN_MATCH && self.strstart.wrapping_sub(self.match_start) > TOO_FAR {
                    match_length = MIN_MATCH - 1;
                }
            }

            if prev_length >= MIN_MATCH && match_length <= prev_length {
                // The previous match was the better one. It started one byte back.
                let dist = (self.strstart - 1).wrapping_sub(prev_match); // the window may have moved since
                let bflush = self.trees.tally_dist(dist, prev_length - MIN_MATCH, self.block_len());
                let max_insert = self.strstart + self.lookahead - MIN_MATCH;
                for str in self.strstart + 1..=max_insert.min(self.strstart + prev_length - 2) {
                    self.insert_string(str);
                }
                self.lookahead -= prev_length - 1;
                self.strstart += prev_length - 1;
                match_available = false;
                match_length = MIN_MATCH - 1;
                if bflush {
                    self.flush_block(false);
                }
            } else {
                // No match one byte back, or a shorter one: that byte goes out as it is.
                if match_available && self.tally_previous_byte() {
                    self.flush_block(false);
                }
                match_available = true;
                self.strstart += 1;
                self.lookahead -= 1;
            }
        }
        if match_available {
            self.tally_previous_byte();
        }
        self.flush_block(true);
        self.trees.into_pending()
    }

    fn tally_previous_byte(&mut self) -> bool {
        self.trees.tally_lit(self.window[self.strstart - 1], self.block_len())
    }

    /// Length of the input from the start of the block to `strstart`.
    fn block_len(&self) -> usize {
        self.strstart.wrapping_add_signed(-self.block_start)
    }

    fn flush_block(&mut self, last: bool) {
        let start = usize::try_from(self.block_start).ok();
        let buf = start.map(|start| &self.window[start..self.strstart]);
        self.trees.flush_block(buf, self.block_len(), last);
        self.block_start = self.strstart as isize;
    }

    /// Enter the three bytes at `str` in the dictionary; returns the previous position with the same hash.
    #[inline]
    fn insert_string(&mut self, str: usize) -> u16 {
        let byte = |i: usize| usize::from(self.window[str + i]);
        let ins_h = ((byte(0) << (2 * HASH_SHIFT)) ^ (byte(1) << HASH_SHIFT) ^ byte(2)) & (HASH_SIZE - 1);
        let hash_head = std::mem::replace(&mut self.head[ins_h], str as u16);
        self.prev[str & W_MASK] = hash_head;
        hash_head
    }

    /// Read input until there is enough ahead or no more; make room first if the window is nearly full.
    fn fill_window(&mut self) {
        while !self.next_in.is_empty() {
            if self.strstart >= W_SIZE + MAX_DIST {
                self.window.copy_within(W_SIZE..WINDOW_SIZE, 0);
                self.match_start = self.match_start.wrapping_sub(W_SIZE);
                self.strstart -= W_SIZE;
                self.block_start -= W_SIZE as isize;
                self.slide_hash();
            }
            let end = self.strstart + self.lookahead;
            let (read, rest) = self.next_in.split_at(self.next_in.len().min(WINDOW_SIZE - end));
            self.window[end..end + read.len()].copy_from_slice(read);
            self.next_in = rest;
            self.lookahead += read.len();
            if self.lookahead >= MIN_LOOKAHEAD {
                return;
            }
        }
    }

    /// Positions move down with the window; those that leave it end their chain.
    fn slide_hash(&mut self) {
        for pos in self.head.iter_mut().chain(self.prev.iter_mut()) {
            *pos = pos.saturating_sub(W_SIZE as u16);
        }
    }

    /// The longest match for the string at `strstart` among those on the chain from `cur_match`, if it is longer than
    /// `prev_length`: sets `match_start` and returns the length. Else returns `prev_length`.
    fn longest_match(&mut self, mut cur_match: usize, prev_length: usize) -> usize {
        let window = &self.window[..];
        let scan = &window[self.strstart..self.strstart + MAX_MATCH];
        let limit = self.strstart.saturating_sub(MAX_DIST);
        let mut best_len = prev_length;
        let mut chain_length = self.config.max_chain;
        if prev_length >= self.config.good_length {
            chain_length >>= 2;
        }
        let scan_start = pair(scan, 0);
        let mut scan_end = pair(scan, best_len - 1);
        loop {
            // The bytes that would make it longer come first, they differ most often.
            let candidate = &window[cur_match..cur_match + MAX_MATCH];
            if pair(candidate, best_len - 1) == scan_end && pair(candidate, 0) == scan_start {
                let len = common_length(scan, candidate);
                if len > best_len {
                    self.match_start = cur_match;
                    best_len = len;
                    if len >= self.config.nice_length {
                        break;
                    }
                    scan_end = pair(scan, best_len - 1);
                }
            }
            cur_match = usize::from(self.prev[cur_match & W_MASK]);
            chain_length -= 1;
            if cur_match <= limit || chain_length == 0 {
                break;
            }
        }
        best_len.min(self.lookahead)
    }
}

#[inline]
fn pair(bytes: &[u8], at: usize) -> [u8; 2] {
    [bytes[at], bytes[at + 1]]
}

/// How many bytes at the start of `a` and `b` are the same.
#[inline]
fn common_length(a: &[u8], b: &[u8]) -> usize {
    let (a_words, a_rest) = a.as_chunks::<8>();
    let (b_words, b_rest) = b.as_chunks::<8>();
    for (i, (x, y)) in a_words.iter().zip(b_words).enumerate() {
        let differ = u64::from_le_bytes(*x) ^ u64::from_le_bytes(*y);
        if differ != 0 {
            return i * 8 + (differ.trailing_zeros() / 8) as usize;
        }
    }
    a_words.len() * 8 + a_rest.iter().zip(b_rest).take_while(|(x, y)| x == y).count()
}
