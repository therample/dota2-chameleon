"""
Cursor packs, installed the way Dota 2 itself reads cursors: LOOSE FILES in
<game>/game/dota/resource/cursor/ - "no compiler, no pak" (d2mm's formats/cursor_files.rs).
A VPK cannot take this place: the stock cursors are loose files the engine reads from disk, so a
packed copy never wins. The pack's own pictures (in the valve/ and workshop/ subfolders of the
same directory) are read, scaled to every size the stock cursor has, and written over the stock
files - .ani for Windows, .bmp (and the _vsz0..3 sizes) for SDL - with every original backed up
once and restored on demand.

A pack the game folder no longer holds as loose files is read from the game's own VPKs instead
(a bought pack can end up packed-only after an update or a verify). And a pack the game itself
keeps live - the one EQUIPPED in Dota 2, which the game re-writes over the stock files on every
launch - is detected (its .bmp files sit over the stock ones, byte for byte) and said out loud:
that is why a replaced cursor pack "does not show" until the equipped one is taken off in the
game's loadout.

The .ani is laid out exactly like Valve's own one-frame cursors (and d2mm's writer): a RIFF ACON
whose LIST "fram" body is the list TYPE followed by the icon chunk itself - an extra length word
between "fram" and "icon" (what this writer used to emit) makes a malformed file the engine
cannot load, which is why replaced cursors "did not work at all" on Windows. Valve's own
one-frame .ani is 4362 bytes; ours is byte-for-byte the same layout.
"""
import struct
import hashlib
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .common import *
from .atomic import atomic_write

CURSOR_DIR = ("game", "dota", "resource", "cursor")
CURSOR_EXTS = (".bmp", ".ani", ".cur")
VPK_CURSOR_ROOT = "resource/cursor/"
VSZ = (32, 48, 72, 96)                      # the pixel sizes of _vsz0.._vsz3


