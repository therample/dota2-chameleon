"""Texture decoder checks on hand-built .vtex_c files (formats per ValveResourceFormat's Texture.cs)."""
import struct, sys, unittest, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chameleon.vtex import decode_vtex_c, lz4_block_decode, encode_png, VTex


def build(fmt, w, h, pixels: bytes, mips=1, compressed=None, lz4=False, trailer=b"", compressed_type=4, zstd=False, intro=None):
    extra = b""
    extra_cnt = 0
    if compressed is not None:
        extra_cnt = 1
        # one extra entry: COMPRESSED_MIP_SIZE (type 4, VRF's VTexExtraData), payload:
        # compression method (1 lz4 / 2 zstd), mips offset, count, then one size per mip level
        payload = struct.pack("<III", 2 if zstd else (1 if lz4 else 0), 8, len(compressed)) + struct.pack(f"<{len(compressed)}i", *compressed)
        # entry: type, offset (relative to the entry end + 8), size; payload follows the entry
        extra = struct.pack("<III", compressed_type, 8, len(payload)) + payload
    data_hdr = struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) + struct.pack("<HHH", w, h, 1) + struct.pack("<BB", fmt, mips) \
        + struct.pack("<I", 0) + struct.pack("<II", 8, extra_cnt)
    data_block = data_hdr + extra
    table_pos = 16
    data_off = table_pos + 12
    head = struct.pack("<IHHII", intro if intro is not None else 0, 12, 0, 8, 1)
    table = b"DATA" + struct.pack("<II", data_off - (table_pos + 4), len(data_block))
    return head + table + data_block + trailer + pixels


def png_size(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


def png_pixels(png):
    w, h = png_size(png)
    idat = b""
    i = 8
    while i < len(png):
        n = struct.unpack(">I", png[i:i + 4])[0]
        t = png[i + 4:i + 8]
        if t == b"IDAT":
            idat += png[i + 8:i + 8 + n]
        i += 12 + n
    raw = zlib.decompress(idat)
    return [raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)] for y in range(h)]


