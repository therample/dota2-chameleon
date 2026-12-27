"""
Prismatic-gem colours of a user's own choosing, baked into the arcana's files the way Dota 2 Mod
Manager does it (crates/mm-core/src/{looks/recolor.rs, formats/material.rs}).

The game passes a gem's colour to the hero's particles through control point 15
(C_INIT/C_OP_RemapCPtoVector into the colour field) and to its materials as `$GemColor` in a
compiled VfxEval expression. Neither can be set from a mod, so the mod changes what the files do
with the gem's colour instead:
  * a particle's initial colours get what the gem's tint would have made of them in the chosen
    colour (bake), and the other written colours move to the chosen one (shade, HSV);
  * a material's read of $GemColor becomes the chosen colour as a constant.

Only files that actually change are shipped, at their own paths.
"""
import struct
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .kv3bin import (KV3Block, KV3Error, Node, kv3_read, kv3_write, num_of, resource_data,
                     resource_replace, resource_blocks, with_resource_references,
                     write_resource_kv3)

Rgb = Tuple[float, float, float]

# The known gem-coloured sets (d2mm's data/recolor-sets.json): the arcana's own particle folders,
# the hero's shared ones, the material folders, and the colour the arcana ships in.
# colouring is offered ONLY where the game really reads a gem's colour - Terrorblade and
# Techies (their arcanas and Terrorblade's gem-coloured immortals). Every other hero's set (the
# Razor crest among them) is gone from here, and with it from the palette and the build.
RECOLOR_SETS: dict[str, dict] = {
    "terrorblade-arcana": {
        "name": "Fractal Horns of Inner Abysm", "gem": (255, 60, 40),
        "own": ["particles/econ/items/terrorblade/terrorblade_horns_arcana/"],
        "shared": ["particles/units/heroes/hero_terrorblade/", "particles/models/heroes/terrorblade/",
                   "particles/econ/items/terrorblade/"],
        "abilities": ["particles/units/heroes/hero_terrorblade/", "particles/models/heroes/terrorblade/"],
        "materials": ["materials/models/heroes/terrorblade/", "materials/models/items/terrorblade/"],
    },
    "techies-arcana": {
        "name": "Swine of the Sunken Galley", "gem": (255, 175, 0),
        "own": ["particles/econ/items/techies/techies_arcana/"],
        "shared": ["particles/units/heroes/hero_techies/"],
        "abilities": ["particles/units/heroes/hero_techies/"],
        "materials": ["materials/models/items/techies/bigshot/"],
    },
    "terrorblade-span": {
        "name": "Span of Sorrow", "gem": (64, 192, 255), "bake": True,
        "own": ["particles/econ/items/terrorblade/terrorblade_back_ti8/"],
        "shared": [], "materials": [],
    },
    "terrorblade-scythes": {
        "name": "Scythes of Sorrow", "gem": (160, 224, 255), "bake": True,
        "own": ["particles/econ/items/terrorblade/terrorblade_ti9_immortal/"],
        "shared": [], "materials": [],
    },
}

# The arcanas that can be built as the hero's own look from the game's own files (d2mm's
# data/arcana-sets.json, issue #118): the arcana's models under the hero's own names (their
# item-gated animations set free), the hero's ambient particle taken from the arcana's version
# with the arcana's own particles hung on it as children, the arcana's portraits and ability
# icons under the plain ones' names, and its versions of other items' particles.
ARCANA_SETS: dict[str, dict] = {
    "terrorblade-arcana": {
        "recolor": "terrorblade-arcana",
        "models": {
            "models/heroes/terrorblade/terrorblade.vmdl_c":
                {"from": "models/heroes/terrorblade/terrorblade_arcana.vmdl_c", "modifier": "abysm"},
            "models/heroes/terrorblade/horns.vmdl_c":
                {"from": "models/heroes/terrorblade/horns_arcana.vmdl_c"},
        },
        "images": {"under": ["panorama/images/heroes/", "panorama/images/spellicons/"],
                   "mark": "_alt1", "hero": "terrorblade"},
        "host": {"at": "particles/units/heroes/hero_terrorblade/terrorblade_ambient_eyes.vpcf_c",
                 "from": "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_eyes_arcana_horns.vpcf_c",
                 "children": [{"path": "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_body_arcana_horns.vpcf",
                               "attachment": "attach_hitloc"}]},
        "swaps": {"particles/econ/items/terrorblade/dreadhunt/dreadhunt_head_ambient.vpcf_c":
                  "particles/econ/items/terrorblade/dreadhunt/dreadhunt_arcana_head_ambient.vpcf_c"},
        # d2mm's "forms": the metamorphosis host carries another item's demon-form ambient (the
        # Dreadhunt set's head demon), hung on the eye attachment, when that item is equipped
        "forms": [{"item": "31410",
                   "at": "particles/units/heroes/hero_terrorblade/terrorblade_metamorphosis.vpcf_c",
                   "child": "particles/econ/items/terrorblade/dreadhunt/dreadhunt_demon_ambient.vpcf",
                   "attachment": "attach_eye"}],
    },
    "techies-arcana": {
        "recolor": "techies-arcana",
        "models": {
            "models/heroes/techies/techies.vmdl_c":
                {"from": "models/heroes/techies/techies.vmdl_c", "modifier": "techies_arcana"},
            "models/heroes/techies/techies_cart.vmdl_c":
                {"from": "models/items/techies/bigshot/bigshot.vmdl_c", "modifier": "techies_arcana"},
        },
        "images": {"under": ["panorama/images/heroes/"], "mark": "_alt1", "hero": "techies"},
        "host": {"at": "particles/units/heroes/hero_techies/techies_ambient.vpcf_c",
                 "from": "particles/econ/items/techies/techies_arcana/techies_ambient_arcana.vpcf_c",
                 "children": [{"path": "particles/econ/items/techies/techies_arcana/techies_bigshot_fuse.vpcf",
                               "attachment": "attach_fxhand"}],
                 "bind": True},
        "swaps": {"particles/units/heroes/hero_techies/techies_base_attack.vpcf_c":
                  "particles/econ/items/techies/techies_arcana/techies_base_attack_arcana.vpcf_c",
                  "particles/units/heroes/hero_techies/techies_loadout.vpcf_c":
                  "particles/econ/items/techies/techies_arcana/techies_loadout_arcana.vpcf_c",
                  "particles/units/heroes/hero_techies/techies_suicide.vpcf_c":
                  "particles/econ/items/techies/techies_arcana/techies_suicide_arcana.vpcf_c"},
    },
}


