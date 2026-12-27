# Start-up settings check

| | |
|---|---|
| What it changes | At start-up, before Dell's own check of the stored settings: byte +1 of all 16 stored picture records is limited to 2, and the stored brightness and contrast bytes to 100 |
| Why | That byte chooses one of 11 tables, and nothing in Dell's code limits it on the way. With a value outside the list the monitor stops while starting, before any menu could repair it. Dell's own check looks at the record of one input only |
| How it was checked | Emulator: with a bad byte in every record, stock stops and the patched image starts (`../fixes/check_behaviour.py clamp`) |
| In the installed menu C4 | No. It has to run before the menu, so it is written to flash on its own, and it is on the test monitor. The [flash tool](../../../docs/tools/flash-tool.md#the-order-and-why) has it as `clamp_record_select` |

More: [stock faults](../../../docs/dell-up2718q/stock-faults.md).

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/startup_check/patch.toml
