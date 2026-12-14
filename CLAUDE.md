# CLAUDE.md

## Licences

Details in [docs/licensing.md](docs/licensing.md).

- New files of ours get one comment line with the SPDX licence identifier `GPL-2.0-only` (see docs/licensing.md for the comment style) and no copyright line: `COPYING` states "Leon Weber and contributors" once.
- Sources copied onto the flash byte for byte, and new patch directories, go into `tools/spdx_check.list` instead.
- Vendor and imported files keep their headers untouched; list the driver's in `drivers/rtl8192cd/LICENSING`. Never claim GPL where the file's header doesn't say it: use `LicenseRef-Realtek-unspecified`.
- A new licence means a `LICENSES/<name>` file without an extension, named like OpenWrt's (`GPL-2.0`, `MIT`), with their preamble (`Valid-License-Identifier` for every form, `SPDX-URL`, `Usage-Guide`, `License-Text`).
- `python3 -I tools/spdx_check.py` must pass before pushing.
- No vendor firmware file names or ISP firmware build names anywhere; the leak guard (`tools/leak_guard.py`) enforces it.
