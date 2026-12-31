"""Malformed resources must fail before growing unbounded buffers or node lists."""
import struct
import unittest
from unittest.mock import patch

from chameleon import kv3bin as kv


class BinaryLimitsTests(unittest.TestCase):
    def test_header_truncation(self):
        for version, length in enumerate((40, 64, 64, 72, 120), start=1):
            data = struct.pack("<I", kv.MAGIC | version) + bytes(length)
            for i in range(length):
                with self.subTest(version=version, cut=i), self.assertRaises(kv.KV3Error):
                    kv.kv3_read(data[:i])

    def test_truncated_lz4_and_oversized_references(self):
        for data, size in ((b"\x20a", 1), (b"\x10a\x01", 1), (b"\xf0\xff", 270),
                           (b"\x1fa\x01\x00", 20), (b"\x10a\x01\x00", 2),
                           (b"", kv._MAX_BYTES + 1)):
            with self.subTest(block=data), self.assertRaises(kv.KV3Error):
                kv.lz4_decode(data, size)
        self.assertEqual(kv.lz4_decode(b"\x10x\x01\x00", 5), b"xxxxx")
        for size in (0, 15, 270, 1024):
            self.assertEqual(kv.lz4_decode(kv.lz4_literals(bytes(size)), size), bytes(size))

    def test_size_limits_precede_allocation(self):
        base = struct.pack("<I16xI", kv.MAGIC | 1, kv.LZ4)
        with patch.object(kv, "lz4_decode") as decode, self.assertRaises(kv.KV3Error):
            kv.kv3_read(base + struct.pack("<iiii", 0, 1, 0, kv._MAX_BYTES + 1))
        decode.assert_not_called()
        for count in (-1, kv._MAX_NODES + 1):
            data = struct.pack("<I16xIiiiiiiBBI", kv.MAGIC | 1, kv.NONE,
                               0, 2, 0, 14, 0, count, 10, 1, kv.TRAILER)
            with self.assertRaisesRegex(kv.KV3Error, "array length"):
                kv.kv3_read(data)

    @unittest.skipIf(kv._zstd is None, "optional zstandard wheel")
    def test_zstd_streams_are_bounded_and_complete(self):
        frame = kv._zstd.ZstdCompressor(write_content_size=False).compress(b"test" * 2048)
        self.assertEqual(kv._zstd_decompress(frame * 2, 16384), b"test" * 4096)
        for data, size in ((frame[:-1], 8192), (frame, 8191), (frame * 2, 8192)):
            with self.assertRaises(kv.KV3Error):
                kv._zstd_decompress(data, size)
