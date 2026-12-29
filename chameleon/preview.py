"""Audio preview for music packs and announcers: finds a sound file of the pack in the game files and pulls the audio out of it."""
import re
from typing import Iterable, List, Optional, Tuple

MAX_BYTES = 6 * 1024 * 1024

# how a raw .vsnd path is stored in the VPK (compiled)
def compiled(path: str) -> List[str]:
    p = str(path).replace("\\", "/").strip().lstrip("/").lower()
    return [p, p[:-2]] if p.endswith("_c") else [p + "_c", p]


def music_pack_ids(raw: dict, known_ids: Iterable[str] = ()) -> List[str]:
    """
    Folder names (under sounds/music/) a music pack's sound files live in.

    Real packs rewrite the DEFAULT sound events with their own prefix:
        "asset"    "valve_dota_001.music.ui_main"     <- the default pack
        "modifier" "valve_ti5.music.ui_main"          <- this pack: folder sounds/music/valve_ti5/
    The pack id is the part before ".music.". Some items name the folder directly instead, which is
    covered by matching every string of the item against the folders that really exist.
    """
    out: List[str] = []
    vis = (raw or {}).get("visuals") or {}
    if isinstance(vis, dict):
        for v in vis.values():
            if not isinstance(v, dict) or str(v.get("type", "")).lower() != "sound":
                continue
            mod = str(v.get("modifier", "")).lower()
            if ".music." in mod:
                out.append(mod.split(".music.")[0])
            elif mod.endswith(".music"):
                out.append(mod[:-len(".music")])
    known = {str(k).lower() for k in known_ids if k}
    if known:
        for s in _all_strings(raw or {}):
            if str(s).lower() in known:
                out.append(str(s).lower())
    return list(dict.fromkeys(out))


def preview_sound_paths(raw: dict) -> List[str]:
    """
    The .vsnd files the item itself offers for listening (real data):
      announcer / mega-kills packs: "announcer_preview" assets -> "sounds/vo/<pack>/line.vsnd"
      music packs:                 store previews -> "sounds/music/<pack>/stingers/store_preview.vsnd"
    """
    out: List[str] = []
    vis = (raw or {}).get("visuals") or {}
    if isinstance(vis, dict):
        for v in vis.values():
            if not isinstance(v, dict):
                continue
            for key in ("asset", "modifier"):
                a = str(v.get(key) or "").replace("\\", "/").strip().lower()
                if a.endswith(".vsnd") and a.startswith("sounds/"):
                    out.append(a)
    return list(dict.fromkeys(out))


def announcer_pack_tokens(raw: dict) -> List[str]:
    """
    Distinctive folder/name tokens of an announcer / mega-kills pack. Real packs carry their sound-event
    script as the announcer modifier ("soundevents/voscripts/game_sounds_vo_announcer_dlc_deus_ex.vsndevts")
    and their voice files live under "sounds/vo/announcer_dlc_deus_ex/". Anything else falls back to the
    longest words of the item's name.
    """
    out: List[str] = []
    vis = (raw or {}).get("visuals") or {}
    if isinstance(vis, dict):
        for v in vis.values():
            if isinstance(v, dict) and str(v.get("type", "")).lower() == "announcer":
                mod = str(v.get("modifier") or "").replace("\\", "/").strip().lower()
                seg = mod.rsplit("/", 1)[-1]
                if seg.startswith("game_sounds_vo_"):
                    seg = seg[len("game_sounds_vo_"):]
                for ext in (".vsndevts", ".vsndevts_c", ".vsnd", ".txt"):
                    if seg.endswith(ext):
                        seg = seg[:-len(ext)]
                if len(seg) >= 6:
                    out.append(seg)
                asset = str(v.get("asset") or "").strip().lower()
                m = re.search(r"announcer[_a-z0-9]*$", asset)
                if m and len(m.group(0)) >= 10:
                    out.append(m.group(0))
    stop = ("announcer", "default", "sound", "sounds", "vo", "voice", "pack", "the", "and")
    for s in _all_strings(raw or {}):
        s = str(s).strip().lower()
        for w in re.findall(r"[a-z][a-z0-9_]{7,}", s):
            if w not in stop and not w.startswith("npc_dota"):
                out.append(w)
    return list(dict.fromkeys(out))