# ------------------------------------------------------------------ colour math
def _round(x: float) -> float:
    f = float(int(x))
    return f + 1 if x - f >= 0.5 else f


def to_hsv(rgb: Rgb) -> Tuple[float, float, float]:
    r, g, b = (c / 255.0 for c in rgb)
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    h = 0.0
    if d != 0:
        if mx == r:
            h = ((g - b) / d) % 6.0
        elif mx == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h = (h * 60.0 + 360.0) % 360.0
    return h, (d / mx if mx != 0 else 0.0), mx


def from_hsv(h: float, s: float, v: float) -> Rgb:
    c = v * s
    x = c * (1.0 - abs((h / 60.0) % 2.0 - 1.0))
    m = v - c
    r, g, b = ((c, x, 0.0) if h < 60 else (x, c, 0.0) if h < 120 else (0.0, c, x) if h < 180
               else (0.0, x, c) if h < 240 else (x, 0.0, c) if h < 300 else (c, 0.0, x))
    return tuple(_round((n + m) * 255.0) for n in (r, g, b))  # type: ignore


def shade(color: Rgb, target: Rgb, from_: Optional[Rgb] = None) -> Rgb:
    """A colour moved to the chosen one: the target's hue, saturation and brightness scaled by it.
    With `from_` (the colour the file was made in) it moves as far as `from_` would to the target."""
    h, s, v = to_hsv(color)
    if s < 0.1:
        return color                                   # a grey has no hue to move
    th, ts, tv = to_hsv(target)
    if from_ is None:
        return from_hsv(th, min(1.0, s * ts), min(1.0, v * tv))
    fh, fs, fv = to_hsv(from_)
    return from_hsv((h + th - fh + 360.0) % 360.0,
                    min(1.0, s * (ts / fs if fs != 0 else 1.0)),
                    min(1.0, v * (tv / fv if fv != 0 else 1.0)))


def _fit(rgb: Tuple[float, float, float]) -> Rgb:
    over = max(255.0, max(rgb)) / 255.0
    return tuple(max(0.0, _round(n / over)) for n in rgb)  # type: ignore


def _is_color_key(key: str) -> bool:
    """m_<...>Colou?r/Tint<...> but not m_b* (a switch)."""
    if not key.startswith("m_") or len(key) < 3 or key[2] in ("b", "B"):
        return False
    rest = key[2:]
    if not all(c.isalnum() or c == "_" for c in rest):
        return False
    low = rest.lower()
    return "color" in low or "colour" in low or "tint" in low


def _is_initial(key: str) -> bool:
    return key in ("m_ConstantColor", "m_ColorMin", "m_ColorMax")


# ------------------------------------------------------------------ the tree walk
def _numbers(kv: KV3Block, node: Node):
    """Every array of numbers in the tree: (member key it sits under, [cell per element])."""
    out: List[Tuple[str, List]] = []
    stack = [node]
    while stack:
        n = stack.pop()
        if n.kind == "object":
            for k, v in n.members:
                if v.kind == "array" and v.items and all(x.kind == "number" for x in v.items):
                    cells = [x.cell for x in v.items]
                    out.append((k, cells))
                stack.append(v)
        elif n.kind == "array":
            stack.extend(n.items)
    return out


class _Tint:
    __slots__ = ("hi", "lo", "from_", "scale", "stage")

    def __init__(self, hi, lo, from_, scale, stage):
        self.hi, self.lo, self.from_, self.scale, self.stage = hi, lo, from_, scale, stage


def _vector(n: Optional[Node]) -> Optional[List[Node]]:
    if n is None or n.kind != "array" or len(n.items) < 3:
        return None
    return n.items if all(x.kind == "number" for x in n.items) else None


def gem_tints(kv: KV3Block) -> List[_Tint]:
    """The operators in a particle that colour it from control point 15, where the game puts a gem's colour."""
    out: List[_Tint] = []

    def visit(node):
        if node.kind == "array":
            for x in node.items:
                visit(x)
            return
        if node.kind != "object":
            return
        cls = node.get("_class")
        cls = cls.s if cls is not None and cls.kind == "string" else ""

        def is_num(k, want):
            v = node.get(k)
            return v is not None and v.kind == "number" and num_of(kv, v) == want

        if cls in ("C_INIT_RemapCPtoVector", "C_OP_RemapCPtoVector") and is_num("m_nCPInput", 15.0) and is_num("m_nFieldOutput", 6.0):
            sm = node.get("m_nSetMethod")
            out.append(_Tint(_vector(node.get("m_vOutputMax")), _vector(node.get("m_vOutputMin")),
                             _vector(node.get("m_vInputMin")),
                             sm is not None and sm.kind == "string" and sm.s == "PARTICLE_SET_SCALE_INITIAL_VALUE",
                             0 if cls.startswith("C_INIT_") else 1))
        for _, v in node.members:
            visit(v)

    visit(kv.root)
    return out


def _range(kv: KV3Block, t: _Tint) -> Optional[Rgb]:
    if t.hi is None:
        return None
    if t.from_ is not None and any(num_of(kv, x) != 0.0 for x in t.from_):
        return None
    lo = [num_of(kv, x) for x in t.lo] if t.lo is not None else [0.0, 0.0, 0.0]
    hi = [num_of(kv, x) for x in t.hi]
    span = [x - y for x, y in zip(hi[:3], lo[:3]) if x is not None and y is not None]
    return (span[0], span[1], span[2]) if len(span) == 3 else None