class VtexTest(unittest.TestCase):
    def test_rgba8888(self):
        px = bytes([255, 0, 0, 255] * 4)
        png = decode_vtex_c(build(4, 2, 2, px))
        self.assertEqual(png_size(png), (2, 2))
        self.assertEqual(png_pixels(png)[0][:4], bytes([255, 0, 0, 255]))

    def test_mip0_is_last(self):
        smallest = bytes([1, 1, 1, 255])
        mid = bytes([2, 2, 2, 255] * 4)
        big = bytes([9, 8, 7, 255] * 16)
        png = decode_vtex_c(build(4, 4, 4, smallest + mid + big, mips=3))
        self.assertEqual(png_pixels(png)[3][:4], bytes([9, 8, 7, 255]))

    def test_bgra_swaps_channels(self):
        png = decode_vtex_c(build(28, 1, 1, bytes([10, 20, 30, 255])))
        self.assertEqual(png_pixels(png)[0][:4], bytes([30, 20, 10, 255]))

    def test_bc1_solid_red(self):
        red565 = (31 << 11)
        block = struct.pack("<HHI", red565, 0, 0)       # all indices 0 -> colour0
        png = decode_vtex_c(build(1, 4, 4, block))
        self.assertEqual(png_size(png), (4, 4))
        self.assertEqual(png_pixels(png)[2][8:12], bytes([255, 0, 0, 255]))

    def test_bc3_alpha_and_colour(self):
        green565 = (63 << 5)
        block = bytes([128, 0]) + b"\x00" * 6 + struct.pack("<HHI", green565, 0, 0)
        png = decode_vtex_c(build(2, 4, 4, block))
        self.assertEqual(png_pixels(png)[0][:4], bytes([0, 255, 0, 128]))

    def test_embedded_png_returned_as_is(self):
        inner = encode_png(bytes([1, 2, 3, 255]) * 4, 2, 2)
        out = decode_vtex_c(build(16, 2, 2, inner))
        self.assertEqual(out, inner)

    def test_embedded_png_on_nul_padding_still_decodes(self):
        # the compiler pads the file to its 16-byte lines after the embedded PNG's IEND;
        # refusing that padding is one reason icons came out grey
        inner = encode_png(bytes([7, 8, 9, 255]) * 4, 2, 2)
        pad = b"\x00" * ((16 - len(inner) % 16) or 16)
        out = decode_vtex_c(build(16, 2, 2, inner + pad))
        self.assertEqual(out[:len(inner)], inner)
        # anything else after IEND is still refused: that is not a whole file
        self.assertIsNone(decode_vtex_c(build(16, 2, 2, inner + b"JUNKJUNK")))

    def test_lz4_compressed_mip(self):
        full = bytes([5, 6, 7, 255] * 16)               # 4x4 RGBA = 64 bytes
        # LZ4 block: 4 literals then a long overlapping match (offset 4, length 60)
        block = bytes([(4 << 4) | 15]) + full[:4] + struct.pack("<H", 4) + bytes([60 - 4 - 15])
        self.assertEqual(lz4_block_decode(block, 64), full)
        png = decode_vtex_c(build(4, 4, 4, block, compressed=[len(block)], lz4=True))
        self.assertEqual(png_pixels(png)[1][:4], bytes([5, 6, 7, 255]))

    def test_extra_blocks_between_header_and_pixels_do_not_shift_the_decode(self):
        # real files carry other blocks (resource names, ...) before the pixels; ASCII there decodes as olive/yellow noise
        junk = b"panorama/images/econ/items/ursa/claws_png.vtex  RERL REDI " * 6
        for fmt, w, h, px, probe in (
            (4, 2, 2, bytes([10, 200, 30, 255]) * 4, bytes([10, 200, 30, 255])),
            (2, 4, 4, bytes([128, 0]) + b"\x00" * 6 + struct.pack("<HHI", (63 << 5), 0, 0), bytes([0, 255, 0, 128])),
        ):
            png = decode_vtex_c(build(fmt, w, h, px, trailer=junk))
            self.assertEqual(png_pixels(png)[0][:4], probe, fmt)

    def test_mip_chain_with_trailer_still_picks_mip0(self):
        smallest, mid, big = bytes([1, 1, 1, 255]), bytes([2, 2, 2, 255] * 4), bytes([9, 8, 7, 255] * 16)
        png = decode_vtex_c(build(4, 4, 4, smallest + mid + big, mips=3, trailer=b"XYZ" * 40))
        self.assertEqual(png_pixels(png)[3][:4], bytes([9, 8, 7, 255]))

    def test_unknown_format_returns_none_not_garbage(self):
        self.assertIsNone(decode_vtex_c(build(19, 4, 4, b"\x00" * 16)))
        self.assertIsNone(decode_vtex_c(b"not a texture at all......"))


def build_ycocg(warm=True):
    """A DXT5 texture whose resource edit info names the compiler's YCoCg conversion step,
    the way the game's own icon textures do. The one pixel colour is chosen so that the
    CORRECT YCoCg decode is a warm red-brown (R far above B); the old channel-swapped decode
    turned exactly this pixel into flat grey."""
    dep = b"Texture Compiler Version Image YCoCg Conversion\x00"
    pad = b"\x00" * 8 + dep + b"\x00" * 8
    # colour endpoint: rgb565 of (203, 115, 4); alpha endpoint 112
    from chameleon.vtex import _rgb565
    r565 = ((203 * 31) // 255 << 11) | ((115 * 63) // 255 << 5) | ((4 * 31) // 255)
    c = _rgb565(r565)
    block = bytes([112, 0]) + b"\x00" * 6 + struct.pack("<HHI", r565, r565, 0)
    data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) + struct.pack("<HHH", 4, 4, 1) +
                struct.pack("<BB", 2, 1) + struct.pack("<I", 0) + struct.pack("<II", 8, 0))
    table_pos = 16 + len(pad)
    data_off = table_pos + 12
    head = struct.pack("<IHHII", data_off + len(data_hdr), 12, 0, 8 + len(pad), 1)
    table = b"DATA" + struct.pack("<II", data_off - (table_pos + 4), len(data_hdr))
    return head + pad + table + data_hdr + block


