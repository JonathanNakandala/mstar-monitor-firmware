# Firmware files: where they come from, and their hashes

**No firmware is included in this repository.** Get the file for your monitor from its maker. The tables list every file that was read
for this project, so you can tell whether yours is the same.

* **The makers' pages are listed in one place:** [Firmwares looked at](../docs/firmwares.md#the-makers-pages), with the date when they were opened. The notes below say what
  each file is and how to unpack it.
* Do not install an update only to follow this project. Reading a file needs no monitor.

## Is my file one of these?

```sh
shasum -a 256 FILE                        # Linux: sha256sum FILE
poetry run mstarfw library lookup FILE    # looks it up in catalog.json; exit code 1 if it is not there
```

**Not in the tables?** That is not a fault: makers replace files, and there are more versions than the ones read here. `poetry run mstarfw identify FILE`
says what it is. A read of your own monitor's flash is never in the list, because every monitor's is different.

**What** in the tables:

| Word | Meaning |
|---|---|
| Firmware image | The file the tools here work on |
| Package | What you download: an installer or an archive with the image inside |
| Image for ... | A program for another chip in the same monitor. The tools here do not read it |

## Getting the image out of a package

Never start an installer only to get at the firmware: it may write to a connected monitor. Open it as an archive.

| Package | How |
|---|---|
| `.zip` | Unpack it. For the makers' ZIP files, `mstarfw identify FILE.zip --member NAME` also reads a member in place |
| `.exe` | Open it with [7-Zip](https://www.7-zip.org/) (`7zz x FILE.exe`) |
| `.dmg` | Open it on a Mac and look beside the program for a `.dat` file |
| `.pkg` | `mstarfw triage FILE.pkg` lists what is inside, with hashes |

`poetry run mstarfw triage FILE` says which of these you have and what to do next.

## Dell UP2718Q

Dell's support pages for the UP2718Q, under drivers and downloads: *Monitor Firmware Update Utility* for Mac. The image is the `.dat` file inside. It carries a
[signature](../docs/signatures.md). This is the only monitor here with a [flash tool](../docs/tools/flash-tool.md).

<!-- begin generated: dell-up2718q -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M2T102 | Firmware image | `8c11000b63e1d23f41dd157861a0badad027c684b76c652332e1f0f918079fa2` | `UP2718Q_LGD_MNC9M_M2T102_20171114_D15E.dat` |
| M2T102 | Package | `5188398ff9999b9726db009ef4cf0882f6de990bd52440b821bba740c3eeec35` | `DELL_UP2718Q_MonitorFirmwareUpdateUtility.dmg` |

<!-- end generated: dell-up2718q -->

## Dell UP3218K

Dell's support pages for the UP3218K: *Monitor Firmware Update Utility* for Mac. It holds a `.upg` file with two versions of the image, one
after the other. The file names of the images in the table were given by this project.

<!-- begin generated: dell-up3218k -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M2T102 | Firmware image | `5b6a81d04eb86e426ba468d2578cec50b4a366da913daf3dad36f008b44728c5` | `UP3218K_M2T102.bin` |
| M2T204 | Firmware image | `dc25f35062a591b723519e7b1387765e74191b0f537dbbb0b2874e370643a125` | `UP3218K_M2T204.bin` |
| M2T204 | Package | `8c041d709cded400a7190559d1d81939942747f95c360321a11763a919f5514e` | `Dell_UP3218K_FWUpdate_M2T204_Mac.pkg` |

<!-- end generated: dell-up3218k -->

## Dell U2718Q

Dell's support pages for the U2718Q: *Monitor Firmware Update Utility* for Windows.

<!-- begin generated: dell-u2718q -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M2B102 | Firmware image | `3f515dbbcd6bacf2ade01237506a570c6dcb006b22a7203e838420824eaf0f2e` | `U2718Q_LGD_LM270WR5-SSB1_[410VM]_M2B102_20171025_1C71(ISP).bin` |
| M2B102 | Package | `43fc403697083f0e8f2a60c4e5113ba6346b8f73f4ae6708320c98d0ab234f1e` | `DELL_U2718Q_FWUpdate_M2B102_Windows.exe` |

<!-- end generated: dell-u2718q -->

## Dell S718QL (projector)

Dell's package M0R005 holds this file: another owner's [project](../docs/other-work/dell-s718ql.md) names the same SHA-256. The projector looks for a file called `Merge.bin` on a USB stick.

Package M0R006 holds the newer file as `Projector FW/MERGE.bin`; open it with `unzip` and run nothing in it. The date in its name is 2019-04-08. Its two SHA-256 values were computed from one download and not compared with Dell's published value. [Dell's page](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=rrwdh).

