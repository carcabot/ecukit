<p align="center"><img src="assets/logo.png" alt="ecukit" width="520"></p>

# ecukit

A small command-line toolkit for raw binary files, built for working with ECU images: read and
edit bytes, compare two dumps, verify and fix checksums, detect or remove DTC codes, and apply DPF-off, EGR-off, immo-off and lambda-off edits. It is
pure Python (standard library only, no packages to install) and runs the same on Linux, macOS and
Windows. A small windowed app (`ecukit_gui.py`) wraps the common edits for people who do not want a
command line.

## Disclaimer

ecukit is intended for research, education and motorsport/off-road use. Modifying the ECU of a road
vehicle may be illegal in your jurisdiction and can void your warranty, damage your engine, or make
your vehicle non-compliant with emissions regulations. The signature edits are reconstructed from
real files and are not guaranteed correct. You are solely responsible for how you use this software.

A word on security: tuning software is a frequent target for malware. Download releases only from
the official repository at https://github.com/carcabot/ecukit/releases.

## Requirements

Python 3.8 or newer. Nothing else. The windowed app also needs Tk (bundled with python.org builds
and in most distributions as `python3-tk`); the prebuilt downloads need nothing installed.

- Linux / macOS: `python3 ecukit.py ...`
- Windows: `py ecukit.py ...`

The examples below use `ecukit.py`; on Windows replace `python3` with `py`.

## Download (no command line)

