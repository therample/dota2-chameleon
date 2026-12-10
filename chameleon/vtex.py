"""
Decodes the biggest mip of a compiled Source 2 texture (.vtex_c) into PNG bytes. No Qt needed.

Most panorama icons need no decoding at all: the .vtex_c is a small resource header with the
untouched picture (PNG, sometimes JPEG/WEBP) appended, and the header's first u32 says where the
picture starts (the way d2mm and Source 2 Viewer read it - the format BYTE says something else
and must not be trusted, which is why item icons used to come out grey).

Layout (checked against ValveResourceFormat's Texture.cs):
  resource header : u32 (file size / where the embedded picture starts), u16 headerVersion, u16 version, u32 blockOffset, u32 blockCount
  block table     : blockCount x (4cc type, u32 offset(relative to the field itself), u32 size)
  DATA block      : u16 version, u16 flags, 4 x f32 reflectivity, u16 width, u16 height, u16 depth,
                    u8 format, u8 mipCount, u32 picmip0Res, u32 extraOffset, u32 extraCount, ...
  extra data      : (u32 type, u32 offset, u32 size) ...; type 4 = compressed mip sizes
  pixel data      : right after the DATA block, mips stored SMALLEST first, so mip 0 is the last one.
Formats handled: embedded PNG/JPEG/WEBP (returned as is), DXT1, DXT5, RGBA8888, BGRA8888, I8,
IA88, BC7 (only if Pillow is installed) - for any of them the compiler's YCoCg conversion is
undone when the texture was compiled with it: the edit info says so, or the pixels themselves
do. Anything else returns None and the caller falls back to the CDN.
"""
import struct
import zlib
from typing import List, Optional, Tuple

F_DXT1, F_DXT5, F_I8, F_RGBA8888 = 1, 2, 3, 4
F_JPEG_RGBA, F_PNG_RGBA, F_JPEG_DXT5, F_PNG_DXT5 = 15, 16, 17, 18
F_BC7, F_IA88, F_BGRA8888, F_WEBP_RGBA, F_WEBP_DXT5 = 20, 22, 28, 29, 30
_EMBEDDED = {F_JPEG_RGBA, F_PNG_RGBA, F_JPEG_DXT5, F_PNG_DXT5, F_WEBP_RGBA, F_WEBP_DXT5}
_BLOCK_BYTES = {F_DXT1: 8, F_DXT5: 16, F_BC7: 16}
_BPP = {F_I8: 1, F_IA88: 2, F_RGBA8888: 4, F_BGRA8888: 4}


# ------------------------------------------------------------------ small codecs
def lz4_block_decode(src: bytes, out_size: int) -> bytes:
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]; i += 1
        lit = token >> 4
        if lit == 15:
            while i < n:
                b = src[i]; i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]; i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        mlen = token & 15
        if mlen == 15:
            while i < n:
                b = src[i]; i += 1
                mlen += b
                if b != 255:
                    break
        mlen += 4
        start = len(out) - off
        if off <= 0 or start < 0:
            raise ValueError("bad LZ4 offset")
        # slice copy instead of byte-by-byte (an overlapping window is
        # repeated, which is exactly what the byte loop produced)
        if off >= mlen:
            out += out[start:start + mlen]
        else:
            seg = out[start:]
            times, rem = divmod(mlen, off)
            out += seg * times + seg[:rem]
    if len(out) != out_size:
        raise ValueError(f"LZ4 size mismatch {len(out)} != {out_size}")
    return bytes(out)


def _rgb565(v: int) -> Tuple[int, int, int]:
    # standard bit replication (identical to GPU / reference decoders)
    r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))


