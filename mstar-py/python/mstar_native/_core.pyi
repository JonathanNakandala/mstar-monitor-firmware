from collections.abc import Buffer, Callable

__version__: str

def sum16(data: Buffer, init: int = 0) -> int: ...
def crc32_boot(data: Buffer, init: int = 0) -> int: ...
def crc16_partition(data: Buffer, init: int = 0) -> int: ...
def build_info() -> tuple[str, str, str]: ...
def _selftest_panic() -> None: ...

class FormTable:
    """Masked instruction forms interned to dense ids; share one between the listings that are compared."""

    def __init__(self) -> None: ...
    def __len__(self) -> int: ...

def parse_listing(data: bytes, table: FormTable) -> tuple[bytes, bytes, bytes, list[str], bytes, bytes, int]:
    """(addr, ids, mnemonic_ids, mnemonics, ops_start, ops_end, n_forms): u32 arrays as native-endian bytes. ValueError if unsupported."""
def index_ngrams(ids: bytes, n: int = 4, cap: int = 6) -> tuple[bytes, bytes, bytes]:
    """(grams, offsets, positions) as native-endian u32 bytes: bucket b is grams[b*n:(b+1)*n] at positions[offsets[b]:offsets[b+1]]."""

def code_scan(app: bytes, base: int, closed: list[tuple[int, int]]) -> dict[str, object]:
    """areas, starts, calls, refs, pointers, texts as native-endian u32 rows; calls_outside; calls_closed (address, target of calls into a closed span); fit. closed spans are not read."""

def code_interrupts(app: bytes, base: int, closed: list[tuple[int, int]], start_up: bytes, start_up_base: int) -> tuple[list[dict[str, object]], list[str]]:
    """The candidates for the timer interrupt handler, the best first (`address`, `role`, `likely`, `tick_word`, `evidence`), and notes."""

def find_table(data: Buffer) -> int:
    """Offset of the first partition table magic. ValueError(kind, message), kind "bounds" or "format"."""
def find_descriptor(data: Buffer, prefix: int) -> int:
    """Offset of the first 4-aligned (prefix, 0x200000) pair before prefix. ValueError(kind, message)."""
def descriptor_words(data: Buffer, at: int, count: int = 12) -> list[int]:
    """count little-endian u32 words at at. ValueError(kind, message) when they do not fit."""
def partition_entries(data: Buffer, table_at: int) -> list[tuple[int, int, int, int]]:
    """Table entries (id, address, length, flags). ValueError(kind, message) when damaged or empty."""
def locate_image(data: Buffer) -> tuple[int, int, int, list[int], list[tuple[int, int, int, int]]]:
    """(table_at, prefix, descriptor_at, descriptor words[12], entries) with the reference's checks. ValueError(kind, message)."""
def second_slot_word(data: Buffer, at: int) -> int | None:
    """The second-slot word (+0x18) of the descriptor at at, None when outside the image."""

GRIDS: bool

class Dimmer:
    """The FALD dimming chain (fald-core). params: dict with the names of fald_sim.algorithm.Params (curves are an int
    index or 512 bytes = 256 little-endian u16); input_curves/output_curves: 16 slots of 512 bytes or None."""

    def __init__(
        self,
        params: dict[str, object] | None = None,
        input_curves: list[bytes | None] | None = None,
        output_curves: list[bytes | None] | None = None,
        cols: int = 24,
        rows: int = 16,
    ) -> None: ...
    def step(self, avg: Buffer, peak: Buffer) -> tuple[bytes, int]:
        """avg, peak: 384 bytes each (16 x 24 zones). Returns (duty as 384 little-endian u16, status)."""
    def steady(self, avg: Buffer, peak: Buffer) -> tuple[bytes, int]:
        """The result for a still picture (temporal filter converged)."""

def scene_names() -> list[str]:
    """The 27 scene names: still_* (8), scn_* (10), vid_* (9)."""
def scene_info(name: str) -> tuple[int, int]:
    """(frames, lead_in) of a scene."""
def scene_checksums(name: str, indices: list[int]) -> list[tuple[int, int]]:
    """(sum, position-weighted sum) of the pixels of frames indices."""
def run_scene(
    name: str,
    params: dict[str, object] | None = None,
    input_curves: list[bytes | None] | None = None,
    output_curves: list[bytes | None] | None = None,
    cols: int = 24,
    rows: int = 16,
) -> tuple[int, int, bytes, bytes]:
    """(lead_in, frames, duty, status): duty is (lead_in + frames) * zones little-endian u16, status one byte per fed frame."""