<!-- begin generated: dell-s718ql -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M0R006 | Firmware image | `f5d3d10947049f970ce98cb253667dd9f312397d8efa186b41013e46b4ce48c4` | `MERGE.bin` |
| M0R006 | Package | `03e7480f12016fee8fd0ad3dbd538250fc503165036e154e7a6087c10735b04a` | `Dell-s718ql-projector-firmware-m0r006-2019-04-08.zip` |
| not stated | Firmware image | `0e752afa54400c0a599dfd9c1638ac4a8aff93ac5210f2b9204c5285bb5a94e9` | `Dell-S718QL-MERGE.bin` |

<!-- end generated: dell-s718ql -->

## KTC M27P20P

A plain image, nothing to unpack.

<!-- begin generated: ktc-m27p20p -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M2720 2.0.3A | Firmware image | `e1c8ae48a9ada8dab79087be8cb0e330dadf64f13f12fc88fa4e4bef5535e519` | `M27P20P_Ger 2.0.3A-6E82.bin` |

<!-- end generated: ktc-m27p20p -->

## Cooler Master GP27U

A plain image, nothing to unpack.

<!-- begin generated: cooler-master-gp27u -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| 1.45 | Firmware image | `b9695ae252f7963797476a2096e18065b877b72399ed77c1b5e24f4ecb3a947f` | `Coolermaster GP27U.bin` |

<!-- end generated: cooler-master-gp27u -->

## LG 28MQ780

A ZIP file with a folder for each chip. LG's support page does not offer it now. `Scaler/` holds the image.

<!-- begin generated: lg-28mq780 -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| 0.12.16 | Image for the USB-C controller | `ed792426578284c404e4c75a000dfad4fde670e36c3927b73b98fee3124fd4f1` | `rts5450_sign_crc_lg_28mq780_V0.12_20221028_silergy_pd1A5_silergy_trysnk_....bin` |
| 3.03 | Firmware image | `966b3b38e7a1d14f0e2df06d78922fa5a7c5aff67d1ed7fbbd1245b12d60a645` | `28MQ780_MSTAR_MST9W00V4_V3.3.0_0x12FBF031_shad4015bb_220317.bin` |
| 4.18 | Image for the second processor | `6662e3ff569c057d36470bb9303194186bff73a601784f6271cb4b066275de0c` | `LPC11U68_NXP_HID_V418_rev7640_210525.bin` |
| SV3.03 PV0.12.16 NV4.18 | Package | `49da1d19f7b9f83dc4a1e062793630c614d6db8236e09a5ac7bbd28739ab1cc9` | `MODEL_28MQ780_SV3.03_PV0.12.16_NV4.18_20221219.zip` |

<!-- end generated: lg-28mq780 -->

## LG 27GP950

A ZIP file like the one above. LG's support page does not offer it now.

<!-- begin generated: lg-27gp950 -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| 4.04 | Firmware image | `762a42af86a8957602fe205571a007ab00da5dbbb295d65569bdd0a87dcc0943` | `27GP950_MSTAR_MST9W00V4_V4.4.0_0x3A35F468_shae20ba19_220124.bin` |
| SV4.04 DV31 NV6.06 | Package | `add1d64888d4a9b86620b96abda74c33e355045dcda7d080c1b3917756652854` | `MODEL_27GP950_SV4.04_DV31_NV6.06_20220307.zip` |

<!-- end generated: lg-27gp950 -->

## HP U28 4K HDR

