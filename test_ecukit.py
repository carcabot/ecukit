"""Tests for ecukit, synthetic data only."""
import contextlib
import hashlib
import io
import struct
import tempfile
import unittest
from pathlib import Path

import ecukit


def ihex(address, tag, data=b""):
    rec = bytes([len(data)]) + address.to_bytes(2, "big") + bytes([tag]) + data
    return ":" + (rec + bytes([-sum(rec) & 0xFF])).hex().upper() + "\n"


def srec(tag, width, address, data=b""):
    rec = bytes([width + len(data) + 1]) + address.to_bytes(width, "big") + data
    return f"S{tag}" + (rec + bytes([~sum(rec) & 0xFF])).hex().upper() + "\n"


class Tests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.src, self.dst = self.d / "in", self.d / "out"

    def run_cli(self, *args):
        self.out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return ecukit.main([str(a) for a in args])

    def decode(self, text, *extra):
        self.src.write_text(text)
        return self.run_cli("decode", self.src, self.dst, *extra)

    def rejected(self, text, message):
        self.assertEqual(self.decode(text), 1)
        self.assertIn(message, self.err.getvalue())
        self.assertEqual([f.name for f in self.d.iterdir()], ["in"])

    def test_read(self):
        self.src.write_bytes(b"0123AB")
        self.assertEqual(self.run_cli("read", self.src, "--offset", 4), 0)
        self.assertRegex(self.out.getvalue(), r"^00000004  41 42 +\|AB\|\n$")

    def test_write_and_compare(self):
        self.src.write_bytes(b"abcd")
        args = ["write", self.src, self.dst, "--offset", 1, "--data", "FF"]
        self.assertEqual(self.run_cli(*args, "--expect", "00"), 1)
        self.assertFalse(self.dst.exists())
        self.assertEqual(self.run_cli(*args, "--expect", "62"), 0)
        self.assertEqual(self.dst.read_bytes(), b"a\xffcd")
        self.assertEqual(self.src.read_bytes(), b"abcd")
        self.assertEqual(self.run_cli("compare", self.src, self.dst), 3)
        self.assertEqual(self.run_cli("compare", self.src, self.src), 0)

    def edc16_block(self):
        """A valid 0x100-byte EDC16 block: bounds, marker and checksum at the end."""
        block = bytearray(0x100)
        struct.pack_into(">II", block, 0x34, 0, 0xFF)  # start=0, end=0xFF in ECU space
        block[0x3C:0x44] = ecukit.MARK
        total = sum(struct.unpack(">64I", block)) & 0xFFFFFFFF
        struct.pack_into(">I", block, 0xFC, (ecukit.GOOD_SUM - total) & 0xFFFFFFFF)
        return block

    def test_checksum(self):
        block = self.edc16_block()
        self.src.write_bytes(block)
        self.assertEqual(self.run_cli("checksum", self.src), 0)
        self.assertIn("00000000-000000FF  OK", self.out.getvalue())
        block[0x10] = 0x42  # corrupt a data value, the sum no longer equals GOOD_SUM
        self.src.write_bytes(block)
        self.assertEqual(self.run_cli("checksum", self.src), 3)

    def test_fixsum(self):
        block = self.edc16_block()
        block[0x10] = 0x42
        self.src.write_bytes(block)
        self.assertEqual(self.run_cli("checksum", self.src), 3)      # start from a bad sum
        self.assertEqual(self.run_cli("fixsum", self.src, self.dst), 0)
        self.assertEqual(self.run_cli("checksum", self.dst), 0)      # the output is correct
        self.assertEqual(self.src.read_bytes(), bytes(block))        # input untouched
        self.assertNotEqual(self.dst.read_bytes()[0xFC:0x100], bytes(block[0xFC:0x100]))
        self.assertEqual(self.dst.read_bytes()[:0xFC], bytes(block[:0xFC]))  # only the checksum
        other, y = self.d / "x", self.d / "y"
        other.write_bytes(b"no marker here")
        self.assertEqual(self.run_cli("fixsum", other, y), 1)        # no blocks, refused
        self.assertIn("unknown format", self.err.getvalue())
        self.assertFalse(y.exists())

    def test_dtc(self):
        buf = bytearray(b"\xAA" * 1048576)
        buf[0x1000:0x1008] = bytes([6, 7, 6, 7, 6, 7, 6, 7])   # EDC16U carb marker
        buf[0x1040:0x1044] = bytes([0x81, 0xD4, 0x17, 0x48])   # flagsstart threshold -> 0x1044
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("dtc", self.src, "--type", "edc16u"), 0)
        self.assertIn("P0607", self.out.getvalue())            # code from the marker (0x0607)
        self.assertEqual(self.run_cli("dtc", self.src, "--type", "edc16u",
                                      "--remove", "P0607", "--out", self.dst), 0)
        out = self.dst.read_bytes()
        self.assertEqual(out[0x1044], 0)                       # flag zeroed
        self.out.truncate(0); self.out.seek(0)
        self.assertEqual(self.run_cli("dtc", self.dst, "--type", "edc16u"), 0)
        self.assertIn("P0607  (off)", self.out.getvalue())     # still listed, marked off
        self.assertEqual(self.src.read_bytes(), bytes(buf))    # input untouched
        self.assertEqual(len(out), len(buf))

    def test_sum16(self):
        self.src.write_bytes(bytes(range(256)) * 4)  # 1024 bytes, sum(range(256))=0x7F80
        self.assertEqual(self.run_cli("sum16", self.src), 0)  # default length is clamped to size
        self.assertIn("FE00h", self.out.getvalue())           # 0x7F80*4 & 0xFFFF
        self.assertEqual(self.run_cli("sum16", self.src, "--length", 256), 0)
        self.assertIn("00000000-000000FF  7F80h", self.out.getvalue())
        self.assertEqual(self.run_cli("sum16", self.src, "--offset", 256, "--length", 256), 0)
        self.assertIn("00000100-000001FF  7F80h", self.out.getvalue())

    def test_detect(self):
        sig = bytes.fromhex("2C0299199919")  # dpf_off_a
        self.src.write_bytes(b"\x00" * 8 + sig + b"\x00" * 8)
        self.assertEqual(self.run_cli("detect", self.src), 0)
        self.assertIn("dpf_off_a", self.out.getvalue())
        self.src.write_bytes(b"\x11" * 64)
        self.assertEqual(self.run_cli("detect", self.src), 3)

    def test_detect_ecu_id(self):
        self.src.write_bytes(b"\x00" * 16 + b"SIEMENS-" + b"\x00" * 8
                             + bytes.fromhex("81D41748") + b"\x00" * 8)
        self.assertEqual(self.run_cli("detect", self.src), 0)
        self.assertIn("id_siemens", self.out.getvalue())
        self.assertIn("flap_edc16u34", self.out.getvalue())

    def test_lambda_detector_only(self):
        # lambda rules are ECU-identification detectors for now, so the command
        # is accepted and changes nothing until a validated patch rule is added.
        self.src.write_bytes(b"\xAA" * 64)
        self.assertEqual(self.run_cli("lambda", self.src), 3)
        self.assertFalse(self.dst.exists())

    def test_dpf(self):
        buf = bytearray(b"\xAA" * 512)
        buf[100:106] = bytes.fromhex("2C0299199919")   # S2 -> dpf_off_a
        buf[200:204] = bytes.fromhex("B052A25A")        # S3 -> dpf_off_b1
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("dpf", self.src, "--include-unvalidated"), 0)  # dry-run
        self.assertIn("dpf_off_a", self.out.getvalue())
        self.assertIn("dpf_off_b1", self.out.getvalue())
        self.assertFalse(self.dst.exists())                          # wrote nothing
        self.assertEqual(self.run_cli("dpf", self.src, "--out", self.dst, "--write", "--include-unvalidated"), 0)
        out = self.dst.read_bytes()
        self.assertEqual((out[106], out[107], out[114], out[115]), (0, 0, 0xFF, 0xFF))
        self.assertEqual((out[208], out[213]), (0, 0))
        self.assertEqual(self.src.read_bytes(), bytes(buf))          # input untouched

    def test_dpf_s1_marker_skips_calibration(self):
        buf = bytearray(b"\xAA" * 512)
        buf[20:26] = bytes.fromhex("4D0199199919")       # S1 marker present
        buf[100:106] = bytes.fromhex("2C0299199919")     # S2 also present
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("dpf", self.src, "--include-unvalidated"), 3)  # only S2, which S1 skips
        self.assertIn("skipped, marker dpf_sig_s1", self.err.getvalue())
        self.assertNotIn("dpf_off_a", self.out.getvalue())

    def test_dpf_write_needs_out_and_fixsum(self):
        block = self.edc16_block()
        block[0x10:0x16] = bytes.fromhex("2C0299199919")  # S2 inside the summed region
        block[0x24:0x28] = bytes.fromhex("B052A25A")      # S3 inside the summed region
        self.src.write_bytes(block)
        with self.assertRaises(SystemExit):           # argparse: --write needs --out
            self.run_cli("dpf", self.src, "--write", "--include-unvalidated")
        self.assertEqual(self.run_cli("dpf", self.src, "--out", self.dst,
                                      "--write", "--fixsum", "--include-unvalidated"), 0)
        self.assertEqual(self.run_cli("checksum", self.dst), 0)        # fixsum repaired the block

    def test_egr(self):
        buf = bytearray(b"\xAA" * 512)
        buf[0x10:0x18] = bytes.fromhex("802200020B01009C")   # egr_map_zf_3
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("egr", self.src, "--rule", "egr_map_zf_3", "--include-unvalidated"), 0)
        self.assertIn("egr_map_zf_3", self.out.getvalue())
        self.assertEqual(self.run_cli("egr", self.src, "--rule", "egr_map_zf_3",
                                      "--out", self.dst, "--write", "--include-unvalidated"), 0)
        out = self.dst.read_bytes()
        self.assertEqual((out[0x17], out[0xCB]), (0, 0))
        self.assertEqual(self.src.read_bytes(), bytes(buf))

    def test_egr_detector_rule_not_applied(self):
        self.src.write_bytes(b"\xAA" * 64)
        self.assertEqual(self.run_cli("egr", self.src, "--rule", "egr_hyst_t1"), 3)

    def test_immo(self):
        sig = bytes.fromhex("00FDD9FF62CC8CF00FF48020")           # immo_citroen_edc17c10
        buf = bytearray(b"\xAA" * 256)
        buf[0x40:0x40 + len(sig)] = sig
        buf[0x4C:0x50] = bytes.fromhex("8B022022")                # the expected original bytes
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("immo", self.src, "--rule", "immo_citroen_edc17c10",
                                      "--out", self.dst, "--write"), 0)
        self.assertEqual(self.dst.read_bytes()[0x4C:0x50], bytes.fromhex("00008212"))

    def test_expect_guard_skips_wrong_bytes(self):
        sig = bytes.fromhex("00FDD9FF62CC8CF00FF48020")
        buf = bytearray(b"\xAA" * 256)
        buf[0x40:0x40 + len(sig)] = sig
        buf[0x4C:0x50] = bytes.fromhex("11223344")                # NOT the expected original
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("immo", self.src, "--rule", "immo_citroen_edc17c10"), 3)
        self.assertIn("do not match the reference", self.err.getvalue())

    def test_egr_zerofill(self):
        sig = bytes.fromhex("0CE40CE50EC40F961068")             # egr_map_edc16u34_fe
        buf = bytearray(b"\xAA" * 256)
        buf[0x40:0x40 + len(sig)] = sig
        self.src.write_bytes(buf)
        self.assertEqual(self.run_cli("egr", self.src, "--rule", "egr_map_edc16u34_fe",
                                      "--out", self.dst, "--write"), 0)
        out = self.dst.read_bytes()
        start = 0x40 + 11                                        # P + 1 + 10
        self.assertEqual(out[start:start + 39], b"\x00" * 39)   # map zeroed
        self.assertEqual(out[0x40], 0x0C)                        # signature itself untouched
        self.assertEqual(out[start + 39], 0xAA)                  # nothing past the fill

    def test_find(self):
        self.src.write_bytes(b"aaab")
        self.assertEqual(self.run_cli("find", self.src, "--hex", "61 61"), 0)
        self.assertEqual(self.out.getvalue(), "00000000\n00000001\n")
        self.assertEqual(self.run_cli("find", self.src, "--text", "aa", "--limit", 1), 0)
        self.assertEqual(self.out.getvalue(), "00000000\n")
        self.assertEqual(self.run_cli("find", self.src, "--text", "z"), 3)

    def test_known_ihex_line(self):
        self.assertEqual(self.decode(
            ":10010000214601360121470136007EFE09D2190140\n:00000001FF\n"), 0)
        self.assertEqual(self.dst.read_bytes().hex(), "214601360121470136007efe09d21901")

    def test_ihex_addresses_gaps_and_order(self):
        text = (ihex(0, 4, b"\x80\x00") + ihex(4, 0, b"CD") + ihex(0, 0, b"AB")
                + ihex(0, 1))
        self.assertEqual(self.decode(text, "--fill", 0), 0)
        self.assertEqual(self.dst.read_bytes(), b"AB\0\0CD")
        self.assertIn("80000000-80000005", self.err.getvalue())

    def test_ihex_segment(self):
        self.assertEqual(self.decode(ihex(0, 2, b"\x10\x00") + ihex(1, 0, b"A") + ihex(0, 1)), 0)
        self.assertIn("00010001-00010001", self.err.getvalue())

    def test_srec_widths(self):
        for tag, width, end in [(1, 2, 9), (2, 3, 8), (3, 4, 7)]:
            text = (srec(0, 2, 0, b"HDR") + srec(tag, width, 0x100, b"AB")
                    + srec(5, 2, 1) + srec(end, width, 0))
            self.assertEqual(self.decode(text), 0, self.err.getvalue())
            self.assertEqual(self.dst.read_bytes(), b"AB")
            self.dst.unlink()

    def test_decode_rejects_bad_files(self):
        good, end = ihex(0, 0, b"AB"), ihex(0, 1)
        self.rejected(good[:-3] + "00\n" + end, "checksum")
        self.rejected(good, "truncated")
        self.rejected(good + ihex(1, 0, b"C") + end, "overlapping")
        self.rejected(good + end + good, "after")
        self.rejected("text\n", "not Intel HEX")
        self.rejected(end, "no data")
        self.rejected(srec(1, 2, 0, b"A") + srec(5, 2, 2) + srec(9, 2, 0), "declared")
        self.rejected(good + ihex(0, 4, b"\x80\x00") + good + end, "limit")

    def test_decode_keeps_existing_output(self):
        self.dst.write_bytes(b"old")
        self.assertEqual(self.decode(ihex(0, 0, b"A") + ihex(0, 1)), 1)
        self.assertEqual(self.dst.read_bytes(), b"old")

    def test_encode_known_lines(self):
        self.src.write_bytes(bytes.fromhex("214601360121470136007efe09d21901"))
        self.assertEqual(self.run_cli("encode", self.src, self.dst, "--format", "ihex",
                                      "--base", "0x100"), 0)
        self.assertEqual(self.dst.read_text(),
                         ":10010000214601360121470136007EFE09D2190140\n:00000001FF\n")
        self.dst.unlink()
        self.src.write_bytes(b"AB")
        self.assertEqual(self.run_cli("encode", self.src, self.dst, "--format", "srec"), 0)
        self.assertIn("S1050000414277\n", self.dst.read_text())

    def test_encode_round_trip(self):
        data = bytes(i * 7 & 0xFF for i in range(0x10025))
        self.src.write_bytes(data)
        back = self.d / "back"
        for kind in ("ihex", "srec"):
            for base in (0, 0xFFF3, 0xFFFFF3, 0x80000000, (1 << 32) - len(data)):
                with self.subTest(kind=kind, base=base):
                    self.assertEqual(self.run_cli("encode", self.src, self.dst, "--format", kind,
                                                  "--base", base), 0)
                    self.assertEqual(self.run_cli("decode", self.dst, back), 0)
                    self.assertEqual(back.read_bytes(), data)
                    self.assertIn(f"addresses {base:08X}-", self.err.getvalue())
                    self.dst.unlink(), back.unlink()

    def test_encode_rejects(self):
        args = ["encode", self.src, self.dst, "--format", "ihex"]
        self.src.write_bytes(b"")
        self.assertEqual(self.run_cli(*args), 1)
        self.src.write_bytes(b"AB")
        self.assertEqual(self.run_cli(*args, "--base", "0xFFFFFFFF"), 1)
        self.assertFalse(self.dst.exists())
        self.dst.write_bytes(b"old")
        self.assertEqual(self.run_cli(*args), 1)
        self.assertEqual(self.dst.read_bytes(), b"old")

    def test_info(self):
        data = b"\x01" + b"\xff" * 300 + b"\x01PART-12345\x01" + b"\0" * 10
        self.src.write_bytes(data)
        self.assertEqual(self.run_cli("info", self.src), 0)
        out = self.out.getvalue()
        self.assertIn(hashlib.sha256(data).hexdigest(), out)
        self.assertIn("00000001-0000012C  300 bytes of FF", out)
        self.assertIn("0000012E  PART-12345", out)
        self.assertNotIn("bytes of 00", out)
        self.assertEqual(self.run_cli("info", self.src, "--min-blank", 10, "--limit", 1), 0)
        self.assertIn("stopped at 1", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()
