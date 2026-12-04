"""
Compiled Panorama resources (.vxml_c / .vcss_c / .vjs_c) are a small container whose DATA block holds the SOURCE TEXT:
  uint32 crc32(text) | uint16 0 (no image table) | text
So a layout can be read out of the game, changed as text and written back; no Valve compiler is needed and the result follows
the game's own current layout (robust against updates). All other blocks (REDI/RED2 ...) are kept as they are.
Container: uint32 file size | u16 header version | u16 resource version | u32 table offset (from this field) | u32 block count,
then 12-byte entries: name(4) | u32 offset (from the offset field + 4... i.e. relative to the entry's second word) | u32 size.
"""
import struct
import zlib
from typing import List, Tuple

from .kv3bin import resource_replace


class PanoramaError(ValueError):
    pass


def read_blocks(data: bytes) -> Tuple[bytes, List[Tuple[bytes, bytes]]]:
    if len(data) < 16:
        raise PanoramaError("file too short")
    size, hv, rv, table_rel, count = struct.unpack_from("<IHHII", data, 0)
    if count < 1 or count > 32:
        raise PanoramaError("unexpected block count")
    table = 8 + table_rel
    blocks = []
    for i in range(count):
        at = table + 12 * i
        name = data[at:at + 4]
        off, ln = struct.unpack_from("<II", data, at + 4)
        start = at + 4 + off
        if start < 0 or start + ln > len(data):
            raise PanoramaError("block outside the file")
        blocks.append((name, data[start:start + ln]))
    return data[:16], blocks


def get_source(data: bytes) -> str:
    _h, blocks = read_blocks(data)
    for name, body in blocks:
        if name == b"DATA":
            if len(body) < 6 or struct.unpack_from("<H", body, 4)[0] != 0:
                raise PanoramaError("DATA block has an image table / unknown layout")
            return body[6:].decode("utf-8")
    raise PanoramaError("no DATA block")


# The recorded templates (REDI + a DATA stub) are gone: the game's current layouts carry the real
# panel tree in a LaCo block, and a layout file without one shows an EMPTY background - exactly the
# "the menu still shows the last game" Chameleon used to fall back to. The menu background is
# always PATCHED out of the game's own three layouts (the way d2mm does it), and what was patched
# is verified by reading it back before it goes into the mod.


MENU_DIR = "d2chameleon"
MENU_VIDEO = MENU_DIR + "/menu_background.webm"
MENU_IMAGE = MENU_DIR + "/menu_background.png"
LAST_MATCH = "panorama/layout/dashboard_background_last_match.vxml_c"
MANAGER = "panorama/layout/dashboard_background_manager.vxml_c"
DASHBOARD = "panorama/layout/dashboard.vxml_c"
SHOWN = "DOTADashboardBackgroundLastMatch"

# ================================================================== the d2mm way: patch the game's own layouts
# The three compiled layouts are read out of the game's paks and written back with one change each in
# their LaCo tree (binary KV3), so nothing else in them is a copy of an older patch. This is how
# Dota 2 Mod Manager builds its menu background, and it follows the game's updates by itself.

def _str_node(s):
    from .kv3bin import Node
    n = Node("string", 6)
    n.s = s
    return n


def _obj(members):
    from .kv3bin import Node
    n = Node("object", 9)
    n.members = list(members)
    return n


def _list(items):
    from .kv3bin import Node
    n = Node("array", 8)
    n.items = list(items)
    return n


def _field(n, key):
    v = n.get(key)
    return v.s if v is not None and v.kind == "string" else None


def laco_attribute(name, value):
    """A panel's attribute as the compiler writes one: a name and its value under it."""
    return _obj([("eType", _str_node("PANEL_ATTRIBUTE")), ("name", _str_node(name)),
                 ("child", _obj([("eType", _str_node("PANEL_ATTRIBUTE_VALUE")), ("name", _str_node(value))]))])