From HP's support pages for the monitor, as `HPFirmware.exe`. Open it
with `7zz x -t7z HPFirmware.exe`. The monitor's start-up code [checks a signature](../docs/signatures.md): for reading only.

<!-- begin generated: hp-u28-4k-hdr -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| 1.0.4.0 | Firmware image | `4034a08de61c867128336d9d40497ec06ef801cafbe84f0a531ce53e7bf84303` | `HP_U28_PanelM280DCA_E3B_eDP_BD_BOE_U28_IIM251_20230725_48D0_1_0_4_0_Service_Header.bin` |
| 1.0.4.0 | Package | `bc660818070b23c0c4256ef9e498dd801058816d5807ec829515f4454f276337` | `HPFirmware.exe` |
| FW6921 | Image for the USB hub | `46c57bacc3aa21d0c276219ca16357f62f0fd39aecb56a6ee6d0213c2263f180` | `GL3523-OTY3H__BOE_HP_U28_Hub_FW6921sig.bin` |

<!-- end generated: hp-u28-4k-hdr -->

## Samsung Odyssey G5 LC34G55T

A ZIP file with one plain image. The name of the ZIP file does not always say the version; the name inside does.

<!-- begin generated: samsung-odyssey-g5-lc34g55t -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| 1005.3 | Firmware image | `2b4d489886939aa58533866b6ad29867cf95ccd3cd942b6f058acdb0cabc39c7` | `M-T5534GCPA-1005.3[E230].bin` |
| 1005.3 | Package | `7bf9dc609bae654bc525e41e5f861db7bfc5e749e3042d6023b0641c85b7b968` | `M-T5534GCPA-1005.3.zip` |
| 1012.1 | Firmware image | `08085c4091728a085145a4e9fbf8ebd8972257546872aa11e3acb68a1e966947` | `M-T5534GCPA-1012.1[602A].bin` |
| 1012.1 | Package | `30a43e4e80b482d55b833d31189ec89f73414daff5ce2e54b6906bdd227cd30f` | `M-T5534GCPA.zip` |

<!-- end generated: samsung-odyssey-g5-lc34g55t -->

## Dough Spectrum One

