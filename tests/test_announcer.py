"""
The announcer rewrite, tested against the game's own scripts (decompiled by
spirit-bear-productions/dota_vpk_updates) and the WORKING reference mods from the D2PFX catalog
(the very mods d2mm installs): what we build for Axe must match what D2PFX ships for Axe.

What it pins:
  * every stock killing-spree line is covered - 1stblood_01 and ownage_01 too, the two lines the
    old file-swap build missed and left to the default announcer (the "voices interleave" bug);
  * variant families merge into one event (wicked_01 + wicked_02 under the stock wicked_01,
    exactly like D2PFX's own Axe mod);
  * events keep the STOCK names and point at the PACK's files, with the pack's durations;
  * the built script reads back clean.
"""
import re
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chameleon.kv3bin import KV3Block, Node, kv3_read, kv3_write, resource_data
from chameleon.soundevents import build_pack_script, stock_script_for, pack_scripts_of

DVU = Path('/tmp/dvu/soundevents/voscripts')
STOCK_ANN = DVU / 'game_sounds_vo_announcer.vsndevts'
STOCK_KS = DVU / 'game_sounds_vo_announcer_killing_spree.vsndevts'
AXE_ANN = DVU / 'game_sounds_vo_announcer_dlc_axe.vsndevts'
AXE_KS = DVU / 'game_sounds_vo_announcer_dlc_axe_killing_spree.vsndevts'
HAVE = STOCK_ANN.exists() and AXE_KS.exists()


# ---------------------------------------------------------------- decompiled KV3 text -> tree
def parse_text(text: str):
    """The decompiled vsndevts: `name =` headers, `key = "value"` / bare numbers, nested {}.
    The decompiler's `<!-- kv3 ... -->` header line is skipped."""
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    tokens = re.findall(r'"[^"]*"|[{}=]|[^\s{}=]+', text)
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else None

    def take():
        nonlocal pos
        t = tokens[pos]
        pos += 1
        return t

    def value():
        t = take()
        if t == '{':
            obj = Node('object', 9)
            while peek() != '}':
                key = take()
                assert take() == '=', (key, tokens[pos:pos + 4])
                obj.members.append((key, value()))
            take()
            return obj
        if t.startswith('"'):
            n = Node('string', 6)
            n.s = t[1:-1]
            return n
        try:
            f = float(t)
        except ValueError:
            n = Node('string', 6)
            n.s = t
            return n
        n = Node('number', 5)
        n.raw = struct.pack('<d', f)
        return n

    root = value()
    return root


def compile_resource(text: str) -> bytes:
    """The decompiled script as a compiled .vsndevts_c-shaped resource (header + DATA block)."""
    root = parse_text(text)
    kv = KV3Block.__new__(KV3Block)
    kv.version = 5
    kv.format = bytes.fromhex('7412167c06e94698aff2e63eb59037e7')
    kv.method = 1
    kv.root = root
    kv.buffers = []
    kv.strings = []
    kv.blobs = []
    kv.originals = []
    kv.head = bytearray(72)
    kv.blob_part = b''
    kv.tail = b''
    kv.inline = []
    kv.fields = {}
    kv._blob_table = None
    block = kv3_write(kv)
    head = struct.pack('<IHHII', 16 + 12 + len(block), 12, 1, 8, 1)
    table = b'DATA' + struct.pack('<II', 8, len(block))
    return head + table + block


def read_events(resource: bytes):
    kv = kv3_read(resource_data(resource))
    out = {}
    for name, ev in kv.root.members:
        files = []
        dur = None
        for k, v in ev.members:
            if k == 'vsnd_files':
                if v.kind == 'string':
                    files = [v.s]
                else:
                    files = [x.s for x in v.items if x.kind == 'string']
            if k == 'vsnd_duration':
                from chameleon.kv3bin import num_of
                dur = num_of(kv, v)
        out[name] = (files, dur)
    return out