class YCoCgTest(unittest.TestCase):
    """The channel layout of the YCoCg undo: Co in red, Cg in green, the scale in blue, the
    brightness in alpha. Read in the wrong order the picture loses its colour and comes out
    grey - the tint the catalog's DXT5 icons had."""

    def test_a_ycocg_texture_keeps_its_colour(self):
        png = decode_vtex_c(build_ycocg())
        px = png_pixels(png)
        r, g, b, a = px[0][:4]
        self.assertGreater(r - b, 40, "a warm YCoCg pixel must stay warm, not turn grey")
        self.assertGreater(max(r, g, b) - min(r, g, b), 40, "the colour must keep its saturation")

    def test_the_same_block_without_the_dependency_is_left_alone(self):
        # same length, so no offset moves: only the compiler-step string is gone. Without the
        # step the block must come out EXACTLY as stored (alpha 112 kept); the YCoCg decode
        # would rewrite every pixel and force alpha to 255.
        data = build_ycocg().replace(b"Texture Compiler Version Image YCoCg Conversion",
                                     b"Texture Compiler Version Image Dilate Color    ")
        png = decode_vtex_c(data)
        px = png_pixels(png)
        r, g, b, a = px[0][:4]
        self.assertEqual(a, 112, "no YCoCg step, no YCoCg decode: the raw block stays as it is")
        self.assertEqual((r, g, b), (198, 113, 0), "the pixel is the stored colour endpoint (rgb565 of it)")

    def test_the_dependency_is_matched_whole_not_by_a_fragment(self):
        # "YCoCg" alone appears in other compiler strings; only the full step name counts
        data = build_ycocg().replace(b"Image YCoCg Conversion", b"Image Y\x00oCg Conversion")
        png = decode_vtex_c(data)
        px = png_pixels(png)
        r, g, b, a = px[0][:4]
        self.assertEqual(a, 112, "a broken step name is not the YCoCg step")


def build_ycocg_big(dep=b"Texture Compiler Version Image YCoCg Conversion", redi_last=False, colours=None, alphas=None):
    """A 32x32 DXT5 picture built the way the compiler writes its YCoCg icons: a REAL
    resource edit info block (REDI) whose SpecialDependencies name the conversion, and
    degenerate BC3 blocks - one flat colour endpoint and one flat brightness each, so the
    block decodes to exactly what was stored. `dep` is the dependency string (None = an edit
    info with no YCoCg step at all), `redi_last` puts the edit info AFTER the pixels (a
    layout a search that only looks before the DATA block can never see), `colours`/`alphas`
    replace the YCoCg channel bytes with those of another picture (gold, a glow ...)."""
    from chameleon.vtex import _rgb565
    blocks = b""
    for i in range(64):
        if colours is None:                                   # a YCoCg-encoded picture: a warm
            # fire gradient forward-encoded the way the compiler does it (scale 1: blue holds
            # the scale byte, alpha the brightness, red/green the chroma around 128) - the
            # detector's round trip must come back a real in-range picture, so the fixture
            # has to be a real encoding, not just any bytes with dim blues
            tr = 200 + (i * 3) % 56                           # the true picture ...
            tg = 90 + (i * 5) % 80
            tb = 20 + (i * 7) % 60
            r = 128 + (tr - tb) // 2                          # ... encoded: co, cg, scale, y
            g = 128 + (2 * tg - tr - tb) // 4
            b = 0
            y = (tr + 2 * tg + tb) // 4
        else:
            r, g, b = colours(i)
            y = alphas(i)
        r565 = (((r * 31) // 255) << 11) | (((g * 63) // 255) << 5) | ((b * 31) // 255)
        blocks += bytes([y, y]) + b"\x00" * 6 + struct.pack("<HHI", r565, r565, 0)
    data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) + struct.pack("<HHH", 32, 32, 1) +
                struct.pack("<BB", 2, 1) + struct.pack("<I", 0) + struct.pack("<II", 8, 0))
    # the edit info: nine (offset, count) sub-block headers, SpecialDependencies (no. 3)
    # holding one 16-byte entry, then the string heap
    heap = b"CompileTexture\x00" + (dep + b"\x00" if dep else b"")
    entries_at = 72
    entry = struct.pack("<IIII", 16 + len(b"CompileTexture\x00"), 12 + 0, 0, 0)
    heads = b"".join(struct.pack("<II", entries_at - 24, 1) if (s == 3 and dep) else struct.pack("<II", 0, 0)
                     for s in range(9))
    redi = heads + entry + heap
    data_at = 40
    if redi_last:
        pixels_at, redi_at = data_at + len(data_hdr), None
        redi_at = pixels_at + len(blocks)
    else:
        redi_at = data_at
        data_at = redi_at + len(redi)
        pixels_at = data_at + len(data_hdr)
    head = struct.pack("<IHHII", pixels_at, 12, 0, 8, 2)
    table = (b"DATA" + struct.pack("<II", data_at - 20, len(data_hdr)) +
             b"REDI" + struct.pack("<II", redi_at - 32, len(redi)))
    if redi_last:
        return head + table + data_hdr + blocks + redi
    return head + table + redi + data_hdr + blocks