Dough has offered these on the [product page](https://dough.tech/products/spectrum-4k-144hz) and, in 2023, on a
[download page](https://web.archive.org/web/20230811182459/https://intl.dough.tech/pages/downloads) (saved copy). Some beta versions were
shared in a user forum. `ES07D03` and the like are different boards, and their files are not interchangeable as far as is known.

The packages also hold a Windows program that writes the scaler, which this project does not use.

<!-- begin generated: dough-spectrum-one -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| ES07D02 101 | Firmware image | `5f0a7bf92119fcc5965f09985d41645a062e86fabd993de86635a515b6e92162` | `ES07D02_V101_rev1148_USB update.bin` |
| ES07D02 101 | Package | `fcb298863617ec1194a63cf54bbd74d77562ebbbabc343e0a6566442c48b7f63` | `spectrum_es07d02_scaler_fw_101.zip` |
| ES07D02 Beta01 rev1167 | Firmware image | `e319da9490df8cec4ff94677385e57a560899a9ef335b6dc7e9b052bf3bcc9f0` | `ES07D02_Beta01_rev1167_USB_update.bin` |
| ES07D02 Beta01 rev1167 | Package | `eb6d1dda4791554fdfbcb93f106e88dd95737f33f215780f4f132520efc8a555` | `spectrum_es07d02_scaler_fw_1167_Beta01.zip` |
| ES07D03 06A4/0A.89.18.02 | Package for the USB chip | `32bad0b1cb52c07f161c4640b2d3dfada3146e51f365a973c9ab3eff75a84381` | `spectrum_es07d03_usb_fw_06A4-0A.89.18.02.zip` |
| ES07D03 06A4/0A.89.19.02 | Package for the USB chip | `13605e7587f2f4269b9d67c0bc253e159566b20395be5979f8a8b8883d14b19b` | `spectrum_es07d03-es07dc9_usb_fw_06A4-0A.89.19.02.zip` |
| ES07D03 102 | Firmware image | `d0fecef0580f1ab340d10724aee33c707ae564cc0e4569055242422bec54cc1e` | `BD_EVE_4K_Release_20210708_V102a_rev875_USB update.bin` |
| ES07D03 102 | Package | `fb2a7e577c07bb6dd7bb90e868c51f86d98dc0ed60c40a2f991fbe071379262d` | `spectrum_es07d03_fw_102.zip` |
| ES07D03 104 | Firmware image | `62027f7e2b1fbacea66ac9f1e769524652ea99de80180e8e564957a0aba08d54` | `BD_EVE_4K_Release_20210823_V104_rev943_USB update.bin` |
| ES07D03 104 | Package | `062997d8e07b5e72cfd7a53a755dfd2a94fcb51118def84bb23cc6110f721934` | `spectrum_es07d03_fw_104.zip` |
| ES07D03 105 | Firmware image | `536d94f761d84fa7d8b616dbf5442b81a2d470f2cb7112cba213bc4fbd10add9` | `BD_EVE_4K_Release_20211126_V105_rev957_USB update.bin` |
| ES07D03 105 | Package | `d95de1784ceb799e92ea5cffaf7acf1aae0a64011f4915bab61e47b464d07cca` | `spectrum_es07d03_scaler_fw_105.zip` |
| ES07D03 106 | Firmware image | `199bb51c3d31023ffb37542acc250af4bd66cc7059f9a221697ce9c6c5b27ab1` | `BD_EVE_4K_Release_20220216_V106_rev988_USB update.bin` |
| ES07D03 106 | Package | `f0040fd38cb1785afbf02ec742f8c424b4aaebdeff9a7bffb97f797df7176f91` | `spectrum_es07d03_scaler_fw_106.zip` |
| ES07D03 107 | Firmware image | `ccf83898548ce7cc608ac095571c9520944fed5392684604c681c5f4a8f96180` | `BD_EVE_4K_Release_20220525_V107_rev1067_USB update.bin` |
| ES07D03 107 | Package | `33ce09e0a93f4bab955727801fd74f05923130bbcbc2dbc8c2f5dc3b42e391c5` | `spectrum_es07d03_scaler_fw_107.zip` |
| ES07D03 108 | Firmware image | `136d982c65f8c7615c6f5dd4adc6f9bfa8226f1f877e6e6dcff3d7bb28591757` | `ES07D03_V108_rev1148_USB update.bin` |
| ES07D03 108 | Package | `06eafe9eb83a117a22002832efce255902ccdccefae07a20e5ed44b2d11a19f8` | `spectrum_one_es07d03_scaler_fw_108.zip` |
| ES07D03 Beta01 rev1149 | Firmware image | `bf394e15b209dc739d77b9e5a3217e1639de08eafe6ea8acc9d92a6d545299b3` | `ES07D03_Beta01_rev1149_USB_update.bin` |
| ES07D03 Beta01 rev1149 | Package | `07c1901344205152f1a958b3f5d738fb1251729ff5558c8436d00bacef95a957` | `spectrum_es07d03_scaler_fw_1149_Beta01.zip` |
| ES07D03 Beta02 rev1169 | Firmware image | `ac2299e193b0f647de456a5e7cfe7a971864dc2fb5eeac72e1cde298810b448d` | `ES07D03_Beta02_rev1169_USB_update.bin` |
| ES07D03 Beta02 rev1169 | Package | `aac4ed75201336a0500c3ca9210e849d4ba822303eec2e30301f3fae8c73299c` | `spectrum_es07d03_scaler_fw_1169_Beta02_2.zip` |
| ES07D03 Beta 03 | Firmware image | `d9be1e1c7aad81813faa7490a200fe6cfb83d0f371169f4ff94b829ea64c5ce3` | `ES07D03_Beta03_rev1169-E771_USB_update.bin` |
| ES07D03 Beta 03 | Package | `b227596f273214f00de3176f40fdbbd97d0d6e5216cb1fd02f6bf63b14772db0` | `spectrum_one_es07d03_scaler_fw_1169-Beta03.zip` |
| ES07D03 USB Firmware v.17.02 | Package for the USB chip | `c734affb14d5ca50756beba91d7c511d76f52e91dbc986d9a1d0cbb0dcbca7fa` | `spectrum_es07d03_usb_fw_06A4-0A.89.17.02.zip` |
| ES07DC9 100 | Firmware image | `435b473e32b26430c418a5ec45148cd1ba2a7465aba85c38270d52f58063fd4b` | `ES07DC9_V100_rev1056_USB_update.bin` |
| ES07DC9 100 | Package | `7af9094cc8f3e0beaa08dc0629477ea4d570dd2962119de6dfdd829979f7f896` | `spectrum_es07dc9_scaler_fw_100.zip` |
| ES07DC9 101 | Firmware image | `0b5d8350af9997e35b8591b4d5585ae859988129b72b4e7b8d55a3ab68ea56a9` | `ES07DC9_V101_rev1148_USB update.bin` |
| ES07DC9 101 | Package | `8a09f42099596e3d5f90451db562c0a9fd7c79ba7fa77a7875eb9462db4a7cd9` | `spectrum_one_es07dc9_scaler_fw_101.zip` |

<!-- end generated: dough-spectrum-one -->

## Other chips, only identified

`mstarfw` recognises these, but nothing more: they are for scalers of another maker, or of a kind the tools do not read.

### Dough Spectrum Black

Probably a Realtek chip. [Product page](https://dough.tech/products/spectrum-black). The package for `ES07E91` that
is called 1.0.13 holds an image that says 1.0.17 of itself.

<!-- begin generated: dough-spectrum-black -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| ES07E91 1.0.6 | Firmware image | `96050da83c44a84f210af904ea5422708b319942073ff2b6a40415ed8ceaa4f4` | `dough_es07e91_v1.0.6_USB-update.bin` |
| ES07E91 1.0.6 | Package | `e573a4f2ba3ba36470c83f59bfaf88f543810f3fc028769c76bf4e234910c8e6` | `spectrum_black_es07e91_scaler_fw_1006.zip` |
| ES07E91 1.0.13 | Package | `7f4ed3ec9c68f89ba7add19325da975a8a539954e9415f5a7a2daa9927d13ef6` | `spectrum_black_es07e91_scaler_fw_1013.zip` |
| ES07E91 1.0.14 | Firmware image | `15264923fad40f21deff5c25554382a3af89284e96760c702214e02a526f7446` | `dough_es07e91_v1.0.14_USB-update.bin` |
| ES07E91 1.0.14 | Package | `742e716ce4a2d3ce26095f9140ee5a6b6fe39b78620c83cacaa23ef06333e6c6` | `spectrum_black_es07e91_scaler_fw_1014.zip` |
| ES07E91 1.0.16 | Firmware image | `b452a95c3a0864e758f9d8fc371d0f1b543b6078986e01ea3107b7da5be194a2` | `dough_es07e91_v1.0.16_USB-update.bin` |
| ES07E91 1.0.16 | Package | `3a8342bcd5345d16bf541ef9171ffc93af8d787776df317cef0488bb52128264` | `spectrum_black_es07e91_scaler_fw_1016.zip` |
| ES07E91 1.0.17 | Firmware image | `97a60bfc28cdc82a5ab0da557b311b2a5ad63ba6c7544748013bf02e0fd175ce` | `dough_es07e91_v1.0.17_USB-update.bin` |
| ES07E91 1.0.17 | Firmware image | `9b5d1fb5483415d7e65c5dd72633f2e2abdf06bb32ac636cd14d1953b8df3cf3` | `dough_es07e91_v1.0.13_USB-update.bin` |
| ES07E91 1.0.17 | Package | `f5853d82a025a3ffa17e17275d80afd585ab678aec73379c110aba1db3f48213` | `spectrum_black_es07e91_scaler_fw_1017.zip` |
| ES07E91 1.0.19 | Firmware image | `c54e56344cf286648603514900ec63fdddad20409a931e5886f09e5b67fdcb5f` | `dough_es07e91_v1.0.19_USB-update.bin` |
| ES07E91 1.0.19 | Package | `1e51bd2ade0f3e6ae800f52de3d63710cfbf1f31e1e7cd7ead402c7ba8560e58` | `spectrum_black_es07e91_scaler_fw_1019.zip` |
| ES07EF5 1.0.14 | Firmware image | `9e50e7902f38d1e054f99063cfc306d0b87fdbe9536e2e74a8fda22195945ae2` | `dough_es07ef5_v1.0.14_USB-update.bin` |
| ES07EF5 1.0.14 | Package | `67a5c5e21c8ddbbc3c425f9cb461c05ebfd0f7ebabca749a8027167e70b941f5` | `spectrum_black_es07ef5_scaler_fw_1014.zip` |
| ES07EF5 1.0.16 | Firmware image | `c96b114a17e06143f0b4f321f36b8c218e1c91ed9015d48288dee0020eba2a99` | `dough_es07ef5_v1.0.16_USB-update.bin` |
| ES07EF5 1.0.16 | Package | `90037f7132777c447db5fe27099dc26e4259cb737a5c429f8e9f4febdf0e486f` | `spectrum_black_es07ef5_scaler_fw_1016.zip` |
| ES07EF5 1.0.17 | Firmware image | `fbc10d1e6539cdb62abd7fd464becaf6526bc50933f59fdac6c37a30e7d51b43` | `dough_es07ef5_v1.0.17_USB-update.bin` |
| ES07EF5 1.0.17 | Package | `3adcfe133103111e2660c2a34f515d50caa8bb91846e360a59f19f1d50df197e` | `spectrum_black_es07ef5_scaler_fw_1017.zip` |
| ES07EF5 1.0.19 | Firmware image | `b92d11b588f13186bebdb832e4b5d0367c42726b64bf2b16ec4990a7aa05b4c9` | `dough_es07ef5_v1.0.19_USB-update.bin` |
| ES07EF5 1.0.19 | Package | `8ee8101929631d7dd2f31b248c93affdf3a5c57ae42020bb0246515159850cf8` | `spectrum_black_es07ef5_scaler_fw_1019.zip` |
| ES07EFB 1.0.14 | Firmware image | `bce160dab0486d786a8986f932cdae5ebfd18d344baf61b51c7f407d681dc7ae` | `dough_es07efb_v1.0.14_USB-update.bin` |
| ES07EFB 1.0.14 | Package | `60ce610445b3c67f89dca9b93124adc410b439df2d1d220707586c9ef3b1fc0c` | `spectrum_black_es07efb_scaler_fw_1014.zip` |
| ES07EFB 1.0.16 | Firmware image | `0f820659f1ef1b7bd3bf2f118b384db3d34ffab4507845739691e1c4f4bde55f` | `dough_es07efb_v1.0.16_USB-update.bin` |
| ES07EFB 1.0.16 | Package | `21812293fb6365b6e92579f9b55237dd9c7b189a6a20a710e3cb7d7ae58ce649` | `spectrum_black_es07efb_scaler_fw_1016.zip` |
| ES07EFB 1.0.17 | Firmware image | `c4eab5ebb070e7d073497746378f9b00cc21e17d7a128d89c787d66341f92fc7` | `dough_es07efb_v1.0.17_USB-update.bin` |
| ES07EFB 1.0.17 | Package | `1836c7589ecca4e7fa17da50fba7bc52c43fd5440f2695bdd1a1b4dfbd60bc18` | `spectrum_black_es07efb_scaler_fw_1017.zip` |
| ES07EFB 1.0.19 | Firmware image | `b8f861c600be4caf2c15f3966e59a5f99e83d93ae445eb2a5e290d15bdbcb95d` | `dough_es07efb_v1.0.19_USB-update.bin` |
| ES07EFB 1.0.19 | Package | `55e5c4ecebbafbf9cd6aa8c989fd72273ab37f999ddecc9e118459cacf73964c` | `spectrum_black_es07efb_scaler_fw_1019.zip` |
| ES07EFE 1.0.13 | Firmware image | `9e1c93fb847531098f6011492ccb45a4a6e341a213f5845006b686293b6fb41b` | `dough_es07efe_v1.0.13_USB-update.bin` |
| ES07EFE 1.0.13 | Package | `5290c37c81f6903652ed509255baeb7bf0fe8eb9d3286aba30c09af0d97ca9a7` | `spectrum_black_es07efe_scaler_fw_1013.zip` |
| ES07EFE 1.0.14 | Firmware image | `17b28010b7f8ae4b00cc8c097d31d5673bd321bff1892550ba4551b3bfe455fa` | `dough_es07efe_v1.0.14_USB-update.bin` |
| ES07EFE 1.0.14 | Package | `82fc1c7a5204b2fa2cf783bb4ee872358c71f3b07db3c04ee4d5f4d44129d8d3` | `spectrum_black_es07efe_scaler_fw_1014.zip` |
| ES07EFE 1.0.16 | Firmware image | `c8615dae1d88c98aa1a427669efec7a37d033f3e1e7e27eca3b5ce5121192bb9` | `dough_es07efe_v1.0.16_USB-update.bin` |
| ES07EFE 1.0.16 | Package | `baa3099f2b6be0c2564ea5e096b36854c1b743409d2df2d76159059845439e6f` | `spectrum_black_es07efe_scaler_fw_1016.zip` |
| ES07EFE 1.0.17 | Firmware image | `2a806725741de3f7b444b2c0f64e842b0d8e67b452dc4775be018762a5e22db8` | `dough_es07efe_v1.0.17_USB-update.bin` |
| ES07EFE 1.0.17 | Package | `da772ab35a7caa00c30f462c80b53bad6598770050436e93ad084a915d0f8834` | `spectrum_black_es07efe_scaler_fw_1017.zip` |
| ES07EFE 1.0.19 | Firmware image | `e3eeedada1464cfb65b927ed2877ebbeffff0d59ba2d793f0c18ddf7cb8ebd40` | `dough_es07efe_v1.0.19_USB-update.bin` |
| ES07EFE 1.0.19 | Package | `bbf4f3a35c5ca68c3f429e57927819430716632c44547e099ca9bad9fbc9ae87` | `spectrum_black_es07efe_scaler_fw_1019.zip` |

<!-- end generated: dough-spectrum-black -->

### Dell U3818DW

A Realtek chip, named in the file.

<!-- begin generated: dell-u3818dw -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M3B106 | Firmware image | `1dea4cf69611874a15fffe747ab2f1ec78bf8ddf93c39238a7bcedcf923bff91` | `U3818DW_M3B106_20190523(ISP).UPG` |
| M3B106 | Package | `8b74e26ec4a7116a722d2983432403468243d40f84e8d02728bd57dedc3c7099` | `Dell_U3818DW_FWUpdate_M3B106_Windows.exe` |

<!-- end generated: dell-u3818dw -->

### Dell U2722DE

The chip is not named in the readable part of the file.

<!-- begin generated: dell-u2722de -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| M3T107 | Package | `ce611f87aedae5d9d9a71b6da51b123283e42751a365c3dc72972b9704aad9fc` | `Dell_U2722DE_FWUpdate_M3T107_Mac.pkg` |
| M3T107 | Update file with several images | `abc22ea3416bd627d5d1043c7deb11c287435f5ab780c49cfb87dc2ec29e8388` | `U2722DE_M3T107_PD1214_20230109.upg` |

<!-- end generated: dell-u2722de -->

### Dell XPS One 2720 (all-in-one computer)

Code for an 8051 only, from an older kind of scaler: [Firmwares looked at](../docs/firmwares.md).

<!-- begin generated: dell-xps-one-2720 -->

| Version | What | SHA-256 | File name |
| --- | --- | --- | --- |
| A00 | Firmware image | `7762d235e50ab383d53ed4ae75bcc2ac3f69377541fbb56303642d8e101e4506` | `PIRELLI.BIN` |
| A00 | Package | `e2c58d1359e81e8a96591b656fecc46164ecc31fcbf942598f4d969eb0dc3666` | `PL_SCFW-auto_ZPE.exe` |

<!-- end generated: dell-xps-one-2720 -->

---

The tables are written by `poetry run python scripts/gen_firmware_tables.py` from `catalog.json`.
