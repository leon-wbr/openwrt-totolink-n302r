# Licensing rules

The repository is provided under GPL-2.0-only, as `COPYING` says; patches carry the licence of the project they patch, and parts of `drivers/rtl8192cd/` have other terms. This page says how each file states its licence. It follows the kernel's [licensing rules](https://docs.kernel.org/process/license-rules.html) and OpenWrt's `LICENSES/`, as far as this repository needs them, and `tools/spdx_check.py` checks the result as the kernel's `scripts/spdxcheck.py` does.

## Our own files

Each source file states its licence with an SPDX identifier, in a comment on the first line that can hold one: the first line of most files, the second line of scripts that start with `#!`.

```
C source, .dts:        // SPDX-License-Identifier: GPL-2.0-only
C header:              /* SPDX-License-Identifier: GPL-2.0-only */
shell, Python, Make:   # SPDX-License-Identifier: GPL-2.0-only
```

The identifier is an SPDX expression: one identifier, or several joined with `AND`, `OR` or `WITH`, each of them a `Valid-License-Identifier` of a file in `LICENSES/`. Use the `-only` and `-or-later` forms, as OpenWrt and the kernel do in new files; `LICENSES/GPL-2.0` lists the old `GPL-2.0` and `GPL-2.0+` too, so the files we patch keep passing.

There are no copyright lines in the files. `COPYING` states the copyright once, as "Leon Weber and contributors", for every file of ours.

Documentation, configuration and data files get no header. Sources that are copied onto the router's flash byte for byte (`openwrt/feed/*/files/`, base-files) get none either: they are listed with their licence in `tools/spdx_check.list`, as are the patch directories.

## Vendor and imported files

Files we took from others keep their headers untouched: no SPDX lines are added to them. For Realtek's driver, `drivers/rtl8192cd/LICENSING` lists each file with the licence its own header states, and its copyright holder. A file whose header grants no licence takes the licence Realtek states in its own published copies of that file: a copy with a header that matches it nearly line for line, or, for the halmac and phydm libraries, an identical copy in a Realtek release whose later revisions carry the header ([evidence](provenance.md#licence-evidence)). Otherwise it is `LicenseRef-Realtek-unspecified`, never GPL by assumption, and the Wi-Fi firmware is `LicenseRef-Realtek-firmware`.

## The Realtek driver

`drivers/rtl8192cd/` is Realtek's driver, from Realtek's GPL SDK, and it declares itself GPL to the kernel.

- About a third of its files carry a GPL version 2 header.
- Another third carry none, but Realtek publishes the same files with that header elsewhere (its halmac and phydm libraries, power sequences and register tables), so they are GPL version 2 too ([evidence](provenance.md#licence-evidence)).
- The rest, among them the WlanHAL core, carry only a Realtek copyright line or nothing, and no licensed copy was found. They are marked [unspecified](../LICENSES/LicenseRef-Realtek-unspecified), not GPL. If Realtek objected, this directory is the part that would come out.
- The Wi-Fi firmware files in `drivers/rtl8192cd/WlanHAL/Data/8192E/` are redistributed as shipped in Realtek's SDK, without a licence statement of their own. They are not the firmware in linux-firmware ([note](../drivers/rtl8192cd/WlanHAL/Data/8192E/FIRMWARE.md), [marking](../LICENSES/LicenseRef-Realtek-firmware)).

## Licence texts

`LICENSES/` holds one file per licence, named like OpenWrt's and the kernel's (`GPL-2.0`, `MIT`), without an extension. Each starts with their preamble:

- `Valid-License-Identifier:` once for every identifier the file covers (for the GPL, the `-only` and `-or-later` forms and the old ones);
- `SPDX-URL:`, the licence's page on spdx.org (not for `LicenseRef-*` texts);
- `Usage-Guide:`, saying when and how to use the licence;
- `License-Text:`, followed by the text itself.

Where OpenWrt or the kernel has the licence, the file is theirs word for word; otherwise it is written in the same shape.

## Check

```
python3 -I tools/spdx_check.py
```

It fails if an SPDX line isn't a valid expression or names an identifier that no `LICENSES/` file lists, if a source of ours has no SPDX line and isn't in `tools/spdx_check.list`, if a driver file has neither an SPDX line nor an entry in `drivers/rtl8192cd/LICENSING`, if a listing line matches no file, or if a `LICENSES/` file is used by nothing. The `licences` job in `.github/workflows/ci.yml` runs it; run it before pushing.
