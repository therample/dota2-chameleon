"""
Binary KV3 + compiled Source 2 resource containers, ported from Dota 2 Mod Manager's Rust core
(crates/mm-core/src/formats/{kv3.rs,resource.rs,lz4.rs}, GPL-3.0 by dota2modmanager).

What it gives Chameleon:
  * read a compiled resource's blocks (DATA / LaCo / NTRO / RERL ...) and replace one block's
    bytes, keeping the 16-byte alignment the format has (resource_blocks / resource_replace);
  * read a binary KV3 block of versions 1..5 (LZ4, none, and zstd when the 'zstandard' wheel is
    installed) into a tree, change numbers where they lie, and write the block back exactly the
    way it came (KV3Block.encode);
  * write a whole block anew from a tree (kv3_write), including the two-buffer layout
    of the game's version 5 sound event banks.

Used by: the announcer / mega-kill event scripts, the menu background layouts (LaCo), and the
prismatic-gem colour baking (particles + materials).
"""
import struct
from typing import Any, Dict, List, Optional, Tuple

_zstd: Any

try:
    import zstandard as _zstd
except ImportError:
    _zstd = None

MAGIC = 0x4B563300          # "KV3" + version byte
NONE, LZ4, ZSTD = 0, 1, 2
TRAILER = 0xFFEEDD00
FRAME = 16384
_MAX_BYTES = 128 * 1024 * 1024
_MAX_NODES = 1_000_000
_MAX_FRAMES = 65_536


class KV3Error(ValueError):
    pass


# --------------------------------------------------------------------- LZ4 block codec
def lz4_decode(src: bytes, size: int) -> bytes:
    """Decode a standalone block without preallocating its advertised length."""
    if not 0 <= size <= _MAX_BYTES:
        raise KV3Error(f"LZ4 output size {size} exceeds bounds")
    out = bytearray()
    _lz4_into(src, out, 0, size)
    if len(out) != size:
        raise KV3Error(f"LZ4 gave {len(out)} bytes, expected {size}")
    return bytes(out)


def lz4_literals(src: bytes) -> bytes:
    """The same bytes as one LZ4 block of literals only: valid LZ4, a little larger."""
    out = bytearray()
    if len(src) >= 15:
        out.append(0xF0)
        rest = len(src) - 15
        while rest >= 255:
            out.append(255)
            rest -= 255
        out.append(rest)
    else:
        out.append((len(src) & 0xF) << 4)
    out += src
    return bytes(out)


def _zstd_decompress(src: bytes, size: int) -> bytes:
    data = b"".join(_zstd_frames(src, size))
    if len(data) != size:
        raise KV3Error(f"zstd gave {len(data)} bytes, expected {size}")
    return data