def bake_tint(kv: KV3Block, tints: List[_Tint], target: Rgb) -> Tuple[int, int]:
    """For a hero with no gem: write into the colours a particle starts from what the gem's tints
    would have made of them in the chosen colour, the tints run as the game runs them."""
    ordered = sorted(tints, key=lambda t: t.stage)
    spans = [_range(kv, t) for t in ordered]
    if any(s is None for s in spans):
        return 0, 1
    changed = skipped = 0
    for key, cells in _numbers(kv, kv.root):
        if not _is_initial(key) or len(cells) not in (3, 4):
            continue
        if any(c is not None and c.float for c in cells):
            continue                                  # a colour is whole numbers; floats here are scales
        if any(c is None for c in cells):
            skipped += 1                              # a zero written as "zero" has no bytes to change
            continue
        rgb = [kv.read_cell(cells[c]) for c in range(3)]
        for t, span in zip(ordered, spans):
            assert span is not None  # checked above
            rgb = [target[c] * span[c] * (rgb[c] / 255.0 if t.scale else 1.0) for c in range(3)]
        for c, v in enumerate(_fit((rgb[0], rgb[1], rgb[2]))):
            kv.write_cell(cells[c], v)
        changed += 1
    return changed, skipped


def retarget(kv: KV3Block, tints: List[_Tint], gem: Rgb, target: Rgb) -> Tuple[int, int]:
    """Make the gem's tint give the chosen colour: each channel's range scaled by chosen / gem
    (d2mm's recolor.rs retarget - the piece that makes an equipped gem's colour follow the pick)."""
    changed = skipped = 0
    for t in tints:
        cells = [x.cell for x in t.hi] if t.hi is not None else None
        ok = (_range(kv, t) is not None and cells is not None
              and len([c for c in cells if c is not None]) == len(t.hi))
        if not ok or cells is None:
            skipped += 1
            continue
        for c in range(3):
            if gem[c] == 0:
                continue                # a channel the gem has none of cannot be scaled into anything
            low = num_of(kv, t.lo[c]) if t.lo is not None else 0.0
            if low is None:
                low = 0.0
            nxt = low + (kv.read_cell(cells[c]) - low) * (target[c] / gem[c])
            kv.write_cell(cells[c], nxt)
        changed += 1
    return changed, skipped


def shade_colors(kv: KV3Block, target: Rgb, skip_initial: bool, from_: Optional[Rgb] = None) -> Tuple[int, int]:
    """The colours written in a particle moved to the chosen one (the initial ones skipped)."""
    changed = skipped = 0
    for key, cells in _numbers(kv, kv.root):
        if not _is_color_key(key) or (skip_initial and _is_initial(key)) or len(cells) not in (3, 4):
            continue
        if any(c is not None and c.float for c in cells):
            continue                                  # a colour is whole numbers; floats here are scales
        if any(c is None for c in cells):
            skipped += 1                              # a zero written as "zero" has no bytes to change
            continue
        rgb = [kv.read_cell(cells[c]) for c in range(3)]
        if any(v < 0 or v > 255 for v in rgb):
            continue
        nxt = shade((rgb[0], rgb[1], rgb[2]), target, from_)
        if nxt == (rgb[0], rgb[1], rgb[2]):
            continue
        for c in range(3):
            kv.write_cell(cells[c], nxt[c])
        changed += 1
    return changed, skipped


class Options:
    """How a particle takes the chosen colour (d2mm's recolor::Options)."""
    __slots__ = ("gem", "own", "bake", "from_")

    def __init__(self, gem=None, own=None, bake=False, from_=None):
        self.gem, self.own, self.bake, self.from_ = gem, own, bake, from_


def recolor_particle(data: bytes, target: Rgb, o: Options) -> Tuple[bytes, Tuple[int, int]]:
    """One compiled particle in the chosen colour, with how many colours changed and could not
    (d2mm's recolor_resource, ported line for line)."""
    kv = kv3_read(resource_data(data))
    own = True if o.own is None else o.own
    tints = gem_tints(kv)
    baked = bake_tint(kv, tints, target) if (o.bake and tints) else (0, 0)
    tint = retarget(kv, tints, o.gem, target) if o.gem is not None else (0, 0)
    if o.bake and tints:
        written = shade_colors(kv, target, True, o.from_)
    elif (own if o.bake else (own and tint[0] == 0)):
        written = shade_colors(kv, target, False, o.from_)
    else:
        written = (0, 0)
    n = (baked[0] + tint[0] + written[0], baked[1] + tint[1] + written[1])
    if not n[0]:
        return data, n
    return resource_replace(data, "DATA", 0, kv3_write(kv)), n


# ------------------------------------------------------------------ materials ($GemColor)
def attribute_token(name: str) -> int:
    """Valve's hash of a name the VfxEval expressions read (MurmurHash2, their seed)."""
    d = name.lower().encode()
    m = 0x5BD1E995
    h = 0x31415926 ^ len(d)
    i = 0
    while len(d) - i >= 4:
        k = struct.unpack_from("<I", d, i)[0]
        k = (k * m) & 0xFFFFFFFF
        k ^= k >> 24
        h = ((h * m) ^ (k * m)) & 0xFFFFFFFF
        i += 4
    rest = d[i:]
    if len(rest) == 3:
        h ^= rest[2] << 16
    if len(rest) >= 2:
        h ^= rest[1] << 8
    if rest:
        h = ((h ^ rest[0]) * m) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * m) & 0xFFFFFFFF
    return h ^ (h >> 15)


_OPERANDS = {}
for op in (0x00, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18):
    _OPERANDS[op] = 0
for op in (0x02, 0x06):
    _OPERANDS[op] = 2
for op in (0x04, 0x07, 0x19, 0x1D, 0x1F):
    _OPERANDS[op] = 4
for op in (0x08, 0x09, 0x1A, 0x1E, 0x22):
    _OPERANDS[op] = 1

RETURN, JUMP, BRANCH, FUNC, FLOAT = 0x00, 0x02, 0x04, 0x06, 0x07
ATTRIBUTE = 0x19
FLOAT3, FLOAT4 = 0x19, 0x18


