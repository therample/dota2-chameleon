"""
Announcer / mega-kill voice changes, built the way the working mods do it (the D2PFX packs the
Dota 2 mod manager installs - verified against their own VPKs, e.g. "Axe.zip" and "Lina.zip"):

    ONE file goes into the mod pak: the pack's events under the STOCK script's path
    (soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c / ..._killing_spree.vsndevts_c),
    each event keeping the STOCK event's name and pointing at the PACK's own .vsnd files,
    which the game already ships.

Because the mod pak is mounted ahead of the game's own, the game reads our script instead of
Valve's, and every line the pack has a voice for plays the pack's voice. A line the pack does
NOT cover is simply absent - silence, not the default announcer bleeding through (which is what
swapping .vsnd files one by one used to cause: half the lines kept Valve's voice and the two
voices interleaved). Nothing else is packed: no .vsnd files, no rebuilt events file.

The matching (verified against the game's real decompiled scripts, all 27 announcer packs the
game ships, and the D2PFX reference mods byte for byte):
  * direct:   stock announcer_announcer_welcome_01 <-> pack announcer_dlc_axe_announcer_welcome_01
              (the stock script family's prefix swapped for the pack's own)
  * variants: stock ..._anc_attack_yr (no suffix) collects the pack's anc_attack_yr_01..04 into
              ONE event with four files, exactly like D2PFX's Lina mod does; a pack's second
              take of a line is numbered on top of it (_01_02 is take two of _01) and rides
              along, but a numbered stock family (welcome_01..08) keeps its lines separate
  * tails:    stock ..._1stblood_01 <-> pack ..._kill_1stblood_01 (Axe's spelling), guarded so a
              tail two stock events share is not trusted
  * cores:    the stock's line looked up INSIDE the pack's line, for the packs that hang their
              own words in front of it (meepo_ann_pick_yr, ann_glados_pick_dire,
              dlc_jensen_ann_pick_yr), with counts zero-padded (count_pick_5 <-> _05), words
              spelled out (1stblood <-> firstblood) and the last word's plural tried
              (battle_begin <-> battle_begins)

The events keep the pack's own type / volume / pitch / vsnd_duration, so the scene system keeps
its durations (a rebuilt script without them is what made lines go missing a duration (-1)).
"""
from typing import Dict, List, Optional, Tuple

from .kv3bin import (KV3Block, KV3Error, Node, kv3_read, kv3_write, resource_data,
                     resource_replace, detached)

STOCK_ANNOUNCER = "soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c"
STOCK_KILLING_SPREE = "soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts_c"

_SND_STEM = "game_sounds_vo_"


def stock_script_for(pack_script: str) -> Tuple[str, bool]:
    """The stock script path a pack script belongs to, and whether that is certain."""
    low = pack_script.lower().rstrip("/").rstrip("\\")
    base, _, ext = low.rpartition(".")
    ext = ext or "vsndevts"
    suffix = "_killing_spree" if base.endswith("_killing_spree") else ""
    if suffix:
        base = base[:-len(suffix)]
    if base.startswith("soundevents/voscripts/game_sounds_vo_announcer"):
        stock = "soundevents/voscripts/game_sounds_vo_announcer" + suffix
        return stock + "." + ext, True
    return ("soundevents/voscripts/game_sounds_vo_announcer" + suffix + "." + ext), bool(suffix)


def _stem(script: str) -> str:
    """The event-name prefix a script's events carry: the file's stem without game_sounds_vo_
    (game_sounds_vo_announcer_dlc_axe.vsndevts -> announcer_dlc_axe; the stock announcer's stem
    IS "announcer", so its events are announcer_announcer_*)."""
    stem = script.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for ext in (".vsndevts_c", ".vsndevts"):
        if stem.endswith(ext):
            stem = stem[:-len(ext)]
    if stem.startswith(_SND_STEM):
        stem = stem[len(_SND_STEM):]
    return stem


def _events(kv: KV3Block) -> List[Tuple[str, Node]]:
    return list(kv.root.members)


def _vsnd_files(event: Node) -> List[str]:
    """An event's sound files, whether the script holds one file, a list, or a list of variants."""
    v = event.get("vsnd_files")
    if v is None:
        return []
    if v.kind == "string":
        return [v.s] if v.s else []
    if v.kind != "array":
        return []
    out: List[str] = []
    for x in v.items:
        if x.kind == "string" and x.s:
            out.append(x.s)
        elif x.kind == "array":                     # a random-variant group: every file counts
            for y in x.items:
                if y.kind == "string" and y.s:
                    out.append(y.s)
    return out