def laco_children(node):
    """A node's children as a list that can be changed: one child alone is stored as `child`, more
    as `vecChildren`, which takes its place at the end."""
    if node.kind != "object":
        raise PanoramaError("a panel is an object")
    vec = node.get("vecChildren")
    if vec is None or vec.kind != "array":
        one = node.get("child")
        node.members = [(k, v) for k, v in node.members if k != "child"]
        node.members.append(("vecChildren", _list([one] if one is not None else [])))
        vec = node.get("vecChildren")
    return vec.items


def _walk(node, name, path, out):
    if node.kind == "object":
        if _field(node, "eType") == "PANEL" and _field(node, "name") == name:
            out.append(list(path))
        for i, (k, v) in enumerate(node.members):
            path.append(i)
            _walk(v, name, path, out)
            path.pop()
    elif node.kind == "array":
        for i, v in enumerate(node.items):
            path.append(i)
            _walk(v, name, path, out)
            path.pop()


def laco_panels(root, name):
    """Where every panel of this name lies in the layout, in the order they come."""
    out = []
    _walk(root, name, [], out)
    return out


def _at_mut(node, path):
    for i in path:
        if node.kind == "object":
            node = node.members[i][1]
        elif node.kind == "array":
            node = node.items[i]
        else:
            raise PanoramaError("a path walk found")
    return node


def laco_set_attribute(panel, name, value):
    """The attribute `name` of a panel set to `value`, in place of the one it had."""
    lst = laco_children(panel)
    had = next((i for i, c in enumerate(lst)
                if _field(c, "eType") == "PANEL_ATTRIBUTE" and _field(c, "name") == name), None)
    if had is not None:
        lst[had] = laco_attribute(name, value)
    else:
        lst.append(laco_attribute(name, value))


def _veil(dim):
    return "#000000%02x" % int(round(max(0.0, min(0.9, dim)) * 255.0))


def _background_panels(blur, dim, like, image=False, block=None):
    """The panels the last match's background gets: the movie (or the still picture), then the veil
    over it. A picture needs no ffmpeg-turned video: an Image panel plays it straight."""
    from .kv3bin import detached
    blur = int(round(max(0.0, min(20.0, float(blur)))))
    line = like.get("sourceLineColumn")
    line = detached(line, block) if line is not None else None

    def panel(name, attrs):
        m = [("eType", _str_node("PANEL")), ("name", _str_node(name)), ("vecChildren", _list(attrs))]
        if line is not None:
            m.append(("sourceLineColumn", line))
        return _obj(m)

    fill = "width: 100%; height: 100%; horizontal-align: center; vertical-align: center;"
    blurred = (" blur: gaussian( %d );" % blur) if blur else ""
    if image:
        media = panel("Image", [
            laco_attribute("id", "ChameleonBackground"),
            laco_attribute("src", "s2r://" + MENU_IMAGE),
            laco_attribute("scaling", "stretch-to-fit-preserve-aspect"),
            laco_attribute("hittest", "false"),
            laco_attribute("style", fill + blurred),
        ])
    else:
        media = panel("MoviePanel", [
            laco_attribute("id", "ChameleonBackground"),
            laco_attribute("src", "s2r://" + MENU_VIDEO),
            laco_attribute("repeat", "true"),
            laco_attribute("autoplay", "onload"),
            laco_attribute("hittest", "false"),
            laco_attribute("style", fill + blurred),
        ])
    return [
        media,
        panel("Panel", [
            laco_attribute("id", "ChameleonBackgroundDim"),
            laco_attribute("hittest", "false"),
            laco_attribute("style", fill + " background-color: " + _veil(dim) + ";"),
        ]),
    ]


def _rewrite_layout(data, change):
    """The compiled layout with its LaCo tree changed by `change` (which gets the KV3Block, so a
    node copied out of the tree can take its numbers' bytes along)."""
    from .kv3bin import kv3_read, kv3_write, resource_blocks
    laco = None
    for name, _, at, size in resource_blocks(data):
        if name == "LaCo":
            laco = data[at:at + size]
            break
    if laco is None:
        raise PanoramaError("the layout has no LaCo block")
    kv = kv3_read(laco)
    change(kv)
    return resource_replace(data, "LaCo", 0, kv3_write(kv))