def _constant_value(value) -> bytes:
    out = bytearray()
    for v in value:
        out.append(FLOAT)
        out += struct.pack("<f", v)
    out += bytes((FUNC, FLOAT4 if len(value) == 4 else FLOAT3, 0))
    return bytes(out)


def constant_expression(value) -> bytes:
    return _constant_value(value) + bytes((RETURN,))


def with_constant(code: bytes, token: int, value) -> Optional[bytes]:
    """An expression with every read of one attribute replaced by a constant, its jumps moved."""
    ops = []
    i = 0
    while i < len(code):
        n = _OPERANDS.get(code[i])
        if n is None or i + 1 + n > len(code):
            return None
        ops.append((i, code[i:i + 1 + n]))
        i += 1 + n
    constant = _constant_value(value)
    found = False
    nxt = []
    for _, b in ops:
        if b[0] == ATTRIBUTE and struct.unpack_from("<I", b, 1)[0] == token:
            found = True
            nxt.append(constant)
        else:
            nxt.append(bytes(b))
    if not found:
        return None
    moved = {}
    at = 0
    for k, (frm, _) in enumerate(ops):
        moved[frm] = at
        at += len(nxt[k])
    moved[len(code)] = at
    for k, (_, b) in enumerate(ops):
        targets = []
        if b[0] == JUMP:
            targets = [1]
        elif b[0] == BRANCH:
            targets = [1, 3]
        for t in targets:
            to = moved.get(struct.unpack_from("<H", b, t)[0])
            if to is None or to > 0xFFFF:
                return None
            nxt[k] = nxt[k][:t] + struct.pack("<H", to) + nxt[k][t + 2:]
    return b"".join(nxt)


def _u32(f: bytes, at: int) -> int:
    return struct.unpack_from("<I", f, at)[0]


def _u16(f: bytes, at: int) -> int:
    return struct.unpack_from("<H", f, at)[0]


def _cstr(f: bytes, at: int) -> str:
    rest = f[at:]
    z = rest.find(b"\x00")
    return rest[:z if z >= 0 else len(rest)].decode("latin1")


def _ntro_expressions(f: bytes):
    """Where an NTRO material keeps its dynamic parameters: (name, code, pointer) each.
    The NTRO block's structs are parsed once, not once per field."""
    from .kv3bin import resource_blocks
    blocks = resource_blocks(f)
    ntro = next((b for b in blocks if b[0] == "NTRO"), None)
    data = next((b for b in blocks if b[0] == "DATA"), None)
    if ntro is None or data is None:
        return []
    structs = _ntro_structs(f, ntro[2])
    mat = structs.get("MaterialResourceData_t") or (0, {})
    param = structs.get("MaterialParamBuffer_t") or (0, {})
    m_params = mat[1].get("m_dynamicParams")
    name_off = param[1].get("m_name")
    value_off = param[1].get("m_value")
    size = param[0]
    if m_params is None or name_off is None or value_off is None or not size:
        return []
    list_at = data[2] + m_params
    first = list_at + _u32(f, list_at)
    out = []
    for k in range(_u32(f, list_at + 4)):
        e = first + k * size
        name_at = e + name_off + _u32(f, e + name_off)
        pointer = e + value_off
        code_at = pointer + _u32(f, pointer)
        ln = _u32(f, pointer + 4)
        a, b_ = max(0, code_at), min(len(f), code_at + ln)
        out.append((_cstr(f, name_at), f[a:max(a, b_)], pointer))
    return out


def _ntro_structs(f: bytes, ntro_at: int) -> Dict[str, Tuple[int, Dict[str, int]]]:
    lst = ntro_at + 4 + _u32(f, ntro_at + 4)
    by_id = {}
    order = []
    for i in range(_u32(f, ntro_at + 8)):
        s = lst + i * 40
        fields = {}
        fl = s + 28 + _u32(f, s + 28)
        for j in range(_u32(f, s + 32)):
            q = fl + j * 24
            fields[_cstr(f, q + _u32(f, q))] = _u16(f, q + 6)
        sid = _u32(f, s + 4)
        name = _cstr(f, s + 8 + _u32(f, s + 8))
        if sid not in by_id:
            order.append(sid)
        by_id[sid] = (name, _u16(f, s + 20), _u32(f, s + 24), fields)
    out = {}
    for sid in order:
        name, size, base, own = by_id[sid]
        fields = dict(own)
        b = by_id.get(base)
        for _ in range(len(by_id)):
            if b is None:
                break
            for k, v in b[3].items():
                fields.setdefault(k, v)
            b = by_id.get(b[2])
        out[name] = (size, fields)
    return out


def _ntro_field(f: bytes, ntro_at: int, struct_name: str, field: str):
    st = _ntro_structs(f, ntro_at).get(struct_name)
    return st[1].get(field) if st else None


def recolor_material(f: bytes, target: Rgb, bake: bool = True) -> Tuple[bytes, Tuple[int, int]]:
    """A material with its reads of the gem's colour replaced by the chosen colour
    (returns the same (changed, skipped) count a particle does)."""
    value = [c / 255.0 for c in target]
    token = attribute_token("$GemColor")
    from .kv3bin import resource_blocks
    is_ntro = any(b[0] == "NTRO" for b in resource_blocks(f))
    if is_ntro:
        blocks = resource_blocks(f)
        data_at = next(b[2] for b in blocks if b[0] == "DATA")
        data = bytearray(resource_data(f, "DATA"))
        added = []
        end = len(data)
        changed = 0
        for name, code, pointer in _ntro_expressions(f):
            nxt = with_constant(code, token, value)
            if nxt is None:
                continue
            if bake:
                nxt = constant_expression(value)
            p = pointer - data_at
            if p < 0 or p + 8 > len(data) or p > end:
                return f, (0, 0)
            struct.pack_into("<I", data, p, end - p)
            struct.pack_into("<I", data, p + 4, len(nxt))
            end += len(nxt)
            added.append(nxt)
            changed += 1
        if not changed:
            return f, (0, 0)
        out = resource_replace(f, "DATA", 0, bytes(data) + b"".join(added))
        return out, (changed, 0)
    # the KV3 material: m_dynamicParams[].m_value is a blob holding the bytecode
    kv = kv3_read(resource_data(f))
    changed = 0
    params = kv.root.get("m_dynamicParams")
    if params is not None and params.kind == "array":
        for p in params.items:
            if p.kind != "object":
                continue
            v = p.get("m_value")
            if v is None or v.kind != "blob":
                continue
            code = kv.blob_bytes(v.index)
            nxt = with_constant(code, token, value)
            if nxt is None:
                continue
            if bake:
                nxt = constant_expression(value)
            kv.set_blob(v.index, nxt)
            changed += 1
    if not changed:
        return f, (0, 0)
    return write_resource_kv3(f, kv, "DATA"), (changed, 0)   # a v4-zstd block goes back as a v4-LZ4 one (kv3_write)