def _base(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


def _pack_word(pack_script: str) -> str:
    """The word a pack's events carry after "announcer_" (announcer_dlc_axe -> dlc_axe / axe)."""
    stem = _stem(pack_script)
    for take_off in ("_killing_spree", "_megakills", "_mega_kills", "_killstreak"):
        if stem.endswith(take_off):
            stem = stem[:-len(take_off)]
    if stem.startswith("announcer_"):
        stem = stem[len("announcer_"):]
    return stem


def _line_of(name: str, prefixes: List[str]) -> str:
    """A name's line, with every known prefix chain link taken off iteratively
    (announcer_killing_spree_announcer_kill_spree_01 -> kill_spree_01)."""
    n = name.lower()
    changed = True
    while changed:
        changed = False
        for p in prefixes:
            if p and n.startswith(p + "_"):
                n = n[len(p) + 1:]
                changed = True
    return n


def _tail2(line: str) -> str:
    parts = line.split("_")
    return "_".join(parts[-2:]) if len(parts) >= 2 else line


def _variant_less(line: str) -> str:
    """A line without its trailing variant suffixes. A pack's second take of a line is numbered
    twice (ann_pick_yr_01_02 is take TWO of pick_yr_01), so a suffix is stripped while another
    still ends the line: ann_pick_yr_01_02 -> ann_pick_yr (anc_attack_yr_03 -> anc_attack_yr)."""
    head, sep, tail = line.rpartition("_")
    while sep and tail.isdigit() and head:
        nxt = head.rpartition("_")
        if not (nxt[1] and nxt[2].isdigit()):
            break                          # a single _NN: the variant suffix itself
        line, head, sep, tail = head, nxt[0], nxt[1], nxt[2]
    head2, sep2, tail2 = line.rpartition("_")
    return head2 if sep2 and tail2.isdigit() and head2 else line


def _spell(line: str) -> str:
    """A line with its numerals spelled out the way the other script spells them
    (1stblood_01 -> firstblood_01: the stock and the packs write the same line both ways, and
    the D2PFX reference mods merge both spellings into the one stock line)."""
    return "_".join("first" if t == "1st" else (t.replace("1st", "first") if "1st" in t else t)
                     for t in line.split("_"))


def _padded(line: str) -> str:
    """A line with its bare numbers padded the way the other script writes them
    (count_pick_5 -> count_pick_05: the stock counts to 5, the packs to 05)."""
    return "_".join((t.zfill(2) if t.isdigit() and len(t) < 2 else t) for t in line.split("_"))


def _stock_line(name: str, stock_prefix: str, shared: List[str]) -> str:
    """A stock event's line: the family prefix off, then the shared chain links off."""
    low = name.lower()
    line = low[len(stock_prefix) + 1:] if low.startswith(stock_prefix + "_") else low
    return _line_of(line, shared)


def _sort_key_line(name: str):
    line = name.lower()
    head, _, tail = line.rpartition("_")
    return (head, int(tail) if tail.isdigit() else 1 << 30, line)


def _string_node(text: str, like: Optional[Node] = None) -> Node:
    n = Node("string", 6, (like.flag if like is not None else 0))
    n.s = text
    return n


def _files_node(files: List[str], like: Node) -> Node:
    """A vsnd_files value of the pack's files: a string for one file when that is the shape the
    event had, an array in every other case (a merged variant family is always a list)."""
    if len(files) == 1 and like.kind == "string":
        return _string_node(files[0], like)
    out = Node("array", 8, like.flag)
    out.items = [_string_node(f) for f in files]
    return out


def build_pack_script(stock_bytes: bytes, pack_bytes: bytes, pack_script: str, stock_script: str
                      ) -> Tuple[bytes, Dict[str, int]]:
    """
    The STOCK script rebuilt with the pack's voice: its own events, renamed to the stock events
    they belong to, with every variant of a line merged into one event's file list (the D2PFX
    layout). Returns (the new .vsndevts_c bytes, stats: kept / stock events / pack events /
    merged lines / tail-matched lines). Raises KV3Error when either side cannot be read.
    """
    stock = kv3_read(resource_data(stock_bytes))
    pack = kv3_read(resource_data(pack_bytes))
    stock_events = _events(stock)
    pack_events = _events(pack)
    stock_prefix = _stem(stock_script)
    pack_prefix = _stem(pack_script)
    word = _pack_word(pack_script)
    pack_prefixes = [p for p in (pack_prefix,
                                 pack_prefix.rsplit("_killing_spree", 1)[0],
                                 "announcer_killing_spree", "announcer", word) if p]
    shared = ["announcer_killing_spree", "announcer_megakills", "announcer_mega_kills",
              "announcer_killstreak", "announcer", word]

    # the pack's events, indexed every way a stock event can be looked up
    by_name: Dict[str, Node] = {}
    by_line: Dict[str, List[Tuple[str, Node]]] = {}
    by_base: Dict[str, List[Tuple[str, Node]]] = {}
    by_tail: Dict[str, List[Tuple[str, Node]]] = {}
    for name, ev in pack_events:
        low = name.lower()
        if low in by_name:
            continue
        by_name[low] = ev
        line = _line_of(low, pack_prefixes + shared)
        by_line.setdefault(line, []).append((low, ev))
        by_base.setdefault(_spell(_variant_less(line)), []).append((low, ev))
        by_tail.setdefault(_spell(_tail2(line)), []).append((low, ev))

    stats = {"kept": 0, "stock": len(stock_events), "pack": len(pack_events),
             "merged": 0, "tails": 0, "cores": 0}
    # the stock's lines, precomputed: families (welcome_01..08 are EIGHT stock lines, so each
    # takes only its own pack event; wicked_01 alone takes the pack's whole wicked family as its
    # random variants, exactly like the D2PFX reference mods do) and tails (for the spelling
    # fallbacks: 1stblood / ownage)
    stock_families: Dict[str, int] = {}
    stock_tails: Dict[str, int] = {}
    for n, _ev in stock_events:
        ln = _stock_line(n, stock_prefix, shared)
        b = _spell(_variant_less(ln))
        stock_families[b] = stock_families.get(b, 0) + 1
        t = _spell(_tail2(ln))
        stock_tails[t] = stock_tails.get(t, 0) + 1

    # the pack's lines as "_token_token_" bodies, for the core match: many packs hang their own
    # words in front of the line (meepo_ann_pick_yr_01, ann_glados_pick_dire_01,
    # dlc_jensen_ann_pick_yr_001), so the stock's line is looked up INSIDE the pack's line
    pack_bodies: List[Tuple[str, str, Node]] = []
    pack_lines: Dict[str, str] = {}
    seen_bodies = set()
    for name, ev in pack_events:
        low = name.lower()
        if low in seen_bodies:
            continue
        seen_bodies.add(low)
        line = _line_of(low, pack_prefixes + shared)
        pack_bodies.append(("_" + _padded(line) + "_", low, ev))
        pack_lines[low] = line

    def core_matches(core: str) -> List[Tuple[str, Node]]:
        """Every pack event whose line contains the stock's core as whole tokens. The last word's
        plural is tried too (the stock says battle_begin, the pack battle_begins)."""
        toks = core.split("_")
        if len(toks) > 1 and len(toks[-1]) > 3:
            plural = "_".join(toks[:-1] + [toks[-1] + "s"])
            single = "_".join(toks[:-1] + [toks[-1][:-1]]) if toks[-1].endswith("s") else core
        else:
            plural = single = core
        cands = {"_" + c + "_" for c in (core, plural, single)}
        return [(low, ev) for body, low, ev in pack_bodies if any(c in body for c in cands)]

    def takes_of(picks: List[Tuple[str, Node]]) -> List[Tuple[str, Node]]:
        """A match widened with its takes: a pack's later recording of the same line is numbered
        on top of it (ann_count_battle_30_02, _02_02, _03 - D2PFX's Meepo mod ships all four
        under the one stock line). Only whole-number tails of the very line count, so a sibling
        (ann_welcome_02) never rides along with its own family (ann_welcome_01)."""
        out = list(picks)
        have = {low for low, _ in out}
        for low, _ev in picks:
            line0 = pack_lines.get(low, "")
            if not line0:
                continue
            for plow, pline in pack_lines.items():
                if plow in have or pline == line0 or not pline.startswith(line0 + "_"):
                    continue
                rest = pline[len(line0) + 1:]
                if rest and all(t.isdigit() for t in rest.split("_")):
                    out.append((plow, by_name[plow]))
                    have.add(plow)
        return out

    members: List[Tuple[str, Node]] = []
    for name, ev in stock_events:
        low = name.lower()
        line = low[len(stock_prefix) + 1:] if low.startswith(stock_prefix + "_") else low
        s_line = _line_of(line, shared)
        base = _spell(_variant_less(s_line))
        tail = _spell(_tail2(s_line))
        numbered_siblings = stock_families.get(base, 0) > 1
        picks: List[Tuple[str, Node]] = []
        if numbered_siblings:
            # welcome_01 is one of the stock's own welcome_01..08: it takes its own pack event
            # and nothing else, so the lines do not bleed into one another
            got = by_line.get(s_line)
            if got:
                picks = sorted(got, key=lambda x: _sort_key_line(x[0]))
        else:
            # the line stands alone: the pack's whole variant family of it is ITS random
            # variants (wicked_01 + wicked_02, anc_attack_yr_01..03 - the D2PFX layout), with
            # the other spelling of the line folded in (1stblood <- kill_1stblood + firstblood)
            got = by_base.get(base) or by_line.get(s_line)
            if got:
                picks = sorted(got, key=lambda x: _sort_key_line(x[0]))
                if len(picks) > 1:
                    stats["merged"] += 1
            if stock_tails.get(tail, 0) == 1:
                for cand in by_tail.get(tail, []):
                    if not any(cand[0] == p[0] for p in picks):
                        picks.append(cand)
                picks.sort(key=lambda x: _sort_key_line(x[0]))
        if not picks:
            got = by_name.get(pack_prefix + "_" + line)
            if got is not None:
                picks = [(pack_prefix + "_" + line, got)]     # an exact pack twin of the name
        if not picks:
            got = by_tail.get(tail)
            # a tail both sides share between DIFFERENT lines is not proof: only one candidate
            # on each side may carry it
            if got and len(got) == 1 and stock_tails.get(tail, 0) == 1:
                picks = got
                stats["tails"] += 1
        if not picks:
            # the core match: the stock's line (its variant suffix kept when the stock numbers
            # the family, taken off when it does not) inside the pack's own line. Two tokens, or
            # one long one, so nothing generic can pass for a line.
            core = s_line[len("announcer_"):] if s_line.startswith("announcer_") else s_line
            core = _spell(core if numbered_siblings else _variant_less(core))
            toks = [t for t in core.split("_") if t]
            if len(toks) >= 2 or (len(toks) == 1 and len(toks[0]) >= 5):
                got = core_matches(_padded(core))
                if got:
                    picks = sorted(got, key=lambda x: _sort_key_line(x[0]))
                    stats["cores"] = stats.get("cores", 0) + 1
                    if len(picks) > 1:
                        stats["merged"] += 1
        if not picks:
            continue                                       # the pack has no voice for this line
        picks = takes_of(picks)

        files: List[str] = []
        for _, pe in picks:
            files += _vsnd_files(pe)
        files = list(dict.fromkeys(files))
        if not files:
            continue
        node = detached(picks[0][1], pack)
        node_members = []
        for k, v in node.members:
            if k == "vsnd_files":
                node_members.append((k, _files_node(files, v)))
            elif k == "vsnd_duration":
                own = _vsnd_files(picks[0][1])
                if len(files) == len(own):                 # one source event: its duration holds
                    node_members.append((k, v))
                # a merged family's duration would be one file's: leave it out (the D2PFX mods
                # ship without vsnd_duration at all, and the game plays them fine)
            else:
                node_members.append((k, v))
        node.members = node_members
        members.append((name, node))
        stats["kept"] += 1

    if not members:
        raise KV3Error("no stock event matched any event of the pack")
    stock.root.members = members
    return resource_replace(stock_bytes, "DATA", 0, kv3_write(stock)), stats


class SoundEventIndex:
    """Reads and caches compiled sound-event scripts out of the game's VPKs."""

    def __init__(self, readers):
        self.readers = readers
        self._cache: Dict[str, Optional[bytes]] = {}

    def script(self, path: str) -> Optional[bytes]:
        low = str(path).replace("\\", "/").strip("/").lower()
        if not low.endswith(".vsndevts_c"):
            low = low + "_c" if low.endswith(".vsndevts") else low
        if low in self._cache:
            return self._cache[low]
        data = None
        for r in self.readers:
            if low in r.files:
                data = r.extract_to_bytes(low)
                break
        self._cache[low] = data
        return data


def pack_scripts_of(mods: List[dict]) -> List[str]:
    """Every sound-event script a pack's visuals name (the `modifier` of its announcer entries)."""
    scripts: List[str] = []
    for v in mods:
        if str(v.get("type", "")).lower() != "announcer":
            continue
        mod = str(v.get("modifier") or "").replace("\\", "/").strip().lower()
        if mod.endswith(".vsndevts"):
            scripts.append(mod)
        elif mod and "/" not in mod:                                   # bare pack name ("announcer_dlc_axe")
            base = mod.rstrip("/")
            scripts.append(f"soundevents/voscripts/game_sounds_vo_{base}.vsndevts")
        elif mod:                                                      # a folder: the script sits inside
            scripts.append(mod.rstrip("/") + "/game_sounds_vo_" + mod.rstrip("/").rsplit("/", 1)[-1] + ".vsndevts")
    return list(dict.fromkeys(scripts))
