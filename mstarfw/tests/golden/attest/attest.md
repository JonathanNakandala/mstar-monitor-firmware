# synthetic-stock: attestation of 4de9f8e98e312cad (0x54a25 bytes), verifiers pass

Subject: `synthetic-stock`

## Findings

- **OK** `attest-hash`: attest_sha256 49c3130b44d5a6b9752336f6d39c9ab643a0072d6c6dd54752946bf82f3b36b1 [C]
- **INFO** `attest-signature`: signature sealed:2f8ab27c in trailer-text (signed range 0x0..0x54905): unchanged; carried, never recomputed [C]
- **OK** `attest-v01-structure`: 7 partitions packed, descriptor words consistent [C]
- **OK** `attest-v02-fields`: all 20 fields agree [C]
- **OK** `attest-v03-crc-cross`: 2 CRC-32 and 5 CRC-16 inputs agree across formulations [C]
- **OK** `attest-v04-refuse-ranges`: all 3 refuse ranges equal stock [C]
- **OK** `attest-v05-trust-classes`: image equals stock [C]
- **OK** `attest-v06-signature`: no signature tail of a known shape; CRC-32 and sum tags only. Nothing to carry or recompute [C]
- **OK** `attest-v08-manifest`: manifest and report agree with the image [C]
- **OK** `attest-v09-sealed`: 4 sealed region fingerprint(s) match [C]
- **INFO** `attest-v10-boot-judge`: no judge supplied: the loader emulation lives in fwtool and mstarfw does not import it; pass judge=... (see tests) or run the Rust emu separately [C]
- **WARN** `attest-incomplete`: verifiers skipped: V10-boot-judge (no judge supplied: the loader emulation lives in fwtool and mstarfw does not import it; pass judge=... (see tests) or run the Rust emu separately) [C]

## Inputs

```
manifest sha256 4a9cf35e80aa690d78832dd220e85895cef95f92036f49e1ed4b89de2fbc7953
base 4de9f8e98e312cad4871a6eade96433591d4f9284f033310f0ce4874096b75bd
family dell-up2718q, flash 0x54a25
field_table: TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT
layout_policy: TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT
trust_map: TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT
```

## Sealed inputs (by hash)

| id | start | length | hash |
|---|---|---|---|
| boot | 0x0 | 0x30080 | sha256:40301aa9a8eea14c265625b4f5b67032e7867d81e73f4e6acc1af2baddf1208f |
| partition-0109 | 0x3404d | 0x20008 | sha256:2fa9582f6544881491f830152a9c66436fc1429252972876af1927ad10f14cb6 |
| partition-0817 | 0x548b5 | 0x44 | sha256:1b790f074ff610be7afc4c508831411957fa174a38259c4b741d59f3999042a3 |
| trailer-text | 0x54905 | 0x100 | sha256:2f8ab27c794db6afcc4f795f819f1d1c0d90fe357d0584cb0c38710838013aa5 |

## Payload inputs

| id | start | length | source | source sha256 | placed sha256 |
|---|---|---|---|---|---|
| prefix-app | 0x30080 | 0x3fcd | base | fb80e03532d14aa8 | fb80e03532d14aa8 |
| partition-0110 | 0x54055 | 0x28 | base | e4a389d7c33fd6e8 | e4a389d7c33fd6e8 |
| partition-0111 | 0x5407d | 0x678 | base | 91e5e2a5c6b86409 | 91e5e2a5c6b86409 |
| partition-0810 | 0x546f5 | 0x140 | base | b186ae3843f89623 | b186ae3843f89623 |
| partition-0820 | 0x54835 | 0x80 | base | a7934e86b340b096 | a7934e86b340b096 |

## Computed fields

| field | offset | width | algorithm | value | recomputed |
|---|---|---|---|---|---|
| load-end | 0x10008 | 4 | u32-expr | 00203fc9 |  |
| image-end | 0x1000c | 4 | u32-expr | 00034049 |  |
| boot-crc32 | 0x10014 | 4 | crc32-0x04C11DB7-seed0 | 608d53da |  |
| trailer-position | 0x10020 | 4 | u32-expr | 00054901 |  |
| length-word | 0x311ca | 4 | u32-expr | 00003fc9 |  |
| pointer-word | 0x311ce | 4 | u32-expr | 00003800 |  |
| table-address:0109 | 0x32090 | 4 | u32-expr | 0003404d |  |
| table-address:0110 | 0x3209b | 4 | u32-expr | 00054055 |  |
| table-address:0111 | 0x320a6 | 4 | u32-expr | 0005407d |  |
| table-address:0810 | 0x320b1 | 4 | u32-expr | 000546f5 |  |
| table-address:0820 | 0x320bc | 4 | u32-expr | 00054835 |  |
| table-address:0817 | 0x320c7 | 4 | u32-expr | 000548b5 |  |
| table-address:d000 | 0x320d2 | 4 | u32-expr | 000548f9 |  |
| app-inflated-size | 0x34043 | 4 | u32-expr | 00001770 |  |
| partition-crc16:0110 | 0x5407b | 2 | crc16-0x8005 | 4fb9 |  |
| partition-crc16:0111 | 0x546f3 | 2 | crc16-0x8005 | e006 |  |
| partition-crc16:0810 | 0x54833 | 2 | crc16-0x8005 | 1b8a |  |
| partition-crc16:0820 | 0x548b3 | 2 | crc16-0x8005 | cc96 |  |
| d000-crc16:d000 | 0x548ff | 2 | crc16-0x8005 | bbb7 |  |
| trailer-crc32 | 0x54901 | 4 | crc32-0x04C11DB7-seed0 | 228ff2c8 | yes |

## Output regions

| id | kind | start | length | sha256 |
|---|---|---|---|---|
| boot | sealed | 0x0 | 0x30080 | 40301aa9a8eea14c |
| prefix-app | payload | 0x30080 | 0x3fcd | fb80e03532d14aa8 |
| partition-0109 | sealed | 0x3404d | 0x20008 | 2fa9582f65448814 |
| partition-0110 | payload | 0x54055 | 0x28 | e4a389d7c33fd6e8 |
| partition-0111 | payload | 0x5407d | 0x678 | 91e5e2a5c6b86409 |
| partition-0810 | payload | 0x546f5 | 0x140 | b186ae3843f89623 |
| partition-0820 | payload | 0x54835 | 0x80 | a7934e86b340b096 |
| partition-0817 | sealed | 0x548b5 | 0x44 | 1b790f074ff610be |
| partition-d000 | computed | 0x548f9 | 0x8 | a9bc3293a8964169 |
| trailer-crc32 | computed | 0x54901 | 0x4 | 715e32b0c8c330d2 |
| trailer-text | sealed | 0x54905 | 0x100 | 2f8ab27c794db6af |
| fill-54a05 | fill | 0x54a05 | 0x20 | 66687aadf862bd77 |

## Verifiers

| check | status | evidence |
|---|---|---|
| V01-structure | pass | a40fc7bd0c475862 |
| V02-fields | pass | 1430b0e9c36897cc |
| V03-crc-cross | pass | cd70ec474ab00ad2 |
| V04-refuse-ranges | pass | 569acd5e45cf7b49 |
| V05-trust-classes | pass | 225fad6474f8208c |
| V06-signature | pass | 84c657693057e048 |
| V08-manifest | pass | 14637c1e47bc40bc |
| V09-sealed | pass | 454b096357f9a3d3 |
| V10-boot-judge | skip | f0aa5061ff5e7c13 |

## Footprint

0 changed 4 KiB sector(s) against the base: 

Result: **warn** (exit code 1)