def encode_ycocg_pixel(tr, tg, tb, scale=1):
    """The compiler's forward step for one pixel: the chroma (squeezed around 128 by the
    scale factor - stored chroma is true chroma TIMES scale, so a scale above 1 means a
    NEUTRAL picture, not a saturated one), the scale byte in blue ((scale-1)<<3), the
    brightness in alpha."""
    co = (tr - tb) // 2
    cg = (2 * tg - tr - tb) // 4
    y = (tr + 2 * tg + tb) // 4
    return (128 + co * scale, 128 + cg * scale, (scale - 1) * 8, y)


class YCoCgDetectionTest(unittest.TestCase):
    """How the conversion is FOUND. An exact match on one full spelling of the dependency
    string missed everything that spells it another way or carries its edit info somewhere
    else - and an un-converted YCoCg picture is exactly the yellow icon the catalog showed.
    The pixels themselves are the last court: whatever the header says, a picture with the
    YCoCg signature (scale byte in blue, brightness in alpha) is converted, and a picture
    without it never is."""

    def _alpha_of(self, png, idx=0):
        return png_pixels(png)[idx][3]

    def test_the_plain_dependency_is_seen(self):
        self.assertEqual(self._alpha_of(decode_vtex_c(build_ycocg_big())), 255, "converted")

    def test_other_spellings_of_the_dependency_are_seen(self):
        # the compiler versions wrote different words around the algorithm's own name; the
        # name itself never changed
        for dep in (b"Image YCoCg Conversion",
                    b"Texture Compiler Version 2.5.166.0 Image YCoCg Conversion",
                    b"Texture Compiler Version Image YCoCg Conversion Legacy"):
            self.assertEqual(self._alpha_of(decode_vtex_c(build_ycocg_big(dep=dep))), 255,
                             f"the conversion is named: {dep!r}")

    def test_edit_info_after_the_pixels_is_still_read(self):
        data = build_ycocg_big(redi_last=True)
        self.assertEqual(self._alpha_of(decode_vtex_c(data)), 255,
                         "the edit info is found wherever in the file it sits")

    def test_without_any_mark_the_pixels_themselves_answer(self):
        # no dependency at all: the decoded picture still carries the YCoCg signature
        # (blue = the scale byte, alpha = the brightness), and that is enough
        self.assertEqual(self._alpha_of(decode_vtex_c(build_ycocg_big(dep=None))), 255,
                         "the pixel signature converts the picture")

    def test_a_flat_neutral_ycocg_picture_is_caught_too(self):
        # no chroma anywhere (Co = Cg = 0): red and green sit at the 128 pivot, the
        # brightness still sweeps - the neutral arm of the pixel check
        data = build_ycocg_big(dep=None, colours=lambda i: (132, 132, 16), alphas=lambda i: 30 + (i * 3) % 190)
        self.assertEqual(self._alpha_of(decode_vtex_c(data)), 255, "a gray YCoCg picture is converted")

    def test_a_dark_ycocg_picture_is_caught(self):
        # brightness pinned low: the round trip still comes back a picture, so the detector
        # converts it - the icons the old detector left dark yellow
        def pic(i):
            return encode_ycocg_pixel(60 + (i * 3) % 50, 40 + (i * 5) % 40, 10 + (i * 7) % 30)
        data = build_ycocg_big(dep=None, colours=lambda i: pic(i)[:3], alphas=lambda i: pic(i)[3])
        self.assertEqual(self._alpha_of(decode_vtex_c(data)), 255, "a dark YCoCg picture is converted")

    def test_a_large_scale_ycocg_picture_is_caught(self):
        # scale 8: blue holds 56 - far past the old "mean blue below 56" ceiling. A large
        # scale means a NEUTRAL picture (the stored chroma is the true chroma times the
        # scale), and the bit-replicated scale byte plus the round trip still know it
        def pic(i):
            return encode_ycocg_pixel(172 + (i * 3) % 12, 146 + (i * 5) % 12, 158 + (i * 7) % 12, scale=8)
        data = build_ycocg_big(dep=None, colours=lambda i: pic(i)[:3], alphas=lambda i: pic(i)[3])
        self.assertEqual(self._alpha_of(decode_vtex_c(data)), 255, "a large-scale YCoCg picture is converted")

    def test_gold_artwork_is_never_touched(self):
        # gold: rich blues (hundreds of values), opaque pixels - nothing like the signature
        data = build_ycocg_big(dep=None,
                               colours=lambda i: (180 + i % 60, 120 + (i * 2) % 70, 30 + (i * 7) % 120),
                               alphas=lambda i: 255)
        px = png_pixels(decode_vtex_c(data))
        self.assertEqual(px[0][3], 255)
        r, g, b = px[0][:3]
        self.assertGreater(b, 20, "the gold's own blue stays: no conversion ran")

    def test_a_warm_glow_is_never_touched(self):
        # a flat orange with a soft alpha edge - the closest a real picture comes to the
        # signature, and still far from it (its red sits at 255, not around the 128 pivot)
        data = build_ycocg_big(dep=None, colours=lambda i: (255, 140, 0), alphas=lambda i: 30 + (i * 3) % 190)
        px = png_pixels(decode_vtex_c(data))
        self.assertEqual(bytes(px[0][:3]), b"\xff\x8a\x00", "the glow keeps its own colour")
        self.assertEqual(px[0][3], 30, "and its own alpha")

    def test_a_dark_sprite_is_never_touched(self):
        # black with a soft alpha edge: blue is flat and dim, alpha sweeps - but red and
        # green sit at 0, not at the 128 pivot, so it is not YCoCg
        data = build_ycocg_big(dep=None, colours=lambda i: (0, 0, 0), alphas=lambda i: 40 + (i * 3) % 180)
        self.assertEqual(self._alpha_of(decode_vtex_c(data)), 40, "a dark sprite keeps its alpha")

    def test_a_normal_map_is_never_touched(self):
        # the old false positive: a tiny flat texture (blue 0, mid alpha). Too few pixels
        # to judge - and no YCoCg mark in the file - so it stays as it is
        data = build_ycocg_big(dep=None, colours=lambda i: (0, 0, 0), alphas=lambda i: 128)
        px = png_pixels(decode_vtex_c(data))
        self.assertEqual(px[0][3], 128, "a flat grey block keeps its alpha")