@unittest.skipIf(not HAVE, 'decompiled game scripts not downloaded')
class AnnouncerBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock_ann = compile_resource(STOCK_ANN.read_text())
        cls.stock_ks = compile_resource(STOCK_KS.read_text())
        cls.axe_ann = compile_resource(AXE_ANN.read_text())
        cls.axe_ks = compile_resource(AXE_KS.read_text())

    def test_killing_spree_every_line_covered(self):
        """The old build left 1stblood and ownage to the DEFAULT announcer - the interleaving."""
        out, st = build_pack_script(self.stock_ks, self.axe_ks,
                                    'soundevents/voscripts/game_sounds_vo_announcer_dlc_axe_killing_spree.vsndevts',
                                    'soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts')
        events = read_events(out)
        stock_lines = read_events(self.stock_ks)
        self.assertEqual(set(events), set(stock_lines), 'every stock killing-spree line kept')
        for name, (files, dur) in events.items():
            self.assertTrue(files, name)
            for f in files:
                self.assertIn('announcer_dlc_axe_killing_spree/', f, f'{name}: {f}')
        # the two lines the old build missed:
        self.assertIn('sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_1stblood_01.vsnd',
                      events['announcer_killing_spree_announcer_1stblood_01'][0])
        self.assertIn('sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_ownage_01.vsnd',
                      events['announcer_killing_spree_announcer_ownage_01'][0])
        # variant families merged (D2PFX's own Axe mod ships exactly these two files here):
        self.assertEqual(events['announcer_killing_spree_announcer_kill_wicked_01'][0],
                         ['sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_wicked_01.vsnd',
                          'sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_wicked_02.vsnd'])
        self.assertEqual(events['announcer_killing_spree_announcer_kill_godlike_01'][0],
                         ['sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_godlike_01.vsnd',
                          'sounds/vo/announcer_dlc_axe_killing_spree/announcer_kill_godlike_02.vsnd'])
        # a single-file event keeps the pack's own duration
        self.assertAlmostEqual(events['announcer_killing_spree_announcer_kill_double_01'][1], 1.985306, places=4)
        # merged families drop the duration (one file's duration would be wrong for the list)
        self.assertIsNone(events['announcer_killing_spree_announcer_kill_wicked_01'][1])
        # the built script reads back (kv3_read inside read_events) and keeps the stock count
        self.assertEqual(st['kept'], 14)

    def test_killing_spree_matches_the_d2pfx_reference(self):
        """Our Axe mega-kill build against D2PFX's own working Axe mod: same event names, and
        every file D2PFX lists for a line is in our list for that line too."""
        out, _ = build_pack_script(self.stock_ks, self.axe_ks,
                                   'soundevents/voscripts/game_sounds_vo_announcer_dlc_axe_killing_spree.vsndevts',
                                   'soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts')
        ours = read_events(out)
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from chameleon.vpk_io import VPKReader
        ref = VPKReader(Path('/tmp/vpkext/pak12_dir.vpk'))       # D2PFX "Axe.zip" mega-kill
        theirs = read_events(ref.extract_to_bytes(
            'soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts_c'))
        self.assertEqual(set(ours), set(theirs))
        for name, (files, _d) in theirs.items():
            for f in files:
                self.assertIn(f, ours[name][0], f'{name}: D2PFX file {f} missing from ours')

    def test_announcer_builds_and_points_at_the_pack(self):
        out, st = build_pack_script(self.stock_ann, self.axe_ann,
                                    'soundevents/voscripts/game_sounds_vo_announcer_dlc_axe.vsndevts',
                                    'soundevents/voscripts/game_sounds_vo_announcer.vsndevts')
        events = read_events(out)
        self.assertGreater(st['kept'], 20)
        self.assertIn('announcer_announcer_welcome_01', events)
        self.assertEqual(events['announcer_announcer_welcome_01'][0],
                         ['sounds/vo/announcer_dlc_axe/announcer_welcome_01.vsnd'])
        # variant merging on the announcer side: the stock's unsuffixed line takes all of them
        self.assertIn('announcer_announcer_anc_attack_yr', events)
        self.assertEqual(events['announcer_announcer_anc_attack_yr'][0],
                         [f'sounds/vo/announcer_dlc_axe/announcer_anc_attack_yr_0{i}.vsnd' for i in (1, 2, 3)])
        # a stock line the pack has nothing for is left OUT (silence, not the default voice)
        self.assertNotIn('announcer_announcer_welcome_02', events)
        for name, (files, _d) in events.items():
            for f in files:
                self.assertIn('sounds/vo/announcer_dlc_axe/', f, name)

    def test_pack_scripts_of_and_stock_script_for(self):
        mods = [{'type': 'announcer',
                 'modifier': 'soundevents/voscripts/game_sounds_vo_announcer_dlc_axe.vsndevts'}]
        self.assertEqual(pack_scripts_of(mods),
                         ['soundevents/voscripts/game_sounds_vo_announcer_dlc_axe.vsndevts'])
        stock, sure = stock_script_for('soundevents/voscripts/game_sounds_vo_announcer_dlc_axe.vsndevts')
        self.assertEqual(stock, 'soundevents/voscripts/game_sounds_vo_announcer.vsndevts')
        self.assertTrue(sure)
        stock, sure = stock_script_for('soundevents/voscripts/game_sounds_vo_announcer_dlc_axe_killing_spree.vsndevts')
        self.assertEqual(stock, 'soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts')


if __name__ == '__main__':
    unittest.main()
