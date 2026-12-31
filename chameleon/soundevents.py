"""Resolve the selected item's native voice and handle direct calls to stock events.

The loadout selects the original speaker, event bank and talker. Read both speakers'
rules to match equivalent calls, leaving the rules and speaker identities intact.
The stock bank keeps its own event names, including calls a pack does not cover.
"""
import logging
import threading
import time
from collections import OrderedDict, defaultdict
from typing import Dict, List, Optional, Tuple

from .kv3bin import (KV3Block, KV3Error, Node, kv3_read, kv3_write, num_of, resource_data,
                     resource_replace, detached)

log = logging.getLogger("Chameleon")

STOCK_ANNOUNCER = "soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c"
STOCK_KILLING_SPREE = "soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts_c"

_SND_STEM = "game_sounds_vo_"

# The English captions in resource/subtitles/subtitles_announcer_english.txt
# specify these exact lanes. The stock suffix is a lane ID, not a random take.
_LANE_FAMILIES = {
    "missing_lane_01": "top_is_missing",
    "missing_lane_02": "mid_is_missing",
    "missing_lane_03": "bot_is_missing",
}

# Exact alternative event family names for direct calls outside the talker.
# A numeric lane or a countdown must never be guessed from the order of takes.
_DIRECT_FAMILIES = {
    "team_complete_dire": "dire_team_complete", "team_complete_rad": "radiant_team_complete",
    "team_complete_yr": "your_team_is_complete", "team_complete_our": "your_team_is_complete",
    "type_easy_mode": "easy_mode", "battle_begin": "game_started",
    "kill_double": "double_kill", "kill_triple": "triple_kill", "kill_ultra": "ultrakill",
    "kill_rampage": "rampage", "kill_spree": "killing_spree", "kill_dominate": "dominating",
    "kill_mega": "megakill", "kill_unstop": "unstoppable", "kill_wicked": "wicked_sick",
    "kill_monster": "monster_kill", "kill_godlike": "godlike", "kill_holy": "holy_shit",
    "firstblood": "first_blood",
}


class VoicePackError(KV3Error):
    """The selected speaker cannot play even without the optional stock aliases."""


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
    out = Node("array", 10, like.flag)
    out.element = (6, 0)
    out.items = [_string_node(f) for f in files]
    return out


def rules_path(script: str) -> str:
    return f"scripts/talker/response_rules_{_stem(script)}.vrr_c"


def _values(node: Node, field: str):
    child = node.get(field)
    return child.items if child else ()


def _text(node: Node, field: str) -> str:
    child = node.get(field)
    return child.s.lower() if child else ""


def _routes(rules: KV3Block, stem: str):
    """Compare gameplay conditions without rewriting the speaker's own identity tests."""
    identities = set()
    class_name = ""
    for req in _values(rules.root, "m_Requirements"):
        key = _text(req, "m_matchKey")
        if key not in ("classname", "announcer_voice") or _text(req, "m_matchExpr") != "npc_dota_hero_" + stem:
            continue
        identities.add(_text(req, "m_name"))
        if key == "classname":
            class_name = req.get("m_name").s
    if not class_name:
        raise KV3Error(f"unrecognised speaker in {stem} rules")
    routes = defaultdict(list)
    for group in _values(rules.root, "m_ResponseGroups"):
        rule = group.get("m_pEmbeddedRule")
        if not rule:
            continue
        tests = {t.s.lower() for t in _values(rule, "m_Requirements")}
        if not tests.intersection(identities):
            continue
        conditions = frozenset(tests - identities)
        for response in _values(group, "m_responses"):
            if _text(response, "m_type") == "speak":
                routes[conditions].append(_text(response, "m_value"))
    if not routes:
        raise KV3Error(f"no voice responses in {stem} rules")
    return routes


def _missing_takes(routes, names):
    """Only reuse a sibling take allowed in every context of the missing response."""
    options = {}
    for group in routes.values():
        for missing in set(group) - names:
            family = _variant_less(missing)
            if family == missing or "count_" in family or "missing_lane" in family:
                continue
            matches = {n for n in group if n in names and _variant_less(n) == family}
            options.setdefault(missing, matches).intersection_update(matches)
    return {name: min(choices) for name, choices in sorted(options.items()) if choices}