def _zstd_frames(src: bytes, limit: int = _MAX_BYTES) -> List[bytes]:
    """Decode consecutive frames, including streaming frames without a content size."""
    if _zstd is None:
        raise KV3Error("this block is zstd-compressed: pip install zstandard")
    if not 0 <= limit <= _MAX_BYTES:
        raise KV3Error("zstd output size exceeds bounds")
    frames: List[bytes] = []
    pos = 0
    while pos < len(src):
        if len(frames) >= _MAX_FRAMES:
            raise KV3Error(f"too many zstd frames at {pos}")
        start = pos
        frame = bytearray()
        try:
            d = _zstd.ZstdDecompressor(max_window_size=_MAX_BYTES).decompressobj()
            while not d.eof:
                if pos == len(src):
                    raise KV3Error(f"truncated zstd frame at {pos}")
                # Limit expansion per call even for streams of consecutive RLE blocks.
                chunk = src[pos:pos + min(4096, 32 + limit // 32768)]
                decoded = d.decompress(chunk)
                if len(decoded) > limit:
                    raise KV3Error(f"zstd output exceeds limit at {pos}")
                frame.extend(decoded)
                limit -= len(decoded)
                pos += len(chunk)
            pos -= len(d.unused_data)
        except _zstd.ZstdError as ex:
            raise KV3Error(f"zstd at {pos}: {ex}") from ex
        if pos <= start:
            raise KV3Error(f"empty zstd input at {pos}")
        frames.append(bytes(frame))
    return frames


def _zstd_pack(src: bytes) -> bytes:
    if _zstd is None:
        raise KV3Error("this block is zstd-compressed: pip install zstandard")
    return _zstd.ZstdCompressor(level=3).compress(src)


# --------------------------------------------------------------------- resource container
def resource_blocks(data: bytes) -> List[Tuple[str, int, int, int]]:
    """[(name, entry_at, data_at, size)] in table order."""
    if len(data) < 16:
        raise KV3Error("resource: file too short")
    structured, version = struct.unpack_from("<IH", data)
    if version != 12 or not 16 <= structured <= len(data):
        raise KV3Error("resource: unsupported header or truncated structure")
    table = 8 + struct.unpack_from("<I", data, 8)[0]
    count = struct.unpack_from("<I", data, 12)[0]
    if count < 1 or count > 256 or table < 16 or table + count * 12 > structured:
        raise KV3Error("resource: unexpected block count")
    out = []
    for k in range(count):
        e = table + k * 12
        if e + 12 > len(data):
            raise KV3Error("resource: block table past the end")
        name = data[e:e + 4].decode("latin1")
        off, size = struct.unpack_from("<II", data, e + 4)
        at = e + 4 + off
        if size and (at < table + count * 12 or at + size > structured):
            raise KV3Error("resource: block outside the file")
        out.append((name, e, at, size))
    return out


def resource_find(data: bytes, name: str, nth: int = 0):
    hits = [b for b in resource_blocks(data) if b[0] == name]
    if len(hits) <= nth:
        raise KV3Error(f"resource: no {name} block #{nth}")
    return hits[nth]


def resource_data(data: bytes, name: str = "DATA", nth: int = 0) -> bytes:
    _, _, at, size = resource_find(data, name, nth)
    return data[at:at + size]


def _align16(n: int) -> int:
    return (n + 15) // 16 * 16


def resource_replace(data: bytes, name: str, nth: int, new: bytes) -> bytes:
    """The file with new bytes in place of the nth block of that name, blocks after it moved by a
    multiple of 16 bytes so they keep their alignment."""
    all_blocks = resource_blocks(data)
    block = [b for b in all_blocks if b[0] == name][nth]
    after = [b for b in all_blocks if b[2] > block[2]]
    end = min((b[2] for b in after), default=block[2] + block[3])
    gap = end - block[2]
    room = len(new) if not after else gap + _align16(len(new) - gap)
    out = bytearray(data[:block[2]])
    out += new
    out += b"\x00" * (block[2] + room - len(out))
    out += data[end:]
    _put_u32(out, block[1] + 8, len(new))
    for b in after:
        was = struct.unpack_from("<I", out, b[1] + 4)[0]
        _put_u32(out, b[1] + 4, was + room - gap)
    # VSND/VTEX can carry a stream after the structured part of the resource.
    _put_u32(out, 0, struct.unpack_from("<I", data)[0] + room - gap)
    return bytes(out)


def _put_u32(buf: bytearray, at: int, v: int):
    struct.pack_into("<I", buf, at, v)


# --------------------------------------------------------------------- the tree
class Cell:
    __slots__ = ("buffer", "offset", "width", "signed", "float")

    def __init__(self, buffer, offset, width, signed, float_):
        self.buffer, self.offset, self.width = buffer, offset, width
        self.signed, self.float = signed, float_

    def __repr__(self):
        return f"Cell(b{self.buffer}@{self.offset}w{self.width})"


class Node:
    """One value: ('object', dict) ('array', items, element, ty) ('number', ty, cell, type_at, raw)
    ('string', s) ('blob', i) ('other', ty, value).  Kept tuple-based for cheap copies."""
    __slots__ = ("kind", "ty", "flag", "members", "items", "element", "cell", "type_at", "raw", "s", "value", "index")

    def __init__(self, kind, ty=0, flag=0):
        self.kind, self.ty, self.flag = kind, ty, flag
        self.members: List[Tuple[str, "Node"]] = []
        self.items: List["Node"] = []
        self.element = None          # (ty, flag)
        self.cell: Optional[Cell] = None
        self.type_at: Optional[Cell] = None
        self.raw: Optional[bytes] = None
        self.s = ""
        self.value = None
        self.index = 0

    # ---- reading
    def get(self, name: str) -> Optional["Node"]:
        if self.kind == "object":
            for k, v in self.members:
                if k == name:
                    return v
        return None

    def set(self, name: str, node: "Node"):
        for i, (k, _) in enumerate(self.members):
            if k == name:
                self.members[i] = (name, node)
                return
        self.members.append((name, node))

    def as_str(self) -> Optional[str]:
        return self.s if self.kind == "string" else None

    def is_number(self) -> bool:
        return self.kind == "number"


def num_of(block: "KV3Block", node: Node) -> Optional[float]:
    """A number node's value: from its bytes, or from its type for 0/1."""
    if node.kind != "number":
        return None
    if node.cell is not None:
        return block.read_cell(node.cell)
    if node.raw is not None:
        return _raw_number(node.ty, node.raw)
    return 1.0 if node.ty in (16, 18, 27) else 0.0


def _raw_number(ty: int, raw: bytes) -> float:
    signed = ty in (22, 20, 11, 19, 3, 5)
    float_ = ty in (19, 5)
    if float_:
        return struct.unpack("<f" if len(raw) == 4 else "<d", raw)[0]
    fmt = {1: "<b" if signed else "<B", 2: "<h" if signed else "<H",
           4: "<i" if signed else "<I", 8: "<q" if signed else "<Q"}.get(len(raw))
    return struct.unpack(fmt, raw)[0] if fmt else 0.0


def detached(node: Node, block: "Optional[KV3Block]" = None) -> Node:
    """A node out of one block that can go into another: each number with its own bytes.
    Without `block` the numbers keep whatever bytes they already carry (a number read from a
    block points into that block's buffers, so it must take its bytes along - d2mm's detached)."""
    out = Node(node.kind, node.ty, node.flag)
    if node.kind == "number":
        out.raw = node.raw
        if out.raw is None and node.cell is not None:
            c = node.cell
            if block is not None:
                buf = block.buffers[c.buffer]
                out.raw = bytes(buf[c.offset:c.offset + c.width])
            out.cell = None
            out.type_at = None
        elif out.raw is not None:
            out.cell = None
            out.type_at = None
    elif node.kind == "object":
        out.members = [(k, detached(v, block)) for k, v in node.members]
    elif node.kind == "array":
        out.items = [detached(x, block) for x in node.items]
        out.element = node.element
    elif node.kind == "string":
        out.s = node.s
    elif node.kind == "other":
        out.value = node.value
    return out


class KV3Block:
    """A binary KV3 block, read in full; `encode` writes it back the way it came."""

    def __init__(self, version: int, fmt: bytes, buffers: List[bytes], strings: List[str],
                 root: Node, blobs: List[bytes], head: bytes, method: int,
                 fields: Dict[str, Tuple[int, int]], blob_part: bytes, tail: bytes,
                 inline: List[Tuple[int, int]], originals: List[bytes]):
        self.version, self.format = version, fmt
        self.buffers: list[bytes | bytearray] = list(buffers)
        self.strings, self.root = strings, root
        self.blobs, self.originals = blobs, originals
        self.head, self.method, self.fields = head, method, fields
        self.blob_part, self.tail, self.inline = blob_part, tail, inline

    # ---- numbers where they lie
    def _mut_buffer(self, i: int) -> bytearray:
        """Buffer `i` as a mutable in-place buffer (converted once, then reused).
        write_cell used to rebuild the whole buffer on every cell write
        (slice + concat), which made a many-colour recolor quadratic in the file size."""
        b = self.buffers[i]
        if not isinstance(b, bytearray):
            b = bytearray(b)
            self.buffers[i] = b
        return b

    def read_cell(self, c: Cell) -> float:
        b = self.buffers[c.buffer][c.offset:c.offset + c.width]
        if not len(b) == c.width:
            raise KV3Error("a cell outside its buffer")
        if c.float:
            return struct.unpack("<f" if c.width == 4 else "<d", b)[0]
        if c.signed:
            return float(struct.unpack({1: "<b", 2: "<h", 4: "<i", 8: "<q"}[c.width], b)[0])
        return float(struct.unpack({1: "<B", 2: "<H", 4: "<I", 8: "<Q"}[c.width], b)[0])

    def write_cell(self, c: Cell, v: float):
        buf = self._mut_buffer(c.buffer)
        end = c.offset + c.width
        if len(buf) < end:
            raise KV3Error("a cell outside its buffer")
        if c.float:
            struct.pack_into("<f" if c.width == 4 else "<d", buf, c.offset, v)
        else:
            lo, hi = ((-1 << (8 * c.width - 1)), (1 << (8 * c.width - 1)) - 1) if c.signed \
                else (0, (1 << (8 * c.width)) - 1)
            # d2mm's kv3.rs: a value in range is truncated, the fraction is not an error
            if not (v == v) or v in (float("inf"), float("-inf")) or v < lo or v > hi:
                raise KV3Error(f"{v} does not fit the cell")
            fmt = {1: "<b", 2: "<h", 4: "<i", 8: "<q"}[c.width] if c.signed \
                else {1: "<B", 2: "<H", 4: "<I", 8: "<Q"}[c.width]
            struct.pack_into(fmt, buf, c.offset, int(v))

    def set_number(self, node: Node, v: float) -> bool:
        """Set a number node where it lies. A number with bytes takes any value its width holds;
        one stored as a type alone can only flip between 0 and 1."""
        if node.kind != "number":
            return False
        if node.cell is not None:
            self.write_cell(node.cell, v)
            return True
        if node.type_at is None or v not in (0.0, 1.0):
            return False
        one = v == 1.0
        want = (26 if node.ty >= 26 else 15 if node.ty <= 16 else 17) + int(one)
        mask = 0x3F if self.version >= 3 else 0x7F
        at = node.type_at
        buf = self._mut_buffer(at.buffer)
        buf[at.offset] = (buf[at.offset] & ~mask & 0xFF) | want
        node.ty = want
        return True

    # ---- blobs
    def blob_bytes(self, i: int) -> bytes:
        return self.blobs[i]

    def set_blob(self, i: int, data: bytes):
        self.blobs[i] = data

    # ---- writing back
    def encode(self) -> bytes:
        if self.method == ZSTD and self.version < 5:
            raise KV3Error("a zstd block before version 5 is not written back")
        head = bytearray(self.head)
        out = list(self.buffers)
        blob_part = self.blob_part
        if self.blobs != self.originals:
            if self.method == ZSTD:
                raise KV3Error("blobs of a zstd block are not written back")
            if self.version < 2:
                # the first buffer laid out again with every blob's new bytes in the 1-byte lane
                c1 = max(0, self._field("c1")); c4 = max(0, self._field("c4"))
                out = [self._relaid_inline(c1, c4)]
                grown = sum(len(b) - len(o) for b, o in zip(self.blobs, self.originals))
                _put_i32(head, self._field_at("c1"), c1 + grown)
                _put_i32(head, self._field_at("unc"), len(out[0]))
            else:
                blob_part = self._rewrite_blobs(head)
                out = list(self.buffers)
                _put_i32(head, self._field_at("blobs"), sum(len(b) for b in self.blobs))
        packed = []
        for buffer in out:
            b = bytes(buffer)
            if self.method == LZ4:
                packed.append(lz4_literals(b))
            elif self.method == ZSTD:
                packed.append(_zstd_pack(b))
            else:
                packed.append(b)
        if self.method != NONE:
            if self.version >= 5:
                _put_i32(head, self._field_at("cmp1"), len(packed[0]))
                _put_i32(head, self._field_at("cmp2"), len(packed[1]))
                frame = len(blob_part) - 4 if (self.method == ZSTD and self._blob_table is not None) else 0
                _put_i32(head, self._field_at("cmp"), len(packed[0]) + len(packed[1]) + frame)
            elif self.version > 1:
                _put_i32(head, self._field_at("cmp"), len(packed[0]))
        res = bytearray(head)
        for p in packed:
            res += p
        res += blob_part
        res += self.tail
        return bytes(res)

    _blob_table: Optional[tuple[int, int, int, int, int, bool, int]] = None   # (lengths_at, count, frames_at, frames, frame_size, lz4, buf)

    def _field(self, name: str) -> int:
        return self.fields.get(name, (0, 0))[0]

    def _field_at(self, name: str) -> int:
        return self.fields[name][1]

    def _relaid_inline(self, c1, c4):
        old = self.buffers[0]
        l1 = bytearray()
        frm = 0
        for i, b in enumerate(self.blobs):
            l1 += old[frm:self.inline[i][0]]
            l1 += b
            frm = self.inline[i][0] + len(self.originals[i])
        l1 += old[frm:c1]
        l4_at = (c1 + 3) & ~3
        l8_at = (l4_at + c4 * 4 + 7) & ~7
        l4 = bytearray(old[l4_at:l4_at + c4 * 4])
        for i, b in enumerate(self.blobs):
            _put_i32(l4, self.inline[i][1] - l4_at, len(b))
        at4 = (len(l1) + 3) & ~3
        at8 = (at4 + len(l4) + 7) & ~7
        out = bytearray(l1)
        out += b"\x00" * (at4 - len(out))
        out += l4
        out += b"\x00" * (at8 - len(out))
        out += old[l8_at:]
        return bytes(out)

    def _rewrite_blobs(self, head: bytearray) -> bytes:
        t = self._blob_table
        if t is None:
            raise KV3Error("kv3: no blob table")
        lengths_at, count, frames_at, frames, frame_size, lz4, buf = t
        chunks = []
        for b in self.blobs:
            for i in range(0, len(b), frame_size):
                chunks.append(b[i:i + frame_size])
        if lz4 and len(chunks) != frames:
            raise KV3Error("a new blob would take another number of frames")
        packed = [lz4_literals(c) if lz4 else c for c in chunks]
        tb = bytearray(self.buffers[buf])
        for i, b in enumerate(self.blobs):
            _put_i32(tb, lengths_at + i * 4, len(b))
        if lz4:
            for i, c in enumerate(packed):
                if len(c) > 0xFFFF:
                    raise KV3Error("a blob frame too long")
                struct.pack_into("<H", tb, frames_at + i * 2, len(c))
        self.buffers[buf] = bytes(tb)
        out = b"".join(packed) + struct.pack("<I", TRAILER)
        return out


def _put_i32(buf: bytearray, at: int, v: int):
    struct.pack_into("<i", buf, at, v)


# --------------------------------------------------------------------- reading
def kv3_read(block: bytes) -> KV3Block:
    """A KV3 block (magic included). Raises KV3Error when it cannot be read whole."""
    try:
        return _read_block(block)
    except (struct.error, IndexError, OverflowError, RecursionError) as exc:
        raise KV3Error(f"kv3: invalid data or excessive nesting ({exc})") from exc


def _read_block(block: bytes) -> KV3Block:
    if len(block) < 24:
        raise KV3Error("kv3: too short")
    magic = struct.unpack_from("<I", block, 0)[0]
    version = magic & 0xFF
    if magic & 0xFFFFFF00 != MAGIC or not 1 <= version <= 5:
        raise KV3Error("kv3: not a binary KV3 block")
    p = 20
    method = struct.unpack_from("<I", block, p)[0]; p += 4
    if method not in (LZ4, NONE) and not (method == ZSTD and version >= 2):
        raise KV3Error(f"kv3: compression {method} is not handled")
    fields: Dict[str, Tuple[int, int]] = {}

    def field(name, w):
        nonlocal p
        if p + w > len(block):
            raise KV3Error(f"kv3: truncated header field {name} at {p}")
        v = struct.unpack_from("<H" if w == 2 else "<i", block, p)[0]
        if v < 0:
            raise KV3Error(f"kv3: negative {name} at {p}")
        fields[name] = (v, p)
        p += w

    if version == 1:
        for f in ("c1", "c4", "c8", "unc"):
            field(f, 4)
    else:
        field("dict", 2); field("frame", 2)
        for f in ("c1", "c4", "c8", "types"):
            field(f, 4)
        field("objects", 2); field("arraysN", 2)
        for f in ("unc", "cmp", "blocks", "blobs"):
            field(f, 4)
    if version >= 4:
        field("c2", 4); field("blockSizes", 4)
    if version >= 5:
        for f in ("unc1", "cmp1", "unc2", "cmp2", "b2c1", "b2c2", "b2c4", "b2c8",
                  "nodes", "b2objects", "b2arrays", "elements"):
            field(f, 4)
    h = lambda n: fields.get(n, (0, 0))[0]
    if h("dict") != 0:
        raise KV3Error("kv3: a compression dictionary is not handled")
    expanded = h("unc1") + h("unc2") if version >= 5 else h("unc")
    if expanded + h("blobs") > _MAX_BYTES or h("blocks") > _MAX_NODES:
        raise KV3Error(f"kv3: excessive buffer or blob count in header at {p}")
    if version >= 2 and h("cmp") > len(block) - p:
        raise KV3Error(f"kv3: short compressed buffer at {p}")
    header_end = p

    def unpack(size, csize):
        nonlocal p
        n = size if method == NONE else csize
        if n > len(block) - p:
            raise KV3Error(f"kv3: short buffer at {p}")
        src = block[p:p + n]
        p += len(src)
        if method == NONE:
            return src
        if method == ZSTD:
            return _zstd_decompress(src, size)
        return lz4_decode(src, size)

    # before version 5, zstd packs the buffer and then the blobs as frames back to back
    # (d2mm's before_v5: frame one is the buffer, checked against `unc`; the rest are the blobs)
    zstd_blobs = None
    if version >= 5:
        buffers = [unpack(h("unc1"), h("cmp1")), unpack(h("unc2"), h("cmp2"))]
    elif method == ZSTD:
        n = max(0, h("cmp"))
        zstd_frames = _zstd_frames(block[p:p + n], expanded + h("blobs"))
        p += n
        raw = zstd_frames[0] if zstd_frames else b""
        if len(raw) != max(0, h("unc")):
            raise KV3Error("kv3: a zstd buffer of another size")
        buffers = [raw]
        zstd_blobs = b"".join(zstd_frames[1:])
    else:
        csize = (len(block) - header_end) if version == 1 else h("cmp")
        buffers = [unpack(h("unc"), csize)]
    blobs_at = p

    # the lanes of the first buffer
    b0 = buffers[0]

    class Lane:
        def __init__(self, buf, at, end):
            if not 0 <= at <= end <= len(buffers[buf]):
                raise KV3Error(f"kv3: lane {at}..{end} outside buffer {buf}")
            self.buf, self.at, self.end = buf, at, end

        def take(self, width):
            at = self.at
            self.at += width
            if self.at > self.end:
                raise KV3Error(f"kv3: short lane in buffer {self.buf} at {at}")
            return at

    def u16(buf, at):
        return struct.unpack_from("<H", buffers[buf], at)[0]

    def i32(buf, at):
        return struct.unpack_from("<i", buffers[buf], at)[0]

    def byte(buf, at):
        return buffers[buf][at]

    off = 0
    l1 = Lane(0, off, off + h("c1")); off = l1.end
    l2 = Lane(0, off, off)
    if h("c2") != 0:
        off = (off + 1) & ~1
        l2 = Lane(0, off, off + h("c2") * 2); off = l2.end
    off = (off + 3) & ~3
    l4 = Lane(0, off, off + h("c4") * 4); off = l4.end
    if version < 5 or h("c8"):
        off = (off + 7) & ~7
    l8 = Lane(0, off, off + h("c8") * 8); off = l8.end
    n_strings = i32(0, l4.take(4))
    if not 0 <= n_strings <= _MAX_NODES:
        raise KV3Error(f"kv3: invalid string count at {l4.at - 4}")
    lanes = [l1, l2, l4, l8]
    main = [0, 1, 2, 3]
    strings = []
    text_at = l1.at if version >= 5 else off
    text_end = l1.end if version >= 5 else len(b0)
    for _ in range(n_strings):
        z = b0.find(b"\x00", text_at, text_end)
        if z < 0:
            raise KV3Error("kv3: a string with no end")
        strings.append(buffers[0][text_at:z].decode("utf-8", "replace"))
        text_at = z + 1
    if version >= 5:
        l1.at = text_at

    object_lengths = None
    if version >= 5:
        ol = Lane(1, 0, h("b2objects") * 4)
        q = ol.end
        m1 = Lane(1, q, q + h("b2c1")); q = m1.end
        m2 = Lane(1, q, q)
        if h("b2c2") != 0:
            q = (q + 1) & ~1
            m2 = Lane(1, q, q + h("b2c2") * 2); q = m2.end
        if h("b2c4") != 0:
            q = (q + 3) & ~3
        m4 = Lane(1, q, q + h("b2c4") * 4); q = m4.end
        if h("b2c8") != 0:
            q = (q + 7) & ~7
        m8 = Lane(1, q, q + h("b2c8") * 8); q = m8.end
        object_lengths = len(lanes)
        lanes.append(ol)
        main = [len(lanes) + i for i in range(4)]
        lanes.extend([m1, m2, m4, m8])
        types = len(lanes)
        lanes.append(Lane(1, q, q + h("types")))
    else:
        ln = (len(b0) - text_at - 4) if version == 1 else h("types") - (text_at - off)
        types = len(lanes)
        lanes.append(Lane(0, text_at, text_at + ln))

    tbuf = lanes[types].buf
    count = max(0, h("blocks")) if version >= 2 else 0
    t_end = lanes[types].end
    trailer_at = t_end + count * 4
    blob_lengths = None
    blob_table = None
    if trailer_at > len(buffers[tbuf]) - 4 or struct.unpack_from("<I", buffers[tbuf], trailer_at)[0] != TRAILER:
        raise KV3Error("kv3: no trailer after the types")
    if count:
        frames_at = trailer_at + 4
        rest = len(buffers[tbuf]) - frames_at
        lz4b = method == LZ4
        if lz4b and rest % 2:
            raise KV3Error("kv3: blob frames left over")
        blob_table = (t_end, count, frames_at, rest // 2 if lz4b else 0,
                      h("frame") if h("frame") > 0 else FRAME, lz4b, tbuf)
        blob_lengths = len(lanes)
        lanes.append(Lane(tbuf, t_end, t_end + count * 4))

    blob_data = b""
    p = blobs_at
    blob_part_end = p
    if blob_table is not None:
        lengths_at, cnt, frames_at, frames, frame_size, lz4b, _bt = blob_table
        lengths = [i32(tbuf, lengths_at + k * 4) for k in range(cnt)]
        total = sum(lengths)
        if total != h("blobs") or any(n < 0 for n in lengths):
            raise KV3Error("kv3: the blob lengths do not add up")
        if method == ZSTD:
            if zstd_blobs is None:
                size = h("cmp") - h("cmp1") - h("cmp2")
                if size < 0 or p + size > len(block):
                    raise KV3Error(f"kv3: invalid compressed blob size at {p}")
                zstd_blobs = _zstd_decompress(block[p:p + size], total)
                p += size
            if len(zstd_blobs) != total or block[p:p + 4] != struct.pack("<I", TRAILER):
                raise KV3Error(f"kv3: invalid zstd blobs or trailer at {p}")
            blob_data = zstd_blobs
            blob_part_end = p + 4
        else:
            pp = p
            if not lz4b:
                blob_data = block[pp:pp + total]
                pp += total
            else:
                data = bytearray()
                frame_index, o = 0, 0
                for n in lengths:
                    left = max(0, n)
                    while left > 0:
                        if frame_index >= frames:
                            raise KV3Error("kv3: the blob frames ran out")
                        size = u16(tbuf, frames_at + frame_index * 2)
                        if size > len(block) - pp:
                            raise KV3Error(f"kv3: short LZ4 frame at {pp}")
                        src = block[pp:pp + size]
                        got = _lz4_into(src, data, o, min(frame_size, left))
                        if got == 0:
                            raise KV3Error("kv3: an empty blob frame")
                        pp += size
                        o += got
                        left -= got
                        frame_index += 1
                blob_data = bytes(data)
            if block[pp:pp + 4] != struct.pack("<I", TRAILER):
                raise KV3Error("kv3: no trailer after the blobs")
            blob_part_end = pp + 4
    blob_part = block[blobs_at:blob_part_end]
    tail = block[blob_part_end:]

    # ---- the walk
    w_strings = strings
    w_blob_read = 0
    w_inline: List[Tuple[int, int]] = []
    w_blobs: List[bytes] = []

    def read_type():
        t_lane = lanes[types]
        at = Cell(t_lane.buf, t_lane.at, 1, False, False)
        t = byte(t_lane.buf, t_lane.take(1))
        flag = 0
        if t & 0x80:
            flag = byte(t_lane.buf, t_lane.take(1))
        if version >= 3:
            if t & 0x40:
                t_lane.take(1)
            t &= 0x3F
        else:
            t &= 0x7F
        return t, at, flag

    def take_cell(l, width, signed, float_):
        # `l` is the set of lanes of one buffer, by width: [1-byte, 2-byte, 4-byte, 8-byte]
        # (d2mm's kv3.rs reads the same way: the value's width picks the lane).
        li = l[{1: 0, 2: 1, 4: 2, 8: 3}[width]] if isinstance(l, list) else l
        at = lanes[li].take(width)
        return Cell(lanes[li].buf, at, width, signed, float_)

    def s_string():
        i = i32(lanes[main[2]].buf, lanes[main[2]].take(4))
        return w_strings[i] if 0 <= i < len(w_strings) else ""

    remaining = _MAX_NODES

    def read_value(t, type_at, l, flag):
        nonlocal w_blob_read, remaining
        remaining -= 1
        if remaining < 0:
            raise KV3Error(f"kv3: too many nodes at type offset {lanes[types].at}")
        if t in (1, 13, 14):
            node = Node("other", t, flag)
            return node
        if t == 2:
            node = Node("other", t, flag)
            li = l[0] if isinstance(l, list) else l
            node.value = byte(lanes[li].buf, lanes[li].take(1))
            return node
        if t in (15, 16, 17, 18, 26, 27):
            node = Node("number", t, flag)
            node.type_at = type_at
            return node
        if t in (22, 23):
            node = Node("number", t, flag)
            node.cell = take_cell(l, 1, t == 22, False)
            return node
        if t in (20, 21):
            node = Node("number", t, flag)
            node.cell = take_cell(l, 2, t == 20, False)
            return node
        if t in (11, 12):
            node = Node("number", t, flag)
            node.cell = take_cell(l, 4, t == 11, False)
            return node
        if t == 19:
            node = Node("number", t, flag)
            node.cell = take_cell(l, 4, True, True)
            return node
        if t in (3, 4):
            node = Node("number", t, flag)
            node.cell = take_cell(l, 8, t == 3, False)
            return node
        if t == 5:
            node = Node("number", t, flag)
            node.cell = take_cell(l, 8, True, True)
            return node
        if t == 6:
            node = Node("string", t, flag)
            node.s = s_string()
            return node
        if t == 7:
            if version < 2:
                n = i32(lanes[main[2]].buf, lanes[main[2]].take(4))
                if n < 0:
                    raise KV3Error("kv3: a blob of negative length")
                at = lanes[main[0]].take(n)
                data = buffers[lanes[main[0]].buf][at:at + n]
                w_inline.append((at, lanes[main[2]].at - 4))
            else:
                if blob_lengths is None:
                    raise KV3Error("kv3: a blob with no blob table")
                n = max(0, i32(lanes[blob_lengths].buf, lanes[blob_lengths].take(4)))
                data = blob_data[w_blob_read:w_blob_read + n]
                w_blob_read += n
            w_blobs.append(bytes(data))
            node = Node("blob", t, flag)
            node.index = len(w_blobs) - 1
            return node
        if t in (8, 10, 24, 25):
            n = (i32(lanes[main[2]].buf, lanes[main[2]].take(4)) if t in (8, 10)
                 else byte(lanes[main[0]].buf, lanes[main[0]].take(1)))
            node = Node("array", t, flag)
            if not 0 <= n <= remaining:
                raise KV3Error(f"kv3: invalid array length {n} at type offset {lanes[types].at}")
            if t == 8:
                for _ in range(n):
                    et, eat, ef = read_type()
                    node.items.append(read_value(et, eat, main, ef))
            else:
                et, _, sf = read_type()
                node.element = (et, sf)
                el = aux if t == 25 else main
                for _ in range(n):
                    node.items.append(read_value(et, None, el, 0))
            return node
        if t == 9:
            n = (i32(lanes[object_lengths].buf, lanes[object_lengths].take(4))
                 if object_lengths is not None else i32(lanes[main[2]].buf, lanes[main[2]].take(4)))
            node = Node("object", t, flag)
            if not 0 <= n <= remaining:
                raise KV3Error(f"kv3: invalid object size {n} at type offset {lanes[types].at}")
            for _ in range(n):
                ty, tat, tf = read_type()
                si = i32(lanes[main[2]].buf, lanes[main[2]].take(4))
                name = w_strings[si] if 0 <= si < len(w_strings) else ""
                node.members.append((name, read_value(ty, tat, main, tf)))
            return node
        raise KV3Error(f"kv3: value type {t}")

    aux = [0, 1, 2, 3]
    rt, rat, rf = read_type()
    root = read_value(rt, rat, main, rf)
    check = list(main) + [types] + (aux if version >= 5 else []) + ([blob_lengths] if blob_lengths is not None else [])
    if any(lanes[l].at != lanes[l].end for l in check):
        raise KV3Error("kv3: the walk did not end where the data does")
    if w_blob_read != len(blob_data):
        raise KV3Error("kv3: blob bytes left over")
    fmt = bytes(block[4:20])
    kv = KV3Block(version, fmt, buffers, strings, root, w_blobs, bytes(block[:header_end]),
                  method, fields, blob_part, tail, w_inline, list(w_blobs))
    kv._blob_table = blob_table
    return kv


def _lz4_into(src: bytes, out: bytearray, start: int, max_: int) -> int:
    """One LZ4 block decoded into `out` at `start` (a reference may reach back before it)."""
    if not 0 <= start <= len(out) or not 0 <= max_ <= _MAX_BYTES - start:
        raise KV3Error(f"kv3: invalid LZ4 output range at {start}")
    i, o = 0, start
    end = start + max_
    n = len(src)
    while i < n:
        token = src[i]; i += 1
        lit = token >> 4
        if lit == 15:
            while i < n:
                b = src[i]; i += 1
                lit += b
                if b != 255:
                    break
            else:
                raise KV3Error(f"kv3: short LZ4 literal length at {i}")
        if i + lit > n:
            raise KV3Error(f"kv3: short LZ4 literal at {i}")
        if o + lit > end:
            raise KV3Error("kv3: LZ4 ran past the output")
        out[o:o + lit] = src[i:i + lit]
        i += lit
        o += lit
        if i >= n:
            break
        if n - i < 2:
            raise KV3Error(f"kv3: short LZ4 offset at {i}")
        back = src[i] | (src[i + 1] << 8); i += 2
        m = token & 15
        if m == 15:
            while i < n:
                b = src[i]; i += 1
                m += b
                if b != 255:
                    break
            else:
                raise KV3Error(f"kv3: short LZ4 match length at {i}")
        m += 4
        if back == 0 or back > o:
            raise KV3Error("kv3: LZ4 reference outside the output")
        if o + m > end:
            raise KV3Error("kv3: LZ4 ran past the output")
        # slice copy instead of the byte-by-byte loop (an overlapping
        # window is repeated, which is what the byte loop produced)
        from_at = o - back
        if back >= m:
            out[o:o + m] = out[from_at:from_at + m]
        else:
            piece = bytes(out[from_at:from_at + back])
            times, rem = divmod(m, back)
            out[o:o + m] = piece * times + piece[:rem]
        o += m
    return o - start


# --------------------------------------------------------------------- writing a block anew
_ARRAYS = (8, 10, 24, 25)


def _slot_type(n: Node) -> int:
    if n.kind == "object":
        return 9
    if n.kind == "array":
        if n.element is not None and n.items:
            e_ty = n.element[0]
            if e_ty in _ARRAYS and any(x.kind == "array" and not x.items for x in n.items):
                return 8
            return 10
        return 8
    if n.kind == "string":
        return 6
    if n.kind == "blob":
        return 7
    if n.ty in (26, 27):
        return 12
    return n.ty


def _element_type(t: int) -> int:
    if t in (24, 25):
        return 10
    if t == 26:
        return 12
    if t == 27:
        return 12
    return t


class _Writer:
    def __init__(self, kv: KV3Block, *, v5=False):
        self.kv = kv
        self.v5 = v5
        self.object_lengths = bytearray()
        self.nodes = 1  # root + object members, excluding the array elements
        self.elements = 0
        self.strings: List[str] = []
        self.ids: Dict[str, int] = {}
        self.l1, self.l2, self.l4, self.l8 = bytearray(), bytearray(), bytearray(), bytearray()
        self.types = bytearray()
        self.blobs: List[bytes] = []
        self.objects = 0
        self.arrays = 0

    def sid(self, s: str) -> int:
        if not s:
            return -1
        if s in self.ids:
            return self.ids[s]
        i = len(self.strings)
        self.strings.append(s)
        self.ids[s] = i
        return i

    def ty(self, t: int, flag: int):
        if flag:
            self.types.append(t | 0x80)
            self.types.append(flag)
        else:
            self.types.append(t)

    def write_int(self, n: int):
        self.l4 += struct.pack("<i", n)

    def write(self, n: Node, slot: int):
        if n.kind == "number":
            raw = n.raw
            if raw is None and n.cell is not None:
                c = n.cell
                raw = self.kv.buffers[c.buffer][c.offset:c.offset + c.width]
            if raw is not None:
                if len(raw) == 1:
                    self.l1 += raw
                elif len(raw) == 2:
                    self.l2 += raw
                elif len(raw) == 4:
                    self.l4 += raw
                elif len(raw) == 8:
                    self.l8 += raw
                else:
                    raise KV3Error(f"kv3: a number {len(raw)} bytes wide")
            elif n.ty == 26:
                self.write_int(0)
            elif n.ty == 27:
                self.write_int(1)
        elif n.kind == "other":
            if n.ty == 2 and n.value is not None:
                self.l1.append(n.value)
        elif n.kind == "string":
            self.write_int(self.sid(n.s))
        elif n.kind == "blob":
            self.blobs.append(self.kv.blobs[n.index])
        elif n.kind == "array":
            self.arrays += 1
            self.elements += len(n.items)
            if slot == 24:
                self.l1.append(len(n.items))
            else:
                self.write_int(len(n.items))
            if slot in (10, 24):
                if n.element is None:
                    raise KV3Error("kv3: a typed array with no element type")
                t = _element_type(n.element[0])
                self.ty(t, n.element[1])
                for x in n.items:
                    self.write(x, t)
            else:
                for x in n.items:
                    st = _slot_type(x)
                    self.ty(st, x.flag)
                    self.write(x, st)
        elif n.kind == "object":
            self.objects += 1
            self.nodes += len(n.members)
            if self.v5:
                self.object_lengths += struct.pack("<i", len(n.members))
            else:
                self.write_int(len(n.members))
            for name, x in n.members:
                st = _slot_type(x)
                if self.v5 and st == 10 and len(x.items) <= 255:
                    st = 24  # short typed array, e.g. a list of VO variants
                self.ty(st, x.flag)
                self.write_int(self.sid(name))
                self.write(x, st)


def _write_v5(w: _Writer, text: bytearray) -> bytes:
    """Write a blob-free v5 block with strings in the first buffer and values in the second."""
    if w.blobs:
        raise KV3Error("kv3: writing version 5 blobs is unsupported")
    first = text + bytes(-len(text) % 4) + struct.pack("<i", len(w.strings))
    second = w.object_lengths + w.l1
    for data, width in ((w.l2, 2), (w.l4, 4), (w.l8, 8)):
        if data:
            second += bytes(-len(second) % width)
            second += data
    second += w.types + struct.pack("<I", TRAILER)
    a, b = lz4_literals(bytes(first)), lz4_literals(bytes(second))
    head = bytearray(120)
    struct.pack_into("<I16sIHH", head, 0, MAGIC + 5, w.kv.format, LZ4, 0, FRAME)
    struct.pack_into("<4iHHii", head, 28, len(text), 1, 0, len(w.types), w.objects, w.arrays,
                     len(first) + len(second), len(a) + len(b))
    struct.pack_into("<12i", head, 72, len(first), len(a), len(second), len(b),
                     len(w.l1), len(w.l2) // 2, len(w.l4) // 4, len(w.l8) // 8,
                     w.nodes, w.objects, w.arrays, w.elements)
    return bytes(head) + a + b


def kv3_write(kv: KV3Block, *, keep_v5: bool = False) -> bytes:
    """Rebuild the tree in LZ4 with its original format GUID. Opt in to v5 for blob-free trees."""
    version = 5 if keep_v5 and kv.version == 5 else max(2, min(kv.version, 4))
    w = _Writer(kv, v5=version == 5)
    root_slot = _slot_type(kv.root)
    w.ty(root_slot, kv.root.flag)
    w.write(kv.root, root_slot)
    if w.objects > 0xFFFF or w.arrays > 0xFFFF:
        raise KV3Error("kv3: too many objects or arrays for the header")

    text = bytearray()
    for s in w.strings:
        text += s.encode("utf-8")
        text.append(0)
    if version == 5:
        return _write_v5(w, text)
    chunks = []
    for b in w.blobs:
        for i in range(0, len(b), FRAME):
            chunks.append(b[i:i + FRAME])
    tail = bytearray()
    for b in w.blobs:
        tail += struct.pack("<i", len(b))
    tail += struct.pack("<I", TRAILER)
    if w.blobs:
        for c in chunks:
            cl = lz4_literals(c)
            if len(cl) > 0xFFFF:
                raise KV3Error("kv3: a blob frame too long")
            tail += struct.pack("<H", len(cl))

    raw = bytearray(w.l1)

    def place(b: bytes, a: int):
        while len(raw) % a:
            raw.append(0)
        raw.extend(b)

    if version >= 4:
        place(bytes(w.l2), 2)
    l4 = struct.pack("<i", len(w.strings)) + bytes(w.l4)
    place(l4, 4)
    place(bytes(w.l8), 8)
    raw += text
    raw += w.types
    raw += tail
    packed = lz4_literals(bytes(raw))

    head = bytearray(72 if version >= 4 else 64)
    struct.pack_into("<I", head, 0, MAGIC + version)
    head[4:20] = kv.format
    struct.pack_into("<I", head, 20, LZ4)
    struct.pack_into("<H", head, 26, FRAME)
    _put_i32(head, 28, len(w.l1))
    _put_i32(head, 32, 1 + len(w.l4) // 4)
    _put_i32(head, 36, len(w.l8) // 8)
    _put_i32(head, 40, len(text) + len(w.types))
    struct.pack_into("<H", head, 44, w.objects)
    struct.pack_into("<H", head, 46, w.arrays)
    _put_i32(head, 48, len(raw))
    _put_i32(head, 52, len(packed))
    _put_i32(head, 56, len(w.blobs))
    _put_i32(head, 60, sum(len(b) for b in w.blobs))
    if version >= 4:
        _put_i32(head, 64, len(w.l2) // 2)
    out = bytes(head) + packed
    if w.blobs:
        for c in chunks:
            out += lz4_literals(c)
        out += struct.pack("<I", TRAILER)
    return out


# --------------------------------------------------------------------- whole resources
def read_resource_kv3(data: bytes, block_name: str = "DATA") -> KV3Block:
    return kv3_read(resource_data(data, block_name))


def write_resource_kv3(data: bytes, kv: KV3Block, block_name: str = "DATA") -> bytes:
    """The resource with one block's tree written back: in place when the block's own layout can
    be kept, and otherwise written anew as a versions 2..4 LZ4 block (d2mm: "kv3::write writes
    such a block anew") - which is the only way a version 4 zstd block, kept the way it came,
    could ever go back."""
    try:
        block = kv.encode()
    except KV3Error:
        block = kv3_write(kv)
    return resource_replace(data, block_name, 0, block)


# --------------------------------------------------------------------- RERL (resource references)
def resource_id(path: str) -> int:
    """The id a resource is named by in RERL: MurmurHash64B of its path, seed 0xEDABCDEF (d2mm)."""
    d = path.encode()
    m = 0x5BD1E995
    h1 = 0xEDABCDEF ^ len(d)
    h2 = 0

    def mix(h, k):
        k = (k * m) & 0xFFFFFFFF
        k ^= k >> 24
        return ((h * m) ^ (k * m)) & 0xFFFFFFFF

    def word(i):
        return struct.unpack_from("<I", d, i)[0]

    i = 0
    while len(d) - i >= 8:
        h1 = mix(h1, word(i))
        h2 = mix(h2, word(i + 4))
        i += 8
    if len(d) - i >= 4:
        h1 = mix(h1, word(i))
        i += 4
    rest = len(d) - i
    if rest == 3:
        h2 ^= d[i + 2] << 16
    if rest >= 2:
        h2 ^= d[i + 1] << 8
    if rest >= 1:
        h2 = ((h2 ^ d[i]) * m) & 0xFFFFFFFF
    h1 ^= h2 >> 18
    h1 = (h1 * m) & 0xFFFFFFFF
    h2 ^= h1 >> 22
    h2 = (h2 * m) & 0xFFFFFFFF
    h1 ^= h2 >> 17
    h1 = (h1 * m) & 0xFFFFFFFF
    h2 ^= h1 >> 19
    h2 = (h2 * m) & 0xFFFFFFFF
    return (h1 << 32) | h2


def resource_references(data: bytes) -> List[str]:
    """The resources a compiled file names in its RERL block (none when it has no such block)."""
    if not any(b[0] == "RERL" for b in resource_blocks(data)):
        return []
    r = resource_data(data, "RERL", 0)
    if len(r) < 8:
        raise KV3Error("resource: truncated RERL header")
    first, n = struct.unpack_from("<II", r)
    if n and (first < 8 or first + n * 16 > len(r)):
        raise KV3Error("resource: invalid RERL table")
    out = []
    for k in range(n):
        e = first + k * 16
        s = e + 8 + struct.unpack_from("<q", r, e + 8)[0]
        if not 0 <= s < len(r):
            raise KV3Error("resource: invalid RERL string offset")
        z = r.find(b"\x00", s)
        if z < 0:
            raise KV3Error("resource: unterminated RERL string")
        out.append(r[s:z].decode("utf-8", "replace"))
    return out


def set_resource_references(data: bytes, names: List[str]) -> bytes:
    """The file with its RERL block naming exactly `names`, in this order, each with its id."""
    if not any(b[0] == "RERL" for b in resource_blocks(data)):
        raise KV3Error("resource: no RERL block to name references in")
    entries = bytearray(len(names) * 16)
    text = bytearray()
    at = 8 + len(entries)
    for k, n in enumerate(names):
        e = k * 16
        struct.pack_into("<Q", entries, e, resource_id(n))
        struct.pack_into("<I", entries, e + 8, at - (8 + e + 8))
        text += n.encode()
        text.append(0)
        at += len(n) + 1
    block = struct.pack("<II", 8, len(names)) + bytes(entries) + bytes(text)
    return resource_replace(data, "RERL", 0, block)


def with_resource_references(data: bytes, paths: List[str]) -> bytes:
    """The file with `paths` added to the resources its RERL block names (each once).
    A path is named as the compiler names it, by its source: a compiled `_c` name loses it."""
    names = resource_references(data)
    for p in paths:
        p = p[:-2] if p[-2:].lower() == "_c" else p
        if p not in names:
            names.append(p)
    return set_resource_references(data, names)
