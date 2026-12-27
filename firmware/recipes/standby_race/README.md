# Keep the request to sleep

| | |
|---|---|
| What it changes | 7 bytes replaced and 25 added: a request for standby is no longer cleared by the routine check for a source |
| Why | With no signal, the monitor counts down and asks for standby. Every few seconds it also looks again for the missing source, which cleared the request. If both fell together, the monitor stayed on "No signal" for good: 37 of 2,401 runs with shifted timing |
| How it was checked | Emulator only: with the change all 37 sleep |
| In the installed menu C4 | Yes: Fixes and options > Fix standby |

The countdown sets bit 1 of the word at `0x46bb54`, which is read later in the same pass. The routine at `0x23f694` already kept
the countdown itself while the source is only being looked for (`0x46a460` bit 2). Now it keeps the request under the same test.
With two pictures on screen nothing changes.

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/standby_race/patch.toml
    poetry run python -I firmware/recipes/compare.py firmware/recipes/standby_race/recipe.json

The scenarios here show that nothing else changes. They do not hit the race: that takes
thousands of runs with shifted timing, and that test is not in this repository ([how it was found](../../../docs/how/patch-testing.md#thousands-of-starts)).