def _bc1_colors(c0: int, c1: int, allow_alpha: bool):
    a, b = _rgb565(c0), _rgb565(c1)
    cols = [a + (255,), b + (255,)]
    if c0 > c1 or not allow_alpha:
        cols.append(tuple((2 * x + y) // 3 for x, y in zip(a, b)) + (255,))
        cols.append(tuple((x + 2 * y) // 3 for x, y in zip(a, b)) + (255,))
    else:
        cols.append(tuple((x + y) // 2 for x, y in zip(a, b)) + (255,))
        cols.append((0, 0, 0, 0))
    return cols


def decode_bc1(data: bytes, w: int, h: int) -> bytes:
    px = bytearray(w * h * 4)
    bw, bh = (w + 3) // 4, (h + 3) // 4
    pos = 0
    for by in range(bh):
        for bx in range(bw):
            c0, c1, bits = struct.unpack_from("<HHI", data, pos); pos += 8
            cols = _bc1_colors(c0, c1, True)
            for j in range(4):
                for i in range(4):
                    x, y = bx * 4 + i, by * 4 + j
                    if x < w and y < h:
                        px[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(cols[(bits >> (2 * (4 * j + i))) & 3])
    return bytes(px)


def decode_bc3(data: bytes, w: int, h: int) -> bytes:
    px = bytearray(w * h * 4)
    bw, bh = (w + 3) // 4, (h + 3) // 4
    pos = 0
    for by in range(bh):
        for bx in range(bw):
            a0, a1 = data[pos], data[pos + 1]
            abits = int.from_bytes(data[pos + 2:pos + 8], "little")
            alphas = [a0, a1]
            if a0 > a1:
                alphas += [((7 - k) * a0 + k * a1) // 7 for k in range(1, 7)]
            else:
                alphas += [((5 - k) * a0 + k * a1) // 5 for k in range(1, 5)] + [0, 255]
            c0, c1, bits = struct.unpack_from("<HHI", data, pos + 8); pos += 16
            cols = _bc1_colors(c0, c1, False)
            for j in range(4):
                for i in range(4):
                    x, y = bx * 4 + i, by * 4 + j
                    if x < w and y < h:
                        r, g, b, _ = cols[(bits >> (2 * (4 * j + i))) & 3]
                        a = alphas[(abits >> (3 * (4 * j + i))) & 7]
                        px[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes((r, g, b, a))
    return bytes(px)


def encode_png(rgba: bytes, w: int, h: int) -> bytes:
    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------ container
class VTex:
    def __init__(self, data: bytes):
        self.data = data
        if len(data) < 16:
            raise ValueError("too small")
        _size, _hv, _ver, block_off, block_cnt = struct.unpack_from("<IHHII", data, 0)
        pos = 8 + block_off
        self.data_off = self.data_size = None
        for _ in range(block_cnt):
            typ = data[pos:pos + 4]
            off, size = struct.unpack_from("<II", data, pos + 4)
            if typ == b"DATA":
                self.data_off, self.data_size = pos + 4 + off, size
            pos += 12
        if self.data_off is None:
            raise ValueError("no DATA block")
        d = self.data_off
        self.version, self.flags = struct.unpack_from("<HH", data, d)
        self.width, self.height, self.depth = struct.unpack_from("<HHH", data, d + 20)
        self.format, self.mips = struct.unpack_from("<BB", data, d + 26)
        extra_off, extra_cnt = struct.unpack_from("<II", data, d + 32)
        # VTexExtraData (ValveResourceFormat): 1 FALLBACK_BITS, 2 SHEET, 3 METADATA, 4 COMPRESSED_MIP_SIZE.
        # Type 3 is METADATA - its payload is the display rect (the picture's own size inside a
        # power-of-two-filled texture, read by _fill_size); reading it as compressed mip sizes is
        # how a whole family of icons came out as garbage or went missing.
        self.compressed: Optional[List[int]] = None
        self.is_lz4 = False
        self.is_zstd = False
        p = d + 32 + extra_off
        for _ in range(extra_cnt):
            try:
                t, o, s = struct.unpack_from("<III", data, p)
            except struct.error:
                break
            if t == 4:                                     # COMPRESSED_MIP_SIZE
                base = p + 4 + o
                try:
                    flag, mo, mc = struct.unpack_from("<III", data, base)
                    if 0 < mc <= 64:                        # one size per mip level, never more
                        self.compressed = list(struct.unpack_from(f"<{mc}i", data, base + 4 + mo))
                        self.is_lz4 = flag == 1
                        self.is_zstd = flag == 2
                except struct.error:
                    pass                                    # a payload that is not what we expect: ignore it
            p += 12
        self.pixels_off = self.data_off + self.data_size

    def _mip_dims(self, level: int) -> Tuple[int, int]:
        return max(1, self.width >> level), max(1, self.height >> level)

    def _mip_size(self, level: int) -> int:
        w, h = self._mip_dims(level)
        if self.format in _BLOCK_BYTES:
            w, h = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)
            return (w * h >> 4) * _BLOCK_BYTES[self.format]
        return w * h * _BPP.get(self.format, 4)

    def _stored_mip_size(self, level: int) -> int:
        """A mip's size on disk: its compressed size when the mips are packed (and smaller),
        else its plain size. The compressed sizes list is indexed BY MIP LEVEL (mip 0 first),
        the way ValveResourceFormat reads it - not by the order the mips sit in the file."""
        s = self._mip_size(level)
        if self.compressed and (self.is_lz4 or self.is_zstd) and level < len(self.compressed):
            c = self.compressed[level]
            if 0 < c < s:
                return c
        return s

    def mip0_bytes(self) -> bytes:
        """
        Mips are stored smallest first, so mip 0 is the LAST block of pixels. Its start is the
        offset the resource header's first u32 names (the compiler puts the pixels after the
        header and its structs) plus the stored size of every smaller mip - exact, the way
        ValveResourceFormat walks the chain. The end-of-file anchor stays as the fallback for
        files whose first u32 is not the pixel offset. NUL padding a compiler can leave after
        the last mip defeats the end anchor (it lands inside the pixels), so the intro anchor
        wins whenever both are valid.
        """
        full = self._mip_size(0)
        size0, packed = full, False
        if self.compressed and (self.is_lz4 or self.is_zstd):
            c0 = self.compressed[0]
            if 0 < c0 <= full:
                size0, packed = c0, True
        intro = struct.unpack_from("<I", self.data, 0)[0] if len(self.data) >= 4 else 0
        # the pixels of the earlier (smaller) mips sit before mip 0
        smaller = sum(self._stored_mip_size(l) for l in range(1, self.mips)) if self.mips > 1 else 0
        intro_anchor = intro + smaller if 0 < intro < len(self.data) else -1
        end_anchor = len(self.data) - size0
        start = end_anchor
        if (intro_anchor >= self.data_off + 8 and intro_anchor + size0 <= len(self.data) and intro >= 16):
            # both anchors are valid but differ: the file has trailing bytes that are not mip 0
            # (NUL padding) - the intro anchor is the one the compiler meant
            start = intro_anchor
        if start < self.data_off + 8:                     # file shorter than the header claims -> not decodable
            raise ValueError("truncated texture")
        if packed:
            raw = self.data[start:start + size0]
            if self.is_zstd:
                import zstandard                          # optional dependency (also used by the menu background)
                return zstandard.ZstdDecompressor().decompress(raw, max_output_size=full)
            return lz4_block_decode(raw, full)
        return self.data[start:]


def describe_vtex_c(data: bytes) -> str:
    """One-line description of a texture (used by the diagnose tool)."""
    try:
        t = VTex(data)
        names = {1: "DXT1", 2: "DXT5", 3: "I8", 4: "RGBA8888", 15: "JPEG_RGBA8888", 16: "PNG_RGBA8888",
                 17: "JPEG_DXT5", 18: "PNG_DXT5", 19: "BC6H", 20: "BC7", 22: "IA88", 28: "BGRA8888"}
        pack = "zstd" if t.is_zstd else ("lz4" if t.is_lz4 else "no")
        return (f"{t.width}x{t.height} format={names.get(t.format, t.format)} mips={t.mips} "
                f"packed={pack} extra_sizes={t.compressed}")
    except Exception as e:
        return f"unreadable ({e})"


def _fill_size(data: bytes, tex: "VTex") -> Optional[Tuple[int, int]]:
    """
    The picture's own size when the compiler filled it out to a power of two: the METADATA extra
    data (type 3, the same type number ValveResourceFormat calls METADATA) carries the display
    rect - a u16 always zero, then width and height. An item icon is 256x170 kept in a 256x256
    texture; drawn whole, the 86 rows under the item were a smear of whatever the compressor
    left there.
    """
    d = tex.data_off
    if d + 40 > len(data):
        return None
    extra_off, extra_cnt = struct.unpack_from("<II", data, d + 32)
    first = d + 32 + extra_off
    for i in range(min(16, extra_cnt)):
        e = first + i * 12
        if e + 12 > len(data):
            return None
        t, o, _s = struct.unpack_from("<III", data, e)
        if t != 3:                                     # METADATA (the display rect)
            continue
        at = e + 4 + o
        if at + 6 > len(data):
            return None
        w, h = struct.unpack_from("<HH", data, at + 2)
        return (w, h) if w > 0 and h > 0 else None
    return None


def _ycocg(rgba: bytearray):
    """The compiler's "Image YCoCg Conversion" step, undone: Co in RED, Cg in green, the scale
    factor in BLUE, the brightness in alpha (ValveResourceFormat's Decode_YCoCg). Without this
    a YCoCg texture decodes into olive/yellow garbage; with the channels read in the wrong
    order it comes out washed-out grey - which is exactly what the catalog's icons looked like.
    """
    for i in range(0, len(rgba), 4):
        r, g, b, a = rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3]
        scale = ((b >> 3) + 1)
        co = (r - 128.0) / scale
        cg = (g - 128.0) / scale
        y = float(a)
        rr = y + co - cg
        gg = y + cg
        bb = y - co - cg
        rgba[i] = 0 if rr < 0 else (255 if rr > 255 else int(rr + 0.5))
        rgba[i + 1] = 0 if gg < 0 else (255 if gg > 255 else int(gg + 0.5))
        rgba[i + 2] = 0 if bb < 0 else (255 if bb > 255 else int(bb + 0.5))
        rgba[i + 3] = 255


# the algorithm's own name, exactly as every compiler version spells it inside the special
# dependency ("Texture Compiler Version Image YCoCg Conversion" today, other versions wrote
# other words around it - the name itself never changed)
_YCOCG_MARK = b"YCoCg"


def _block_span(data: bytes, want: bytes) -> Optional[Tuple[int, int]]:
    """(offset, size) of a block from the resource header's block table. The compiler writes
    its blocks wherever it pleases - the edit info usually sits before the DATA block, but
    the position is never assumed: a block table that does not name the block answers None."""
    if len(data) < 20:
        return None
    try:
        _size, _hv, _ver, block_off, block_cnt = struct.unpack_from("<IHHII", data, 0)
    except struct.error:
        return None
    if block_cnt > 64 or block_off + 8 > len(data):
        return None
    pos = 8 + block_off
    for _ in range(block_cnt):
        if pos + 12 > len(data):
            return None
        typ = data[pos:pos + 4]
        off, size = struct.unpack_from("<II", data, pos + 4)
        if typ == want:
            at = pos + 4 + off
            if 0 < at <= len(data):
                return at, size
        pos += 12
    return None


def _redi_strings(data: bytes, sub: int, stride: int, cap: int = 64) -> List[str]:
    """The first string of every entry in one list of the resource edit info (REDI) - the
    same layout ValveResourceFormat reads: nine sub-blocks, each a table of (offset, count)
    pairs (InputDependencies 0, AdditionalInputDependencies 1, ArgumentDependencies 2,
    SpecialDependencies 3, ...), entries of `stride` bytes whose first field is a
    NUL-terminated offset-string. Every bound is checked: an edit info too broken to parse
    answers "nothing", never garbage."""
    redi = _block_span(data, b"REDI")
    if redi is None:
        return []
    at = redi[0]
    if at + (sub + 1) * 8 > len(data):
        return []
    off, cnt = struct.unpack_from("<II", data, at + sub * 8)
    entries = at + sub * 8 + off
    if not (0 < entries <= len(data)) or cnt > 4096:
        return []
    out: List[str] = []
    for i in range(min(cnt, cap)):
        e = entries + i * stride
        if e + 4 > len(data):
            break
        rel = struct.unpack_from("<I", data, e)[0]
        s = e + rel
        if 0 < s < len(data):
            end = data.find(b"\x00", s, s + 160)
            if end > s:
                out.append(data[s:end].decode("utf-8", "replace"))
    return out


def _is_ycocg(data: bytes) -> bool:
    """True when the texture was compiled with the YCoCg conversion. Two looks, each catching
    what the other misses:
      1. the edit info's SpecialDependencies, parsed the way ValveResourceFormat reads them
         (it matches the dependency whose compiler is "CompileTexture" and whose string names
         the algorithm): whatever words the compiler version wrote around the name, wherever
         in the file the block sits - an exact match on one full spelling missed exactly
         this, and those icons came out yellow;
      2. the algorithm's name as raw bytes anywhere in the file - an edit info stored the
         newer RED2 way (a KV3 document this walker does not open), or too broken to walk,
         still says what the compiler did to the pixels as long as its strings survived.
    (A third look - at the pixels themselves - lives in _looks_ycocg and is taken by the
    decoder, which has the picture in hand.)"""
    for s in _redi_strings(data, 3, 16):
        if "ycocg" in s.lower():
            return True
    return data.find(_YCOCG_MARK) >= 0


def _looks_ycocg(rgba: bytearray) -> bool:
    """Whether DECODED pixels are a picture the compiler's YCoCg step still hides in.
    Three signatures, all required - calibrated on the game's own YCoCg textures (61 files:
    the announcer icon and sixty custom-game spellicons) against 3769 real game icons, on
    which it never fires:
      1. the scale byte sits in BLUE and nowhere else: a handful of distinct values, each a
         multiple of 8 (uncompressed storage: (scale-1)<<3) or 5-to-8-bit replicated
         ((b & 7) == (b >> 5) - what BC1's RGB565 rounding leaves of a constant byte; the
         old test demanded multiples of 8 and lost every scale above 4). Real pictures
         have hundreds of blues.
      2. the brightness sits in ALPHA - the Y picture sweeps the range - instead of artwork
         opacity (all 0/255, or one flat value).
      3. the round trip comes back a real picture: undo the conversion per sampled pixel -
         a true YCoCg texture was a picture before the compiler encoded it, so its channels
         land inside [0,255] (DXT noise gets a few points of slack). Glow and gradient
         artwork that happens to wear signatures 1 and 2 decodes to values far outside,
         and the share of such pixels is what tells them apart.
    Dark and bright YCoCg pictures (alpha pinned near the ends) and large scale bytes pass
    all three - the previous heuristic gave up on exactly those and shipped olive-green
    icons. Flat alpha (0/255 only) still cannot be told from opaque artwork and needs the
    edit info's word for it."""
    n = len(rgba) // 4
    if n < 256:
        return False
    step = max(1, n // 3000)
    blues = set()
    alphas = set()
    tot = scale_ok = mid = bsum = bad = 0
    lo_n = lo_sum = 0
    for i in range(0, n, step):
        o = i * 4
        r, g, b, a = rgba[o], rgba[o + 1], rgba[o + 2], rgba[o + 3]
        blues.add(b)
        if len(blues) > 12:                          # a scale byte takes a handful of values
            return False
        alphas.add(a)
        tot += 1
        scale_ok += (b & 7) == 0 or (b & 7) == (b >> 5)
        bsum += b
        if 0 < a < 250:
            mid += 1
        s = (b >> 3) + 1
        co = (r - 128.0) / s
        cg = (g - 128.0) / s
        rr = a + co - cg
        gg = a + cg
        bb = a - co - cg
        if rr < -10 or rr > 265 or gg < -10 or gg > 265 or bb < -10 or bb > 265:
            bad += 1
        if a < 32:                                   # where the brightness is lowest a real
            lo_n += 1                                # picture's chroma is small: the encoder
            lo_sum += abs(r - 128) + abs(g - 128)    # squeezed it into the byte range
    if (tot < 200 or scale_ok < tot * 0.97 or bsum > tot * 120
            or (mid < tot * 0.25 and len(alphas) < 24) or bad > tot * 0.08):
        return False
    return lo_n < 100 or lo_sum <= lo_n * 150


def png_has_yellow_cast(png: bytes) -> bool:
    """
    True when a PNG image (as stored inside a PNG_DXT5 / PNG_RGBA8888 texture, or a plain .png file) has the
    yellow cast - 8-bit non-interlaced RGB / RGBA PNGs only. Anything else returns False so the picture is
    kept: the check must never reject something it could not read. Most Dota panorama icons are embedded
    PNGs, and the tinted-hero-picture setting has to work for them too.
    """
    px = _png_pixels(png)
    return px is not None and yellow_cast(px)


def _png_pixels(data: bytes) -> Optional[bytes]:
    """RGBA pixels of an 8-bit non-interlaced RGB (2) / RGBA (6) PNG, or None for any other layout."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, w, h, nch = 8, bytearray(), 0, 0, 0
    while pos + 8 <= len(data):
        ln = int.from_bytes(data[pos:pos + 4], "big")
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            if len(body) < 13:
                return None
            w, h = int.from_bytes(body[0:4], "big"), int.from_bytes(body[4:8], "big")
            depth, ctype, interlace = body[8], body[9], body[12]
            if depth != 8 or interlace != 0 or ctype not in (2, 6) or w <= 0 or h <= 0 or w > 8192 or h > 8192:
                return None
            nch = 3 if ctype == 2 else 4
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
    if nch == 0 or not idat:
        return None
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error:
        return None
    stride = w * nch
    if len(raw) < (stride + 1) * h:
        return None
    out = bytearray(stride * h)
    prev = bytearray(stride)
    for y in range(h):
        at = y * (stride + 1)
        f = raw[at]
        line = bytearray(raw[at + 1:at + 1 + stride])
        if f == 1:
            for i in range(nch, stride):
                line[i] = (line[i] + line[i - nch]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                left = line[i - nch] if i >= nch else 0
                line[i] = (line[i] + (left + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - nch] if i >= nch else 0
                b = prev[i]
                c = prev[i - nch] if i >= nch else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    if nch == 3:                                        # RGB -> RGBA
        rgba = bytearray(w * h * 4)
        for i in range(w * h):
            rgba[i * 4:i * 4 + 3] = out[i * 3:i * 3 + 3]
            rgba[i * 4 + 3] = 255
        return bytes(rgba)
    return bytes(out)


def yellow_cast(rgba: bytes) -> bool:
    """
    True when an image is dominated by a yellow or yellow-GREEN cast (R and G high, B far lower) - the signature of a
    mis-decoded or wrong texture. Pure green (R low) and orange/red (G low) pictures are NOT flagged.
    """
    n = len(rgba) // 4
    if n == 0:
        return False
    r = g = b = c = 0
    for i in range(0, n, 5):
        o = i * 4
        if rgba[o + 3] > 128:
            r += rgba[o]; g += rgba[o + 1]; b += rgba[o + 2]; c += 1
    if c < 3:
        return False
    r, g, b = r / c, g / c, b / c
    hi = max(r, g)
    if hi < 105 or b >= 0.5 * hi or hi - b <= 55:
        return False
    return (r >= 0.55 * g) if g >= r else (g >= 0.75 * r)


def _embedded_at(data: bytes, start: int) -> Optional[bytes]:
    """
    The picture a .vtex_c carries whole, when `start` (the resource header's first u32 - the way
    d2mm and Source 2 Viewer read it) points at its signature. The format BYTE is never asked:
    most panorama icons are an untouched PNG behind a small header whose format field says
    something else entirely, and trusting that field is exactly why almost every item icon came
    out grey. The file must END on its picture (NUL padding to a 16-byte line is fine).
    """
    if not (0 < start < len(data) - 8):
        return None
    head = data[start:start + 8]
    if head[:4] == b"\x89PNG":
        end = data.rfind(b"IEND")
        if end < 0 or end + 8 > len(data) or data[end + 8:].strip(b"\x00"):
            return None
        return data[start:end + 8]
    if head[:3] == b"\xff\xd8\xff":                       # JPEG: ends on its EOI marker
        end = data.rfind(b"\xff\xd9")
        if end < 0 or end + 2 > len(data) or data[end + 2:].strip(b"\x00"):
            return None
        return data[start:end + 2]
    if head[:4] == b"RIFF" and data[start + 8:start + 12] == b"WEBP":
        size = struct.unpack_from("<I", data, start + 4)[0]      # the RIFF chunk says its own end
        end = start + 8 + size
        if end > len(data) or data[end:].strip(b"\x00"):
            return None
        return data[start:end]
    return None


_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_JPEG_SIG = b"\xff\xd8\xff"
_MIN_EMBEDDED = 32               # a real picture is never smaller; the end-of-file check does the rest


def _embedded_scan(data: bytes, not_before: int = 0) -> Optional[bytes]:
    """
    The picture a .vtex_c carries whole, found by SIGNATURE wherever it sits. Where the picture
    begins is a compiler's choice: behind the header (the first u32 points at it), after the
    VTex struct, after the extra-data entries - so when the offset the header names does not
    land on one, the file itself is searched. A signature found this way is only trusted when
    the picture runs to the end of the file (NUL padding aside): a signature inside other data
    never does. This is the path that makes an icon load whatever layout shipped it.
    """
    for sig, endmark, tail in ((_PNG_SIG, b"IEND", 8), (_JPEG_SIG, b"\xff\xd9", 2)):
        at = data.find(sig, not_before)
        while at >= 0:
            if len(data) - at >= _MIN_EMBEDDED:
                end = data.rfind(endmark)
                if end > at and end + tail <= len(data) and data[end + tail:].strip(b"\x00") == b"":
                    return data[at:end + tail]
            at = data.find(sig, at + 1)
    at = data.find(b"WEBP", not_before)
    while at >= 8:
        riff = at - 8
        if data[riff:riff + 4] == b"RIFF" and len(data) - riff >= _MIN_EMBEDDED:
            size = struct.unpack_from("<I", data, riff + 4)[0]
            end = riff + 8 + size
            if end <= len(data) and data[end:].strip(b"\x00") == b"":
                return data[riff:end]
        at = data.find(b"WEBP", at + 1)
    return None


def decode_vtex_c(data: bytes, reject_yellow: bool = False) -> Optional[bytes]:
    """PNG (or the embedded JPEG/PNG/WEBP) bytes for mip 0, or None when the format isn't supported
    (or, with reject_yellow, when the decoded picture has a yellow cast and should not be trusted)."""
    try:
        # the embedded picture first, WITHOUT asking the format byte: this is the one path that
        # covers most panorama icons. Two tries: the offset the header names (d2mm's read), and
        # a search for the signature wherever the compiler put the picture - between them every
        # layout that ships a whole picture decodes, whatever its header claims.
        embedded = _embedded_at(data, struct.unpack_from("<I", data, 0)[0] if len(data) >= 16 else 0)
        if embedded is None:
            embedded = _embedded_scan(data)
        if embedded is not None:
            if reject_yellow and embedded[:4] == b"\x89PNG" and png_has_yellow_cast(embedded):
                return None                           # tinted picture: refuse it like a mis-decoded one
            return embedded
        tex = VTex(data)
        w, h, fmt = tex.width, tex.height, tex.format
        if w <= 0 or h <= 0 or w > 8192 or h > 8192:
            return None
        if fmt in _EMBEDDED:
            # a texture that says it keeps a picture but the header does not point at one: scan
            # for the signature after the DATA block (kept for files built by other compilers)
            tail = tex.data[tex.data_off + 40:]
            for sig in (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF"):
                i = tail.find(sig)
                if i >= 0:
                    tail = tail[i:]
                    break
            else:
                return None
            if tail[:4] == b"\x89PNG":
                end = tail.rfind(b"IEND")
                # the file may sit on NUL padding up to the next 16-byte line: that padding is
                # fine (refusing it is one reason icons came out grey), anything else is not a
                # whole file and must not be guessed at
                if end < 0 or end + 8 > len(tail) or tail[end + 8:].strip(b"\x00"):
                    return None
                tail = tail[:end + 8]                        # the picture, without the padding
                if reject_yellow and png_has_yellow_cast(tail):
                    return None
            return tail
        raw = tex.mip0_bytes()
        ycocg = False
        if fmt == F_DXT1:
            rgba = bytearray(decode_bc1(raw, w, h))
        elif fmt == F_DXT5:
            rgba = bytearray(decode_bc3(raw, w, h))
            # YCoCg lives in DXT5: undo it, or the icon is olive/yellow garbage. The edit
            # info decides; when even that is unreadable, the pixels themselves are asked.
            ycocg = _is_ycocg(data) or _looks_ycocg(rgba)
        elif fmt == F_RGBA8888:
            rgba = bytearray(raw[:w * h * 4])
            # the conversion is not tied to DXT5 alone (ValveResourceFormat undoes it for
            # every format); the pixels back the metadata up when the edit info is unreadable
            ycocg = _is_ycocg(data) or _looks_ycocg(rgba)
        elif fmt == F_BGRA8888:
            b = bytearray(raw[:w * h * 4]); b[0::4], b[2::4] = raw[2:w * h * 4:4], raw[0:w * h * 4:4]; rgba = b
            ycocg = _is_ycocg(data) or _looks_ycocg(rgba)
        elif fmt == F_I8:
            rgba = bytearray(b"".join(bytes((v, v, v, 255)) for v in raw[:w * h]))
        elif fmt == F_IA88:
            rgba = bytearray(b"".join(bytes((raw[i], raw[i], raw[i], raw[i + 1])) for i in range(0, w * h * 2, 2)))
        elif fmt == F_BC7:
            try:
                from PIL import Image                      # optional dependency
                im = Image.frombytes("RGBA", (w, h), raw, "bcn", 7)
                rgba = bytearray(im.tobytes())
                ycocg = _is_ycocg(data) or _looks_ycocg(rgba)
            except Exception:
                return None
        else:
            return None
        if len(rgba) < w * h * 4:
            return None
        if ycocg:
            _ycocg(rgba)
        # an icon the compiler filled out to a power of two: crop to its own size
        fw = _fill_size(data, tex)
        if fw is not None and fw[0] <= w and fw[1] <= h and fw != (w, h):
            cw, ch = fw
            cut = bytearray()
            stride = w * 4
            for y in range(ch):
                cut += rgba[y * stride:(y * stride) + cw * 4]
            rgba, w, h = cut, cw, ch
        if reject_yellow and yellow_cast(bytes(rgba)):
            return None
        return encode_png(bytes(rgba), w, h)
    except Exception:
        return None
