# ecukit

A small command-line toolkit for raw binary files, built for working with ECU images: read and
edit bytes, compare two dumps, verify and fix checksums, and detect or remove DTC codes. It is
pure Python (standard library only, no packages to install) and runs the same on Linux, macOS and
Windows.

## Requirements

Python 3.8 or newer. Nothing else.

- Linux / macOS: `python3 ecukit.py ...`
- Windows: `py ecukit.py ...`

The examples below use `ecukit.py`; on Windows replace `python3` with `py`.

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
757 DTC codes:
  P0072
  P0101
  P0130
  ...
```

Then remove one or more codes into a new file:

```
$ python3 ecukit.py dtc original.bin --type edc16u --remove P0101 --remove P0130 --out off.bin
DTC P0101 Removed
DTC P0130 Removed
off.bin
```

`--remove-all` removes every detected code. Removal writes `0x00` over each code's fault-class
byte; the input stays untouched. It does **not** recompute the checksum, so run `fixsum` on the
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
file. The rules are in `ecu_rules.json`.

## A typical workflow

```
python3 ecukit.py info car.bin                         # identify the file
python3 ecukit.py dtc car.bin --type edc16u            # see the DTC codes
python3 ecukit.py dtc car.bin --type edc16u --remove P0101 --out step1.bin
python3 ecukit.py fixsum step1.bin final.bin           # fix the checksum
python3 ecukit.py compare car.bin final.bin            # confirm only the intended bytes changed
```

## Safety

The input file is never modified and outputs never overwrite an existing file. No command
recomputes an ECU checksum automatically after an edit, so run `fixsum` yourself when the ECU needs
it. The `detect` signatures and the exact byte positions of edits are reconstructed and marked
`unvalidated`: confirm a result against a known-good reference before you write it to a real ECU. A
wrong edit flashed to an ECU can damage it.

## Exit codes

`0` success, `1` error (file, range, `--expect`), `2` bad arguments, `3` files differ (`compare`) /
wrong sums (`checksum`) / nothing found (`find`, `detect`, `dtc`), `130` interrupted.

## Tests

```
python3 -m unittest
```