class FlashFit:
    """The core of flashfit.py (crate mstar-flashfit); ValueError for a NoFit at construction."""

    def __init__(self, stream: Buffer, old_app: Buffer, new_app: Buffer, base: int, limit: int) -> None: ...
    def fit(self, max_grow: int, say: Callable[[str], object] | None = None) -> tuple[tuple[bytes, list[int], list[int], int, list[tuple[int, int, int, int]]] | None, str]: ...

def gzip133_compress(data: Buffer, level: int = 9) -> bytes:
    """Raw DEFLATE as gzip 1.3.3 writes it (levels 4 to 9, the stock MStar compressor). ValueError for another level."""

class AeonIsa:
    """The shared AEON decoder bound to the caller's form objects, keyed by vendor mnemonic."""

    def __init__(self, forms: dict[str, object]) -> None: ...
    def run(self, data: bytes, at: int, size: int) -> list[tuple[int, object | None, int, int]]:
        """Linear walk: (offset from at, form, length, word or byte); form None if undecodable."""

def aeon_scan_targets(data: bytes, names: list[str]) -> bytes:
    """offset + first number of every instruction named in names, at every offset, inside data: native u32 bytes."""
def aeon_skeleton(data: bytes, start: int, end: int, mask: int) -> tuple[list[int], bytes]:
    """(boundaries, first byte & mask of each) by the top three bits of the first byte."""
def aeon_align(data: bytes, offset: int, base: int) -> int:
    """The instruction boundary at or before offset, walking from the boundary base."""

def shingle_match(
    src: bytes, dst: bytes, funcs: list[tuple[int, int]], mask: int, params: tuple[int, int, int, int, int]
) -> list[tuple[int, int, int, int, int, float, int, tuple[float, int] | None, bool, bool]]:
    """funcs: (offset in src, size); params: (k, MIN_INSTR, MAX_WINDOW, COMMON, CANDIDATES). Per matched function:
    (index, instruction, window, start, end, score, votes, runner-up, src prologue, dst prologue) (crate mstar-match)."""

def shingle_locate(
    data: bytes, fp: bytes, base: int, mask: int, near: int | None, radius: int | None, k: int, top: int
) -> list[tuple[int, float]]:
    """(offset, score) of the windows like the skeleton fp, best first, ties nearest to near then lowest offset."""

def bulk_find_prop_font(app: bytes, min_glyphs: int) -> tuple[int, int, int] | None:
    """(T1 offset, word stream offset, entries) of the menu font, or None."""
def bulk_pixels_rgba(fmt: int, data: bytes) -> bytes:
    """RGBA of bitmap format 1, 2 or 3."""
def bulk_from_rgba(fmt: int, rgba: bytes) -> bytes:
    """Bitmap format 1, 2 or 3 of RGBA."""
def bulk_shared_runs(a: bytes, b: bytes, min_run: int) -> list[tuple[int, int, int]]:
    """(offset in a, offset in b, length) of the shared byte runs."""

def pmscan_windows(code: bytes, w: int, ones_lo: float, ones_hi: float, close_max: float, dmin: int) -> list[int]:
    """Start offsets of the windows that pass pmdiscover's filters."""
def pmscan_xrefs(code: bytes) -> list[tuple[int, int]]:
    """(code offset, target) of every pointer-like immediate load."""
def pmscan_reachable(code: bytes, seeds: list[int], blocked: bytes, limit: int, max_steps: int, lengths: bytes, cond: bytes) -> tuple[bytes, list[int]]:
    """8051 flow decode: (mark, one byte per offset below limit; instruction starts). lengths, cond: 256 bytes."""
def pmscan_mirror(w0: bytes, w1: bytes, masked: bytes, n: int, block: int, equal_min: float) -> tuple[int, int, list[int], list[tuple[int, int]]]:
    """(end of the common prefix, offsets compared, differing offsets, agreeing block runs) of two banks."""
def pmscan_released(masked: bytes, reached: bytes, stub: bytes, agree: bytes, w0: bytes, w1: bytes, n: int) -> bytes:
    """One byte per offset below n: 1 when it may be released. w0 is empty when there is no bank 0."""
def pmscan_runs(mark: bytes, lo: int, hi: int, want: int) -> list[tuple[int, int]]:
    """(start, end) runs of bytes equal to want inside [lo, hi)."""