def _point_at_last_match(kv):
    """Every manager panel of the dashboard is told to show the last match's background."""
    found = laco_panels(kv.root, "DOTADashboardBackgroundManager")
    if not found:
        raise PanoramaError("the game's dashboard has no DOTADashboardBackgroundManager panel")
    for p in reversed(found):          # the later ones first: a panel inside another keeps its path
        laco_set_attribute(_at_mut(kv.root, p), "override-background", SHOWN)


def _movie_into_last_match(kv, blur, dim, image=False):
    found = laco_panels(kv.root, SHOWN)
    if not found:
        raise PanoramaError("the game's layout has no " + SHOWN + " panel")
    shown = _at_mut(kv.root, found[0])
    own = [i for i, c in enumerate(laco_children(shown)) if _field(c, "eType") == "PANEL"]
    # hidden rather than removed: the panel's code finds its children by id
    for i in own:
        laco_set_attribute(laco_children(shown)[i], "style", "visibility: collapse;")
    made = _background_panels(blur, dim, laco_children(shown)[own[0]] if own else shown, image, kv)
    lst = laco_children(shown)
    at = (own[0] + 1) if own else len(lst)
    lst[at:at] = made


def _panel_attrs(panel) -> list:
    """A panel's (name, value) attributes, its other children skipped."""
    out = []
    for c in laco_children(panel):
        if _field(c, "eType") == "PANEL_ATTRIBUTE":
            out.append((_field(c, "name"), _field(c.get("child"), "name")))
    return out


def _verify_layout(data, path):
    """Read a patched layout back and check the change really sits in it: a file the game cannot
    parse shows the stock background, and that is exactly the bug this guards against."""
    from .kv3bin import kv3_read, resource_blocks
    laco = None
    for name, _, at, size in resource_blocks(data):
        if name == "LaCo":
            laco = data[at:at + size]
            break
    if laco is None:
        raise PanoramaError(f"{path}: the patched layout has no LaCo block")
    kv = kv3_read(laco)
    if path == LAST_MATCH:
        # the stock last-match layout keeps its OWN (now hidden) Movie panel: ours is the one
        # whose id or src names the mod, not simply the first panel of the kind in the tree
        panels = laco_panels(kv.root, "MoviePanel") + laco_panels(kv.root, "Image")
        ours = []
        for p in panels:
            attrs = _panel_attrs(_at_mut(kv.root, p))
            src = next((v for k, v in attrs if k == "src"), None)
            pid = next((v for k, v in attrs if k == "id"), "")
            if pid == "ChameleonBackground" or (src or "").startswith("s2r://" + MENU_DIR + "/"):
                ours.append((p, src))
        if not ours:
            raise PanoramaError(f"{path}: the background panel is not in the patched layout")
        for _, src in ours:
            if not src or not src.startswith("s2r://" + MENU_DIR + "/"):
                raise PanoramaError(f"{path}: the background panel does not point at the chosen file")
    else:
        found = laco_panels(kv.root, "DOTADashboardBackgroundManager")
        if not found:
            raise PanoramaError(f"{path}: the manager panel is not in the patched layout")
        for p in found:
            if ("override-background", SHOWN) not in _panel_attrs(_at_mut(kv.root, p)):
                raise PanoramaError(f"{path}: override-background did not take")


def background_files(read, blur=0, dim=10, image=False):
    """
    {path: compiled bytes} of the menu background built from the GAME'S OWN three layouts
    (the way Dota 2 Mod Manager does it), each one verified by reading it back.
    `read(path)` gives a file's bytes or None. Raises PanoramaError when the game's files cannot
    be used - the caller reports it instead of falling back to a layout the game would ignore.
    """
    def get(path):
        data = read(path)
        if not data:
            raise PanoramaError(f"the game has no {path}")
        return data

    last_match = _rewrite_layout(get(LAST_MATCH), lambda kv: _movie_into_last_match(kv, blur, dim, image))
    out = {
        DASHBOARD: _rewrite_layout(get(DASHBOARD), _point_at_last_match),
        MANAGER: _rewrite_layout(get(MANAGER), _point_at_last_match),
        LAST_MATCH: last_match,
    }
    for path, data in out.items():
        _verify_layout(data, path)
    return out