def _voice_aliases(stock_data, pack_data, stock_stem, pack_stem, names):
    stock = kv3_read(resource_data(stock_data))
    pack = kv3_read(resource_data(pack_data))
    default = _routes(stock, stock_stem)
    selected = _routes(pack, pack_stem)
    referenced = {event for group in selected.values() for event in group}
    if not referenced.intersection(names):
        raise KV3Error("the pack rules refer to a different bank")
    # Keep the extra Rick and Morty horn take confined to the start of the match.
    horn = "announcer_dlc_rick_and_morty_game_started_01"
    if horn in names and horn not in referenced:
        for conditions, responses in selected.items():
            if "isgamestart" in conditions and "announcer_dlc_rick_and_morty_game_started_03" in responses:
                responses.append(horn)
    repairs = _missing_takes(selected, names)
    aliases = defaultdict(dict)
    for conditions, targets in default.items():
        for event in targets:
            for name in selected.get(conditions, ()):
                name = repairs.get(name, name)
                if name in names:
                    aliases[event][name] = None
    return aliases, len(referenced.intersection(names)), repairs


def _extra_takes(events, paths):
    """Recover recordings omitted from the bank, confined to its own VO folder."""
    known = {}
    families = {}
    for _, ev in events:
        for path in _vsnd_files(ev):
            stem = _base(path).removesuffix(".vsnd")
            known[stem] = ev
            families.setdefault(_variant_less(stem), ev)
    added = 0
    for path in paths:
        stem = _base(path).removesuffix(".vsnd")
        if stem in known:
            continue
        # Alternate studio takes in the Rick and Morty folder have these tags.
        stem = stem.removeprefix("xem_").removeprefix("lame_")
        line, _, take = stem.rpartition("_")
        if not take.isdigit() or line.startswith(("count_", "announcer_count_")):
            continue
        # A second take (_01_02) belongs to _01. Never drop a team, lane or hero.
        ev = known.get(stem) or known.get(line) or families.get(line)
        if ev is None:
            continue
        value = ev.get("vsnd_files")
        if value.kind == "array" and any(v.kind != "string" for v in value.items):
            continue
        ev.set("vsnd_files", _files_node(_vsnd_files(ev) + [path], value))
        added += 1
    return added


