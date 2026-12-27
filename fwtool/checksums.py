"""The checksums in the image, and forcing a CRC back with four free bytes.

The CRC functions are those of `mstarfw.core.checksums` (one implementation, one switch: `MSTAR_IMAGE_CORE`,
`MSTAR_IMAGE_CORE_<NAME>`, `active_cores()`, `reselect()`; see that module). `Unsolvable` and `solve_affine` live here.
"""

from collections.abc import Callable

from mstarfw.core.checksums import active_cores, crc16_partition, crc32_boot, reselect, sum16

__all__ = ["Unsolvable", "active_cores", "crc16_partition", "crc32_boot", "reselect", "solve_affine", "sum16"]


class Unsolvable(Exception):
    pass


def solve_affine(function: Callable[[int], int], target: int) -> int:
    """x (32 bits) with function(x) == target, for a function affine over GF(2), as any CRC of
    data containing x is (also a CRC of data that contains another CRC of x)."""
    base = function(0)
    pivots: dict[int, tuple[int, int]] = {}  # leading bit -> (output, input)

    def reduce(output: int, value: int) -> tuple[int, int]:
        while output and output.bit_length() in pivots:
            pivot_output, pivot_value = pivots[output.bit_length()]
            output ^= pivot_output
            value ^= pivot_value
        return output, value

    for bit in range(32):
        output, value = reduce(function(1 << bit) ^ base, 1 << bit)
        if output:
            pivots[output.bit_length()] = (output, value)
    remainder, solution = reduce(target ^ base, 0)
    if remainder:
        raise Unsolvable("these four bytes cannot produce the wanted CRC")
    return solution