# ------------------------------------------------------------------ whole sets
class _SetMatch:
    """One set's prefixes, pre-resolved: `own` beats `shared` when a file sits under both
    (the arcana's shared folder covers the whole hero's items, the item's own set is the
    closer match - that is the treatment the game gives it too). `bake` is the SET'S own flag
    (d2mm's RecolorSet.bake): a set that ships baked never reads a gem, so its gem is dropped
    even without `bake_all`."""
    __slots__ = ("key", "spec", "own", "shared", "materials", "bake")

    def __init__(self, set_key: str, extra_own: Sequence[str] = ()):
        self.key = set_key
        self.spec = RECOLOR_SETS.get(set_key) or {}
        shared = tuple(self.spec.get("shared", []))
        # folders of items the user wears with this hero (and of the items of their sets) count as
        # the set's own: a cosmetic of the hero's arcana set that ships its own colours is not in
        # the fixed table, and a gem only recolours what is "own" by tint - so these are shaded
        self.own = tuple(self.spec.get("own", [])) + tuple(
            f for f in extra_own if any(f.startswith(x) for x in shared))
        self.shared = shared + tuple(self.spec.get("abilities", []))
        self.materials = tuple(self.spec.get("materials", []))
        self.bake = bool(self.spec.get("bake", False))


def recolor_sets(index, set_keys: List[str], target: Rgb, bake_all: bool = False,
                 extra_own: Sequence[str] = ()) -> Tuple[Dict[str, bytes], List[Tuple[str, str]], int]:
    """
    Every file of several known gem-coloured sets moved to one chosen colour, the way d2mm's
    recolor_files does it: {real path: new bytes} of only the files that changed, the files that
    could not be read (path, why) so the caller can say what happened, and the colour count.

    One walk over the game's VPKs serves every set at once (a hero's arcana set shares folders
    with its other gem-coloured cosmetics, so a per-set walk would read the same files again);
    a file that sits under two sets takes the closer one: a set's own folder before a shared
    prefix. `index` is a deps.BaseIndex over the game's VPKs; `bake_all` forces the bake
    (d2mm's fourth argument): the colour is written into the files outright, for a hero with
    no gem of its own.
    """
    from .deps import BaseIndex
    matches = [m for m in (_SetMatch(k, extra_own) for k in set_keys) if m.spec]
    out: Dict[str, bytes] = {}
    failed: List[Tuple[str, str]] = []
    changed = 0

    def under(p, prefixes):
        return any(p.startswith(x) for x in prefixes)

    for r in index.readers:
        for path in r.files:
            particle = path.endswith(".vpcf_c")
            is_material = path.endswith(".vmat_c")
            if not particle and not is_material:
                continue
            pick = None
            own_hit = shared_hit = None
            for m in matches:
                if particle:
                    if under(path, m.own):
                        own_hit = own_hit or m
                    elif under(path, m.shared):
                        shared_hit = shared_hit or m
                elif under(path, m.materials):
                    own_hit = own_hit or m        # a material has no shared layer: any match wins
            pick = own_hit or shared_hit
            if pick is None:
                continue
            try:
                data = r.extract_to_bytes(path)
                if not data:
                    raise KV3Error("empty in the game files")
                # an ability's effect is baked: the game hands the gem to Sunder, not to Terror Wave
                # or Demon Zeal, whose tint then never ran and left Valve's blue
                ability = under(path, pick.spec.get("abilities", []))
                if particle:
                    o = Options(gem=None if pick.bake else pick.spec["gem"],
                                own=under(path, pick.own) or ability,
                                bake=bake_all or pick.bake or ability)
                    new, n = recolor_particle(data, target, o)
                else:
                    new, n = recolor_material(data, target, bake_all or pick.bake)
                changed += n[0]
                if n[0]:
                    out[path] = new
            except KV3Error as ex:
                failed.append((path, str(ex)))
            except Exception as ex:                # a reader problem is reported, not swallowed
                failed.append((path, f"{type(ex).__name__}: {ex}"))
    return out, failed, changed


def recolor_set(index, set_key: str, target: Rgb, bake_all: bool = False,
                extra_own: Sequence[str] = ()) -> Tuple[Dict[str, bytes], List[Tuple[str, str]], int]:
    """One set of the gem-coloured files in the chosen colour (see recolor_sets)."""
    return recolor_sets(index, [set_key], target, bake_all, extra_own)


