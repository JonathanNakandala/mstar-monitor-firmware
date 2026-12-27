# Functions: menu logic

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Menu logic

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x256659` | `stock_zui_callback_3c7788_1` | 17 | name-low | table of routines |   |
| `0x258739` | `stock_osd_menu_page_draw` | 1,210 | name-medium | behaviour |   |
| `0x258fc1` | `stock_zui_callback_3c422c_6` | 8 | name-low | table of routines |   |
| `0x258fc9` | `stock_zui_callback_3c43c4_1` | 8 | name-low | table of routines |   |
| `0x258fd1` | `stock_zui_callback_3c4784_4` | 8 | name-low | table of routines |   |
| `0x258fd9` | `stock_zui_callback_3c4784_12` | 14 | name-low | table of routines |   |
| `0x258fe7` | `stock_zui_callback_3c4784_10` | 40 | name-low | table of routines |   |
| `0x259016` | `stock_zui_callback_3c4784_15` | 40 | name-low | table of routines |   |
| `0x259045` | `stock_zui_callback_3c4e4c_12` | 11 | name-low | table of routines |   |
| `0x259050` | `stock_zui_callback_3c4e4c_13` | 11 | name-low | table of routines |   |
| `0x2590b6` | `stock_zui_callback_3c517c_0` | 28 | name-low | table of routines |   |
| `0x2590d2` | `stock_zui_callback_3c5544_28` | 11 | name-low | table of routines |   |
| `0x2590dd` | `stock_zui_callback_3c5700_0` | 11 | name-low | table of routines |   |
| `0x2590e8` | `stock_zui_callback_3c5544_9` | 11 | name-low | table of routines |   |
| `0x2590f3` | `stock_zui_callback_3c5544_11` | 11 | name-low | table of routines |   |
| `0x2590fe` | `stock_zui_callback_3c5544_5` | 11 | name-low | table of routines |   |
| `0x259109` | `stock_zui_callback_3c5544_7` | 11 | name-low | table of routines |   |
| `0x259114` | `stock_zui_callback_3c5760_0` | 11 | name-low | table of routines |   |
| `0x25911f` | `stock_zui_callback_3c5544_30` | 11 | name-low | table of routines |   |
| `0x25912a` | `stock_zui_callback_3c57c0_0` | 11 | name-low | table of routines |   |
| `0x259135` | `stock_zui_callback_3c5544_32` | 11 | name-low | table of routines |   |
| `0x259140` | `stock_zui_callback_3c5820_0` | 11 | name-low | table of routines |   |
| `0x25914b` | `stock_zui_callback_3c5544_34` | 11 | name-low | table of routines |   |
| `0x259156` | `stock_zui_callback_3c5544_22` | 11 | name-low | table of routines |   |
| `0x259161` | `stock_zui_callback_3c5544_24` | 11 | name-low | table of routines |   |
| `0x25916c` | `stock_zui_callback_3c5880_0` | 33 | name-low | table of routines |   |
| `0x25918d` | `stock_zui_callback_3c5880_2` | 33 | name-low | table of routines |   |
| `0x2591ae` | `stock_zui_callback_3c7a88_0` | 38 | name-low | table of routines |   |
| `0x25921c` | `stock_zui_callback_3c6cac_2` | 18 | name-low | table of routines |   |
| `0x259233` | `stock_zui_callback_3c6cac_4` | 18 | name-low | table of routines |   |
| `0x25924a` | `stock_zui_callback_3c6cac_6` | 18 | name-low | table of routines |   |
| `0x259261` | `stock_zui_callback_3c6cac_8` | 18 | name-low | table of routines |   |
| `0x259278` | `stock_zui_callback_3c6cac_10` | 18 | name-low | table of routines |   |
| `0x25928f` | `stock_zui_callback_3c6cac_12` | 18 | name-low | table of routines |   |
| `0x2592a6` | `stock_zui_callback_3c6cac_14` | 18 | name-low | table of routines |   |
| `0x2592bd` | `stock_zui_callback_3c6cac_16` | 8 | name-low | table of routines |   |
| `0x2592c5` | `stock_zui_callback_3c6cac_18` | 8 | name-low | table of routines |   |
| `0x2592cd` | `stock_zui_callback_3c6cac_20` | 8 | name-low | table of routines |   |
| `0x2593a4` | `stock_zui_callback_3c7a88_6` | 26 | name-low | table of routines |   |
| `0x2593c3` | `stock_zui_callback_3c7a88_2` | 8 | name-low | table of routines |   |
| `0x2593d0` | `stock_zui_callback_3c7a88_3` | 8 | name-low | table of routines |   |
| `0x2593dd` | `stock_zui_callback_3c7a88_7` | 8 | name-low | table of routines |   |
| `0x2593ea` | `stock_zui_callback_3c7a88_8` | 8 | name-low | table of routines |   |
| `0x259434` | `stock_zui_callback_3c7a88_5` | 11 | name-low | table of routines |   |
| `0x25943f` | `stock_zui_callback_3c7a88_9` | 8 | name-low | table of routines |   |
| `0x25944c` | `stock_zui_callback_3c7788_4` | 36 | name-low | table of routines |   |
| `0x25947b` | `stock_zui_callback_3c75d4_0` | 28 | name-low | table of routines |   |
| `0x259497` | `stock_zui_callback_3c75d4_1` | 11 | name-low | table of routines |   |
| `0x2594e1` | `stock_zui_callback_3c76b4_0` | 28 | name-low | table of routines |   |
| `0x2594fd` | `stock_zui_callback_3c7788_2` | 35 | name-low | table of routines |   |
| `0x259526` | `stock_zui_callback_3c7a88_10` | 37 | name-low | table of routines |   |
| `0x2595cc` | `stock_zui_callback_3c7a88_18` | 36 | name-low | table of routines |   |
| `0x259678` | `stock_zui_callback_3c7c5c_0` | 40 | name-low | table of routines |   |
| `0x2596a0` | `stock_zui_callback_3c7c5c_2` | 37 | name-low | table of routines |   |
| `0x2596c5` | `stock_zui_callback_3c7c5c_4` | 37 | name-low | table of routines |   |
| `0x2596ea` | `stock_zui_callback_3c7c5c_6` | 40 | name-low | table of routines |   |
| `0x259722` | `stock_deferred_save_flag_set` | 12 | name-low | looks like it |   |
| `0x25972e` | `stock_osd_menu_state_clear` | 68 | name-medium | behaviour |   |
| `0x259d59` | `stock_osd_set_popup_timeout` | 161 | name-medium | behaviour |   |
| `0x259f98` | `stock_osd_timeout_close_step` | 362 | name-medium | behaviour |   |
| `0x25a102` | `stock_osd_timeout_handler` | 1,282 | name-medium | its texts |   |
| `0x25b296` | `stock_zui_getter_3c4a34_3` | 10 | name-low | table of routines |   |
| `0x25b2a0` | `stock_zui_getter_3c4a34_4` | 10 | name-low | table of routines |   |
| `0x25b2aa` | `stock_zui_callback_3c4130_1` | 38 | name-low | table of routines |   |
| `0x25b2e4` | `stock_zui_callback_3c4784_16` | 27 | name-low | table of routines |   |
| `0x25b2ff` | `stock_zui_callback_3c46dc_0` | 38 | name-low | table of routines |   |
| `0x25b401` | `stock_zui_getter_3c4784_1` | 10 | name-low | table of routines |   |
| `0x25b40b` | `stock_zui_getter_3c4784_2` | 10 | name-low | table of routines |   |
| `0x25b415` | `stock_zui_getter_3c4784_3` | 10 | name-low | table of routines |   |
| `0x25b41f` | `stock_zui_getter_3c4784_5` | 10 | name-low | table of routines |   |
| `0x25b429` | `stock_zui_getter_3c4784_6` | 10 | name-low | table of routines |   |
| `0x25b433` | `stock_zui_getter_3c4784_7` | 10 | name-low | table of routines |   |
| `0x25b43d` | `stock_zui_getter_3c4784_8` | 10 | name-low | table of routines |   |
| `0x25b447` | `stock_zui_getter_3c4130_5` | 10 | name-low | table of routines |   |
| `0x25b489` | `stock_zui_getter_3c4130_7` | 10 | name-low | table of routines |   |
| `0x25b493` | `stock_zui_getter_3c4a34_5` | 10 | name-low | table of routines |   |
| `0x25b49d` | `stock_zui_getter_3c4a34_6` | 10 | name-low | table of routines |   |
| `0x25b4a7` | `stock_zui_callback_3c4c08_0` | 28 | name-low | table of routines |   |
| `0x25b4cd` | `stock_zui_getter_3c4c08_1` | 10 | name-low | table of routines |   |
| `0x25b4d7` | `stock_zui_callback_3c4a34_2` | 28 | name-low | table of routines |   |
| `0x25b4fd` | `stock_zui_getter_3c6be0_1` | 10 | name-low | table of routines |   |
| `0x25b507` | `stock_zui_getter_3c6cac_1` | 10 | name-low | table of routines |   |
| `0x25b511` | `stock_zui_getter_3c6cac_3` | 10 | name-low | table of routines |   |
| `0x25b51b` | `stock_zui_getter_3c6cac_5` | 10 | name-low | table of routines |   |
| `0x25b525` | `stock_zui_getter_3c6cac_7` | 10 | name-low | table of routines |   |
| `0x25b52f` | `stock_zui_getter_3c6cac_9` | 10 | name-low | table of routines |   |
| `0x25b539` | `stock_zui_getter_3c6cac_11` | 10 | name-low | table of routines |   |
| `0x25b543` | `stock_zui_getter_3c6cac_13` | 10 | name-low | table of routines |   |
| `0x25b54d` | `stock_zui_getter_3c6cac_15` | 10 | name-low | table of routines |   |
| `0x25b557` | `stock_zui_callback_3c4c80_0` | 28 | name-low | table of routines |   |
| `0x25b57d` | `stock_zui_callback_3c4c80_1` | 28 | name-low | table of routines |   |
| `0x25b5a3` | `stock_zui_callback_3c4c80_2` | 28 | name-low | table of routines |   |
| `0x25b5c9` | `stock_zui_callback_3c7a88_11` | 35 | name-low | table of routines |   |
| `0x25b5f6` | `stock_zui_callback_3c7a88_13` | 35 | name-low | table of routines |   |
| `0x25b623` | `stock_zui_callback_3c7a88_15` | 35 | name-low | table of routines |   |
| `0x25b650` | `stock_zui_callback_3c7a88_17` | 35 | name-low | table of routines |   |
| `0x25b67d` | `stock_zui_callback_3c7a88_19` | 35 | name-low | table of routines |   |
| `0x25b6aa` | `stock_zui_callback_3c7a88_21` | 35 | name-low | table of routines |   |
| `0x25b865` | `stock_zui_getter_3c7c5c_1` | 10 | name-low | table of routines |   |
| `0x25b86f` | `stock_zui_getter_3c7c5c_3` | 10 | name-low | table of routines |   |
| `0x25b879` | `stock_zui_getter_3c7c5c_5` | 10 | name-low | table of routines |   |
| `0x25b883` | `stock_zui_getter_3c7c5c_7` | 10 | name-low | table of routines |   |
| `0x25b88d` | `stock_zui_getter_3c7230_3` | 10 | name-low | table of routines |   |
| `0x25b897` | `stock_zui_getter_3c7230_4` | 10 | name-low | table of routines |   |
| `0x25b8a1` | `stock_zui_getter_3c7230_5` | 10 | name-low | table of routines |   |
| `0x25b8ab` | `stock_zui_getter_3c7230_6` | 10 | name-low | table of routines |   |
| `0x25b8b5` | `stock_zui_getter_3c7230_7` | 10 | name-low | table of routines |   |
| `0x25b8bf` | `stock_zui_getter_3c7230_8` | 10 | name-low | table of routines |   |
| `0x25bedc` | `stock_osd_menu_value_rows_draw` | 1,159 | name-medium | behaviour |   |
| `0x25c529` | `stock_zui_callback_3c7788_3` | 4 | name-low | table of routines |   |
| `0x25c6e4` | `stock_osd_draw_input_timing` | 637 | name-medium | behaviour |   |
| `0x25ca46` | `stock_osd_page_text_render` | 523 | name-medium | its texts |   |
| `0x25d818` | `stock_osd_cjk_row_strings_layout` | 219 | name-low | looks like it |   |
| `0x25da38` | `stock_zui_getter_3c4130_2` | 10 | name-low | table of routines |   |
| `0x25da42` | `stock_zui_getter_3c4130_4` | 10 | name-low | table of routines |   |
| `0x25db24` | `stock_zui_getter_3c422c_0` | 27 | name-low | table of routines |   |
| `0x25db3f` | `stock_zui_getter_3c422c_1` | 27 | name-low | table of routines |   |
| `0x25db5a` | `stock_zui_getter_3c422c_3` | 27 | name-low | table of routines |   |
| `0x25db75` | `stock_zui_getter_3c422c_5` | 27 | name-low | table of routines |   |
| `0x25dc2c` | `stock_zui_getter_3c43c4_0` | 27 | name-low | table of routines |   |
| `0x25dc47` | `stock_zui_getter_3c45ec_0` | 27 | name-low | table of routines |   |
| `0x25dc62` | `stock_zui_getter_3c45ec_1` | 27 | name-low | table of routines |   |
| `0x25dc7d` | `stock_zui_getter_3c45ec_2` | 27 | name-low | table of routines |   |
| `0x25dc98` | `stock_zui_getter_3c45ec_3` | 27 | name-low | table of routines |   |
| `0x25dcb3` | `stock_zui_getter_3c45ec_4` | 27 | name-low | table of routines |   |
| `0x25dd0a` | `stock_zui_getter_3c4434_1` | 27 | name-low | table of routines |   |
| `0x25dd25` | `stock_zui_getter_3c4434_2` | 27 | name-low | table of routines |   |
| `0x25dd40` | `stock_zui_getter_3c4434_3` | 27 | name-low | table of routines |   |
| `0x25dd5b` | `stock_zui_getter_3c4674_0` | 10 | name-low | table of routines |   |
| `0x25dd65` | `stock_zui_getter_3c4514_0` | 27 | name-low | table of routines |   |
| `0x25de8e` | `stock_zui_getter_3c7230_2` | 27 | name-low | table of routines |   |
| `0x25dea9` | `stock_zui_getter_3c7230_0` | 27 | name-low | table of routines |   |
| `0x25dec4` | `stock_zui_getter_3c7230_1` | 27 | name-low | table of routines |   |
| `0x25dedf` | `stock_zui_getter_3c708c_0` | 27 | name-low | table of routines |   |
| `0x25defa` | `stock_zui_getter_3c708c_1` | 27 | name-low | table of routines |   |
| `0x25df15` | `stock_zui_getter_3c708c_2` | 27 | name-low | table of routines |   |
| `0x25df30` | `stock_zui_callback_3c4784_14` | 58 | name-low | table of routines |   |
| `0x25df7d` | `stock_zui_callback_3c4784_13` | 60 | name-low | table of routines |   |
| `0x25dfcc` | `stock_zui_getter_3c4784_17` | 27 | name-low | table of routines |   |
| `0x25dfe7` | `stock_zui_getter_3c4784_19` | 27 | name-low | table of routines |   |
| `0x25e002` | `stock_zui_getter_3c4784_20` | 27 | name-low | table of routines |   |
| `0x25e01d` | `stock_zui_getter_3c4784_25` | 27 | name-low | table of routines |   |
| `0x25e038` | `stock_zui_getter_3c4784_24` | 27 | name-low | table of routines |   |
| `0x25e053` | `stock_zui_getter_3c4784_22` | 27 | name-low | table of routines |   |
| `0x25e06e` | `stock_zui_getter_3c4784_23` | 27 | name-low | table of routines |   |
| `0x25e089` | `stock_zui_getter_3c4784_21` | 27 | name-low | table of routines |   |
| `0x25e0de` | `stock_zui_getter_3c4784_9` | 27 | name-low | table of routines |   |
| `0x25e117` | `stock_zui_getter_3c4784_18` | 27 | name-low | table of routines |   |
| `0x25e132` | `stock_zui_getter_3c4130_0` | 27 | name-low | table of routines |   |
| `0x25e14d` | `stock_zui_getter_3c4d2c_4` | 27 | name-low | table of routines |   |
| `0x25e168` | `stock_zui_getter_3c4d2c_2` | 27 | name-low | table of routines |   |
| `0x25e183` | `stock_zui_getter_3c4d2c_3` | 27 | name-low | table of routines |   |
| `0x25e19e` | `stock_zui_getter_3c4d2c_0` | 27 | name-low | table of routines |   |
| `0x25e1b9` | `stock_zui_getter_3c4d2c_1` | 27 | name-low | table of routines |   |
| `0x25e1d4` | `stock_zui_getter_3c4c80_3` | 27 | name-low | table of routines |   |
| `0x25e1ef` | `stock_zui_getter_3c4c80_4` | 27 | name-low | table of routines |   |
| `0x25e20a` | `stock_zui_getter_3c4e4c_0` | 27 | name-low | table of routines |   |
| `0x25e225` | `stock_zui_callback_3c4c80_6` | 44 | name-low | table of routines |   |
| `0x25e264` | `stock_zui_getter_3c73bc_0` | 27 | name-low | table of routines |   |
| `0x25e27f` | `stock_zui_getter_3c7444_0` | 27 | name-low | table of routines |   |
| `0x25e29a` | `stock_zui_getter_3c5008_2` | 27 | name-low | table of routines |   |
| `0x25e2b5` | `stock_zui_getter_3c4e4c_1` | 27 | name-low | table of routines |   |
| `0x25e2d0` | `stock_zui_getter_3c4e4c_2` | 27 | name-low | table of routines |   |
| `0x25e2eb` | `stock_zui_callback_3c4e4c_10` | 61 | name-low | table of routines |   |
| `0x25e33b` | `stock_zui_getter_3c520c_1` | 27 | name-low | table of routines |   |
| `0x25e356` | `stock_zui_getter_3c5128_0` | 27 | name-low | table of routines |   |
| `0x25e371` | `stock_zui_getter_3c517c_1` | 27 | name-low | table of routines |   |
| `0x25e38c` | `stock_zui_getter_3c50c8_0` | 27 | name-low | table of routines |   |
| `0x25e3a7` | `stock_zui_getter_3c5008_0` | 27 | name-low | table of routines |   |
| `0x25e3c2` | `stock_zui_callback_3c4e4c_14` | 24 | name-low | table of routines |   |
| `0x25e3f5` | `stock_zui_callback_3c4e4c_15` | 24 | name-low | table of routines |   |
| `0x25e428` | `stock_zui_callback_3c4e4c_17` | 24 | name-low | table of routines |   |
| `0x25e45b` | `stock_zui_callback_3c4e4c_16` | 24 | name-low | table of routines |   |
| `0x25e48e` | `stock_zui_callback_3c4e4c_18` | 24 | name-low | table of routines |   |
| `0x25e4c1` | `stock_zui_callback_3c4e4c_19` | 30 | name-low | table of routines |   |
| `0x25e515` | `stock_zui_callback_3c4e4c_20` | 24 | name-low | table of routines |   |
| `0x25e623` | `stock_zui_callback_3c4e4c_5` | 24 | name-low | table of routines |   |
| `0x25e656` | `stock_zui_callback_3c4e4c_6` | 24 | name-low | table of routines |   |
| `0x25e689` | `stock_zui_callback_3c4e4c_3` | 24 | name-low | table of routines |   |
| `0x25e6bc` | `stock_zui_callback_3c4e4c_4` | 24 | name-low | table of routines |   |
| `0x25e6ef` | `stock_zui_callback_3c4e4c_7` | 24 | name-low | table of routines |   |
| `0x25e722` | `stock_zui_callback_3c4e4c_8` | 24 | name-low | table of routines |   |
| `0x25e755` | `stock_zui_getter_3c520c_20` | 10 | name-low | table of routines |   |
| `0x25e75f` | `stock_zui_getter_3c520c_2` | 10 | name-low | table of routines |   |
| `0x25e769` | `stock_zui_getter_3c520c_4` | 10 | name-low | table of routines |   |
| `0x25e773` | `stock_zui_getter_3c520c_5` | 10 | name-low | table of routines |   |
| `0x25e77d` | `stock_zui_getter_3c520c_3` | 10 | name-low | table of routines |   |
| `0x25e787` | `stock_zui_callback_3c520c_16` | 56 | name-low | table of routines |   |
| `0x25e7f1` | `stock_zui_getter_3c53c4_0` | 10 | name-low | table of routines |   |
| `0x25e7fb` | `stock_zui_callback_3c520c_17` | 28 | name-low | table of routines |   |
| `0x25e821` | `stock_zui_getter_3c520c_7` | 10 | name-low | table of routines |   |
| `0x25e82b` | `stock_zui_getter_3c520c_8` | 10 | name-low | table of routines |   |
| `0x25e835` | `stock_zui_getter_3c5424_0` | 10 | name-low | table of routines |   |
| `0x25e83f` | `stock_zui_getter_3c5544_0` | 10 | name-low | table of routines |   |
| `0x25e849` | `stock_zui_getter_3c5484_0` | 10 | name-low | table of routines |   |
| `0x25e853` | `stock_zui_getter_3c520c_10` | 10 | name-low | table of routines |   |
| `0x25e85d` | `stock_zui_getter_3c520c_11` | 10 | name-low | table of routines |   |
| `0x25e867` | `stock_zui_callback_3c520c_18` | 35 | name-low | table of routines |   |
| `0x25e894` | `stock_zui_getter_3c54e4_0` | 10 | name-low | table of routines |   |
| `0x25e89e` | `stock_zui_getter_3c520c_13` | 10 | name-low | table of routines |   |
| `0x25e8a8` | `stock_zui_getter_3c520c_14` | 10 | name-low | table of routines |   |
| `0x25e8b2` | `stock_zui_callback_3c520c_19` | 28 | name-low | table of routines |   |
| `0x25e8d8` | `stock_zui_getter_3c5efc_0` | 27 | name-low | table of routines |   |
| `0x25e8f3` | `stock_zui_getter_3c5f5c_0` | 27 | name-low | table of routines |   |
| `0x25e90e` | `stock_zui_getter_3c601c_0` | 27 | name-low | table of routines |   |
| `0x25e929` | `stock_zui_getter_3c5fbc_0` | 27 | name-low | table of routines |   |
| `0x25e944` | `stock_zui_getter_3c5da0_8` | 10 | name-low | table of routines |   |
| `0x25e94e` | `stock_zui_getter_3c5da0_4` | 27 | name-low | table of routines |   |
| `0x25e969` | `stock_zui_getter_3c5da0_5` | 27 | name-low | table of routines |   |
| `0x25e984` | `stock_zui_callback_3c5da0_11` | 37 | name-low | table of routines |   |
| `0x25e9bc` | `stock_zui_callback_3c5da0_12` | 37 | name-low | table of routines |   |
| `0x25e9f4` | `stock_zui_getter_3c5da0_13` | 10 | name-low | table of routines |   |
| `0x25e9fe` | `stock_zui_getter_3c607c_0` | 27 | name-low | table of routines |   |
| `0x25ea19` | `stock_zui_getter_3c5da0_1` | 27 | name-low | table of routines |   |
| `0x25ea34` | `stock_zui_getter_3c5da0_2` | 27 | name-low | table of routines |   |
| `0x25ea4f` | `stock_zui_getter_3c5da0_15` | 27 | name-low | table of routines |   |
| `0x25ea6a` | `stock_zui_callback_3c5da0_10` | 44 | name-low | table of routines |   |
| `0x25eaa9` | `stock_zui_getter_3c5b54_5` | 27 | name-low | table of routines |   |
| `0x25eac4` | `stock_zui_getter_3c5c80_0` | 27 | name-low | table of routines |   |
| `0x25eadf` | `stock_zui_getter_3c5ce0_0` | 27 | name-low | table of routines |   |
| `0x25eafa` | `stock_zui_getter_3c5d40_0` | 27 | name-low | table of routines |   |
| `0x25eb15` | `stock_zui_getter_3c5c20_0` | 27 | name-low | table of routines |   |
| `0x25eb30` | `stock_zui_getter_3c5da0_0` | 27 | name-low | table of routines |   |
| `0x25eb4b` | `stock_zui_callback_3c5da0_14` | 4 | name-low | table of routines |   |
| `0x25eb4f` | `stock_zui_getter_3c5b54_0` | 27 | name-low | table of routines |   |
| `0x25eb6a` | `stock_zui_getter_3c5b54_1` | 27 | name-low | table of routines |   |
| `0x25eb85` | `stock_zui_callback_3c5b54_4` | 37 | name-low | table of routines |   |
| `0x25ebbd` | `stock_zui_getter_3c5a84_1` | 10 | name-low | table of routines |   |
| `0x25ebc7` | `stock_zui_getter_3c5a84_2` | 10 | name-low | table of routines |   |
| `0x25ebd1` | `stock_zui_getter_3c5a84_3` | 10 | name-low | table of routines |   |
| `0x25ebdb` | `stock_zui_getter_3c5a84_4` | 10 | name-low | table of routines |   |
| `0x25ebe5` | `stock_zui_getter_3c5a84_8` | 10 | name-low | table of routines |   |
| `0x25ebef` | `stock_zui_getter_3c5a84_5` | 10 | name-low | table of routines |   |
| `0x25ebf9` | `stock_zui_getter_3c5a84_6` | 10 | name-low | table of routines |   |
| `0x25ec03` | `stock_zui_getter_3c5a84_7` | 10 | name-low | table of routines |   |
| `0x25ec0d` | `stock_zui_getter_3c5b54_3` | 27 | name-low | table of routines |   |
| `0x25ec28` | `stock_zui_getter_3c5948_3` | 27 | name-low | table of routines |   |
| `0x25ec43` | `stock_zui_getter_3c5948_4` | 27 | name-low | table of routines |   |
| `0x25ec5e` | `stock_zui_getter_3c5948_7` | 27 | name-low | table of routines |   |
| `0x25ec79` | `stock_zui_callback_3c5948_6` | 44 | name-low | table of routines |   |
| `0x25ecb8` | `stock_zui_getter_3c5a84_0` | 27 | name-low | table of routines |   |
| `0x25ecd3` | `stock_zui_getter_3c5a24_0` | 27 | name-low | table of routines |   |
| `0x25ecee` | `stock_zui_getter_3c5948_0` | 27 | name-low | table of routines |   |
| `0x25ed09` | `stock_zui_getter_3c5948_1` | 27 | name-low | table of routines |   |
| `0x25ed24` | `stock_zui_getter_3c5544_2` | 27 | name-low | table of routines |   |
| `0x25ed3f` | `stock_zui_getter_3c5544_3` | 27 | name-low | table of routines |   |
| `0x25ed5a` | `stock_zui_getter_3c5760_1` | 27 | name-low | table of routines |   |
| `0x25ed75` | `stock_zui_getter_3c57c0_1` | 27 | name-low | table of routines |   |
| `0x25ed90` | `stock_zui_getter_3c5544_18` | 27 | name-low | table of routines |   |
| `0x25edab` | `stock_zui_getter_3c5544_17` | 27 | name-low | table of routines |   |
| `0x25edc6` | `stock_zui_getter_3c5544_19` | 27 | name-low | table of routines |   |
| `0x25ede1` | `stock_zui_getter_3c5544_20` | 27 | name-low | table of routines |   |
| `0x25edfc` | `stock_zui_getter_3c5544_15` | 27 | name-low | table of routines |   |
| `0x25ee17` | `stock_zui_getter_3c5544_14` | 27 | name-low | table of routines |   |
| `0x25ee32` | `stock_zui_getter_3c5880_1` | 27 | name-low | table of routines |   |
| `0x25ee4d` | `stock_zui_getter_3c5880_3` | 27 | name-low | table of routines |   |
| `0x25ee68` | `stock_zui_callback_3c5544_27` | 37 | name-low | table of routines |   |
| `0x25eeb3` | `stock_zui_callback_3c5544_33` | 19 | name-low | table of routines |   |
| `0x25ef1f` | `stock_zui_callback_3c5544_31` | 19 | name-low | table of routines |   |
| `0x25ef5f` | `stock_zui_getter_3c5820_1` | 27 | name-low | table of routines |   |
| `0x25ef7a` | `stock_zui_getter_3c5544_23` | 27 | name-low | table of routines |   |
| `0x25ef95` | `stock_zui_getter_3c5544_25` | 27 | name-low | table of routines |   |
| `0x25eff3` | `stock_zui_getter_3c5544_36` | 27 | name-low | table of routines |   |
| `0x25f00e` | `stock_zui_getter_3c5544_1` | 27 | name-low | table of routines |   |
| `0x25f029` | `stock_zui_getter_3c5700_1` | 27 | name-low | table of routines |   |
| `0x25f044` | `stock_zui_getter_3c5544_6` | 27 | name-low | table of routines |   |
| `0x25f05f` | `stock_zui_getter_3c5544_8` | 27 | name-low | table of routines |   |
| `0x25f07a` | `stock_zui_getter_3c5544_10` | 27 | name-low | table of routines |   |
| `0x25f095` | `stock_zui_getter_3c5544_12` | 27 | name-low | table of routines |   |
| `0x25f124` | `stock_zui_getter_3c6194_20` | 27 | name-low | table of routines |   |
| `0x25f13f` | `stock_zui_getter_3c62f8_0` | 27 | name-low | table of routines |   |
| `0x25f15a` | `stock_zui_getter_3c6358_0` | 27 | name-low | table of routines |   |
| `0x25f283` | `stock_zui_getter_3c607c_3` | 27 | name-low | table of routines |   |
| `0x25f29e` | `stock_zui_getter_3c607c_5` | 27 | name-low | table of routines |   |
| `0x25f2b9` | `stock_zui_getter_3c607c_4` | 27 | name-low | table of routines |   |
| `0x25f2d4` | `stock_zui_callback_3c6194_3` | 60 | name-low | table of routines |   |
| `0x25f380` | `stock_zui_callback_3c6194_2` | 60 | name-low | table of routines |   |
| `0x25f42c` | `stock_zui_callback_3c6194_1` | 60 | name-low | table of routines |   |
| `0x25f4d8` | `stock_zui_getter_3c68c8_0` | 27 | name-low | table of routines |   |
| `0x25f4f3` | `stock_zui_getter_3c68c8_1` | 27 | name-low | table of routines |   |
| `0x25f50e` | `stock_zui_getter_3c68c8_2` | 27 | name-low | table of routines |   |
| `0x25f529` | `stock_zui_getter_3c68c8_3` | 27 | name-low | table of routines |   |
| `0x25f544` | `stock_zui_getter_3c68c8_4` | 27 | name-low | table of routines |   |
| `0x25f55f` | `stock_zui_getter_3c68c8_5` | 27 | name-low | table of routines |   |
| `0x25f57a` | `stock_zui_getter_3c664c_3` | 27 | name-low | table of routines |   |
| `0x25f595` | `stock_zui_getter_3c67f0_0` | 27 | name-low | table of routines |   |
| `0x25f5b0` | `stock_zui_getter_3c68c8_6` | 27 | name-low | table of routines |   |
| `0x25f5cb` | `stock_zui_getter_3c6be0_0` | 27 | name-low | table of routines |   |
| `0x25f5e6` | `stock_zui_getter_3c664c_0` | 27 | name-low | table of routines |   |
| `0x25f601` | `stock_zui_getter_3c664c_1` | 27 | name-low | table of routines |   |
| `0x25f61c` | `stock_zui_getter_3c664c_2` | 27 | name-low | table of routines |   |
| `0x25f637` | `stock_zui_getter_3c6cac_0` | 27 | name-low | table of routines |   |
| `0x25f652` | `stock_zui_callback_3c6450_5` | 24 | name-low | table of routines |   |
| `0x25f685` | `stock_zui_callback_3c6450_4` | 24 | name-low | table of routines |   |
| `0x25f6b8` | `stock_zui_callback_3c6450_3` | 24 | name-low | table of routines |   |
| `0x25f6eb` | `stock_zui_callback_3c6450_2` | 24 | name-low | table of routines |   |
| `0x25f71e` | `stock_zui_callback_3c6450_1` | 24 | name-low | table of routines |   |
| `0x25f751` | `stock_zui_callback_3c6450_0` | 24 | name-low | table of routines |   |
| `0x25f784` | `stock_zui_getter_3c6588_5` | 27 | name-low | table of routines |   |
| `0x25f79f` | `stock_zui_getter_3c6588_0` | 27 | name-low | table of routines |   |
| `0x25f7ba` | `stock_zui_getter_3c6588_1` | 27 | name-low | table of routines |   |
| `0x25f7d5` | `stock_zui_getter_3c6588_2` | 27 | name-low | table of routines |   |
| `0x25f7f0` | `stock_zui_getter_3c6588_3` | 27 | name-low | table of routines |   |
| `0x25f80b` | `stock_zui_getter_3c6cac_17` | 27 | name-low | table of routines |   |
| `0x25f826` | `stock_zui_getter_3c6cac_19` | 27 | name-low | table of routines |   |
| `0x25f841` | `stock_zui_getter_3c6cac_21` | 27 | name-low | table of routines |   |
| `0x25f85c` | `stock_zui_getter_3c6ffc_0` | 27 | name-low | table of routines |   |
| `0x25f877` | `stock_zui_getter_3c6ffc_1` | 27 | name-low | table of routines |   |
| `0x25f892` | `stock_zui_getter_3c6ffc_2` | 27 | name-low | table of routines |   |
| `0x25f8ad` | `stock_zui_getter_3c6dc8_0` | 27 | name-low | table of routines |   |
| `0x25f8c8` | `stock_zui_getter_3c6dc8_1` | 27 | name-low | table of routines |   |
| `0x25f8e3` | `stock_zui_getter_3c6dc8_2` | 27 | name-low | table of routines |   |
| `0x25f8fe` | `stock_zui_getter_3c6e58_0` | 27 | name-low | table of routines |   |
| `0x25f919` | `stock_zui_getter_3c6e58_1` | 27 | name-low | table of routines |   |
| `0x25f934` | `stock_zui_getter_3c6e58_2` | 27 | name-low | table of routines |   |
| `0x25f94f` | `stock_zui_callback_3c6ee8_0` | 37 | name-low | table of routines |   |
| `0x25f987` | `stock_zui_callback_3c6ee8_1` | 39 | name-low | table of routines |   |
| `0x25f9ae` | `stock_zui_callback_3c6ee8_2` | 39 | name-low | table of routines |   |
| `0x25f9d5` | `stock_zui_callback_3c6ee8_3` | 39 | name-low | table of routines |   |
| `0x25f9fc` | `stock_zui_getter_3c6f84_0` | 27 | name-low | table of routines |   |
| `0x25fa17` | `stock_zui_getter_3c71ac_0` | 27 | name-low | table of routines |   |
| `0x25fa32` | `stock_zui_getter_3c71ac_1` | 27 | name-low | table of routines |   |
| `0x25fa4d` | `stock_zui_getter_3c7d08_4` | 27 | name-low | table of routines |   |
| `0x25fa68` | `stock_zui_getter_3c7d08_3` | 27 | name-low | table of routines |   |
| `0x25fa83` | `stock_zui_getter_3c7d08_2` | 10 | name-low | table of routines |   |
| `0x25fa8d` | `stock_zui_getter_3c7d08_1` | 10 | name-low | table of routines |   |
| `0x25fa97` | `stock_zui_getter_3c7d08_0` | 10 | name-low | table of routines |   |
| `0x25faa1` | `stock_zui_getter_3c6194_13` | 10 | name-low | table of routines |   |
| `0x25faab` | `stock_zui_getter_3c6194_14` | 10 | name-low | table of routines |   |
| `0x25fab5` | `stock_zui_getter_3c6194_15` | 10 | name-low | table of routines |   |
| `0x25fabf` | `stock_zui_getter_3c6194_16` | 10 | name-low | table of routines |   |
| `0x25fac9` | `stock_zui_getter_3c6194_17` | 10 | name-low | table of routines |   |
| `0x25fad3` | `stock_zui_getter_3c6194_18` | 10 | name-low | table of routines |   |
| `0x25fadd` | `stock_zui_getter_3c6194_4` | 10 | name-low | table of routines |   |
| `0x25fae7` | `stock_zui_getter_3c6194_5` | 10 | name-low | table of routines |   |
| `0x25faf1` | `stock_zui_getter_3c6194_6` | 10 | name-low | table of routines |   |
| `0x25fafb` | `stock_zui_getter_3c6194_7` | 10 | name-low | table of routines |   |
| `0x25fb05` | `stock_zui_getter_3c6194_8` | 10 | name-low | table of routines |   |
| `0x25fb0f` | `stock_zui_getter_3c6194_9` | 10 | name-low | table of routines |   |
| `0x25fb19` | `stock_zui_getter_3c6194_10` | 10 | name-low | table of routines |   |
| `0x25fb23` | `stock_zui_getter_3c6194_11` | 10 | name-low | table of routines |   |
| `0x25fe65` | `stock_osd_str_append_number` | 188 | name-low | looks like it |   |
| `0x25ff21` | `stock_osd_str_append_glyph` | 85 | name-low | looks like it |   |
| `0x25ff76` | `stock_osd_format_resolution` | 220 | name-medium | behaviour |   |
| `0x260052` | `stock_osd_format_scan_lines` | 170 | name-medium | behaviour |   |
| `0x2601ec` | `stock_osd_draw_resolution_field` | 673 | name-medium | behaviour |   |
| `0x261757` | `stock_zui_getter_3de0d8_2` | 10 | name-low | table of routines |   |
| `0x261761` | `stock_zui_getter_3de198_0` | 10 | name-low | table of routines |   |
| `0x26176b` | `stock_zui_getter_3de1f8_0` | 10 | name-low | table of routines |   |
| `0x261775` | `stock_zui_getter_3ddff0_4` | 10 | name-low | table of routines |   |
| `0x26177f` | `stock_zui_getter_3ddff0_5` | 10 | name-low | table of routines |   |
| `0x261789` | `stock_zui_getter_3ddff0_6` | 10 | name-low | table of routines |   |
| `0x261793` | `stock_zui_getter_3ddff0_7` | 10 | name-low | table of routines |   |
| `0x26179d` | `stock_zui_getter_3ddff0_8` | 10 | name-low | table of routines |   |
| `0x2617a7` | `stock_zui_getter_3ddff0_9` | 10 | name-low | table of routines |   |
| `0x2617b1` | `stock_zui_getter_3de7f8_0` | 10 | name-low | table of routines |   |
| `0x2617bb` | `stock_zui_getter_3de858_0` | 10 | name-low | table of routines |   |
| `0x2617c5` | `stock_zui_getter_3de8b8_0` | 10 | name-low | table of routines |   |
| `0x2617cf` | `stock_zui_getter_3de918_0` | 10 | name-low | table of routines |   |
| `0x2617d9` | `stock_zui_getter_3de978_0` | 10 | name-low | table of routines |   |
| `0x2617e3` | `stock_zui_callback_3ddff0_0` | 28 | name-low | table of routines |   |
| `0x261809` | `stock_zui_getter_3ddff0_1` | 10 | name-low | table of routines |   |
| `0x261813` | `stock_zui_getter_3de9d8_0` | 10 | name-low | table of routines |   |
| `0x26181d` | `stock_zui_callback_3ddff0_2` | 28 | name-low | table of routines |   |
| `0x261843` | `stock_zui_getter_3dea38_1` | 10 | name-low | table of routines |   |
| `0x26184d` | `stock_zui_getter_3de0d8_1` | 10 | name-low | table of routines |   |
| `0x261857` | `stock_zui_getter_3ddff0_3` | 10 | name-low | table of routines |   |
| `0x261861` | `stock_zui_getter_3de0d8_0` | 10 | name-low | table of routines |   |
| `0x26186b` | `stock_zui_getter_3dea38_0` | 10 | name-low | table of routines |   |
| `0x266b72` | `stock_value_to_percent_u8` | 67 | tested | see the header | `uint16_t (uint16_t x, uint16_t lo, uint16_t hi)` |
| `0x266c03` | `stock_osd_color_gain_getters_switch` | 1,417 | name-none | not recorded |   |
| `0x267307` | `stock_zui_callback_3c76b4_1` | 27 | name-low | table of routines |   |
| `0x26734a` | `stock_zui_callback_3c7788_0` | 21 | name-low | table of routines |   |
| `0x267386` | `stock_osd_get_contrast` | 271 | name-medium | behaviour |   |
| `0x2674e2` | `stock_osd_get_timer_percent` | 33 | name-medium | behaviour |   |
| `0x267503` | `stock_zui_callback_3c5b54_2` | 33 | name-low | table of routines |   |
| `0x267524` | `stock_osd_get_gain_b_percent` | 83 | name-medium | behaviour |   |
| `0x267577` | `stock_custom_color_gain_g_percent_get` | 83 | name-low | looks like it |   |
| `0x2676a8` | `stock_osd_get_saturation_active` | 84 | name-medium | behaviour |   |
| `0x26771a` | `stock_zui_callback_3c5a84_9` | 14 | name-low | table of routines |   |
| `0x267728` | `stock_zui_callback_3c5da0_6` | 33 | name-low | table of routines |   |
| `0x267749` | `stock_zui_callback_3c5da0_3` | 23 | name-low | table of routines |   |
| `0x267760` | `stock_zui_callback_3c4e4c_21` | 10 | name-low | table of routines |   |
| `0x267838` | `stock_smart_hdr_path_enabled` | 112 | tested | see the header | `uint32_t (void)` |
| `0x267c0c` | `stock_zui_callback_3c520c_6` | 10 | name-low | table of routines |   |
| `0x267e0e` | `stock_zui_callback_3c520c_15` | 33 | name-low | table of routines |   |
| `0x267fca` | `stock_zui_callback_3c5da0_7` | 33 | name-low | table of routines |   |
| `0x267feb` | `stock_zui_callback_3c5da0_9` | 4 | name-low | table of routines |   |
| `0x267fef` | `stock_zui_callback_3c73bc_1` | 14 | name-low | table of routines |   |
| `0x267ffd` | `stock_zui_callback_3c4c80_5` | 23 | name-low | table of routines |   |
| `0x268014` | `stock_zui_callback_3c520c_12` | 17 | name-low | table of routines |   |
| `0x268025` | `stock_osd_get_sharpness_percent` | 351 | name-medium | behaviour |   |
| `0x268184` | `stock_osd_get_transparency_percent` | 32 | tested | see the header | `uint32_t (void)` |
| `0x2681bf` | `stock_zui_callback_3c607c_6` | 14 | name-low | table of routines |   |
| `0x2681cd` | `stock_zui_callback_3c6140_0` | 14 | name-low | table of routines |   |
| `0x2681db` | `stock_zui_callback_3c6194_0` | 14 | name-low | table of routines |   |
| `0x2681e9` | `stock_zui_callback_3c6194_12` | 22 | name-low | table of routines |   |
| `0x268229` | `stock_zui_callback_3c6194_19` | 22 | name-low | table of routines |   |
| `0x268269` | `stock_osd_get_color_temp_percent` | 42 | name-medium | behaviour |   |
| `0x268293` | `stock_zui_callback_3c4e4c_9` | 10 | name-low | table of routines |   |
| `0x26829d` | `stock_osd_get_contrast_sub` | 246 | name-medium | behaviour |   |
| `0x268393` | `stock_zui_callback_3c5544_21` | 14 | name-low | table of routines |   |
| `0x2683a1` | `stock_zui_callback_3c5544_16` | 14 | name-low | table of routines |   |
| `0x2683af` | `stock_zui_callback_3c5544_4` | 14 | name-low | table of routines |   |
| `0x2683bd` | `stock_zui_callback_3c5544_13` | 36 | name-low | table of routines |   |
| `0x2683e5` | `stock_zui_callback_3c5544_26` | 14 | name-low | table of routines |   |
| `0x2683f3` | `stock_zui_callback_3c5948_5` | 23 | name-low | table of routines |   |
| `0x26840a` | `stock_zui_callback_3c5948_2` | 23 | name-low | table of routines |   |
| `0x268421` | `stock_zui_callback_3c520c_9` | 22 | name-low | table of routines |   |
| `0x268437` | `stock_zui_callback_3c6588_6` | 25 | name-low | table of routines |   |
| `0x26846f` | `stock_zui_callback_3c6588_4` | 14 | name-low | table of routines |   |
| `0x26b90c` | `stock_osd_step_sub_window_contrast` | 547 | name-medium | behaviour |   |
| `0x26cd99` | `stock_smart_hdr_set_onoff` | 121 | name-medium | behaviour |   |
| `0x26d1ce` | `stock_osd_display_reset_and_save` | 287 | name-medium | behaviour |   |
| `0x26dc90` | `stock_osd_apply_after_picture_change` | 791 | name-none | not recorded |   |
| `0x27cbf4` | `stock_osd_window1_state_advance` | 593 | name-medium | behaviour |   |
| `0x27ce45` | `stock_osd_window_position` | 781 | name-medium | behaviour |   |
| `0x27d152` | `stock_osd_split_windows_redraw` | 367 | name-medium | behaviour |   |
| `0x27d2c1` | `stock_menu_window_page_state_build` | 1,481 | name-medium | its texts |   |
| `0x27fbc8` | `stock_open_language_popup` | 54 | name-medium | behaviour |   |
| `0x283ba6` | `stock_burnin_exit_restore_display` | 252 | name-low | looks like it |   |
| `0x284636` | `stock_osd_place_testbox` | 328 | name-medium | behaviour |   |
| `0x28477e` | `stock_osd_bounce_window` | 326 | name-medium | behaviour |   |
| `0x2848c4` | `stock_focused_window_has_value_child` | 148 | name-low | looks like it |   |
| `0x284d5a` | `stock_osd_app_get_value` | 78 | name-medium | behaviour |   |
| `0x284da8` | `stock_osd_item_mark_dispatch` | 81 | name-medium | behaviour |   |
| `0x284df9` | `stock_osd_app_get_text` | 45 | name-medium | behaviour |   |
| `0x284f64` | `stock_zui_window_class_proc_dispatch` | 206 | name-low | looks like it |   |
| `0x2851e2` | `stock_osd_app_show_page` | 25 | name-medium | behaviour |   |
| `0x285503` | `stock_osd_logo_page_action_exec` | 93 | name-low | looks like it |   |
| `0x2856c9` | `stock_osd_idle_app_get_value` | 104 | name-medium | its texts |   |
| `0x28573d` | `stock_zui_idle_dynamic_list_change_action` | 696 | name-medium | its texts |   |
| `0x285e20` | `stock_osd_hwnd_is_slider_or_popup_choice` | 319 | name-low | looks like it |   |
| `0x285f5f` | `stock_osd_id_in_special_set_test` | 568 | name-none | not recorded |   |
| `0x2862b3` | `stock_osd_show_only_submenu` | 108 | name-medium | behaviour |   |
| `0x2865b2` | `stock_osd_menu_page_show_hide` | 3,221 | name-low | callers |   |
| `0x2872db` | `stock_osd_item_state_variant1` | 1,474 | name-low | looks like it |   |
| `0x28789d` | `stock_osd_colour_theme_table_init` | 3,494 | name-none | not recorded |   |
| `0x288643` | `stock_osd_main_menu_dynamic_bitmap` | 12,698 | name-low | looks like it |   |
| `0x28b9f4` | `stock_osd_move_successors_by_state` | 484 | name-low | callers |   |
| `0x28bcf0` | `stock_osd_dialog_position` | 619 | name-low | looks like it |   |
| `0x28bf5b` | `stock_osd_submenu_show_handler_b` | 1,954 | name-low | callers |   |
| `0x28c6fd` | `stock_osd_submenu_show_handler_a` | 2,589 | name-low | callers |   |
| `0x290aba` | `stock_osd_menu_app_show_page` | 1,164 | name-medium | behaviour |   |
| `0x291198` | `stock_osd_window_id_to_string_id` | 77 | name-medium | behaviour |   |
| `0x291fcc` | `stock_osd_page3_action_exec` | 64 | name-low | looks like it |   |
| `0x292206` | `stock_osd_get_item_string` | 835 | name-medium | its texts |   |
| `0x292549` | `stock_osd_page4_popup_action_exec` | 130 | name-low | looks like it |   |
| `0x2927f1` | `stock_osd_app4_show_page` | 625 | name-medium | behaviour |   |
| `0x292a66` | `stock_stub_return0_osd_type6` | 4 | name-low | looks like it |   |
| `0x292a6a` | `stock_factory_menu_action_exec` | 2,902 | name-low | looks like it |   |
| `0x2935c0` | `stock_osd_text_dispatch_model_strings` | 714 | name-medium | its texts |   |
| `0x29656d` | `stock_osd_begin_paint` | 25 | tested | see the header | `uint32_t (void)` |
| `0x29659f` | `stock_osd_swap_buffers` | 22 | tested | see the header | `uint32_t (uint32_t r3)` |
| `0x2965fc` | `stock_osd_get_window_rect` | 32 | tested | see the header | `uint32_t * (uint32_t *out)` |
| `0x296742` | `stock_osd_gdi_orientation_change` | 1,334 | name-medium | its texts |   |
| `0x29738f` | `stock_osd_gdi_window_create` | 1,247 | name-medium | its texts |   |
| `0x2978f5` | `stock_zui_u16_to_string` | 45 | tested | see the header | `uint32_t (uint32_t v)` |
| `0x297922` | `stock_zui_get_string` | 56 | name-medium | behaviour |   |
| `0x297c10` | `stock_osd_page_alpha` | 61 | read-medium | see the header | `uint8_t (uint32_t osd_id)` |
| `0x297c4d` | `stock_osd_page_blend_enable` | 61 | read-medium | see the header | `uint8_t (uint32_t osd_id)` |
| `0x297c8a` | `stock_zui_get_page_window_table` | 56 | name-medium | its texts |   |
| `0x297cc2` | `stock_zui_get_page_table_67a4` | 53 | name-medium | its texts |   |
| `0x297d64` | `stock_zui_get_page_window_count` | 61 | name-medium | its texts |   |
| `0x298049` | `stock_zui_set_window_rect` | 40 | name-medium | behaviour |   |
| `0x298071` | `stock_zui_clear_visible_bit` | 38 | name-low | looks like it |   |
| `0x2984e5` | `stock_zui_invalidate_window` | 49 | tested | see the header | `uint32_t (uint32_t id)` |
| `0x29856a` | `stock_zui_post_message` | 168 | name-medium | behaviour |   |
| `0x298c67` | `stock_zui_message_route_to_window` | 139 | name-low | looks like it |   |
| `0x299939` | `stock_zui_count_children_in_range` | 94 | name-low | looks like it |   |
| `0x299dad` | `stock_zui_dynamic_list_debug_dump` | 1,529 | name-medium | its texts |   |
| `0x29a792` | `stock_zui_text_cursor_follower_proc` | 240 | name-medium | its texts |   |
| `0x29d03d` | `stock_zui_set_blink_timer` | 110 | name-low | looks like it |   |
| `0x29d4c1` | `stock_zui_horizontal_bar_proc` | 378 | name-medium | behaviour |   |
| `0x29d63b` | `stock_zui_vertical_bar_proc` | 418 | name-low | looks like it |   |
| `0x2a70a3` | `stock_ge_bitblit` | 1,222 | name-low | looks like it |   |
| `0x2a988b` | `stock_gop_gwin_enable` | 243 | name-medium | behaviour |   |
| `0x2a997e` | `stock_gop_gwin_set_blending` | 97 | name-medium | behaviour |   |
| `0x2a9faf` | `stock_gop_window_update` | 1,105 | name-medium | behaviour |   |
| `0x2aa4c3` | `stock_gop_destroy_gwin` | 241 | name-low | looks like it |   |
| `0x2aad93` | `stock_gop_map_fb_to_gwin` | 326 | name-medium | behaviour |   |
| `0x2aaedd` | `stock_gop_gwin_set_position` | 381 | name-medium | behaviour |   |
| `0x2ab45e` | `stock_gop_create_window` | 351 | name-medium | behaviour |   |
| `0x2ab8ca` | `stock_gop_driver_init` | 1,318 | name-medium | its texts |   |
| `0x2aca8d` | `stock_gop_set_gwin_info` | 1,711 | name-medium | its texts |   |
| `0x2ae100` | `stock_gop_gwin_read_hw_info` | 1,655 | name-low | looks like it |   |
| `0x2ae777` | `stock_gop_mux_default_for_ctx` | 8 | name-low | looks like it |   |
| `0x2afb9d` | `stock_gop_mux_set_enable_bit` | 340 | name-medium | behaviour |   |
| `0x2afd80` | `stock_gop_destination_mux_set` | 614 | name-medium | behaviour |   |
| `0x2b1e65` | `stock_osd_text_pack_cells` | 1,466 | name-low | looks like it |   |
| `0x2dfbde` | `stock_zui_callback_469cdc_0` | 12 | name-low | table of routines |   |