# ------------------------------------------------------------------ the binary formats
def rgba_from_bmp(data: bytes) -> Optional[Tuple[int, int, List[List[List[int]]]]]:
    """A 24/32-bit BMP (top-down or bottom-up) as rows of [r, g, b, a]. An all-zero alpha means opaque."""
    if len(data) < 54 or data[:2] != b"BM":
        return None
    at = struct.unpack_from("<I", data, 10)[0]
    w, h = struct.unpack_from("<ii", data, 18)
    bpp = struct.unpack_from("<H", data, 28)[0]
    if bpp not in (24, 32) or w <= 0 or h == 0:
        return None
    bottom_up = h > 0
    h = abs(h)
    stride = (w * (bpp // 8) + 3) & ~3
    if at < 0 or at + stride * h > len(data):
        return None
    rows = []
    for y in range(h):
        sy = (h - 1 - y) if bottom_up else y
        row = []
        base = at + sy * stride
        for x in range(w):
            i = base + x * (bpp // 8)
            b, g, r = data[i], data[i + 1], data[i + 2]
            a = data[i + 3] if bpp == 32 else 255
            row.append([r, g, b, a])
        rows.append(row)
    alpha_all_zero = bpp == 32 and all(px[3] == 0 for row in rows for px in row)
    if alpha_all_zero:
        for row in rows:
            for px in row:
                px[3] = 255
    return w, h, rows


def bmp_from_rgba(rgba: List[List[List[int]]]) -> bytes:
    """A 32-bit BGRA bottom-up BMP with straight alpha (what the game's own .bmp cursors are)."""
    h, w = len(rgba), len(rgba[0]) if rgba else 0
    image = w * h * 4
    out = bytearray()
    out += b"BM"
    out += struct.pack("<I", 54 + image)
    out += struct.pack("<HH", 0, 0)
    out += struct.pack("<I", 54)
    out += struct.pack("<Iiihhiiiiii", 40, w, h, 1, 32, 0, image, 2835, 2835, 0, 0)
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = rgba[y][x]
            out += bytes((b, g, r, a))
    return bytes(out)


def cur_from_rgba(rgba: List[List[List[int]]], hot: Tuple[int, int]) -> bytes:
    """One .cur frame: an icon directory entry + a DIB with the AND mask (a set bit is see-through)."""
    size = len(rgba)
    image = size * size * 4
    mask_stride = (size + 31) // 32 * 4
    mask = mask_stride * size
    dib_len = 40 + image + mask
    out = bytearray()
    out += bytes((0, 0, 2, 0, 1, 0))                     # reserved, type = cursor, one image
    out.append(size if size < 256 else 0)
    out.append(size if size < 256 else 0)
    out += bytes((0, 0))
    out += struct.pack("<HH", min(hot[0], size - 1), min(hot[1], size - 1))
    out += struct.pack("<II", dib_len, 22)
    out += struct.pack("<Iiihhiiiiii", 40, size, size * 2, 1, 32, 0, image + mask, 0, 0, 0, 0)
    for y in range(size - 1, -1, -1):                     # bottom-up DIB
        for x in range(size):
            r, g, b, a = rgba[y][x]
            out += bytes((b, g, r, a))
    for y in range(size - 1, -1, -1):
        row = bytearray(mask_stride)
        for x in range(size):
            if rgba[y][x][3] == 0:
                row[x // 8] |= 0x80 >> (x % 8)
        out += row
    return bytes(out)


def _riff_chunk(name: bytes, body: bytes) -> bytes:
    """A RIFF chunk, padded to an even length the way the format requires (d2mm's chunk)."""
    out = name + struct.pack("<I", len(body)) + body
    if len(body) % 2 == 1:
        out += b"\x00"
    return out


def ani_from_rgba(rgba: List[List[List[int]]], hot: Tuple[int, int]) -> bytes:
    """A RIFF ACON with one 32x32 frame, laid out the way Valve's own .ani cursors are:
    RIFF(ACON, anih, LIST(fram, icon)) - the "fram" is the LIST's TYPE, not a chunk of its own,
    so no length word sits between "fram" and "icon". A whole Valve one-frame cursor is 4362
    bytes; this writes the same layout."""
    anih = b"".join(struct.pack("<I", v) for v in (36, 1, 1, 0, 0, 0, 0, 10, 1))
    icon = cur_from_rgba(rgba, hot)
    fram = b"fram" + _riff_chunk(b"icon", icon)
    body = b"ACON" + _riff_chunk(b"anih", anih) + _riff_chunk(b"LIST", fram)
    return _riff_chunk(b"RIFF", body)


def scale_rgba(rgba: List[List[List[int]]], size: int) -> List[List[List[int]]]:
    """A picture scaled to size x size with a smooth filter when Qt is there, nearest otherwise."""
    h, w = len(rgba), len(rgba[0]) if rgba else 0
    if (w, h) == (size, size):
        return rgba
    try:
        from PySide6.QtGui import QImage
        from PySide6.QtCore import Qt
        raw = bytearray()
        for y in range(h):
            for x in range(w):
                r, g, b, a = rgba[y][x]
                raw += bytes((r, g, b, a))
        src = QImage(bytes(raw), w, h, w * 4, QImage.Format.Format_RGBA8888)
        scaled = src.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
        out = []
        for y in range(scaled.height()):
            start = y * scaled.bytesPerLine()
            pixels = bytes(scaled.constBits()[start:start + scaled.width() * 4])
            out.append([list(pixels[x * 4:x * 4 + 4]) for x in range(scaled.width())])
        return out
    except Exception:
        out = []
        for y in range(size):
            sy = min(h - 1, y * h // size)
            row = []
            for x in range(size):
                sx = min(w - 1, x * w // size)
                row.append(list(rgba[sy][sx]))
            out.append(row)
        return out


def parse_res(text: str) -> Dict[str, Tuple[int, int]]:
    """cursor.res (KeyValues): {name: (hotx, hoty)}, the hotspots of the game's cursors.
    A block only counts when it holds nothing but the two values (d2mm's parse_res), which is
    what keeps the file's own quoted header - "resource/cursor/cursor.res" { ... } - from
    being read as a cursor named after the file."""
    out: Dict[str, Tuple[int, int]] = {}
    for m in re.finditer(r'"?([A-Za-z0-9_]+)"?\s*\{\s*"hotx"\s*"(-?\d+)"\s*"hoty"\s*"(-?\d+)"\s*\}',
                         text):
        out[m.group(1)] = (max(0, int(m.group(2))), max(0, int(m.group(3))))
    return out


def write_res(spots: Dict[str, Tuple[int, int]]) -> str:
    """cursor.res written back the way Valve ships it (d2mm's write_res), the names sorted."""
    out = ("// This file is only needed when using SDL, since it opens the cursors\n"
           "// as BMP files instead of loading .ani files.\n"
           '"resource/cursor/cursor.res"\n{\n')
    for name in sorted(spots):
        x, y = spots[name]
        out += f"\t{name}\n\t{{\n\t\t\"hotx\"\t\t\"{x}\"\n\t\t\"hoty\"\t\t\"{y}\"\n\t}}\n\n"
    return out + "}\n"


# ------------------------------------------------------------------ the installer
class CursorPackInstaller:
    """Writes a cursor pack's files over the game's own loose cursor files, with backups.

    `readers` (the game's VPK readers, optional) let a pack be found and read from the game's own
    packed files when its folder is not on disk - and let the pack Dota itself keeps live (the one
    equipped in the game) be recognised, so the user can be told why a pack "does not show"."""

    def __init__(self, dota_path: Path, readers=None):
        self.dota_path = Path(dota_path)
        self.live = self.dota_path.joinpath(*CURSOR_DIR)
        self.readers = list(readers or [])
        root = os.path.normcase(str(self.dota_path.resolve()))
        self.installation = hashlib.sha256(os.fsencode(root)).hexdigest()
        self.legacy_file = BACKUP_DIR / "cursor" / "installed.json"
        self.backup_dir = self.legacy_file.parent / self.installation
        self.state_file = self.backup_dir / "installed.json"
        self._undo: Optional[dict[Path, Optional[bytes]]] = None
        self._vpk_packs: Optional[List[str]] = None

    @contextmanager
    def transaction(self):
        """Remember only files touched in this operation, including the backup data."""
        if self._undo is not None:
            yield
            return
        self._undo = {}
        try:
            yield
        except Exception:
            for path, data in reversed(self._undo.items()):
                try:
                    if data is None:
                        path.unlink(missing_ok=True)
                    elif not _same_bytes(path, data):
                        atomic_write(path, data)
                except OSError:
                    log.exception("Could not undo cursor change: %s", path.name)
            raise
        finally:
            self._undo = None

    def _put(self, path: Path, data: Optional[bytes]):
        if (path.is_symlink() or path.parent.is_symlink()
                or getattr(path.parent, "is_junction", lambda: False)()):
            raise ValueError(f"Refusing a redirected cursor path: {path.name}")
        if self._undo is not None and path not in self._undo:
            self._undo[path] = path.read_bytes() if path.exists() else None
        if data is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, data)

    def _save_state(self, state):
        self._put(self.state_file, json.dumps(state).encode("utf-8"))

    # ---- what the game folder has
    def pack_folders(self) -> List[str]:
        """The cursor pack folders that exist for the game: valve/<pack> and workshop/<pack> on
        disk, plus the ones that live only inside the game's VPKs."""
        out = []
        for sub in ("valve", "workshop"):
            base = self.live / sub
            if not base.is_dir():
                continue
            for f in sorted(base.iterdir()):
                if f.is_dir() and any(x.suffix.lower() in CURSOR_EXTS for x in f.iterdir()):
                    out.append(f"{sub}/{f.name}")
        for p in self._vpk_pack_folders():
            if p not in out:
                out.append(p)                     # a bought pack the folder lost still installs
        return sorted(out)

    def _vpk_pack_folders(self) -> List[str]:
        """The pack folders inside the game's VPKs (resource/cursor/<group>/<pack>/...)."""
        if self._vpk_packs is not None:
            return self._vpk_packs.copy()
        out = set()
        for r in self.readers:
            for path in r.files:
                if not path.startswith(VPK_CURSOR_ROOT):
                    continue
                parts = path[len(VPK_CURSOR_ROOT):].split("/")
                if (len(parts) >= 3 and parts[0] in ("valve", "workshop")
                        and parts[-1].lower().endswith(CURSOR_EXTS)):
                    out.add("/".join(parts[:2]))
        self._vpk_packs = sorted(out)
        return self._vpk_packs.copy()

    def _pack_bmps(self, pack_folder: str) -> Dict[str, bytes]:
        """A pack's own .bmp files as raw bytes by lowercase stem: the loose folder first, then the
        game's VPKs (a pack the folder does not hold may still be packed in the game's own files)."""
        out: Dict[str, bytes] = {}
        src_dir = self._resolve_pack_dir(pack_folder)
        if src_dir is not None:
            for f in sorted(src_dir.iterdir()):
                if f.is_file() and f.suffix.lower() == ".bmp":
                    try:
                        out[f.stem.lower()] = f.read_bytes()
                    except OSError:
                        pass
        if out:
            return out
        prefix = (VPK_CURSOR_ROOT + pack_folder.replace("\\", "/").strip("/").lower() + "/").lower()
        for r in self.readers:
            for path in r.files:
                low = path.lower()
                if low.startswith(prefix) and low.endswith(".bmp") and "/" not in path[len(prefix):]:
                    data = r.extract_to_bytes(path)
                    if data:
                        out.setdefault(path.rsplit("/", 1)[1][:-4].lower(), data)
        return out

    def _pack_res(self, pack_folder: str) -> Dict[str, Tuple[int, int]]:
        """A pack's own cursor.res hotspots, from its folder or from the game's VPKs."""
        src_dir = self._resolve_pack_dir(pack_folder)
        if src_dir is not None:
            res = src_dir / "cursor.res"
            if res.exists():
                try:
                    return parse_res(res.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    pass
        prefix = (VPK_CURSOR_ROOT + pack_folder.replace("\\", "/").strip("/").lower() + "/cursor.res").lower()
        for r in self.readers:
            for path in r.files:
                if path.lower() == prefix:
                    data = r.extract_to_bytes(path)
                    if data:
                        try:
                            return parse_res(data.decode("utf-8", "ignore"))
                        except Exception:
                            return {}
        return {}

    def _stock_variants(self, name: str) -> List[str]:
        """The files of one stock cursor: x.ani, x.bmp and every x_vszN.bmp that exists."""
        out = []
        for cand in (f"{name}.ani", f"{name}.bmp", *(f"{name}_vsz{i}.bmp" for i in range(4))):
            if (self.live / cand).exists():
                out.append(cand)
        return out

    def installed_pack(self) -> str:
        try:
            pack = self._state().get("pack", "")
            return pack if isinstance(pack, str) else ""
        except (OSError, ValueError):
            return ""

    def _mark(self, pack: str):
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        state = self._state()
        state["pack"] = pack
        self._save_state(state)

    def _state(self):
        if not self.state_file.exists():
            return {"installation": self.installation, "made": [], "backed": [], "installed": {}, "original": {}}
        if self.state_file.stat().st_size > 1024 * 1024:
            raise ValueError("Oversized cursor manifest")
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except RecursionError as exc:
            raise ValueError("Invalid cursor manifest") from exc
        if (not isinstance(state, dict) or state.get("installation") != self.installation
                or not isinstance(state.get("original"), dict) or not isinstance(state.get("installed"), dict)):
            raise ValueError("Cursor backup does not identify this installation")
        for key in ("made", "backed"):
            if not isinstance(state.get(key), list):
                raise ValueError("Invalid cursor file list")
            for name in state.get(key, []):
                if not self._cursor_file(name):
                    raise ValueError("Invalid cursor file name")
        names = state["made"] + state["backed"]
        if (len(set(map(str.casefold, names))) != len(names)
                or set(state["installed"]) != set(names) or set(state["original"]) != set(state["backed"])
                or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{64}", v)
                       for v in (*state["installed"].values(), *state["original"].values()))):
            raise ValueError("Conflicting cursor backup entries")
        return state

    @staticmethod
    def _cursor_file(name):
        return (isinstance(name, str) and Path(name).name == name and ":" not in name
                and "\0" not in name and "\\" not in name
                and (name == "cursor.res" or Path(name).suffix.lower() in CURSOR_EXTS))

    # ---- what the game itself keeps live
    def live_pack(self) -> str:
        """The pack whose own .bmp files sit over the stock cursor files right now, byte for
        byte: the one EQUIPPED in Dota 2 (the game re-writes its files over the stock ones, so
        a pack installed over it is undone on the next launch - that is the "does not show"
        case). "" when the stock files are the game's own, or ours (the pack this app installed
        is skipped: our writer can produce the very bytes the pack ships in, and either way
        the same artwork shows)."""
        installed = (self.installed_pack() or "").lower()
        for pack in self.pack_folders():
            if pack.lower() == installed:
                continue                     # ours: what we wrote, not what Dota keeps putting back
            bmps = self._pack_bmps(pack)
            compared = same = 0
            for stem, data in bmps.items():
                target = self.live / f"{stem}.bmp"
                try:
                    if not target.exists():
                        continue
                    compared += 1
                    if target.read_bytes() == data:
                        same += 1
                except OSError:
                    continue
            if compared >= 2 and same == compared:
                return pack                 # every picture of the pack that is there matches
        return ""

    def packs_state(self) -> dict:
        """What the UI asks about cursors: the packs there are, the one Dota itself keeps live
        (equipped in the game) and the one this app installed."""
        return {"packs": self.pack_folders(), "live": self.live_pack(),
                "installed": self.installed_pack()}

    # ---- install / restore
    def _resolve_pack_dir(self, pack_folder: str) -> Optional[Path]:
        """The pack's folder, matched without regard to case (a Linux install, or a game update
        that renamed the folder, must not make the pack unreachable)."""
        parts = [p for p in pack_folder.replace("\\", "/").split("/") if p]
        if not parts:
            return None
        cur = self.live
        for part in parts:
            if not cur.is_dir():
                return None
            hit = next((x for x in cur.iterdir() if x.is_dir() and x.name.lower() == part.lower()), None)
            if hit is None:
                return None
            cur = hit
        return cur

    def install(self, pack_folder: str) -> Tuple[int, str, str]:
        if self.legacy_file.exists():
            raise ValueError("Unbound legacy cursor backup. Preserve backups/cursor and restore with the previous version first.")
        with self.transaction():
            return self._install(pack_folder)

    def _install(self, pack_folder: str) -> Tuple[int, str, str]:
        """
        One pack's cursors over the stock ones. Returns (how many stock files were written over,
        a human note: "" when all went well, the reason when nothing happened, a warning about a
        pack Dota itself keeps over the stock files). Re-installing a pack that is already in
        place is a SUCCESS (0 files to change) - it used to be reported as "pictures not found",
        which is what confused every second install.
        """
        pack_folder = str(pack_folder or "").replace("\\", "/").strip("/")
        if not pack_folder or "/" not in pack_folder:
            return 0, f"the pack folder name is not understood ({pack_folder!r})", ""
        equipped = self.live_pack()              # BEFORE anything is written: what Dota keeps live
        src_dir = self._resolve_pack_dir(pack_folder)
        raw = self._pack_bmps(pack_folder)
        if src_dir is None and raw:
            log.info("cursor pack %s read from the game's own packed files (no loose folder)", pack_folder)
        if src_dir is None and not raw:
            return 0, (f"the game has no cursor folder '{pack_folder}' "
                       f"(looked in {self.live / pack_folder}, and in the game's own packed files)"), ""
        # the pack's own hotspots first, the stock's for whatever it does not name
        hotspots: Dict[str, Tuple[int, int]] = {}
        hotspots.update(self._pack_res(pack_folder))
        stock_res = self.live / "cursor.res"
        if stock_res.exists():
            for k, v in parse_res(stock_res.read_text(encoding="utf-8", errors="ignore")).items():
                hotspots.setdefault(k, v)
        pics: Dict[str, List[List[List[int]]]] = {}
        unreadable: List[str] = []
        for stem, data in raw.items():
            decoded = rgba_from_bmp(data)
            if not decoded:
                unreadable.append(stem + ".bmp")
                continue
            pics[stem] = decoded[2]               # any shape: scale_rgba handles the scaling
        if not pics:
            why = "the pack folder holds no readable .bmp pictures"
            if unreadable:
                why += f" ({len(unreadable)} could not be read, first: {unreadable[0]})"
            return 0, why, ""
        if self.installed_pack() and self.installed_pack() != pack_folder:
            self.restore()
        self.live.mkdir(parents=True, exist_ok=True)
        n = same = 0
        res: Dict[str, Tuple[int, int]] = {}
        for stem, rgba in pics.items():
            pw = len(rgba[0]) if rgba else 32
            ph = len(rgba)
            hot = hotspots.get(stem, (0, 0))

            def at(size: int, hot=hot, pw=pw, ph=ph) -> Tuple[int, int]:
                """The pack's hotspot in `size`-pixel coordinates (d2mm's spot(size))."""
                return (min(size - 1, round(hot[0] * size / max(1, pw))),
                        min(size - 1, round(hot[1] * size / max(1, ph))))

            for target in self._stock_variants(stem):
                if target.endswith(".ani"):
                    data = ani_from_rgba(scale_rgba(rgba, 32), at(32))
                elif "_vsz" in target:
                    i = int(target.rsplit("_vsz", 1)[1].split(".")[0] or 0)
                    size = VSZ[i] if 0 <= i < 4 else 32
                    data = bmp_from_rgba(scale_rgba(rgba, size))
                    res[target[:-4]] = at(size)     # SDL reads each size's hotspot from here
                else:
                    data = bmp_from_rgba(scale_rgba(rgba, 32))
                    res[stem] = at(32)
                got = self._write_over(target, data)
                n += got
                same += 1 if got == 0 else 0
        if n or same:
            # cursor.res with the pack's hotspots for the cursors we replaced, the stock's for
            # the rest - SDL reads its hotspots from here, so the stock's own values would sit
            # wrong on the pack's artwork (d2mm's set_files writes the same file)
            if res:
                stock_res = (self.live / "cursor.res")
                keep = parse_res(stock_res.read_text(encoding="utf-8", errors="ignore")) \
                    if stock_res.exists() else {}
                keep.update(res)
                got = self._write_over("cursor.res", write_res(keep).encode("utf-8"))
                n += got
                same += 1 if got == 0 else 0
        warn = ""
        if equipped and equipped.lower() != pack_folder.lower():
            warn = (f"Dota 2 itself keeps the '{equipped}' cursor pack you have equipped in the "
                    f"game over the stock files - it will put '{equipped}' back over '{pack_folder}' "
                    f"on the next launch. Unequip the cursor pack in Dota 2 (your loadout's cursor "
                    f"slot) for the chosen one to show.")
        if n or same:
            self._mark(pack_folder)
            return n, "", warn
        return 0, "no stock cursor file could be written (is the game folder read-only, or the game running?)", warn

    def restore(self) -> int:
        """An original already restored by a previous interrupted run is safe to keep."""
        if not self.state_file.is_file():
            return 0
        state = self._state()
        changes: dict[Path, Optional[bytes]] = {}
        for name in state["backed"] + state["made"]:
            target = self.live / name
            original = None
            if name in state["original"]:
                original = (self.backup_dir / name).read_bytes()
                if hashlib.sha256(original).hexdigest() != state["original"][name]:
                    raise ValueError(f"Damaged cursor backup: {name}")
            current = target.read_bytes() if target.exists() else None
            if current == original:
                continue
            if current is None or hashlib.sha256(current).hexdigest() != state["installed"][name]:
                raise ValueError(f"Cursor was changed externally, keeping both copies: {name}")
            changes[target] = original
        with self.transaction():
            for target, original in changes.items():
                self._put(target, original)
            self._put(self.state_file, None)
        return len(changes)

    def _write_over(self, target_name: str, data: bytes) -> int:
        if not self._cursor_file(target_name):
            raise ValueError("Invalid cursor target")
        state = self._state()
        made = state.setdefault("made", [])
        # Two packs can use different casing for the same Windows file. Reuse
        # the original spelling so the second write cannot replace its backup.
        known = {name.lower(): name for name in state["backed"] + made}
        target_name = known.get(target_name.lower(), target_name)
        target = self.live / target_name
        current = target.read_bytes() if target.exists() else None
        if target_name in state["installed"]:
            if current is None or hashlib.sha256(current).hexdigest() != state["installed"][target_name]:
                raise ValueError(f"Cursor was changed externally: {target_name}")
        if current == data:
            return 0
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if target_name.lower() not in known:
            if current is not None:
                self._put(self.backup_dir / target_name, current)
                state["original"][target_name] = hashlib.sha256(current).hexdigest()
                state["backed"].append(target_name)
            else:
                made.append(target_name)
        state["installed"][target_name] = hashlib.sha256(data).hexdigest()
        self._save_state(state)
        self._put(target, data)
        return 1


def _same_bytes(a: Path, data: bytes) -> bool:
    try:
        return a.exists() and a.read_bytes() == data
    except OSError:
        return False