def recolor_paths(files: Dict[str, bytes], set_keys: List[str], target: Rgb,
                  extra_own: Sequence[str] = ()) -> int:
    """
    The chosen colour pressed into files that are ALREADY in hand - the ones an item's own
    pick packs (its particles, swapped under the hero's paths) must follow the hero's gem
    colour exactly like the files the set walk reads out of the VPKs, or the equipped items
    stay in their shipped colour while everything around them takes the pick (the Terrorblade
    and Techies case: the arcana's own orange-red overrode the recoloured files because they
    were written later). Every file of `files` that sits under one of the sets' folders is
    recoloured in place the same way recolor_sets would have; the count of files changed is
    returned. Files that cannot be parsed are left untouched.
    """
    matches = [m for m in (_SetMatch(k, extra_own) for k in set_keys) if m.spec]
    if not matches or not files:
        return 0

    def under(p, prefixes):
        return any(p.startswith(x) for x in prefixes)

    changed = 0
    for path, data in list(files.items()):
        particle = path.endswith(".vpcf_c")
        is_material = path.endswith(".vmat_c")
        if not particle and not is_material:
            continue
        pick = None
        own_hit = shared_hit = None
        for m in matches:
            if particle:
                if under(path, m.own):
                    own_hit = own_hit or m
                elif under(path, m.shared):
                    shared_hit = shared_hit or m
            elif under(path, m.materials):
                own_hit = own_hit or m
        pick = own_hit or shared_hit
        if pick is None:
            continue
        try:
            ability = under(path, pick.spec.get("abilities", []))
            if particle:
                o = Options(gem=None if pick.bake else pick.spec["gem"],
                            own=under(path, pick.own) or ability,
                            bake=pick.bake or ability)
                new, n = recolor_particle(data, target, o)
            else:
                new, n = recolor_material(data, target, pick.bake)
            if n[0]:
                files[path] = new
                changed += 1
        except KV3Error:
            continue                                  # a file that will not parse is left as it is
        except Exception:
            continue
    return changed


def particle_closure(index, roots: Iterable[str], limit: int = 300) -> Set[str]:
    """Every particle the given ones start (children, followed through their references), no
    models or materials: just the .vpcf_c paths, `limit` files at most."""
    from .deps import scan_refs
    seen: Set[str] = set()
    todo = list(roots)
    while todo and len(seen) < limit:
        got = index.read(todo.pop())
        if not got or got[0] in seen:
            continue
        seen.add(got[0])
        todo.extend(r for r in scan_refs(got[1]) if ".vpcf" in r)
    return seen


def own_folders(paths: Iterable[str], hero_short: str) -> List[str]:
    """The item folders (particles/econ/items/<hero>/<item>/) the given particle paths sit in."""
    root = f"particles/econ/items/{(hero_short or '').lower()}/"
    out: List[str] = []
    for p in paths:
        low = str(p).lower().replace("\\", "/")
        if not low.startswith(root):
            continue
        head = low[len(root):].split("/", 1)
        if len(head) == 2 and head[0]:
            folder = root + head[0] + "/"
            if folder not in out:
                out.append(folder)
    return out


def set_for_item(item_name: str, hero_short: str = "") -> Optional[str]:
    """The recolor set key an arcana/item belongs to (by its own name, or the hero's one arcana)."""
    low = (item_name or "").lower()
    for key, spec in RECOLOR_SETS.items():
        if spec["name"].lower() == low:
            return key
    if hero_short:
        for key, spec in RECOLOR_SETS.items():
            if key.startswith(hero_short + "-"):
                return key
    return None


def hero_sets(hero_short: str) -> List[str]:
    """Every gem-coloured set of one hero, the arcana's first: a prismatic gem does not only
    colour the arcana it sits in - the hero's OTHER gem-coloured cosmetics (Span of Sorrow,
    Scythes of Sorrow ...) follow the very same gem in the game, so they all take the colour."""
    low = (hero_short or "").lower()
    keys = [k for k in RECOLOR_SETS if k.split("-", 1)[0] == low]
    keys.sort(key=lambda k: 0 if k in ARCANA_SETS else 1)
    return keys


def closest_style_color(target: Rgb, colors: List[Tuple[Rgb, str]]) -> Optional[str]:
    """The name of the official colour closest to the chosen one (by RGB distance in HSV space)."""
    th, ts, tv = to_hsv(target)
    best, best_d = None, 1e9
    for rgb, name in colors:
        h, s, v = to_hsv(rgb)
        dh = min(abs(h - th), 360 - abs(h - th)) / 180.0
        d = dh * dh + (s - ts) ** 2 + (v - tv) ** 2
        if d < best_d:
            best, best_d = name, d
    return best


# ================================================================== the arcana as the hero's own look
# Ported from d2mm's crates/mm-core/src/arcana/mod.rs: an arcana rebuilt by hand so it works as
# the hero's DEFAULT look - which is what makes a prismatic colour show on a hero whose arcana
# was never bought: the models go under the hero's own names (their item-gated animations set
# free), the ambient particle comes from the arcana with the arcana's own particles as children,
# and the whole thing is baked in the chosen colour (there is no gem on a default hero).

def _name_of(n: Node) -> str:
    v = n.get("m_name")
    return v.s if v is not None and v.kind == "string" else ""


def _activities(n: Node) -> Optional[List[Node]]:
    a = n.get("m_activityArray")
    return a.items if a is not None and a.kind == "array" else None


def _play_without(items: List[Node], modifier: str) -> bool:
    """In a list of sequences or animation clips, the ones that need `modifier` made the ones their
    activities play: the modifier taken off them, and their activity off the plain ones beside them."""
    def is_act(a: Node) -> bool:
        return _name_of(a).startswith("ACT_")

    needed: Set[int] = set()
    taken: Set[str] = set()
    for i, x in enumerate(items):
        acts = _activities(x)
        if acts is None or not any(_name_of(a) == modifier for a in acts):
            continue
        needed.add(i)
        for a in acts:
            if is_act(a):
                taken.add(_name_of(a))
        x.set("m_activityArray", _list_node([a for a in acts if _name_of(a) != modifier]))
    for i, x in enumerate(items):
        acts = _activities(x)
        if i in needed or acts is None or any(not is_act(a) for a in acts):
            continue
        x.set("m_activityArray", _list_node([a for a in acts if _name_of(a) not in taken]))
    return bool(needed)


def _list_node(items: List[Node]) -> Node:
    n = Node("array", 8)
    n.items = list(items)
    return n


def _obj_node(members) -> Node:
    n = Node("object", 9)
    n.members = list(members)
    return n


def _str_node(s: str, like: Optional[Node] = None) -> Node:
    n = Node("string", 6, like.flag if like is not None else 0)
    n.s = s
    return n