def _all_strings(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        for v in node.values():
            _all_strings(v, out)
    elif isinstance(node, str):
        out.append(node)
    return out


def extract_audio(data: bytes) -> Optional[Tuple[str, bytes]]:
    """Prefer the compiled resource's stream offset over scanning compressed audio for tags."""
    if not data:
        return None
    # Source 2 resources store the size of their structured data in the first
    # word. Bytes spelling ID3 or OggS can occur well inside an MP3 frame.
    if data[4:6] == b"\x0c\x00":
        start = int.from_bytes(data[:4], "little")
        if 16 <= start <= len(data) - 4:
            header = data[start:start + 4]
            if header.startswith(b"ID3") or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
                return "audio/mpeg", data[start:start + MAX_BYTES]
            if header in (b"OggS", b"fLaC") or (header == b"RIFF" and data[start + 8:start + 12] == b"WAVE"):
                mime = {b"OggS": "audio/ogg", b"fLaC": "audio/flac", b"RIFF": "audio/wav"}[header]
                return mime, data[start:start + MAX_BYTES]
    for sig, mime in ((b"OggS", "audio/ogg"), (b"ID3", "audio/mpeg")):
        i = data.find(sig)
        if i >= 0:
            return mime, data[i:i + MAX_BYTES]
    i = data.find(b"RIFF")
    if i >= 0 and data[i + 8:i + 12] == b"WAVE":
        return "audio/wav", data[i:i + MAX_BYTES]
    if data.find(b"fLaC") >= 0:
        i = data.find(b"fLaC")
        return "audio/flac", data[i:i + MAX_BYTES]
    # raw MPEG frames: a sync word followed by a second valid frame header at the length the first one announces
    for m in re.finditer(rb"\xff[\xe2-\xff]", data[16:65536]):
        i = 16 + m.start()
        h = data[i:i + 4]
        if len(h) == 4 and (h[1] & 0x18) != 0x08 and (h[1] & 0x06) != 0 and (h[2] >> 4) not in (0, 15) and ((h[2] >> 2) & 3) != 3:
            br = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)[max(0, min(13, (h[2] >> 4) - 1))] * 1000
            sr = (44100, 48000, 32000)[(h[2] >> 2) & 3]
            ln = int(144 * br / sr) + ((h[2] >> 1) & 1)
            nxt = data[i + ln:i + ln + 2]
            if len(nxt) == 2 and nxt[0] == 0xFF and (nxt[1] & 0xE0) == 0xE0:
                return "audio/mpeg", data[i:i + MAX_BYTES]
    return None


def pick_file(paths: Iterable[str]) -> Optional[str]:
    c: List[str] = sorted(p for p in paths if p.endswith(".vsnd_c") or p.endswith(".vsnd"))
    if not c:
        return None
    # never the first file by name: that is often "... are battlecup champions"; prefer a neutral, representative line
    skip = ("battlecup", "champion", "wins", "victory", "defeat", "ancient_destroyed", "tournament", "winner")
    good = [p for p in c if not any(x in p.rsplit("/", 1)[-1] for x in skip)] or c
    for want in ("store_preview", "menu", "main", "theme", "welcome", "hello", "battle", "prepare",
                 "start", "firstblood", "first_blood", "kill", "killing", "streak", "01"):
        for p in good:
            if want in p.rsplit("/", 1)[-1]:
                return p
    return good[len(good) // 2]


def find_sound(files: Iterable[str], kind: str, pack_names: Iterable[str]) -> Optional[str]:
    """One representative sound file of the pack. `files` are the game's .vsnd(_c) paths."""
    files = [f.lower() for f in files]
    for pn in [p.lower() for p in pack_names if p]:
        pn = pn.strip("/")
        if kind == "music":
            hit = pick_file(f for f in files if f.startswith("sounds/music/") and f"/{pn}/" in f)
        else:
            hit = pick_file(f for f in files if f.startswith("sounds/vo/") and pn in f)
        if hit:
            return hit
    return None
