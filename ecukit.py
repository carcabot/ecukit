#!/usr/bin/env python3
"""ecukit: read, write and compare hex for binary files. Python standard library only."""
import argparse
import hashlib
import os
import re
import struct
import sys
import tempfile
import time

CHUNK = 64 * 1024  # multiple of 16
ASCII = "".join(chr(b) if 32 <= b < 127 else "." for b in range(256))


def number(text):
    try:
        value = int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid number: {text} (examples: 256, 0x100)")
    if value < 0:
        raise argparse.ArgumentTypeError("value cannot be negative")
    return value


def hex_bytes(text):
    try:
        data = bytes.fromhex(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'invalid hex bytes: {text!r} (example: "FF 00")')
    if not data:
        raise argparse.ArgumentTypeError("missing bytes")
    return data


def progress(done, total, started):
    eta = (time.monotonic() - started) / done * (total - done)
    line = f"{done}/{total} bytes ({100 * done // total}%) ETA {eta:.0f}s"
    tty = sys.stderr.isatty()
    print(f"\r{line}   " if tty else line, end="" if tty else "\n", file=sys.stderr, flush=True)


def read(path, offset, length):
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        if offset > size:
            raise ValueError(f"offset 0x{offset:X} is past the end of file (0x{size:X} bytes)")
        total = size - offset if length is None else length
        if offset + total > size:
            raise ValueError(f"requested range runs past the end of file (0x{size:X} bytes)")
        print(f"ecukit: {path}, {total} bytes from 0x{offset:X}", file=sys.stderr, flush=True)
        f.seek(offset)
        # on a terminal, progress would mix with the data
        show = not sys.stdout.isatty()
        started = last = time.monotonic()
        done, shown = 0, False
        while done < total:
            data = f.read(min(CHUNK, total - done))
            if not data:
                raise ValueError("file shrank while reading")
            lines = []
            for i in range(0, len(data), 16):
                row = data[i:i + 16]
                text = row.decode("latin-1").translate(ASCII)
                lines.append(f"{offset + done + i:08X}  {row.hex(' ').upper():<47}  |{text}|\n")
            sys.stdout.write("".join(lines))
            done += len(data)
            now = time.monotonic()
            if show and now - last >= 1:
                progress(done, total, started)
                last, shown = now, True
        sys.stdout.flush()
        if shown and sys.stderr.isatty():
            print(file=sys.stderr)


class Ticker:
    """Progress on stderr, at most once a second."""

    def __init__(self, total):
        self.total, self.started, self.shown = total, time.monotonic(), False
        self.last = self.started

    def update(self, done):
        now = time.monotonic()
        if done and now - self.last >= 1:
            progress(done, self.total, self.started)
            self.last, self.shown = now, True

    def end(self):
        if self.shown and sys.stderr.isatty():
            print(file=sys.stderr)