def _int32(v: int) -> Node:
    """A whole number made, not read: an INT32 with its bytes."""
    n = Node("number", 11)
    n.raw = struct.pack("<i", int(v))
    return n


def as_model(file: bytes, modifier: Optional[str]) -> bytes:
    """A model put under another path that plays without the item what it played with it."""
    if not modifier:
        return file
    out = file
    for name, key in (("ASEQ", "m_localS1SeqDescArray"), ("ANIM", "m_animArray")):
        if not any(b[0] == name for b in resource_blocks(out)):
            continue
        kv = kv3_read(resource_data(out, name, 0))
        arr = kv.root.get(key)
        changed = arr is not None and arr.kind == "array" and _play_without(arr.items, modifier)
        if changed:
            out = resource_replace(out, name, 0, kv3_write(kv))
    return out


def _class_of(n: Node) -> str:
    v = n.get("_class")
    return v.s if v is not None and v.kind == "string" else ""


def _first_child(root: Node) -> Optional[Node]:
    lst = root.get("m_Children")
    if lst is None or lst.kind != "array" or not lst.items:
        return None
    f = lst.items[0]
    if f.kind != "object":
        return None
    ref = f.get("m_ChildRef")
    return f if ref is not None and ref.kind == "string" else None


def _first_drivers(root: Node) -> Optional[List[Node]]:
    cfg = root.get("m_controlPointConfigurations")
    if cfg is None or cfg.kind != "array" or not cfg.items:
        return None
    d = cfg.items[0].get("m_drivers")
    return d.items if d is not None and d.kind == "array" else None


def _like_driver(drivers: List[Node]) -> Optional[Node]:
    def binds(d: Node, keys) -> bool:
        return d.kind == "object" and all(d.get(k) is not None for k in keys)

    both = next((d for d in drivers if binds(d, ("m_attachmentName", "m_iControlPoint"))), None)
    if both is not None:
        return both
    return next((d for d in drivers if binds(d, ("m_attachmentName",))), None)


def _finish(file: bytes, kv: KV3Block, children: List[str]) -> bytes:
    replaced = resource_replace(file, "DATA", 0, kv3_write(kv))
    return with_resource_references(replaced, children)


def with_children(file: bytes, children: List[dict]) -> bytes:
    """A particle with more children: each new entry in `m_Children` is a copy of the first one
    there, pointing at another file, and the file names them in RERL. A child with an attachment
    gets a control point of its own: the parent hands point k to child k and binds its points to
    attachments in its first configuration, so both grow by one."""
    kv = kv3_read(resource_data(file, "DATA", 0))
    first = _first_child(kv.root)
    if first is None:
        raise KV3Error("arcana: the host has no children to copy")
    reference = first.get("m_ChildRef")
    for child in children:
        attachment = (child.get("attachment") or "").strip()
        if attachment:
            kids = kv.root.get("m_Children")
            k = len(kids.items) if kids is not None and kids.kind == "array" else 0
            pre = kv.root.get("m_PreEmissionOperators")
            ops = [o for o in (pre.items if pre is not None and pre.kind == "array" else []) if o.kind == "object"]
            spread = next((i for i, o in enumerate(ops) if _class_of(o) == "C_OP_SetParentControlPointsToChildCP"), None)
            count = None
            if spread is not None:
                c = ops[spread].get("m_nNumControlPoints")
                count = num_of(kv, c) if c is not None and c.kind == "number" else None
            drivers = _first_drivers(kv.root)
            if drivers is None or count != float(k) or len(drivers) != k:
                raise KV3Error("arcana: the host does not hand its children control points one by one")
            like = _like_driver(drivers)
            if like is None or like.get("m_attachmentName") is None:
                raise KV3Error("arcana: the host binds no control point to an attachment")
            driver = _obj_node([(k2, v) for k2, v in like.members])
            driver.set("m_iControlPoint", _int32(k))
            am = like.get("m_attachmentName")
            driver.set("m_attachmentName", _str_node(attachment, am))
            drivers.append(driver)
            if spread is not None:
                ops[spread].set("m_nNumControlPoints", _int32(k + 1))
        kids = kv.root.get("m_Children")
        copy = _obj_node([(k2, v) for k2, v in first.members])
        copy.set("m_ChildRef", _str_node(child["path"], reference))
        if kids is None:
            raise KV3Error("arcana: missing child array")
        kids.items.append(copy)
    paths = [c["path"] for c in children]
    return _finish(file, kv, paths)


def _names_point(key: str) -> bool:
    rest = key[3:] if key.startswith("m_n") else ""
    return bool(rest) and all(c.isalnum() or c == "_" for c in rest) and ("CP" in rest or "ControlPoint" in rest)


def _used_points(kv: KV3Block, ops: List[Node]) -> float:
    """The highest control point the operators name, -1 for none. A point set with no number is 1."""
    top = -1.0
    for o in ops:
        if _class_of(o) == "C_OP_SetSingleControlPointPosition" and o.get("m_nCP1") is None:
            top = max(top, 1.0)
        if o.kind != "object":
            continue
        for key, v in o.members:
            if v.kind == "number":
                n = num_of(kv, v)
                if n is not None and _names_point(key):
                    top = max(top, n)
    return top