class CompressedMipTest(unittest.TestCase):
    """The compressed mip sizes sit in extra data type 4 (COMPRESSED_MIP_SIZE), one size per
    mip level - type 3 is METADATA (the display rect). Sizes indexed by storage order, or a
    type number off by one, decode garbage out of packed textures."""

    def test_metadata_extra_data_is_not_compressed_sizes(self):
        # a texture with a METADATA entry (type 3: u16 zero, w, h) must not blow up the parse
        # and must still crop to the display rect
        meta = struct.pack("<HHH", 0, 2, 1) + b"\x00" * 122          # 128 bytes, as the game writes
        meta_entry = struct.pack("<III", 3, 8, len(meta)) + meta
        data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) + struct.pack("<HHH", 4, 4, 1) +
                    struct.pack("<BB", 4, 1) + struct.pack("<I", 0) + struct.pack("<II", 8, 1))
        pixels = bytes([10, 200, 30, 255] * 16)
        table_pos = 16
        data_off = table_pos + 12
        head = struct.pack("<IHHII", 0, 12, 0, 8, 1)
        table = b"DATA" + struct.pack("<II", data_off - (table_pos + 4), len(data_hdr) + len(meta_entry))
        file = head + table + data_hdr + meta_entry + pixels
        png = decode_vtex_c(file)
        self.assertEqual(png_size(png), (2, 1), "the display rect crops the texture to its own size")
        self.assertEqual(png_pixels(png)[0][:4], bytes([10, 200, 30, 255]))

    def test_packed_mips_are_indexed_by_level(self):
        # every mip is its own LZ4 block (the way the game stores them), laid out smallest
        # first. The sizes list is one size PER LEVEL, mip 0 first - ValveResourceFormat's
        # indexing. The old code took the LAST entry for mip 0 and added the sizes in file
        # order - both wrong for a real chain, and mip 0 came out of the middle of the stream.
        big = bytes([9, 8, 7, 255] * 16)                             # 4x4 RGBA, mip 0
        mid = bytes([2, 2, 2, 255] * 4)                              # 2x2, mip 1
        small = bytes([1, 1, 1, 255])                                # 1x1, mip 2 (stored plain)
        lz_big = bytes([0x4F]) + big[:4] + struct.pack("<H", 4) + bytes([60 - 4 - 15])   # 8 bytes
        lz_mid = bytes([0x48]) + mid[:4] + struct.pack("<H", 4)                          # 7 bytes
        self.assertEqual(lz4_block_decode(lz_big, 64), big)
        self.assertEqual(lz4_block_decode(lz_mid, 16), mid)
        stored = small + lz_mid + lz_big                             # smallest first
        file = build(4, 4, 4, stored, mips=3, compressed=[8, 7, 4], lz4=True)
        intro = len(file) - len(stored)                              # where the pixels begin
        file = intro.to_bytes(4, "little") + file[4:]
        png = decode_vtex_c(file)
        self.assertEqual(png_size(png), (4, 4))
        rows = png_pixels(png)
        self.assertEqual(rows[3][:4], bytes([9, 8, 7, 255]), "mip 0 is the 64-byte mip, not the small ones")

    def test_zstd_packed_mip(self):
        import zstandard
        big = bytes([5, 6, 7, 255] * 16)
        packed = zstandard.ZstdCompressor().compress(big)
        png = decode_vtex_c(build(4, 4, 4, packed, compressed=[len(packed)], zstd=True))
        self.assertEqual(png_pixels(png)[1][:4], bytes([5, 6, 7, 255]))


