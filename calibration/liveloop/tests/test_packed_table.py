"""The packed final table: there and back, and what cannot be packed."""

import numpy as np
import pytest
from liveloop.packed_table import pack_channel, unpack_channel


def test_a_table_survives_packing():
    for values in (np.arange(256) * 64, np.rint(np.linspace(0, 1, 256) ** 0.5 * 16000).astype(int)):
        back = unpack_channel(pack_channel(values))
        steep = np.flatnonzero(np.diff(values, prepend=0) > 950)
        error = np.abs(back - values)
        error[steep] = 0
        assert np.all(np.diff(back) >= 0)
        assert np.median(error) <= 1 and error[64:].max() <= 8


def test_falling_values_are_refused():
    values = np.arange(256) * 64
    values[100] = 0
    with pytest.raises(ValueError):
        pack_channel(values)