def write(src, dst, offset, expect, data):
    """Copy src to dst (a new file) and replace the bytes at offset."""
    if len(expect) != len(data):
        raise ValueError(f"--expect has {len(expect)} bytes, --data has {len(data)}; "
                         "they must be equal, the file size does not change")
    if os.path.lexists(dst):
        raise ValueError(f"{dst} already exists, choose another name")
    with open(src, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        if offset + len(data) > size:
            raise ValueError(f"range runs past the end of file (0x{size:X} bytes)")
        f.seek(offset)
        found = f.read(len(expect))
        if found != expect:
            raise ValueError(f"at 0x{offset:X} the bytes are {found.hex(' ').upper()}, "
                             f"not {expect.hex(' ').upper()}; nothing written")
        print(f"ecukit: {src} -> {dst}, {len(data)} bytes at 0x{offset:X}, "
              f"{size} total", file=sys.stderr, flush=True)
        f.seek(0)
        fd, tmp = tempfile.mkstemp(prefix="ecukit-", dir=os.path.dirname(os.path.abspath(dst)))
        try:
            ticker, done = Ticker(size), 0
            with os.fdopen(fd, "w+b") as out:
                while block := f.read(CHUNK):
                    out.write(block)
                    done += len(block)
                    ticker.update(done)
                ticker.end()
                out.seek(offset)
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
                out.seek(offset)
                if out.read(len(data)) != data or out.seek(0, os.SEEK_END) != size:
                    raise ValueError("post-write verification failed")
            os.chmod(tmp, os.stat(src).st_mode & 0o666 | 0o200)
            if os.path.lexists(dst):
                raise ValueError(f"{dst} appeared meanwhile, not overwriting it")
            os.replace(tmp, dst)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    print(dst)


def compare(a, b):
    """Print the differing ranges. Returns True if the files are identical."""
    with open(a, "rb") as fa, open(b, "rb") as fb:
        sa, sb = fa.seek(0, os.SEEK_END), fb.seek(0, os.SEEK_END)
        fa.seek(0), fb.seek(0)
        common = min(sa, sb)
        print(f"ecukit: comparing {a} ({sa} bytes) with {b} ({sb} bytes)",
              file=sys.stderr, flush=True)
        ticker, pos, count = Ticker(common), 0, 0
        start, old, new = None, bytearray(), bytearray()

        def flush():
            print(f"{start:08X}  {len(old)} bytes  {preview(old)} -> {preview(new)}")

        while pos < common:
            n = min(CHUNK, common - pos)
            da, db = fa.read(n), fb.read(n)
            if len(da) != n or len(db) != n:
                raise ValueError("a file shrank while reading")
            if da == db:
                if start is not None:
                    flush()
                    start = None
            else:
                for i, (x, y) in enumerate(zip(da, db)):
                    if x != y:
                        if start is None:
                            start, old, new = pos + i, bytearray(), bytearray()
                        old.append(x)
                        new.append(y)
                        count += 1
                    elif start is not None:
                        flush()
                        start = None
            pos += n
            ticker.update(pos)
        ticker.end()
        if start is not None:
            flush()
        if sa != sb:
            print(f"different sizes: {sa} and {sb} bytes")
        same = sa == sb and count == 0
        print("identical 1:1" if same else f"different: {count} bytes in the common area")
        return same


# Bosch EDC16 checksum format (EDC16U1/U31/U34). A protected region is marked by
# FADECAFE CAFEAFFE at start+0x3C. The two big-endian dwords before the marker are
# the start and end addresses (inclusive) in ECU address space; the address base is
# derived from the marker always sitting at start+0x3C, so it works on 1 MB dumps
# (base 0x800000) too, not only 2 MB ones (base 0). The sum of all BE dwords over
# [start, end], including the checksum word, must equal GOOD_SUM. The checksum word is
# the last dword of the region (end+1-4); correction absorbs the difference into it.
# Cross-checked against the ZedSuite edc16-checksum.ts implementation.
MARK = bytes.fromhex("FADECAFECAFEAFFE")
MARK_AT = 0x3C
REGION_ALIGN = 0x100
GOOD_SUM = 0xD01FE500


def regions(data):
    """Yield (start, end, csum) for each valid EDC16 region, end inclusive."""
    pos = data.find(MARK)
    while pos >= 0:
        start = pos - MARK_AT
        if start >= 0:
            start_addr, end_addr = struct.unpack_from(">II", data, pos - 8)
            end = start + (end_addr - start_addr)  # the base cancels out; see the comment
            # reject markers that occur by chance in data: coherent, aligned bounds
            if (0 <= start < end < len(data) and start % REGION_ALIGN == 0
                    and (end + 1) % REGION_ALIGN == 0 and (end + 1 - start) % 4 == 0):
                yield start, end, end + 1 - 4
        pos = data.find(MARK, pos + 1)


def block_sum(data, start, end):
    return sum(struct.unpack_from(f">{(end + 1 - start) // 4}I", data, start)) & 0xFFFFFFFF


def checksum(path):
    """Verify the 32-bit sum of each block. Does not modify or correct anything."""
    with open(path, "rb") as f:
        data = f.read()
    print(f"ecukit: checksum {path}, {len(data)} bytes", file=sys.stderr, flush=True)
    found, bad = 0, 0
    for start, end, _ in regions(data):
        found += 1
        total = block_sum(data, start, end)
        good = total == GOOD_SUM
        bad += not good
        print(f"{start:08X}-{end:08X}  {'OK' if good else 'BAD'}  "
              f"sum {total:08X}, expected {GOOD_SUM:08X}")
    if not found:
        raise ValueError("unknown format: no checksum blocks found, cannot verify")
    print(f"{found - bad} of {found} blocks correct")
    return bad == 0


def fixsum(src, dst):
    """Correct the EDC16 sums in a new copy. Never modifies src."""
    if os.path.lexists(dst):
        raise ValueError(f"{dst} already exists, choose another name")
    with open(src, "rb") as f:
        data = bytearray(f.read())
    regs = list(regions(data))
    print(f"ecukit: fixsum {src} -> {dst}, {len(data)} bytes, {len(regs)} blocks",
          file=sys.stderr, flush=True)
    if not regs:
        raise ValueError("unknown format: no checksum blocks found, correcting nothing")
    fixed = 0
    for start, end, csum in regs:
        total = block_sum(data, start, end)
        stored = struct.unpack_from(">I", data, csum)[0]
        if total == GOOD_SUM:
            print(f"{start:08X}-{end:08X}  already correct  sum {total:08X}", file=sys.stderr)
            continue
        new = (stored + (GOOD_SUM - total)) & 0xFFFFFFFF
        struct.pack_into(">I", data, csum, new)
        after = block_sum(data, start, end)
        if after != GOOD_SUM:  # safety net, should not happen
            raise ValueError(f"correction at {start:08X} failed, sum stayed {after:08X}")
        print(f"{start:08X}-{end:08X}  fixed  checksum at {csum:08X}: "
              f"{stored:08X} -> {new:08X}  (sum {total:08X} -> {after:08X})", file=sys.stderr)
        fixed += 1
    save_new(src, dst, [bytes(data)])
    print(f"ecukit: {fixed} fixed, {len(regs) - fixed} already correct", file=sys.stderr)
    print(dst)


def detect(path):
    """Search a file for known DPF/EGR signatures and show what they WOULD change.
    Read-only, modifies nothing. The rules live in ecu_rules.json next to ecukit."""
    rules = _load_rules()
    with open(path, "rb") as f:
        data = f.read()
    print(f"ecukit: detect {path}, {len(data)} bytes, {len(rules)} rules", file=sys.stderr, flush=True)
    print("WARNING: unvalidated rules reconstructed from disassembly. Confirm against a known-good "
          "reference before writing to an ECU.", file=sys.stderr)
    hits = 0
    for r in rules:
        sig = bytes.fromhex(r["sig"].replace(" ", ""))
        pos, offs = data.find(sig), []
        while pos >= 0:
            offs.append(pos)
            pos = data.find(sig, pos + 1)
        if offs:
            hits += 1
            locs = " ".join(f"P={o + 1} (0x{o:X})" for o in offs[:8])
            extra = " ..." if len(offs) > 8 else ""
            print(f"{r['name']:20} [{r['tool']}/{r['op']}]  {len(offs)}x  {locs}{extra}")
            print(f"  sig {r['sig']}  ->  {r['edits']}  ({r['status']})")
    if not hits:
        print("no known signature found in the file")
    else:
        print(f"{hits} rules matched")
    return 0 if hits else 3


_WARN_UNVALIDATED = (
    "WARNING: edits reconstructed from disassembly, not validated against known-good "
    "before/after pairs. Confirm the result (ecukit compare) against a reference save "
    "before writing to an ECU.")


def _rules_dir():
    """Where ecu_rules.json lives: the PyInstaller bundle dir when frozen, else
    the directory of this file."""
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _load_rules():
    """Read the signature/patch rules shipped next to ecukit."""
    import json
    with open(os.path.join(_rules_dir(), "ecu_rules.json"), encoding="utf-8") as f:
        return json.load(f)["rules"]


def _sig(rule):
    return bytes.fromhex(rule["sig"].replace(" ", ""))


def _find_all(data, sig):
    out, pos = [], data.find(sig)
    while pos >= 0:
        out.append(pos)
        pos = data.find(sig, pos + 1)
    return out


def _applicable(rule):
    return "patch" in rule or "zerofill" in rule


def _collect(data, name, rule, pos):
    """Edits for applying one rule at 0-based match start pos. The recovered code
    writes at buffer[P + delta] where P is the 1-based match position, so the
    0-based offset is pos + 1 + delta. A rule carries 'patch' ([delta, value]
    pairs), 'zerofill' ([start_delta, length], all zeros), or both. Returns
    [(name, off, old, new)]."""
    out = []
    for delta, value in rule.get("patch", []):
        off = pos + 1 + delta
        if 0 <= off < len(data):
            out.append((name, off, data[off], value))
    zf = rule.get("zerofill")
    if zf:
        start_delta, length = zf
        for i in range(length):
            off = pos + 1 + start_delta + i
            if 0 <= off < len(data):
                out.append((name, off, data[off], 0))
    return out


def _fix_in_place(data):
    """Correct every EDC16 block sum in the bytearray. Returns (fixed, blocks)."""
    regs = list(regions(data))
    fixed = 0
    for start, end, csum in regs:
        total = block_sum(data, start, end)
        if total == GOOD_SUM:
            continue
        stored = struct.unpack_from(">I", data, csum)[0]
        new = (stored + (GOOD_SUM - total)) & 0xFFFFFFFF
        struct.pack_into(">I", data, csum, new)
        if block_sum(data, start, end) != GOOD_SUM:
            raise ValueError(f"checksum correction at {start:08X} failed")
        fixed += 1
    return fixed, len(regs)


def _emit(path, out, write, do_fixsum, data, edits, label):
    """Shared tail for dpf/egr: show the diff, then dry-run or write a new file."""
    if not edits:
        print(f"no applicable {label} signature found, nothing to change")
        return 3
    changed = [e for e in edits if e[2] != e[3]]
    names = sorted({n for n, _, _, _ in edits})
    print(f"{len(edits)} byte edits from {len(names)} rule(s), "
          f"{len(changed)} change a value:")
    for name, off, old, new in edits:
        tail = "" if old != new else "  (unchanged)"
        print(f"  {name:18} 0x{off:06X}: {old:02X} -> {new:02X}{tail}")
    if not write:
        print(f"ecukit: dry-run, nothing written. Add --out NEW --write to apply.",
              file=sys.stderr)
        return 0
    if out is None:
        raise ValueError("writing needs --out <new file>")
    if os.path.lexists(out):
        raise ValueError(f"{out} already exists, choose another name")
    for _, off, _, new in edits:
        data[off] = new
    if do_fixsum:
        fixed, blocks = _fix_in_place(data)
        note = f", checksum: {fixed}/{blocks} blocks corrected"
    else:
        note = ", run 'fixsum' afterwards"
    save_new(path, out, [bytes(data)])
    print(f"ecukit: wrote {out}{note}", file=sys.stderr)
    print(out)
    return 0


def _apply_tool(path, tool, out, write, do_fixsum, only_rules, only_ops, include_unvalidated):
    """Apply a tool's rules (dpf, egr or immo). By default only 'validated' rules run
    (those that reproduce a real before/after pair); pass include_unvalidated to add
    the ones reconstructed from disassembly. Detector-only rules never apply. A rule
    may carry skip_if (skip when another rule's signature is present) and group (only
    the first matching rule in a group runs). Narrow with --rule or --op. Dry-run by
    default; pass --out NEW --write to write. Never modifies path."""
    allr = _load_rules()
    by_name = {r["name"]: r for r in allr}
    rules = [r for r in allr if r["tool"] == tool and _applicable(r)
             and (include_unvalidated or r.get("status") == "validated")]
    if only_rules:
        want = {x.lower() for x in only_rules}
        rules = [r for r in rules if r["name"].lower() in want]
    if only_ops:
        want = {x.lower() for x in only_ops}
        rules = [r for r in rules if r["op"].lower() in want]
    with open(path, "rb") as f:
        data = bytearray(f.read())
    print(f"ecukit: {tool} {path}, {len(data)} bytes, {len(rules)} applicable rule(s)",
          file=sys.stderr, flush=True)
    print(_WARN_UNVALIDATED, file=sys.stderr)
    edits, done_groups = [], set()
    for r in rules:
        skip = r.get("skip_if")
        if skip and skip in by_name and _sig(by_name[skip]) in data:
            print(f"{r['name']}: skipped, marker {skip} is present", file=sys.stderr)
            continue
        group = r.get("group")
        if group and group in done_groups:
            continue
        matches = _find_all(data, _sig(r))
        if not matches:
            continue
        expect = bytes.fromhex(r["expect"].replace(" ", "")) if r.get("expect") else None
        targets = matches if r.get("all") else matches[:1]
        if not r.get("all") and len(matches) > 1:
            print(f"{r['name']}: {len(matches)} matches, editing the first only "
                  f"(0x{matches[0]:X})", file=sys.stderr)
        applied = False
        for pos in targets:
            cand = _collect(data, r["name"], r, pos)
            if expect is not None and bytes(old for _, _, old, _ in cand) != expect:
                print(f"{r['name']}: signature at 0x{pos:X} but the bytes it would change "
                      f"do not match the reference, skipping", file=sys.stderr)
                continue
            edits += cand
            applied = True
        if group and applied:
            done_groups.add(group)
    return _emit(path, out, write, do_fixsum, data, edits, tool)


def dpf(path, out, write, do_fixsum, only_rules, only_ops, include_unvalidated):
    return _apply_tool(path, "dpf", out, write, do_fixsum, only_rules, only_ops,
                       include_unvalidated)


def egr(path, out, write, do_fixsum, only_rules, only_ops, include_unvalidated):
    return _apply_tool(path, "egr", out, write, do_fixsum, only_rules, only_ops,
                       include_unvalidated)


def immo(path, out, write, do_fixsum, only_rules, only_ops, include_unvalidated):
    return _apply_tool(path, "immo", out, write, do_fixsum, only_rules, only_ops,
                       include_unvalidated)


def lambda_off(path, out, write, do_fixsum, only_rules, only_ops, include_unvalidated):
    return _apply_tool(path, "lambda", out, write, do_fixsum, only_rules, only_ops,
                       include_unvalidated)


def _vbhex(b):
    """VB6/VB.NET Hex(): uppercase, WITHOUT leading zeros."""
    return format(b, "X")


def _pcode(code):
    """16-bit DTC code -> 'Pxxxx' text."""
    h = format(code, "X")
    return "P" + h.zfill(4) if len(h) <= 4 else h


def _dtc_detect(f, ecu):
    """Locate the DTC table for a Bosch ME7 / EDC16U / EDC16CP image. Returns
    (carb, manuf, flagsstart, lenth, entries), where entries is a list of
    (code_int, flag_addr). Raises ValueError on a wrong file size."""
    n = len(f)
    carb = manuf = flagsstart = temp = 0
    if ecu == "me7":
        if n not in (1048576, 524288):
            raise ValueError("wrong size for ME7 (must be 1 MiB or 512 KiB)")
        for i in range(0, n - 4):
            if f[i] == 1 and f[i + 1] == 0x7F and f[i + 2] == 0x00:
                flagsstart = i + 2; break
            if f[i] == 1 and f[i + 1] == 0x7F and f[i + 2] == 0x50 and f[i + 3] == 0x00:
                flagsstart = i + 3; break
            if f[i] == 1 and f[i + 1] == 0x7F and f[i + 2] == 0x0F and f[i + 3] == 0x00:
                flagsstart = i + 3; break
        for i in range(flagsstart, n - 9):
            if f[i] == 0x60 and f[i + 1] == 0x14 and f[i + 2] == 0x60 and f[i + 3] == 0x14:
                temp = i; break
        if temp > 8000:
            for i in range(temp, temp - 8000 - 1, -1):
                if f[i:i + 8] == b"\x00" * 8:
                    manuf = i; break
            for i in range(temp, temp + 8000 + 1):
                if f[i:i + 8] == b"\x00" * 8:
                    carb = i + 8; break
        big = False
        region = manuf
        lenth = round((carb - manuf) / 8) if (carb and manuf) else 0
    else:  # edc16u / edc16cp
        if n not in (1048576, 2097152):
            raise ValueError("wrong size for EDC16 (must be 1 MiB or 2 MiB)")
        if ecu == "edc16u":
            marker = bytes([6, 7, 6, 7, 6, 7, 6, 7])
            for num15 in range(0, n - 8, 2):
                if f[num15:num15 + 8] == marker:
                    j = 0
                    while f[num15 - 8 - j * 8] == 0:
                        j += 1
                    carb = num15 - j * 8; break
        else:  # edc16cp
            marker = bytes([5, 51, 5, 50, 5, 49, 0, 0])
            for num3 in range(0, n - 8, 2):
                if f[num3:num3 + 8] == marker:
                    carb = num3 - 48; break
        if carb:
            i = carb
            while i != n - 4:
                i += 1
                s = _vbhex(f[i]) + _vbhex(f[i + 1]) + _vbhex(f[i + 2]) + _vbhex(f[i + 3])
                if s == "0EC46EC" or s == "81D41748":
                    break
            flagsstart = i + 4
            manuf = round((flagsstart - carb) / 2 + carb)
        big = True
        region = carb
        lenth = round((manuf - carb) / 8) if (carb and manuf) else 0
    entries = []
    if carb > 0 and manuf > 0 and flagsstart > 0 and lenth > 0:
        num_off = 0
        for num in range(0, lenth * 16, 2):
            if region + num + 1 >= n:
                break
            code = (f[region + num] * 256 + f[region + num + 1]) if big \
                else (f[region + num] + f[region + num + 1] * 256)
            entries.append((code, flagsstart + num_off))
            if (num + 2) % 8 == 0:
                num_off += 1
            if num_off == lenth:
                num_off = 0
    return carb, manuf, flagsstart, lenth, entries


def _dtc_active(f, entries):
    """Codes whose fault-class byte is non-zero, i.e. still monitored by the ECU.
    Removal zeroes that byte and leaves the code table itself in place, so a
    switched-off code is still listed but is no longer in this set."""
    return {c for c, addr in entries if c != 0 and addr < len(f) and f[addr] != 0}


def dtc(path, ecu, removes, remove_all, out):
    """Detect and (optionally) remove DTC codes. Removal writes 0x00 to a code's
    fault-class byte; the code stays in the table and is listed as "(off)".
    Does not recompute the checksum (run fixsum afterwards)."""
    with open(path, "rb") as fh:
        f = fh.read()
    print(f"ecukit: dtc {path} ({ecu}), {len(f)} bytes", file=sys.stderr, flush=True)
    carb, manuf, flagsstart, lenth, entries = _dtc_detect(f, ecu)
    if not entries:
        print("DTC Codes Not Found")
        return 3
    print(f"carb 0x{carb:X}  manufacturer 0x{manuf:X}  flagsstart 0x{flagsstart:X}  "
          f"lenth {lenth}  ({len(entries)} entries)", file=sys.stderr)
    if not removes and not remove_all:
        active = _dtc_active(f, entries)
        uniq = sorted({c for c, _ in entries if c != 0})
        print(f"{len(uniq)} DTC codes, {len(active)} active:")
        for c in uniq:
            print(f"  {_pcode(c)}" + ("" if c in active else "  (off)"))
        return 0
    if out is None:
        raise ValueError("removal needs --out <new file>")
    if os.path.lexists(out):
        raise ValueError(f"{out} already exists, choose another name")
    data = bytearray(f)

    def want(code):
        if remove_all:
            return code != 0
        for r in removes:
            rr = r.upper()
            if rr.startswith("P") and _pcode(code) == rr:
                return True
            if not rr.startswith("P"):
                try:
                    if int(r, 0) == code:
                        return True
                except ValueError:
                    pass
        return False

    done = set()
    for code, addr in entries:
        if want(code) and addr < len(data):
            data[addr] = 0
            done.add(_pcode(code))
    save_new(path, out, [bytes(data)])
    for c in sorted(done):
        print(f"DTC {c} Removed")
    print(f"ecukit: {len(done)} codes removed, wrote {out}. Run 'fixsum' afterwards.",
          file=sys.stderr)
    print(out)
    return 0


def sum16(path, offset, length):
    """16-bit additive sum of the bytes in a range. This is the 'Checksum Value' shown
    by some tools: on 2 MiB EDC16 files it is the sum of the first 1 MiB (program bank),
    independent of edits in the calibration area."""
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        if offset > size:
            raise ValueError(f"offset 0x{offset:X} is past the end of file (0x{size:X} bytes)")
        end = size if length is None else min(offset + length, size)
        n = end - offset
        print(f"ecukit: sum16 {path}, {n} bytes from 0x{offset:X}", file=sys.stderr, flush=True)
        f.seek(offset)
        total, done, ticker = 0, 0, Ticker(n)
        while done < n:
            chunk = f.read(min(CHUNK, n - done))
            if not chunk:
                raise ValueError("file shrank while reading")
            total += sum(chunk)
            done += len(chunk)
            ticker.update(done)
        ticker.end()
    total &= 0xFFFF
    print(f"{offset:08X}-{end - 1:08X}  {total:04X}h")
    return total


def find(path, needle, limit):
    """Print the offsets, including overlapping matches. Returns True if found."""
    with open(path, "rb") as f:
        data = f.read()
    print(f"ecukit: searching {preview(needle)} in {path}, {len(data)} bytes",
          file=sys.stderr, flush=True)
    ticker, count, pos = Ticker(len(data)), 0, data.find(needle)
    while pos >= 0:
        if count == limit:
            print(f"ecukit: stopped at {limit} results, more follow; see --limit", file=sys.stderr)
            break
        print(f"{pos:08X}")
        count += 1
        ticker.update(pos)
        pos = data.find(needle, pos + 1)
    ticker.end()
    print(f"ecukit: {count} results", file=sys.stderr)
    return count > 0


MAX_IMAGE = 256 * 1024 * 1024


def parse_records(path):
    """Return (format, [(address, bytes)]) from an Intel HEX or S-record file."""
    blocks, kind, base, linear, ended, count = [], None, 0, True, False, 0
    size = os.path.getsize(path)
    print(f"ecukit: decoding {path}, {size} bytes", file=sys.stderr, flush=True)
    ticker, done = Ticker(size), 0

    def add(address, data):
        if not data:
            return
        if blocks and blocks[-1][0] + len(blocks[-1][1]) == address:
            blocks[-1][1].extend(data)
        else:
            blocks.append((address, bytearray(data)))

    with open(path, "rb") as f:
        for n, raw in enumerate(f, 1):
            done += len(raw)
            ticker.update(done)
            line = raw.strip()
            if not line:
                continue
            if ended:
                raise ValueError(f"line {n}: data after the end record")
            this = {b":": "Intel HEX", b"S": "S-record"}.get(line[:1])
            if this is None or kind not in (None, this):
                raise ValueError(f"line {n}: not {kind or 'Intel HEX or S-record'}")
            kind = this
            try:
                rec = bytes.fromhex(line[1 if kind == "Intel HEX" else 2:].decode("ascii"))
            except ValueError:
                raise ValueError(f"line {n}: invalid hex characters")
            if kind == "Intel HEX":
                if len(rec) < 5 or len(rec) != rec[0] + 5:
                    raise ValueError(f"line {n}: wrong length")
                if sum(rec) & 0xFF:
                    raise ValueError(f"line {n}: bad checksum")
                address, tag, data = int.from_bytes(rec[1:3], "big"), rec[3], rec[4:-1]
                sizes = {1: 0, 2: 2, 3: 4, 4: 2, 5: 4}
                if tag and (tag not in sizes or len(data) != sizes[tag]):
                    raise ValueError(f"line {n}: invalid type {tag:02X} record")
                if tag == 0:
                    limit = 0x100000000 - base if linear else 0x10000
                    if address + len(data) > limit:
                        raise ValueError(f"line {n}: data exceeds the address space")
                    add(base + address, data)
                elif tag == 1:
                    ended = True
                elif tag in (2, 4):
                    linear = tag == 4
                    base = int.from_bytes(data, "big") << (16 if linear else 4)
            else:
                tag = line[1:2].decode("latin-1")
                width = {"0": 2, "1": 2, "2": 3, "3": 4, "5": 2, "6": 3,
                         "7": 4, "8": 3, "9": 2}.get(tag)
                if width is None:
                    raise ValueError(f"line {n}: unknown type S{tag}")
                if len(rec) < width + 2 or len(rec) != rec[0] + 1:
                    raise ValueError(f"line {n}: wrong length")
                if sum(rec) & 0xFF != 0xFF:
                    raise ValueError(f"line {n}: bad checksum")
                address, data = int.from_bytes(rec[1:1 + width], "big"), rec[1 + width:-1]
                if tag in "123":
                    if address + len(data) > 1 << (8 * width):
                        raise ValueError(f"line {n}: data exceeds the address space")
                    add(address, data)
                    count += 1
                elif tag in "56" and address != count % (1 << (8 * width)):
                    raise ValueError(f"line {n}: {address} records declared, {count} found")
                elif tag in "789":
                    ended = True
    ticker.end()
    if not ended:
        raise ValueError("missing end record, the file looks truncated")
    if not blocks:
        raise ValueError("the file contains no data")
    return kind, sorted(blocks, key=lambda b: b[0])


def save_new(src, dst, chunks):
    """Write the chunks to a new file, which appears at dst only once complete."""
    fd, tmp = tempfile.mkstemp(prefix="ecukit-", dir=os.path.dirname(os.path.abspath(dst)))
    try:
        with os.fdopen(fd, "wb") as out:
            for chunk in chunks:
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, os.stat(src).st_mode & 0o666 | 0o200)
        if os.path.lexists(dst):
            raise ValueError(f"{dst} appeared meanwhile, not overwriting it")
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def decode(src, dst, fill):
    """Write the binary image; byte 0 corresponds to the lowest address."""
    if os.path.lexists(dst):
        raise ValueError(f"{dst} already exists, choose another name")
    kind, blocks = parse_records(src)
    start, end = blocks[0][0], blocks[0][0]
    for address, data in blocks:
        if address < end:
            raise ValueError(f"overlapping data at address 0x{address:X}")
        end = address + len(data)
    if end - start > MAX_IMAGE:
        raise ValueError(f"the image would be {end - start} bytes, over the {MAX_IMAGE} limit")
    image = bytearray([fill]) * (end - start)
    for address, data in blocks:
        image[address - start:address - start + len(data)] = data
    save_new(src, dst, [image])
    print(f"ecukit: {kind}, addresses {start:08X}-{end - 1:08X}, {len(image)} bytes, "
          f"{len(image) - sum(len(d) for _, d in blocks)} filled with {fill:02X}", file=sys.stderr)
    print(dst)