The [releases page](https://github.com/carcabot/ecukit/releases) has a ready-to-run app for Windows,
macOS and Linux. Open it, pick your language, open a `.bin` or `.ori` file, and it shows in plain
words what it can do (repair checksum, DPF off, EGR off, immo off, remove fault codes). Each action
writes a new, checksum-corrected file next to the original and never changes the original. From
source, run `python3 ecukit_gui.py`.

## How it works, in one minute

Every command takes a file. Numbers (offsets, lengths) can be decimal (`4096`) or hex (`0x1000`).
The input file is never changed. Commands that produce a result write a brand-new file, and they
refuse to overwrite a file that already exists, so you cannot lose data by accident.

## Commands

### read: look at the bytes

```
$ python3 ecukit.py read original.bin --offset 0x1C0000 --length 32
001C0000  00 00 00 58 00 80 D5 50 00 03 E0 00 00 18 00 00  |...X...P........|
001C0010  31 30 33 37 33 38 33 30 36 30 50 34 37 35 41 41  |1037383060P475AA|
```

Left is the offset, middle is the hex, right is the printable text. Without `--offset`/`--length`
it dumps the whole file.

### compare: what changed between two files

```
$ python3 ecukit.py compare original.bin modified.bin
001D0540  1 bytes  03 -> 00
001D0620  3 bytes  0D 0E 0D -> 00 00 00
different: 4 bytes in the common area
```

Shows every range that differs, as `offset  count  old -> new`. Exit code is `0` if the files are
identical, `3` if they differ. This is the quickest way to see exactly what a tool changed.

### write: change specific bytes safely

```
$ python3 ecukit.py write original.bin patched.bin --offset 0x1D0540 --expect "03" --data "00"
patched.bin
```

Copies `original.bin` to `patched.bin` and sets the byte at `0x1D0540` from `03` to `00`. The
`--expect` value is a safety check: if the current byte is not `03`, nothing is written. `--expect`
and `--data` must be the same length, so the file size never changes. For several edits, run it in
turn, each starting from the previous result.

### find: locate a pattern

```
$ python3 ecukit.py find original.bin --hex "FA DE CA FE"
0003FFC0
0017FFFC
```

Prints the offset of every match. Use `--text "1037"` to search for ASCII text instead. Up to 1000
hits by default (`--limit`).

### info: a quick overview of a file

```
$ python3 ecukit.py info original.bin
size    2097152 (0x200000)
sha256  aa6be857...3ac9

blank runs of at least 256 bytes
  00000000-0003FFFF  262144 bytes of FF
  ...
text sequences of at least 8 characters
  001C0CBE  03G906016GD
  001C0CE4  R4 1,9L EDC
```

Shows the size, SHA-256, the long runs of `00`/`FF` (empty flash), and the readable ASCII strings.
Handy to identify an ECU file and spot its id block.

### decode / encode: Intel HEX and Motorola S-record

```
$ python3 ecukit.py decode dump.hex dump.bin        # HEX/S-record -> binary
$ python3 ecukit.py encode dump.bin dump.s19 --format srec --base 0x80000000
```

`decode` detects the format by content and checks every line checksum. `encode` does the reverse;
`--base` sets the address of the first byte.

### checksum / fixsum: Bosch EDC16 block checksums

```
$ python3 ecukit.py checksum original.bin
00040000-0017FFFF  OK   sum D01FE500, expected D01FE500
00180000-001BFFFF  OK   sum D01FE500, expected D01FE500
001C0000-001FDFFF  OK   sum D01FE500, expected D01FE500
3 of 3 blocks correct
```

`checksum` verifies the EDC16U1/U31/U34 block sums (the regions marked by `FA DE CA FE CA FE AF FE`).
After you edit a file the sum goes wrong:

```
$ python3 ecukit.py fixsum edited.bin fixed.bin
001C0000-001FDFFF  fixed  checksum at 001FDFFC: 9F9331E1 -> B1A13EE1  (sum BE11D800 -> D01FE500)
fixed.bin
```

`fixsum` writes a corrected copy. On a file that is not this EDC16 family, `checksum` says
"unknown format" instead of guessing.

### sum16: the 16-bit "Checksum Value"

```
$ python3 ecukit.py sum16 original.bin
00000000-000FFFFF  9854h
```

A simple 16-bit additive sum that some tools display as a "Checksum Value". By default it sums the
first 1 MiB; use `--offset` and `--length` for any range.

### dtc: list and remove fault codes

For Bosch ME7, EDC16U and EDC16CP images. First list what is there:

```
$ python3 ecukit.py dtc original.bin --type edc16u
757 DTC codes, 708 active:
  P0072
  P0101
  P0130  (off)
  ...
```

A code marked `(off)` has a zero fault-class byte: the ECU no longer stores or reports it.

Then remove one or more codes into a new file:

```
$ python3 ecukit.py dtc original.bin --type edc16u --remove P0101 --remove P0130 --out off.bin
DTC P0101 Removed
DTC P0130 Removed
off.bin
```

`--remove-all` removes every detected code. Removal writes `0x00` over each code's fault-class
byte; the input stays untouched. The code table itself is not erased, so a removed code is still
listed, now as `(off)`, and the active count drops. It does **not** recompute the checksum, so run `fixsum` on the
result afterwards. A code is written as `Pxxxx` or as a number. If the image does not match the
expected layout, it prints "DTC Codes Not Found" and changes nothing.

### detect: scan for known DPF/EGR signatures (read-only)

```
$ python3 ecukit.py detect original.bin
egr_edc16u1_t2  [egr/EGR off]  8x  P=2038211 (0x1F19C2) ...
  sig 0D 20 0B 40 09 90 07 C2  ->  [+7..+10]=03 5C 02 24 ...  (unvalidated)
3 rules matched
```

Searches for known DPF/EGR byte signatures and prints what they would change, without touching the
file. The rules are in `ecu_rules.json`. It also carries ECU-identification detectors (`id_*`, tool
`id`): byte strings that identify a file's ECU family, such as
`SIEMENS-`, `/EDC17`, `EDC16C39`, `DENSO`, `MAREL0100`, `MJD6`, `EDC15C7`, and the petrol markers
`ME7.5`, `ME2.8`, `MED911`. These name the ECU but never change bytes.

### dpf: apply the DPF-off edits

```
$ python3 ecukit.py dpf original.bin
6 byte edits from 2 rule(s), 6 change a value:
  dpf_off_a          0x012A46: 2C -> 00
  dpf_off_a          0x012A47: 02 -> 00
  dpf_off_a          0x012A4E: 99 -> FF
  dpf_off_a          0x012A4F: 19 -> FF
  dpf_off_b1         0x018C08: A2 -> 00
  dpf_off_b1         0x018C0D: 5A -> 00
ecukit: dry-run, nothing written. Add --out NEW --write to apply.

$ python3 ecukit.py dpf original.bin --out dpf_off.bin --write --fixsum
ecukit: wrote dpf_off.bin, checksum: 1/3 blocks corrected
dpf_off.bin
```

Applies the DPF-off edits: the calibration edit (signature S2, skipped when the S1 "already off"
marker is present) and the switch edit (first of signature S3 or S4). It prints every byte it would
change (offset, old, new) and, by default, writes nothing. Add `--out NEW --write` to write the
result to a new file, and `--fixsum` to also correct the EDC16 checksums in the same step (the edits
land inside a summed block, so without it the ECU rejects the file; otherwise run `fixsum` yourself).

### egr: apply the EGR-off edits

```
$ python3 ecukit.py egr original.bin --op "EGR off"
egr_edc16u1_t2: 8 matches, editing the first only (0x1E099C)
20 byte edits from 1 rule(s), 20 change a value:
  egr_edc16u1_t2     0x1E09A4: 00 -> 03
  ...
```

Same shape as `dpf`. Only rules whose byte writes were fully recovered are applied; the rest stay
detector-only and show up in `detect`. By default every applicable rule that matches is included;
narrow it with `--rule NAME` (repeatable) or `--op "EGR off"`. `--out NEW --write` and `--fixsum`
work as for `dpf`. When a signature matches more than once, only the first match is edited unless the
rule is one that patches every match.

Each rule carries a `status`: `validated` means it reproduces a real before/after pair byte for
byte, `unvalidated` means it is reconstructed from disassembly but not yet confirmed on a pair. By
default `dpf`, `egr` and `immo` apply only `validated` rules; add `--include-unvalidated` to also
apply the reconstructed ones. A patch rule can carry an `expect` guard (the original bytes it
replaces) and is skipped where the current bytes differ, so a signature that also occurs in an
unrelated file does not get edited by accident. Rules are mined from real original/modified pairs of
the same ECU family, so two cars that share a platform can share a rule; when a file matches several
rules, each edit is listed in the dry-run, and you can narrow to one method with `--rule` or `--op`.

### immo: apply the immo-off edits

```
$ python3 ecukit.py immo original.bin --op "Immo off"
immo_vw_med17: 1 matches, editing the first only (0x5624)
4 byte edits from 1 rule(s), 4 change a value:
  immo_vw_med17      0x005630: 00 -> 00  (unchanged)
  ...
```

Same shape as `egr`: dry-run unless `--out NEW --write`. Covers the EDC17 and MED17 immo-off edit
that writes `00 00 82 12` at a code location identified by its surrounding bytes, mined from several
real pairs (Citroen, Ford, VAG, VW Golf).

### lambda: apply the lambda/O2-off edits

```
$ python3 ecukit.py lambda original.bin
```

Same shape as `egr` and `immo`: dry-run unless `--out NEW --write`. The lambda/O2 edits cover petrol
ECUs (Bosch ME7, ME7.5, ME2.8, ME7.6.2, MED9.1.1). Their ECU markers are recognised by `detect`
today; the lambda patch rules are added as they are confirmed on real before/after pairs, so
`lambda` reports nothing to change until then.

## A typical workflow

```
python3 ecukit.py info car.bin                         # identify the file
python3 ecukit.py detect car.bin                       # see which DPF/EGR signatures are present
python3 ecukit.py dpf car.bin                          # dry-run: what DPF-off would change
python3 ecukit.py dpf car.bin --out step1.bin --write --fixsum   # apply and fix the checksum
python3 ecukit.py dtc step1.bin --type edc16u --remove P0101 --out step2.bin
python3 ecukit.py fixsum step2.bin final.bin           # fix the checksum again after the DTC edit
python3 ecukit.py compare car.bin final.bin            # confirm only the intended bytes changed
```

## Safety

The input file is never modified and outputs never overwrite an existing file. `dpf` and `egr` are a
dry-run unless you pass `--write`, and `dtc` only edits with `--remove`/`--remove-all`. After an
edit the ECU checksum must match again: `dpf` and `egr` can do it in the same step with `--fixsum`,
otherwise run `fixsum` yourself. The `detect`/`dpf`/`egr` signatures and the exact byte positions of
their edits are reconstructed and marked `unvalidated`: confirm a result against a known-good
reference (`ecukit compare`) before you write it to a real ECU. A wrong edit flashed to an ECU can
damage it.

Many "DPF off" / "EGR off" files from tools in the wild ship with the calibration block checksum
left uncorrected. `checksum` flags that block as `BAD` and `fixsum` repairs it by rewriting only the
4-byte checksum word, so run one of them before you flash a file you did not checksum yourself.

## Exit codes

`0` success, `1` error (file, range, `--expect`), `2` bad arguments, `3` files differ (`compare`) /
wrong sums (`checksum`) / nothing found (`find`, `detect`, `dtc`, `dpf`, `egr`, `immo`, `lambda`), `130` interrupted.

## Tests

```
python3 -m unittest
```