def with_child_at(file: bytes, child: str, attachment: str) -> bytes:
    """A particle with one more child, drawn at an attachment its parent did not bind: the host
    binds a new control point to it in its first configuration, and hands that point to the child
    as its first (the spread operator counts children from the first, so the new one goes first
    and the others keep the points they had). For a host with_children cannot extend."""
    kv = kv3_read(resource_data(file, "DATA", 0))
    first = _first_child(kv.root)
    drivers = _first_drivers(kv.root)
    if first is None or drivers is None:
        raise KV3Error("arcana: the host binds no control point to an attachment")
    like = _like_driver(drivers)
    if like is None or like.get("m_attachmentName") is None:
        raise KV3Error("arcana: the host binds no control point to an attachment")
    pre = kv.root.get("m_PreEmissionOperators")
    has_pre = pre is not None and pre.kind == "array"
    ops = [o for o in (pre.items if pre is not None and has_pre else []) if o.kind == "object"]
    if any(_class_of(o) == "C_OP_SetParentControlPointsToChildCP" for o in ops):
        raise KV3Error("arcana: the host already hands its children points")
    # a point nobody uses: the host's own operators may place points it never binds
    point = int(max(float(len(drivers)), _used_points(kv, ops) + 1.0))
    driver = _obj_node([(k2, v) for k2, v in like.members])
    driver.set("m_iControlPoint", _int32(point))
    driver.set("m_attachmentName", _str_node(attachment, like.get("m_attachmentName")))
    drivers.append(driver)
    copy = _obj_node([(k2, v) for k2, v in first.members])
    copy.set("m_ChildRef", _str_node(child, first.get("m_ChildRef")))
    lst = kv.root.get("m_Children")
    if lst is None:
        raise KV3Error("arcana: missing child array")
    lst.items.insert(0, copy)
    hand = _obj_node([("_class", _str_node("C_OP_SetParentControlPointsToChildCP")),
                      ("m_nNumControlPoints", _int32(1)),
                      ("m_nFirstSourcePoint", _int32(point))])
    if pre is not None and has_pre:
        pre.items.append(hand)
    else:
        shape = _list_node([hand])
        kv.root.set("m_PreEmissionOperators", shape)
    return _finish(file, kv, [child])


def arcana_pictures(index, set_key: str) -> Dict[str, bytes]:
    """The arcana's portraits and ability icons out of the game's files, under the plain ones' names."""
    spec = ARCANA_SETS.get(set_key)
    if not spec:
        return {}
    images = spec["images"]
    out: Dict[str, bytes] = {}
    for p in (path for reader in index.readers for path in reader.files):
        if not any(p.startswith(u) for u in images["under"]):
            continue
        if images["hero"] not in p or images["mark"] not in p:
            continue
        plain = p.replace(images["mark"], "", 1)
        if plain not in out and index.resolve(plain) == plain:
            src = index.read(p)                    # the marked copy goes under the plain name
            if src:
                out[plain] = src[1]
    return out


def arcana_swaps(index, set_key: str, target: Rgb) -> Dict[str, bytes]:
    """The arcana's versions of other items' particles, under those items' paths and in the chosen
    colour: nothing in the game swaps them without the item."""
    out: Dict[str, bytes] = {}
    spec = ARCANA_SETS.get(set_key)
    if not spec:
        return out
    gem = RECOLOR_SETS[spec_key_of(set_key)]["gem"]
    for at, frm in (spec.get("swaps") or {}).items():
        got = index.read(frm)
        if got:
            new, _n = recolor_particle(got[1], target, Options(gem=gem, bake=True))
            out[at] = new
    return out


def spec_key_of(set_key: str) -> str:
    """The recolor set an arcana set uses (same key by construction, kept explicit like d2mm)."""
    return ARCANA_SETS.get(set_key, {}).get("recolor", set_key)


def arcana_forms(index, set_key: str, target: Rgb, item_ids: Set[str],
                 files: Dict[str, bytes], note=None) -> None:
    """The forms' particles for the items among `item_ids` (the user's picks, by item id): each
    host from `files` (already in the chosen colour) or the game, with the item's particle hung
    on it, and that particle in the chosen colour under its own path (d2mm's arcana_forms). A
    host that cannot take it stays as it was."""
    spec = ARCANA_SETS.get(set_key) or {}
    gem = RECOLOR_SETS[spec_key_of(set_key)]["gem"]
    for f in (spec.get("forms") or []):
        if str(f.get("item", "")) not in item_ids:
            continue
        host = files.get(f["at"])
        if host is None:
            got = index.read(f["at"])
            host = got[1] if got else None
        child_c = f["child"] + "_c"
        got = index.read(child_c)
        if not host or not got:
            continue
        try:
            hung = with_child_at(host, f["child"], f.get("attachment") or "")
            new_child, _n = recolor_particle(got[1], target, Options(gem=gem, bake=True))
        except KV3Error as ex:
            if note is not None:
                note(f"arcana: {f['child']} not hung on {f['at']}: {ex}")
            continue
        files[f["at"]] = hung
        files[child_c] = new_child


def build_arcana(index, set_key: str, target: Rgb, item_ids: Optional[Set[str]] = None,
                 extra_own: Sequence[str] = ()) -> Tuple[Dict[str, bytes], List[Tuple[str, str]], int]:
    """
    The arcana in the chosen colour as the hero's own look, from the game's own files:
    {path: bytes} for the mod pak, the files that could not be recoloured, and the colour count.
    `item_ids` are the user's other picks (by item id): an equipped item whose demon form the
    arcana carries (the Dreadhunt metamorphosis) gets its form's particle hung and recoloured.
    """
    spec = ARCANA_SETS.get(set_key)
    if not spec:
        raise KV3Error(f"arcana: no set {set_key}")
    files, failed, changed = recolor_set(index, spec_key_of(set_key), target, bake_all=True, extra_own=extra_own)
    for to, m in spec["models"].items():
        got = index.read(m["from"])
        if not got:
            raise KV3Error(f"arcana: no {m['from']}")
        files[to] = as_model(got[1], m.get("modifier"))
    files.update(arcana_pictures(index, set_key))
    files.update(arcana_swaps(index, set_key, target))
    arcana_forms(index, set_key, target, item_ids or set(), files)
    host = spec["host"]
    got = index.read(host["from"])
    if not got:
        raise KV3Error(f"arcana: no {host['from']}")
    data = got[1]
    if host.get("bind"):
        for c in host["children"]:
            data = with_child_at(data, c["path"], (c.get("attachment") or ""))
    else:
        data = with_children(data, host["children"])
    gem = RECOLOR_SETS[spec_key_of(set_key)]["gem"]
    files[host["at"]], _n = recolor_particle(data, target, Options(gem=gem, bake=True))
    return files, failed, changed