def ihex_line(address, tag, data=b""):
    rec = bytes([len(data)]) + address.to_bytes(2, "big") + bytes([tag]) + data
    return b":" + (rec + bytes([-sum(rec) & 0xFF])).hex().upper().encode() + b"\n"


def srec_line(tag, width, address, data=b""):
    rec = bytes([width + len(data) + 1]) + address.to_bytes(width, "big") + data
    return b"S%d" % tag + (rec + bytes([~sum(rec) & 0xFF])).hex().upper().encode() + b"\n"


def records(data, base, kind):
    """Generate the file lines, with at most 16 data bytes per line."""
    ticker, pos, count, high = Ticker(len(data)), 0, 0, 0
    last = base + len(data) - 1
    width = 2 if last <= 0xFFFF else 3 if last <= 0xFFFFFF else 4
    if kind == "srec":
        yield srec_line(0, 2, 0, b"ecukit")
    while pos < len(data):
        address = base + pos
        # lines align to 16, so they never cross a 64 KiB boundary
        row = data[pos:pos + 16 - address % 16]
        if kind == "srec":
            yield srec_line(width - 1, width, address, row)
        else:
            if address >> 16 != high:
                high = address >> 16
                yield ihex_line(0, 4, high.to_bytes(2, "big"))
            yield ihex_line(address & 0xFFFF, 0, row)
        pos += len(row)
        count += 1
        ticker.update(pos)
    if kind == "srec":
        if count <= 0xFFFFFF:
            yield srec_line(5, 2, count) if count <= 0xFFFF else srec_line(6, 3, count)
        yield srec_line(11 - width, width, 0)
    else:
        yield ihex_line(0, 1)
    ticker.end()