def build_real(fmt, w, h, pixels: bytes, pad_after=0, intro_at=None):
    """The compiler's own layout: the resource header, the block table, the VTex struct right
    after it - and the PIXELS at the offset the header's first u32 names, padded out to the
    compiler's 16-byte line, optionally with NUL padding AFTER the last mip too."""
    data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) +
                struct.pack("<HHH", w, h, 1) + struct.pack("<BB", fmt, 1) +
                struct.pack("<I", 0) + struct.pack("<II", 8, 0))
    data_off = 16 + 12                                     # right after the one table entry
    line = (data_off + len(data_hdr) + 15) & ~15
    intro = line if intro_at is None else intro_at
    head = struct.pack("<IHHII", intro, 12, 0, 8, 1)
    table = b"DATA" + struct.pack("<II", data_off - 20, len(data_hdr))
    return (head + table + data_hdr + b"\x00" * (line - data_off - len(data_hdr))
            + pixels + b"\x00" * pad_after)


class RealLayoutTest(unittest.TestCase):
    """Files the way Valve's own compiler writes them: the picture/pixels at the offset the
    header's first u32 names, whole-file padding after them - the layout every gray icon had."""

    def test_the_embedded_png_at_the_intro_offset(self):
        inner = encode_png(bytes([7, 8, 9, 255]) * 4, 2, 2)
        out = decode_vtex_c(build_real(16, 2, 2, inner))
        self.assertEqual(out, inner)

    def test_the_embedded_png_after_the_struct_is_found_by_signature(self):
        # a file whose first u32 does NOT land on the picture (it names the struct area): the
        # picture is still in there, and the signature scan is what must find it
        inner = encode_png(bytes([11, 12, 13, 255]) * 4, 2, 2)
        data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) +
                    struct.pack("<HHH", 2, 2, 1) + struct.pack("<BB", 16, 1) +
                    struct.pack("<I", 0) + struct.pack("<II", 8, 0))
        data_off = 16 + 12
        head = struct.pack("<IHHII", data_off, 12, 0, 8, 1)    # points at the struct, not the PNG
        table = b"DATA" + struct.pack("<II", data_off - 20, len(data_hdr) + len(inner))
        file = head + table + data_hdr + inner + b"\x00" * 3
        out = decode_vtex_c(file)
        self.assertEqual(out, inner)

    def test_bgra_pixels_with_padding_after_the_last_mip(self):
        # NUL padding after the pixels: an end-of-file anchor lands inside them and the picture
        # comes out shifted - the intro anchor is the one the compiler meant
        px = bytes([10, 20, 30, 255, 1, 2, 3, 128])          # 2x1: two pixels, one row
        png = decode_vtex_c(build_real(28, 2, 1, px, pad_after=9))
        row = png_pixels(png)[0]
        self.assertEqual(row[:8], bytes([30, 20, 10, 255, 3, 2, 1, 128]))

    def test_bgra_pixels_without_padding_still_work(self):
        px = bytes([10, 20, 30, 255])
        png = decode_vtex_c(build_real(28, 1, 1, px))
        self.assertEqual(png_pixels(png)[0][:4], bytes([30, 20, 10, 255]))

    def test_a_picture_signature_inside_other_data_is_not_trusted(self):
        # a PNG header deep inside the file whose IEND is NOT at the end: never taken
        inner = encode_png(bytes([1, 2, 3, 255]) * 4, 2, 2)
        junk = b"\x89PNG\r\n\x1a\n" + b"x" * 500              # a signature with no IEND after it
        data_hdr = (struct.pack("<HH4f", 1, 0, 0, 0, 0, 0) +
                    struct.pack("<HHH", 2, 2, 1) + struct.pack("<BB", 16, 1) +
                    struct.pack("<I", 0) + struct.pack("<II", 8, 0))
        head = struct.pack("<IHHII", 16 + 12, 12, 0, 8, 1)
        table = b"DATA" + struct.pack("<II", 4, len(data_hdr))
        file = head + table + data_hdr + junk + inner[:0]      # junk at the end, no whole picture
        self.assertIsNone(decode_vtex_c(file))


