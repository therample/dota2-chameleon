"""The Terrorblade-bake regression: a version 4 zstd KV3 block (buffer + blob frames, the way
about thirty heroes' animations are stored) must read, give its tree back, and write.

The bug it pins: _zstd_decompress called zstandard's one-shot decompress(), which refuses
streaming frames with exactly the user's error - "could not determine content size in frame
header" - so every prismatic colour of such a hero died with "the colour could not be baked".
"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chameleon.kv3bin import (KV3Block, KV3Error, Node, kv3_read, kv3_write, resource_replace,
                              write_resource_kv3, MAGIC, NONE, LZ4, ZSTD, TRAILER, FRAME)

try:
    import zstandard as zstd
except ImportError:
    zstd = None


def s_(t):
    n = Node("string")
    n.s = t
    return n


def num(v):
    n = Node("number", 5)
    n.raw = struct.pack("<d", float(v))
    return n


def build_tree(kv):
    """Fills kv.root/kv.blobs: blob nodes point into kv.blobs by index (the kv3_write contract)."""
    blobs = [b"\x01" * 300, b"\x02" * 7000]            # the second is bigger than one frame

    def blob(i):
        n = Node("blob", 7)
        n.index = i
        return n

    arr = Node("array", 8)
    arr.items = [s_("idle"), s_("run"), num(3.5)]
    root = Node("object", 9)
    root.members = [
        ("m_name", s_("terrorblade_model")),
        ("m_scale", num(1.25)),
        ("m_animArray", arr),
        ("m_blobData", blob(0)),
        ("m_blobData2", blob(1)),                        # bigger than one LZ4 frame
        ("m_zero", num(0.0)),
    ]
    kv.root = root
    kv.blobs = blobs
    kv.originals = list(blobs)
    return kv


def v4_zstd_block(kv: KV3Block) -> bytes:
    """A version 4 block, method zstd, laid out the way the game writes it: one frame for the
    buffer, then one frame per blob, back to back in the compressed region."""
    lz = kv3_write(kv)                                     # v4 LZ4 block of the same tree
    version = struct.unpack_from("<I", lz, 0)[0] & 0xFF
    assert version == 4, version
    method, = struct.unpack_from("<I", lz, 20)
    assert method == LZ4
    # the fields the LZ4 block carries (offsets of the version>=4 header)
    fields = {}
    def h16(off, name): fields[name] = struct.unpack_from("<H", lz, off)[0]
    def h32(off, name): fields[name] = struct.unpack_from("<i", lz, off)[0]
    h32(28, "c1"); h16(26, "frame")
    # c4 etc: use kv3_write's own header layout - easier: rebuild from the block we parsed
    parsed = kv3_read(lz)
    comp = zstd.ZstdCompressor(level=3, write_content_size=False)

    # take the parsed LZ4 block apart and repack it as zstd: buffer + blobs as frames
    head = bytearray(72)
    struct.pack_into("<I", head, 0, MAGIC + 4)
    head[4:20] = parsed.format
    struct.pack_into("<I", head, 20, ZSTD)
    # one buffer: repack parsed.buffers[0]
    buf = comp.compress(parsed.buffers[0])
    blobs = [comp.compress(b) for b in parsed.blobs]
    # blob lengths table + trailer are in the blob part; for zstd v4 the whole blob region is
    # the concatenation of the blob frames and the LENGTHS LIVE IN THE BUFFER (rewrite_blobs
    # keeps them there) - so we need a lengths lane. Simplest true-to-game shape: build the
    # buffer the way d2mm's write does for zstd v4: buffer frame then blob frames.
    total_cmp = len(buf) + sum(len(b) for b in blobs)
    # header fields: c1/c4/c8/types/unc/cmp/blocks/blobs + c2/blockSizes (v4)
    c1 = parsed._field("c1"); c4 = parsed._field("c4"); c8 = parsed._field("c8")
    types = parsed._field("types"); blocks = parsed._field("blocks")
    blobs_total = sum(len(b) for b in parsed.blobs)
    struct.pack_into("<H", head, 26, FRAME)
    _i32 = lambda off, v: struct.pack_into("<i", head, off, v)
    _i32(28, c1); _i32(32, c4); _i32(36, c8); _i32(40, types)
    struct.pack_into("<H", head, 44, 0)      # objects
    struct.pack_into("<H", head, 46, 0)      # arrays
    _i32(48, len(parsed.buffers[0]))         # unc
    _i32(52, total_cmp)                      # cmp
    _i32(56, blocks)                         # blocks (blob frames)
    _i32(60, blobs_total)                    # blobs
    _i32(64, parsed._field("c2"))            # c2 (v4)
    _i32(68, 0)                              # blockSizes
    # the lengths lane the walk reads is inside the buffer already (parsed kept it); v4-zstd
    # blocks from the game carry the blob lengths in the buffer's own l4 lane, which the LZ4
    # write of the same tree also has (blocks > 0). We rely on parsed.buffers[0] carrying it.
    return bytes(head) + buf + b"".join(blobs), parsed


@unittest.skipIf(zstd is None, "zstandard not installed")
class V4Zstd(unittest.TestCase):
    def test_reads_writes_and_gives_the_tree_back(self):
        # 1. write the tree as a v4 LZ4 block, parse it (fields/lanes now real)
        kv = KV3Block.__new__(KV3Block)
        blk_lz = kv3_write(build_tree(_fake_block(Node('object', 9))))
        parsed = kv3_read(blk_lz)
        self.assertEqual(parsed.root.get("m_name").s, "terrorblade_model")

        # 2. rebuild the same block as v4 zstd (buffer frame + blob frames)
        comp = zstd.ZstdCompressor(level=3, write_content_size=False)
        head = bytearray(72)
        struct.pack_into("<I", head, 0, MAGIC + 4)
        head[4:20] = parsed.format
        struct.pack_into("<I", head, 20, ZSTD)
        buf = comp.compress(parsed.buffers[0])
        blob_frames = [comp.compress(b) for b in parsed.blobs]
        total_cmp = len(buf) + sum(len(f) for f in blob_frames)
        blobs_total = sum(len(b) for b in parsed.blobs)
        for off, v in ((26, FRAME),):
            struct.pack_into("<H", head, off, v)
        for off, v in ((28, parsed._field("c1")), (32, parsed._field("c4")),
                       (36, parsed._field("c8")), (40, parsed._field("types")),
                       (44, 0), (46, 0), (48, len(parsed.buffers[0])), (52, total_cmp),
                       (56, parsed._field("blocks")), (60, blobs_total),
                       (64, parsed._field("c2")), (68, 0)):
            struct.pack_into("<i", head, off, v)
        block = bytes(head) + buf + b"".join(blob_frames)

        # 3. THE regression: reading it used to die with the zstd one-shot error
        again = kv3_read(block)
        self.assertEqual(again.root.get("m_name").s, "terrorblade_model")
        self.assertEqual(again.blobs, parsed.blobs)
        self.assertAlmostEqual(num_of(again, again.root.get("m_scale")), 1.25, places=5)

        # 4. writing back: encode() refuses a v4-zstd block; write_resource_kv3 falls back
        # to a fresh v4-LZ4 block (d2mm: kv3::write)
        node = again.root.get("m_scale")
        self.assertTrue(again.set_number(node, 9.75))
        res = make_resource(block)      # a proper container whose DATA is the block
        out = write_resource_kv3(res, again, "DATA")
        third = kv3_read(out[28:])
        self.assertAlmostEqual(num_of(third, third.root.get("m_scale")), 9.75, places=5)
        self.assertEqual(third.blobs, parsed.blobs)

    def test_streaming_frame_without_content_size(self):
        # the exact shape the game writes: no content size in the frame header
        comp = zstd.ZstdCompressor(level=3, write_content_size=False)
        frame = comp.compress(b"hello world" * 100)
        from chameleon.kv3bin import _zstd_decompress, _zstd_frames
        self.assertEqual(_zstd_decompress(frame, None), b"hello world" * 100)
        two = comp.compress(b"aaa") + comp.compress(b"bbb")
        self.assertEqual(_zstd_decompress(two, None), b"aaabbb")       # across frames
        self.assertEqual(_zstd_frames(two), [b"aaa", b"bbb"])          # split apart


def make_resource(block: bytes) -> bytes:
    """A resource container with one DATA block (the layout resource_blocks reads)."""
    head = struct.pack("<IHHII", 16 + 12 + len(block), 12, 1, 8, 1)   # table at 8+8 = 16
    table = b"DATA" + struct.pack("<II", 8, len(block))   # data at 16+4+8 = 28, after the table
    return head + table + block


def _fake_block(root) -> KV3Block:
    kv = KV3Block.__new__(KV3Block)
    kv.root = root
    kv.version = 4
    kv.format = bytes.fromhex("7412167c06e94698aff2e63eb59037e7")
    kv.method = NONE
    kv.root = root
    kv.buffers = []
    kv.strings = []
    kv.blobs = []
    kv.head = bytearray(72)
    kv.blob_part = b""
    kv.tail = b""
    kv.inline = []
    kv.originals = []
    kv.fields = {}
    kv._blob_table = None
    return kv


def num_of(block, node):
    from chameleon.kv3bin import num_of as _n
    return _n(block, node)


if __name__ == "__main__":
    unittest.main()