def encode(src, dst, kind, base):
    if os.path.lexists(dst):
        raise ValueError(f"{dst} already exists, choose another name")
    size = os.path.getsize(src)
    if not size:
        raise ValueError("the file is empty")
    if size > MAX_IMAGE:
        raise ValueError(f"the file is {size} bytes, over the {MAX_IMAGE} limit")
    if base + size > 1 << 32:
        raise ValueError("data exceeds the 32-bit address space")
    print(f"ecukit: {src} -> {dst}, {kind}, {size} bytes, "
          f"addresses {base:08X}-{base + size - 1:08X}", file=sys.stderr, flush=True)
    with open(src, "rb") as f:
        data = f.read()
    if len(data) != size:
        raise ValueError("the file changed while reading")
    save_new(src, dst, records(data, base, kind))
    print(dst)


def info(path, min_text, min_blank, limit):
    """Print the size, SHA-256, the 00 or FF runs and the ASCII strings."""
    with open(path, "rb") as f:
        data = f.read()
    print(f"ecukit: info {path}, {len(data)} bytes", file=sys.stderr, flush=True)
    print(f"size    {len(data)} (0x{len(data):X})")
    print(f"sha256  {hashlib.sha256(data).hexdigest()}")

    def section(title, pattern, describe):
        print(f"\n{title}")
        ticker, count = Ticker(len(data)), 0
        for m in re.finditer(pattern, data):
            if count == limit:
                print(f"  stopped at {limit}, more follow; see --limit")
                break
            print("  " + describe(m))
            count += 1
            ticker.update(m.end())
        ticker.end()
        if not count:
            print("  none")

    section(f"blank runs of at least {min_blank} bytes",
            b"\x00{%d,}|\xff{%d,}" % (min_blank, min_blank),
            lambda m: f"{m.start():08X}-{m.end() - 1:08X}  {m.end() - m.start()} bytes of "
                      f"{data[m.start()]:02X}")
    section(f"text sequences of at least {min_text} characters",
            b"[\x20-\x7e]{%d,}" % min_text,
            lambda m: f"{m.start():08X}  {m.group()[:200].decode('ascii')}"
                      + (" ..." if len(m.group()) > 200 else ""))