class ReferenceCrossCheck(unittest.TestCase):
    """BC1/BC3 against Pillow's independent decoder on random blocks (skipped without Pillow)."""
    def test_matches_pillow(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow not installed")
        import random
        from chameleon.vtex import decode_bc1, decode_bc3
        rnd = random.Random(5)
        for fn, bs, fid in ((decode_bc1, 8, 1), (decode_bc3, 16, 3)):
            for _ in range(60):
                data = bytes(rnd.getrandbits(8) for _ in range(4 * 4 * bs))
                ref = Image.frombytes("RGBA", (16, 16), data, "bcn", fid).tobytes()
                self.assertEqual(fn(data, 16, 16), ref)


if __name__ == "__main__":
    unittest.main()


class RealCompiledTextures(unittest.TestCase):
    """If real .vtex_c files are available (set CHAMELEON_REAL_VTEX to a folder) every one must decode and be well formed."""
    def test_real_files(self):
        import os, glob
        root = os.environ.get("CHAMELEON_REAL_VTEX")
        if not root:
            self.skipTest("set CHAMELEON_REAL_VTEX to a folder with real .vtex_c files")
        files = glob.glob(os.path.join(root, "**", "*.vtex_c"), recursive=True)
        self.assertTrue(files)
        for f in files:
            data = open(f, "rb").read()
            png = decode_vtex_c(data)
            self.assertIsNotNone(png, f)
            w, h = png_size(png)
            self.assertEqual((w, h), (VTex(data).width, VTex(data).height), f)