def build_pack_script(stock_bytes: Optional[bytes], pack_bytes: bytes, pack_script: str, stock_script: str,
                      *, index=None, native_out=None) -> Tuple[Optional[bytes], Dict[str, int]]:
    """Validate the native speaker first, then redirect compatible stock calls if available."""
    pack_prefix = _stem(pack_script)
    try:
        pack = kv3_read(resource_data(pack_bytes))
        available = set(index.recordings(pack_prefix)) if index is not None else None
        pack_events = [(n, ev) for n, ev in _events(pack)
                       if any(f and (available is None or f.lower() in available) for f in _vsnd_files(ev))]
    except Exception as exc:
        raise VoicePackError(f"Unreadable voice bank for {pack_prefix}") from exc
    if not pack_events:
        raise VoicePackError(f"No matching recordings for {pack_prefix}")
    if not stock_bytes:
        return None, {}

    stock = kv3_read(resource_data(stock_bytes))
    stock_events = _events(stock)
    stock_prefix = _stem(stock_script)
    word = _pack_word(pack_script)
    pack_prefixes = [p for p in (pack_prefix,
                                 pack_prefix.rsplit("_killing_spree", 1)[0],
                                 "announcer_killing_spree", "announcer", word) if p]
    shared = ["announcer_killing_spree", "announcer_megakills", "announcer_mega_kills",
              "announcer_killstreak", "announcer", word]

    routes = {}
    routed = 0
    repairs = {}
    if index is not None:
        stock_rules = index.script(rules_path(stock_script))
        pack_rules = index.script(rules_path(pack_script))
        if stock_rules and pack_rules:
            try:
                routes, routed, repairs = _voice_aliases(
                    stock_rules, pack_rules, stock_prefix, pack_prefix,
                    {n.lower() for n, _ in pack_events})
            except Exception as exc:
                log.warning("Using event aliases without %s response rules: %s", pack_prefix, exc)

    # A few shipped response rules still request deleted takes. Supply only those
    # missing names in the original speaker's bank. Never change its talker.
    repaired = None
    if repairs and native_out is not None:
        native = {n.lower(): ev for n, ev in pack.root.members}
        additions = [(n, native[other]) for n, other in repairs.items() if n not in native]
        if additions:
            pack.root.members.extend(additions)
            repaired = resource_replace(pack_bytes, "DATA", 0, kv3_write(pack, keep_v5=True))
    extra = _extra_takes(pack_events, sorted(available)) if available else 0

    # the pack's events, indexed every way a stock event can be looked up
    by_name: Dict[str, Node] = {}
    by_line: Dict[str, List[Tuple[str, Node]]] = {}
    by_base: Dict[str, List[Tuple[str, Node]]] = {}
    for name, ev in pack_events:
        low = name.lower()
        if low in by_name:
            continue
        by_name[low] = ev
        line = _line_of(low, pack_prefixes + shared)
        by_line.setdefault(line, []).append((low, ev))
        by_base.setdefault(_spell(_variant_less(line)), []).append((low, ev))

    stats = {"kept": 0, "stock": len(stock_events), "pack": len(pack_events),
             "merged": 0, "cores": 0, "routed": routed, "rules": len(routes), "extra": extra}
    # the stock's lines, precomputed: families (welcome_01..08 are EIGHT stock lines, so each
    # takes only its own pack event; wicked_01 alone takes the pack's whole wicked family as its
    # random variants).
    stock_families: Dict[str, int] = {}
    for n, _ev in stock_events:
        ln = _stock_line(n, stock_prefix, shared)
        b = _spell(_variant_less(ln))
        stock_families[b] = stock_families.get(b, 0) + 1

    # the pack's lines as "_token_token_" bodies, for the core match: many packs hang their own
    # words in front of the line (meepo_ann_pick_yr_01, ann_glados_pick_dire_01,
    # dlc_jensen_ann_pick_yr_001), so the stock's line is looked up INSIDE the pack's line
    by_token = defaultdict(list)
    takes = defaultdict(list)
    for low, ev in by_name.items():
        line = _line_of(low, pack_prefixes + shared)
        padded = _padded(_spell(line))
        for token in set(padded.split("_")):
            by_token[token].append(("_" + padded + "_", low, ev))
        while line.rpartition("_")[2].isdigit() and "_" in line:
            line = line.rsplit("_", 1)[0]
            takes[line].append((low, ev))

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
        return [(low, ev) for body, low, ev in by_token.get(toks[0], ()) if any(c in body for c in cands)]

    def takes_of(picks: List[Tuple[str, Node]]) -> List[Tuple[str, Node]]:
        """A match widened with its takes: a pack's later recording of the same line is numbered
        on top of it (ann_count_battle_30_02, _02_02, _03 - D2PFX's Meepo mod ships all four
        under the one stock line). Only whole-number tails of the very line count, so a sibling
        (ann_welcome_02) never rides along with its own family (ann_welcome_01)."""
        out = list(picks)
        have = {low for low, _ in out}
        for low, _ev in picks:
            line0 = _line_of(low, pack_prefixes + shared)
            for plow, ev in takes.get(line0, ()):
                if plow not in have:
                    out.append((plow, ev))
                    have.add(plow)
        return out

    replacements: Dict[str, Node] = {}
    for name, ev in stock_events:
        low = name.lower()
        line = low[len(stock_prefix) + 1:] if low.startswith(stock_prefix + "_") else low
        s_line = _line_of(line, shared)
        base = _spell(_variant_less(s_line))
        numbered_siblings = stock_families.get(base, 0) > 1
        picks = [(n, by_name[n]) for n in routes.get(low, ())]
        if picks:
            stats["merged"] += int(len(picks) > 1)
        elif numbered_siblings:
            # welcome_01 is one of the stock's own welcome_01..08: it takes its own pack event
            # and nothing else, so the lines do not bleed into one another
            got = by_line.get(s_line)
            if not got and s_line in _LANE_FAMILIES:
                got = by_base.get(_LANE_FAMILIES[s_line])
            if got:
                picks = sorted(got, key=lambda x: _sort_key_line(x[0]))
                stats["merged"] += int(len(picks) > 1)
        else:
            # the line stands alone: the pack's whole variant family of it is ITS random
            # variants (wicked_01 + wicked_02, anc_attack_yr_01..03 - the D2PFX layout), with
            # the other spelling of the line folded in (1stblood / firstblood)
            got = by_base.get(base) or by_line.get(s_line)
            if not got and base in _DIRECT_FAMILIES:
                got = by_base.get(_DIRECT_FAMILIES[base])
            if got:
                picks = sorted(got, key=lambda x: _sort_key_line(x[0]))
                if len(picks) > 1:
                    stats["merged"] += 1
        if not picks:
            twin = by_name.get(pack_prefix + "_" + line)
            if twin is not None:
                picks = [(pack_prefix + "_" + line, twin)]     # an exact pack twin of the name
        if not picks and not routes:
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
            continue
        if low not in routes:
            picks = takes_of(picks)

        files: List[str] = []
        for _, pe in picks:
            files += _vsnd_files(pe)
        files = list(dict.fromkeys(f.lower() for f in files if available is None or f.lower() in available))
        if not files:
            continue
        # Dota's VO switch has a duration even for lists of variants. Retain the
        # stock event type and use the longest selected take for the time window.
        node = detached(ev, stock)
        value = node.get("vsnd_files")
        if value is None:
            continue
        node.set("vsnd_files", _files_node(files, value))
        durations = [d for _, pe in picks if (d := pe.get("vsnd_duration")) is not None]
        if durations:
            longest = max(durations, key=lambda d: num_of(pack, d) or 0)
            node.set("vsnd_duration", detached(longest, pack))
        replacements[name] = node

    if not replacements:
        raise KV3Error("no stock event matched any event of the pack")
    stats["kept"] = len(replacements)
    stock.root.members = [(name, replacements.get(name, event)) for name, event in stock_events]
    result = resource_replace(stock_bytes, "DATA", 0, kv3_write(stock, keep_v5=True))
    if repaired is not None:
        native_out[pack_script.removesuffix("_c") + "_c"] = repaired
        stats["repaired"] = len(additions)
    return result, stats