def preview(data, limit=16):
    return data[:limit].hex(" ").upper() + (" ..." if len(data) > limit else "")


def main(argv=None):
    p = argparse.ArgumentParser(prog="ecukit")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="print the bytes in hex, without modifying the file")
    r.add_argument("file")
    r.add_argument("--offset", type=number, default=0, help="start, e.g. 0x100")
    r.add_argument("--length", type=number, help="number of bytes; default to the end")
    w = sub.add_parser("write", help="write bytes into a new copy of the file")
    w.add_argument("input")
    w.add_argument("output", help="new file, must not exist")
    w.add_argument("--offset", type=number, required=True)
    w.add_argument("--expect", type=hex_bytes, required=True, help='current bytes, e.g. "4D 5A"')
    w.add_argument("--data", type=hex_bytes, required=True, help='new bytes, e.g. "FF 00"')
    c = sub.add_parser("compare", help="compare two files byte by byte")
    c.add_argument("a")
    c.add_argument("b")
    k = sub.add_parser("checksum", help="verify the block sums, no correction")
    k.add_argument("file")
    x = sub.add_parser("fixsum", help="correct the block sums into a new copy")
    x.add_argument("input")
    x.add_argument("output", help="new file, must not exist")
    dt = sub.add_parser("detect", help="search for known DPF/EGR signatures (read-only)")
    dt.add_argument("file")
    pf = sub.add_parser("dpf", help="apply DPF-off edits (dry-run unless --write)")
    pf.add_argument("file")
    pf.add_argument("--rule", action="append", default=[], metavar="NAME",
                    help="limit to these rule names; repeatable")
    pf.add_argument("--op", action="append", default=[], metavar="OP",
                    help='limit to these ops; repeatable')
    pf.add_argument("--out", help="new file for the result (required with --write)")
    pf.add_argument("--write", action="store_true", help="write the result; default is a dry-run")
    pf.add_argument("--fixsum", action="store_true", help="also correct the EDC16 checksums")
    pf.add_argument("--include-unvalidated", action="store_true",
                    help="also apply rules not yet confirmed on a before/after pair")
    eg = sub.add_parser("egr", help="apply EGR-off edits (dry-run unless --write)")
    eg.add_argument("file")
    eg.add_argument("--rule", action="append", default=[], metavar="NAME",
                    help="limit to these rule names; repeatable")
    eg.add_argument("--op", action="append", default=[], metavar="OP",
                    help='limit to these ops, e.g. "EGR off"; repeatable')
    eg.add_argument("--out", help="new file for the result (required with --write)")
    eg.add_argument("--write", action="store_true", help="write the result; default is a dry-run")
    eg.add_argument("--fixsum", action="store_true", help="also correct the EDC16 checksums")
    eg.add_argument("--include-unvalidated", action="store_true",
                    help="also apply rules not yet confirmed on a before/after pair")
    im = sub.add_parser("immo", help="apply immo-off edits (dry-run unless --write)")
    im.add_argument("file")
    im.add_argument("--rule", action="append", default=[], metavar="NAME",
                    help="limit to these rule names; repeatable")
    im.add_argument("--op", action="append", default=[], metavar="OP",
                    help='limit to these ops; repeatable')
    im.add_argument("--out", help="new file for the result (required with --write)")
    im.add_argument("--write", action="store_true", help="write the result; default is a dry-run")
    im.add_argument("--fixsum", action="store_true", help="also correct the EDC16 checksums")
    im.add_argument("--include-unvalidated", action="store_true",
                    help="also apply rules not yet confirmed on a before/after pair")
    la = sub.add_parser("lambda", help="apply lambda/O2-off edits (dry-run unless --write)")
    la.add_argument("file")
    la.add_argument("--rule", action="append", default=[], metavar="NAME",
                    help="limit to these rule names; repeatable")
    la.add_argument("--op", action="append", default=[], metavar="OP",
                    help='limit to these ops; repeatable')
    la.add_argument("--out", help="new file for the result (required with --write)")
    la.add_argument("--write", action="store_true", help="write the result; default is a dry-run")
    la.add_argument("--fixsum", action="store_true", help="also correct the EDC16 checksums")
    la.add_argument("--include-unvalidated", action="store_true",
                    help="also apply rules not yet confirmed on a before/after pair")
    dc = sub.add_parser("dtc", help="detect/remove DTC codes (Bosch ME7/EDC16)")
    dc.add_argument("file")
    dc.add_argument("--type", required=True, choices=["me7", "edc16u", "edc16cp"],
                    help="ECU type (Bosch ME7 / EDC16U / EDC16CP)")
    dc.add_argument("--remove", action="append", default=[], metavar="CODE",
                    help="code to remove (e.g. P0100 or numeric); repeatable")
    dc.add_argument("--remove-all", action="store_true", help="remove every code found")
    dc.add_argument("--out", help="new file for the result (required for removal)")
    g = sub.add_parser("sum16", help="16-bit additive sum of a range")
    g.add_argument("file")
    g.add_argument("--offset", type=number, default=0, help="start, default 0")
    g.add_argument("--length", type=number, default=0x100000,
                   help="number of bytes; default the first 1 MiB (program bank)")
    s = sub.add_parser("find", help="search for bytes or text and print the offsets")
    s.add_argument("file")
    what = s.add_mutually_exclusive_group(required=True)
    what.add_argument("--hex", type=hex_bytes, help='e.g. "FA DE CA FE"')
    what.add_argument("--text", help="UTF-8 text, case sensitive")
    s.add_argument("--limit", type=number, default=1000, help="default 1000")
    d = sub.add_parser("decode", help="convert Intel HEX or S-record to binary")
    d.add_argument("input")
    d.add_argument("output", help="new file, must not exist")
    d.add_argument("--fill", type=number, default=0xFF, help="fill byte for gaps, default 0xFF")
    e = sub.add_parser("encode", help="convert a binary to Intel HEX or S-record")
    e.add_argument("input")
    e.add_argument("output", help="new file, must not exist")
    e.add_argument("--format", choices=["ihex", "srec"], required=True)
    e.add_argument("--base", type=number, default=0, help="address of the first byte, default 0")
    n = sub.add_parser("info", help="size, SHA-256, blank runs and text")
    n.add_argument("file")
    n.add_argument("--min-text", type=number, default=8, help="default 8 characters")
    n.add_argument("--min-blank", type=number, default=256, help="default 256 bytes")
    n.add_argument("--limit", type=number, default=100, help="results per section, default 100")
    a = p.parse_args(argv)
    if a.cmd == "info" and not all(1 <= v <= 1 << 30 for v in (a.min_text, a.min_blank, a.limit)):
        p.error("--min-text, --min-blank and --limit must be between 1 and 0x40000000")
    if a.cmd == "find" and (a.text == "" or a.limit == 0):
        p.error("--text cannot be empty, and --limit must be at least 1")
    if a.cmd == "decode" and a.fill > 0xFF:
        p.error("--fill must be between 0 and 0xFF")
    if a.cmd in ("dpf", "egr", "immo", "lambda") and a.write and not a.out:
        p.error("--write needs --out NEW")
    try:
        if a.cmd == "write":
            write(a.input, a.output, a.offset, a.expect, a.data)
        elif a.cmd == "compare":
            return 0 if compare(a.a, a.b) else 3
        elif a.cmd == "checksum":
            return 0 if checksum(a.file) else 3
        elif a.cmd == "fixsum":
            fixsum(a.input, a.output)
        elif a.cmd == "sum16":
            sum16(a.file, a.offset, a.length)
        elif a.cmd == "detect":
            return detect(a.file)
        elif a.cmd == "dpf":
            return dpf(a.file, a.out, a.write, a.fixsum, a.rule, a.op, a.include_unvalidated)
        elif a.cmd == "egr":
            return egr(a.file, a.out, a.write, a.fixsum, a.rule, a.op, a.include_unvalidated)
        elif a.cmd == "immo":
            return immo(a.file, a.out, a.write, a.fixsum, a.rule, a.op, a.include_unvalidated)
        elif a.cmd == "lambda":
            return lambda_off(a.file, a.out, a.write, a.fixsum, a.rule, a.op, a.include_unvalidated)
        elif a.cmd == "dtc":
            return dtc(a.file, a.type, a.remove, a.remove_all, a.out)
        elif a.cmd == "find":
            return 0 if find(a.file, a.hex or a.text.encode(), a.limit) else 3
        elif a.cmd == "decode":
            decode(a.input, a.output, a.fill)
        elif a.cmd == "encode":
            encode(a.input, a.output, a.format, a.base)
        elif a.cmd == "info":
            info(a.file, a.min_text, a.min_blank, a.limit)
        else:
            read(a.file, a.offset, a.length)
        return 0
    except BrokenPipeError:  # e.g. ecukit read f | head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        print("\necukit: interrupted, run the command again", file=sys.stderr)
        return 130
    except (OSError, ValueError) as e:
        print(f"ecukit: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # the Windows console may use an encoding without some characters
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