class SoundEventIndex:
    """Reads and caches compiled sound-event scripts out of the game's VPKs."""

    MAX_BYTES = 16 * 1024 * 1024
    RETRY_SECONDS = 1.0

    def __init__(self, readers):
        self.readers = tuple(readers)
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._retry: OrderedDict[str, float] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self._folders = None

    def recordings(self, stem):
        if self._folders is None:
            folders = defaultdict(set)
            for reader in self.readers:
                for path in reader.files:
                    if path.startswith("sounds/vo/announcer") and path.endswith(".vsnd_c"):
                        folders[path.rsplit("/", 1)[0]].add(path[:-2])
            self._folders = folders
        return sorted(self._folders.get("sounds/vo/" + stem, ()))

    def script(self, path: str) -> Optional[bytes]:
        low = str(path).replace("\\", "/").strip("/").lower()
        if low.endswith((".vsndevts", ".vrr")):
            low += "_c"
        with self._lock:
            if low in self._cache:
                self._cache.move_to_end(low)
                return self._cache[low]
            if time.monotonic() < self._retry.get(low, 0):
                return None
            reader = next((r for r in self.readers if low in r.files), None)
            if reader is None:
                return None
            try:
                data = reader.extract_to_bytes(low)
            except OSError as ex:
                log.warning("Sound bank %s: %s", low, ex)
                data = None
            if not data:
                self._retry[low] = time.monotonic() + self.RETRY_SECONDS
                self._retry.move_to_end(low)
                if len(self._retry) > 256:
                    self._retry.popitem(last=False)
                return None
            self._retry.pop(low, None)
            if len(data) <= self.MAX_BYTES:
                while self._bytes + len(data) > self.MAX_BYTES:
                    self._bytes -= len(self._cache.popitem(last=False)[1])
                self._cache[low] = data
                self._bytes += len(data)
            return data


def pack_scripts_of(mods: List[dict]) -> List[str]:
    """Every sound-event script a pack's visuals name (the `modifier` of its announcer entries)."""
    scripts: List[str] = []
    for v in mods:
        if str(v.get("type", "")).lower() != "announcer":
            continue
        mod = str(v.get("modifier") or "").replace("\\", "/").strip().lower()
        if mod.endswith((".vsndevts", ".vsndevts_c")):
            scripts.append(mod.removesuffix("_c"))
        elif mod and "/" not in mod:                                   # bare pack name ("announcer_dlc_axe")
            base = mod.rstrip("/")
            scripts.append(f"soundevents/voscripts/game_sounds_vo_{base}.vsndevts")
        elif mod:                                                      # a folder: the script sits inside
            scripts.append(mod.rstrip("/") + "/game_sounds_vo_" + mod.rstrip("/").rsplit("/", 1)[-1] + ".vsndevts")
    return list(dict.fromkeys(scripts))
