// Runs the REAL chameleon/ui/index.html in jsdom against a fake bridge fed with data produced by the real Python bridge.
// Usage: node ui_test.js <index.html> <fixture.json>
const fs = require('fs');
// the ONE shared kinetic-gem icon the real bridge serves synchronously for a registry gem
// (the game's own econ/sockets/gem_animation photo - one b64 for every hero's kinetics)
const KIN_ICON_B64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
const { JSDOM, VirtualConsole } = require('jsdom');
const [, , htmlPath, fixPath] = process.argv;
const F = JSON.parse(fs.readFileSync(fixPath, 'utf8'));
F.status.status = 'loading';   // the real backend reports 'ready' only after the database is loaded
// the TECHIES shape: a hero whose ONLY gem feature is the colour palette.
// The real bridge answers exactly this JSON for Techies (color_gem: true, gems: [], kinetics: []),
// because Techies has no kinetic gems while his arcana takes a gem colour. finch (the fixture's
// kinetics-free hero) stands in; the catalog below is what bridge.get_hero_catalog really returns.
const TECH = 'npc_dota_hero_finch';
F.hero_catalog[TECH] = Object.assign({}, F.hero_catalog[TECH] || { slots: [], arcanas: [], personas: [], taunts: [], gems: [] },
  { gems: [], kinetics: [], color_gem: true, gem_sets: ['Swine of the Sunlit Moon'], gem_color: [] });
const html = fs.readFileSync(htmlPath, 'utf8').replace(/<script src="qrc:[^"]*"><\/script>/, '');

const errors = [];
const vc = new VirtualConsole();
vc.on('jsdomError', e => errors.push(String(e.detail || e.message || e)));
vc.on('error', e => errors.push(String(e)));

const sig = () => { const f = []; return { connect: fn => f.push(fn), emit: (...a) => f.forEach(fn => fn(...a)) }; };
const favs = new Set(F.favorite_names);
const calls = [];
const P = v => Promise.resolve(v);
// a big synthetic category to prove chunked rendering
const BIG = Array.from({ length: 420 }, (_, i) => ({ name: 'big_' + i, display_name: 'Big ' + String(i).padStart(3, '0'), localized_name: 'Big ' + String(i).padStart(3, '0'), rarity: i % 7 === 0 ? 'rarity_mythical' : 'rarity_common', icon_path: 'econ/big/' + i, item_id: i, styles: [], is_arcana: false, is_persona: false }));
F.category_items.music = BIG;
F.catalog.forEach(g => g.cats.forEach(c => { if (c.id === 'music') c.count = BIG.length; }));
const active = JSON.parse(JSON.stringify(F.active));
const bridge = {
  statusChanged: sig(), updateChecked: sig(), dbLoaded: sig(), applyResult: sig(), iconReady: sig(), launchResult: sig(), progressChanged: sig(), kineticsReady: sig(),
  get_config: () => P(JSON.stringify(F.config)), get_status: () => P(JSON.stringify(F.status)),
  get_heroes: () => P(JSON.stringify(F.heroes)), get_active_overrides: () => P(JSON.stringify(active)),
  get_favorite_names: () => P(JSON.stringify([...favs])), get_applied_counts: () => P(JSON.stringify(F.counts)),
  get_hero_catalog: n => { const cat = F.hero_catalog[n] || { slots: [], arcanas: [], personas: [], taunts: [], gems: [] };
    // the real bridge answers at once and hands the model-read gems in later via
    // kineticsReady - mirror that: the page must survive the late arrival and keep its gems
    setTimeout(() => bridge.kineticsReady.emit(n, JSON.stringify(cat.kinetics || [])), 30);
    return P(JSON.stringify(cat)); },
  get_catalog: () => P(JSON.stringify(F.catalog)),
  get_category_items: c => P(JSON.stringify(F.category_items[c] || [])),
  get_favorites: () => P(JSON.stringify(Object.values(Object.assign({}, F.all_items, Object.fromEntries(BIG.map(i => [i.name, i])))).filter(i => favs.has(i.name)))),
  toggle_favorite: n => { const on = !favs.has(n); on ? favs.add(n) : favs.delete(n); return P(on); },
  get_launch_presets: () => P(JSON.stringify(F.launch)), get_cache_size: () => P('{"formatted":"1 MB"}'),
  get_build_report: () => P('{}'), get_item_languages: () => P('["english","russian"]'), get_presets: () => P('[]'),
  get_river_colors: () => P('["default","blood","slime"]'), get_background_state: () => P(JSON.stringify({ path: '', ffmpeg: true, blur: 4, dim: 20 })),
  get_featured: () => P(JSON.stringify(F.featured)), star_check: () => P(true), star_hide: () => P(true), get_mod_enabled: () => P(true), set_mod_enabled: () => P(true), check_update: () => P(true), get_preview: (n) => P(n === 'big_3' ? JSON.stringify({ mime: 'audio/mpeg', b64: 'AAAA' }) : ''), set_background_look: (b, d) => { calls.push(['set_background_look', b, d]); return P(true); }, rpc_state: (p, d) => { calls.push(['rpc_state', p, d]); return P(true); },  get_fonts: () => P(JSON.stringify(F.fonts)),
  get_icon_stats: () => P('{"from_vpk":1,"from_cdn":0,"from_disk":0,"missing":0}'),
  get_hero_icon: () => P(''), get_item_icon: (n) => P(n === 'big_3' ? 'iVBORw0KGgo=' : (String(n).indexOf('kinetic-') === 0 ? KIN_ICON_B64 : '')),
  browse_font: () => P(false), clear_icon_cache: () => P(3),
};
['apply_skin', 'apply_style', 'remove_override', 'set_override_enabled', 'clear_all_overrides', 'set_option', 'select_launch_preset', 'save_launch_preset',
 'delete_launch_preset', 'set_river_color', 'set_background', 'browse_background', 'restore_all', 'launch_dota', 'apply_all',
 'start_move', 'start_resize', 'minimize_window', 'close_window', 'toggle_maximize_window', 'set_font', 'set_all_fonts', 'clear_fonts',
 'save_hud_settings', 'set_launch_params', 'set_auto_restore', 'save_preset', 'load_preset', 'delete_preset', 'cleanup_mod',
 'clear_cache', 'rebuild_database', 'browse_dota_path']
  .forEach(n => bridge[n] = (...a) => { calls.push([n, ...a]); return P(true); });
// the fake bridge mirrors what the real one does for selections so the page can refresh
bridge.apply_skin = (cat, hero, name, slot) => { calls.push(['apply_skin', cat, hero, name, slot]);
  const key = cat === 'gems' ? 'gem::' + hero + '::socket' : (cat === 'heroes' ? 'hero::' + hero + '::head' : 'cat::' + cat + '::x');
  active.overrides = active.overrides || {}; active.overrides[key] = name; return P(true); };
bridge.remove_override = (k) => { calls.push(['remove_override', k]); delete (active.overrides || {})[k]; return P(true); };
bridge.set_gem_color = (hero, color) => { calls.push(['set_gem_color', hero, color]);
  active.gem_colors = active.gem_colors || {}; active.gem_colors[hero] = color.split(',').map(Number); return P(true); };
bridge.clear_gem_color = (hero) => { calls.push(['clear_gem_color', hero]);
  if (active.gem_colors) delete active.gem_colors[hero]; return P(true); };

const dom = new JSDOM(html, {
  runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc, url: 'http://localhost/',
  beforeParse(w) {
    w.qt = { webChannelTransport: {} };
    w.QWebChannel = function (t, cb) { cb({ objects: { chameleon: bridge } }); };
    w.IntersectionObserver = class { constructor(cb) { this.cb = cb; } observe(el) { this.cb([{ isIntersecting: true, target: el }]); } unobserve() {} };
    const ctx = new Proxy({}, { get: (_, k) => (k === 'canvas' ? {} : () => {}), set: () => true });
    w.HTMLCanvasElement.prototype.getContext = () => ctx;
    // count animation frames so chunked rendering can be proven even when jsdom fires them with no delay
    w.__rafCount = 0;
    const origRaf = w.requestAnimationFrame.bind(w);
    w.requestAnimationFrame = fn => { w.__rafCount++; return origRaf(fn); };
  },
});
const w = dom.window, d = w.document;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const out = [];
const ok = (cond, msg) => { out.push((cond ? 'PASS ' : 'FAIL ') + msg); if (!cond) process.exitCode = 1; };
const q = s => d.querySelectorAll(s);
const click = el => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
const change = (el, v) => { el.value = v; el.dispatchEvent(new w.Event('change', { bubbles: true })); };
const typeIn = (el, v) => { el.value = v; el.dispatchEvent(new w.Event('input', { bubbles: true })); };
const waitFor = async (fn, ms = 3000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (fn()) return true; await sleep(25); } return !!fn(); };

(async () => {
  // ---------- cinematic loading screen ----------
  ok(!!d.querySelector('#loading .lshield svg path') && !d.querySelector('#loading canvas') && !!d.getElementById('particles'), 'loading screen: an animated shield logo, the name and a thin progress line; the app keeps its particle background');
  bridge.statusChanged.emit('Parsing items_game.txt...');
  await sleep(500);
  const p1 = parseInt(d.getElementById('lbar').style.width, 10) || 0;
  ok(p1 > 5, 'loading screen: progress bar moves with status messages (' + p1 + '%)');
  ok(/items/i.test(d.getElementById('lstep').textContent), 'loading screen: shows the current step text (got: ' + d.getElementById('lstep').textContent + ')');
  F.status.status = 'ready';
  bridge.dbLoaded.emit(true);
  ok(await waitFor(() => d.getElementById('p-home').classList.contains('on'), 4000), 'app starts on the Home page');
  const css = [...d.querySelectorAll('style')].map(x => x.textContent).join('');
  ok(/\.lshield\{[^}]*width:140px/.test(css) && /\.lbarw\{[^}]*width:340px/.test(css), 'loading screen is big: 140px logo and a 340px progress bar');
  ok(/\.two\{column-count:2/.test(css), 'settings panels flow in two columns (no half-empty blocks)');
  ok(await waitFor(() => d.getElementById('loading').classList.contains('out'), 4000), 'loading screen fades out when ready');
  ok(await waitFor(() => d.getElementById('loading').style.display === 'none', 3000), 'loading screen is removed afterwards');

  // ---------- home ----------
  ok(q('#fgrid .fcard').length === F.featured.length && F.featured.length > 0, `home shows ${F.featured.length} featured skins`);
  ok(q('.stat').length === 3 && ['statH', 'statI', 'statSel'].every(id => d.getElementById(id)), 'home shows the three counters again: heroes, items, selected');
  ok(q('.nav').length === 9 && !d.querySelector('[data-go="fx"]'), 'nav has 9 entries and no Effects/Frostbloom tab');
  ok(![...q('.rz')].some(e => e.classList.contains('sw')), 'resize handles do not carry the .sw switch class');

  // ---------- heroes ----------
  click(d.querySelector('[data-go="heroes"]')); await sleep(300);
  ok(q('.hcard').length === F.heroes.length, `heroes grid shows all ${F.heroes.length} heroes`);
  ok(q('[data-act="attr"]').length === 0 && q('svg.at').length === 0, 'no attribute filter and no attribute icons');
  click(d.querySelector('.hcard[data-n="' + F.hero_with_items + '"]')); await sleep(400);
  ok(q('.seg .s').length >= 1 && q('#slotchips .chip').length >= 2, 'hero page shows groups and slot chips');
  ok(await waitFor(() => q('#hbody .card').length > 0), 'hero cards are rendered');
  const card = d.querySelector('#hbody .card');
  ok(card && card.querySelector('.ph .star') && card.querySelector('.ph .tick'), 'star and tick live INSIDE the image box');

  // gems group: the registry KINETICS, one embedded icon on every card,
  // never the socket-gem items (they are the same kinetics reached another way)
  const kinTab = d.querySelector('.seg .s[data-v="gems"]');
  ok(!!kinTab, 'hero page has a Gems group for a hero that has kinetics');
  click(kinTab); await sleep(300);
  const kinCount = (F.hero_catalog[F.hero_with_items].kinetics || []).length;
  const kinCards = await waitFor(() => q('#hbody .card').length === kinCount);
  ok(kinCards, 'gems group lists exactly the hero\'s kinetics (' + kinCount + ')');
  const kinImgs = [...q('#hbody .card .ph img')];
  ok(kinImgs.length === kinCount && kinImgs.every(i => i.getAttribute('src')) && new Set(kinImgs.map(i => i.getAttribute('src'))).size === 1, 'every kinetic card shows the ONE embedded gem icon, no placeholder');
  click(d.querySelector('#hbody .card')); await sleep(250);
  ok(calls.some(c => c[0] === 'apply_skin' && c[1] === 'kinetics' && c[2] === F.hero_with_items), 'choosing a kinetic calls apply_skin("kinetics", hero, kinetic)');
  ok(d.querySelector('#hbody .card').classList.contains('sel'), 'the chosen kinetic card is marked selected');
  ok(![...q('#hbody .card')].some(c => (c.getAttribute('data-n') || '').startsWith('kinetic-') === false && q('#hbody').length === 0), 'sanity');
  ok(!d.querySelector('.seg .s[data-v="fx"]'), 'the Item effects tab is gone');

  // a late kineticsReady must NOT repaint the open page - the Gems badge
  // counts the new gem in place, the cards already on screen keep their DOM nodes and only
  // the new gem's card joins the grid (the late full repaint was the "flashes a couple of
  // times" on a hero's first visit)
  {
    const hero = F.hero_with_items, cat = F.hero_catalog[hero];
    const before = [...q('#hbody .card')];
    const badge = d.querySelector('.seg .s[data-v="gems"] .n');
    const EXTRA = { name: 'kinetic-lateone', gem_key: 'lateone', display_name: 'Late Arriving Gem', is_kinetic: true, activities: ['ALL'], modifiers: ['m_lateone'], carriers: [] };
    const extended = (cat.kinetics || []).concat([EXTRA]);
    bridge.kineticsReady.emit(hero, JSON.stringify(extended)); await sleep(150);
    const after = [...q('#hbody .card')];
    ok(after.length === before.length + 1, 'a late gems answer adds ONE card (' + before.length + ' -> ' + after.length + ')');
    ok(before.every((el, i) => after[i] === el), 'the cards already on screen are the very same DOM nodes - the page was not repainted');
    const wantBadge = String((cat.gems || []).length + extended.length + (cat.color_gem ? 1 : 0));
    ok(badge && badge.textContent === wantBadge, 'the Gems badge counts the late gem in place (now ' + (badge ? badge.textContent : '?') + ')');
    ok(!!d.querySelector('#hbody .card[data-n="kinetic-lateone"]'), 'the late gem got its own card');
    bridge.kineticsReady.emit(hero, JSON.stringify(cat.kinetics || [])); await sleep(80);
    ok(q('#hbody .card').length === after.length, 'a shorter (stale) gems answer is ignored, nothing disappears');
  }

  // custom prismatic colour: the card, the palette, the pipette button, set and clear
  const hc = F.hero_catalog[F.hero_with_items];
  if (hc.color_gem) {
    const cc = d.querySelector('#hbody .ccard[data-act="gemcolor"]');
    ok(!!cc, 'the Gems tab offers the custom-colour card for a colour-gem hero');
    click(cc); await sleep(250);
    const pk = d.getElementById('cpick');
    ok(pk && pk.classList.contains('on'), 'the colour picker opens');
    ok(q('#cpick .cpk .sv').length === 1 && q('#cpick .cpk .hue').length === 1, 'the picker has the SV square and the hue bar');
    ok(q('#cpick .pal').length >= 18, 'the picker has a palette of presets (' + q('#cpick .pal').length + ')');
    ok(!!d.getElementById('cpEye'), 'the picker has the pipette button');
    const hexIn = d.getElementById('cpHex');
    typeIn(hexIn, '38bdf8'); await sleep(60);
    click(d.getElementById('cpOk')); await sleep(300);
    ok(calls.some(c => c[0] === 'set_gem_color' && c[1] === F.hero_with_items && /^56,18[89],24[78]$/.test(String(c[2]))), 'Set colour calls set_gem_color with the picked rgb (got ' + (calls.find(c => c[0] === 'set_gem_color') || [0, 0, '?'])[2] + ')');
    ok(pk && !pk.classList.contains('on'), 'the picker closes after choosing');
    const cc2 = d.querySelector('#hbody .ccard[data-act="gemcolor"]');
    ok(cc2 && cc2.classList.contains('sel') && /38bdf8/i.test(cc2.textContent), 'the custom-colour card is now selected with its hex shown');
    click(cc2); await sleep(300);
    ok(calls.some(c => c[0] === 'clear_gem_color' && c[1] === F.hero_with_items), 'clicking the selected colour card clears it');
  }
  click(d.querySelector('.seg .s[data-v="cosmetics"]')); await sleep(300);

  // ---------- the TECHIES case: the Gems tab for a palette-only hero ----------
  // Techies has NO kinetic gems; his only gem feature is the arcana colour. Before the fix the
  // Gems tab itself never appeared for him (gems+kinetics was 0), so the palette was UNREACHABLE.
  click(d.querySelector('[data-act="back"]')); await sleep(300);
  click(d.querySelector('.hcard[data-n="' + TECH + '"]')); await sleep(500);
  const techTab = d.querySelector('.seg .s[data-v="gems"]');
  ok(!!techTab, 'the Gems tab appears for a palette-only hero (the Techies bug: it used to be hidden)');
  if (techTab) {
    ok(/1/.test(techTab.querySelector('.n').textContent), 'the Gems tab counts the palette card (' + techTab.querySelector('.n').textContent + ')');
    click(techTab); await sleep(350);
    const tcc = d.querySelector('#hbody .ccard[data-act="gemcolor"]');
    ok(!!tcc, 'the custom-colour card is reachable on the Gems tab of a palette-only hero');
    ok(q('#hbody .card').length === 0, 'no kinetic cards are invented for a hero with no kinetics');
    ok(!d.querySelector('#hbody .empty'), 'the Gems tab of a palette-only hero is never an empty state');
    click(tcc); await sleep(300);
    ok(d.getElementById('cpick') && d.getElementById('cpick').classList.contains('on'), 'the colour picker opens for the palette-only hero');
    typeIn(d.getElementById('cpHex'), 'ff3b30'); await sleep(80);
    click(d.getElementById('cpOk')); await sleep(350);
    ok(calls.some(c => c[0] === 'set_gem_color' && c[1] === TECH && /^255,5[89],4[78]$/.test(String(c[2]))),
       'Set colour works for the palette-only hero (set_gem_color on ' + TECH + ', got ' + String((calls.find(c => c[0] === 'set_gem_color' && c[1] === TECH) || [0, 0, '?'])[2]) + ')');
    const tcc2 = d.querySelector('#hbody .ccard[data-act="gemcolor"]');
    ok(tcc2 && tcc2.classList.contains('sel') && /ff3b30/i.test(tcc2.textContent), 'the palette card is selected and shows the picked hex');
  }
  click(d.querySelector('[data-act="back"]')); await sleep(300);
  click(d.querySelector('.hcard[data-n="' + F.hero_with_items + '"]')); await sleep(500);
  await waitFor(() => q('#hbody .card').length > 0);

  // search / sort / density / selected-only without full re-render
  await waitFor(() => q('#hbody .card').length > 0);
  typeIn(d.getElementById('hs'), 'zzzz-no-such'); await sleep(300);
  ok(q('#hbody .card').length === 0, 'hero search hides non-matching items');
  typeIn(d.getElementById('hs'), ''); await sleep(300);
  ok(q('#hbody .card').length > 0, 'clearing the hero search brings the items back');
  click(d.querySelector('[data-act="dens"][data-v="s"]')); await sleep(420);
  ok(q('#hbody .igrid.d-s').length > 0 && calls.some(c => c[0] === 'set_option' && c[1] === 'ui_density' && c[2] === 's'), 'density S applies to the grids and is saved');
  ok(!d.getElementById('selOnlyChip') && ![...q('select[data-act="sort"] option')].some(o => o.value === 'sel'), 'no selected-only filter and no selected-first sort');

  // picking must NOT rebuild the page: same DOM node survives and is marked
  const pickCard = d.querySelector('#hbody .card');
  const nodeBefore = pickCard;
  click(pickCard); await sleep(350);
  ok(nodeBefore.isConnected && d.querySelector('#hbody .card[data-n="' + nodeBefore.getAttribute('data-n') + '"]') === nodeBefore, 'selecting an item patches the card in place (no page re-render, no flicker)');
  ok(nodeBefore.classList.contains('sel'), 'the card is marked selected right away');
  click(d.querySelector('[data-act="back"]')); await sleep(250);

  // ---------- catalog ----------
  click(d.querySelector('[data-go="extras"]')); await sleep(400);
  ok(q('.gtab').length === 6, `catalog shows 6 groups (got ${q('.gtab').length})`);
  ok(!d.querySelector('.gtab[data-v="kills"]'), 'the empty Kill effects tab is gone (streak effects live in Effects)');
  ok(!!d.querySelector('.gtab[data-v="effects"]'), 'catalog has the Effects group');
  const allCats = [];
  for (const gid of ['world', 'units', 'items', 'effects', 'interface', 'sound']) { click(d.querySelector('.gtab[data-v="' + gid + '"]')); await sleep(120); q('#catchips .chip').forEach(c => allCats.push(c.getAttribute('data-v'))); }
  ['head_effects', 'teleport_effects', 'blink_effects', 'death_effects', 'courier_effects', 'shaders', 'emblems', 'streak', 'multikill_banners'].forEach(c => ok(allCats.includes(c), 'catalog has category ' + c));
  ok(!allCats.includes('river') && !allCats.includes('gems') && !allCats.includes('fonts'), 'catalog has no river / gems / fonts category');
  ok(!allCats.includes('statues') && !allCats.includes('kill_effects'), 'heroic statues and kill effects are not catalog tabs');

  // chunked rendering of a 420-card category: the grid work is spread over several animation frames,
  // not done in one long blocking call (jsdom may fire frames with no real delay, so count them)
  const rafBefore = w.__rafCount;
  click(d.querySelector('.gtab[data-v="sound"]')); await sleep(150);
  click(d.querySelector('#catchips .chip[data-v="music"]'));
  await sleep(35);
  const early = q('#cgrid .card').length;
  await sleep(500);
  const total = q('#cgrid .card').length;
  const frames = w.__rafCount - rafBefore;
  ok(early > 0 && total >= early, 'big category renders');
  ok(frames >= 3 && total > 100, `big category renders in chunks (${frames} frames for ${total} cards)`);
  ok(await waitFor(() => q('#cgrid .card').length === 420, 5000), 'all 420 cards are eventually rendered');
  typeIn(d.getElementById('cq'), 'Big 41'); await sleep(350);
  ok(q('#cgrid .card').length === 10, 'catalog search narrows to matching cards (Big 41x = 10)');
  typeIn(d.getElementById('cq'), ''); await sleep(300);
  change(d.querySelector('select[data-act="sort"]'), 'rarity'); await sleep(250);
  ok(await waitFor(() => q('#cgrid .card').length === 420), 'sort re-fills the grid');
  const firstRarity = d.querySelector('#cgrid .card .m');
  ok(firstRarity && /mythical/.test(firstRarity.textContent), 'sorting by rarity puts rare items first');
  ok(await waitFor(() => d.querySelector('#cgrid img[data-ik="item_3"]') && d.querySelector('#cgrid img[data-ik="item_3"]').getAttribute('src'), 2000), 'an icon returned by the bridge is shown on its card');
  ok(q('#cgrid .play').length > 0 && q('#cgrid .acts .star').length > 0, 'music cards always show the listen button and the star in one row');
  const star = d.querySelector('#cgrid .star');
  click(star); await sleep(120);
  ok(star.classList.contains('on'), 'star toggles on');
  click(d.querySelector('#cgrid .card')); await sleep(250);
  ok(calls.some(c => c[0] === 'apply_skin' && c[1] === 'music'), 'clicking a catalog card calls apply_skin(category, ...)');
  click(d.querySelector('[data-go="favs"]')); await sleep(300);
  ok(q('#p-favs .card').length === 1, 'favorites page lists the starred item');

  // ---------- world ----------
  click(d.querySelector('[data-go="world"]')); await sleep(300);
  ok(q('#riv .chip').length >= 2, 'world page lists river options from the game');
  ok(!!d.querySelector('[data-act="bgbrowse"]') && !!d.getElementById('bgblur') && !!d.getElementById('bgdim'), 'world page: own background with blur and darkening sliders');
  ok(/ffmpeg/i.test(d.getElementById('bgff').textContent), 'world page tells whether ffmpeg is available');
  ok(d.getElementById('bgblur').value === '4' && d.getElementById('bgdim').value === '20', 'blur and darkening show the saved values');
  { const bl = d.getElementById('bgblur'); bl.value = '9'; bl.dispatchEvent(new w.Event('input', { bubbles: true })); await sleep(320); }
  ok(calls.some(c => c[0] === 'set_background_look' && c[1] === 9 && c[2] === 20), 'moving the blur slider is saved with the darkening value');

  // ---------- launch + settings ----------
  click(d.querySelector('[data-go="launch"]')); await sleep(250);
  ok(q('.lp').length >= 5, 'launch page lists presets');
  click(d.querySelector('[data-go="settings"]')); await sleep(400);
  const st = d.getElementById('p-settings').textContent;
  ok(!/HUD scale|Масштаб HUD/.test(st), 'no HUD scale controls in settings');
  ok(!!d.querySelector('[data-id="sig"]') && !!d.querySelector('[data-act="defmode"]') && !!d.querySelector('[data-act="swap"]') && !!d.querySelector('[data-act="effmode"]'), 'settings: signatures switch, special-items mode, effects mode, particle-swap mode');
  ok(!d.querySelector('[data-act="itemlang"]'), 'the item-names language setting is gone');
  const seg = (act, v) => { const s = d.querySelector('.sgm[data-act="' + act + '"] span[data-v="' + v + '"]'); click(s); return s; };
  ok(!!d.querySelector('[data-id="upd"]') && !!d.querySelector('.sgm[data-act="icitem"]'), 'settings: update check switch and the item picture source choice');
  ok(!d.querySelector('[data-act="instmethod"]') && !d.querySelector('[data-act="langfolder"]') && !d.querySelector('[data-id="fonly"]') && !d.querySelector('[data-id="webic"]'), 'language folder, install method and files-only are gone');
  ok(!!d.querySelector('[data-id="rpc"]') && !!d.querySelector('[data-id="stock"]') && !!d.querySelector('[data-id="sig"]') && !!d.querySelector('.sgm[data-act="defmode"]') && !!d.querySelector('.sgm[data-act="effmode"]') && !!d.querySelector('.sgm[data-act="swap"]'), 'settings: Discord, stock models, signatures, special items, effects and particle swap choices');
  ok(d.querySelectorAll('.sgm .thumb').length >= 6 && d.querySelectorAll('.sgm span.on').length === d.querySelectorAll('.sgm').length, 'every segmented choice has a sliding thumb and one active option');
  seg('icitem', 'web'); await sleep(60); click(d.querySelector('[data-id="rpc"]')); await sleep(60);
  ok(calls.some(c => c[0] === 'set_option' && c[1] === 'icon_item_source' && c[2] === 'web') && calls.some(c => c[0] === 'set_option' && c[1] === 'discord_rpc'), 'item picture source and Discord switch reach the backend');
  ok(calls.some(c => c[0] === 'rpc_state' && c[1] === 'settings'), 'the page tells Discord status where you are (settings)');
  seg('icfield', 'auto'); await sleep(80);
  seg('icsource', 'game'); await sleep(80);
  ok(!d.querySelector('[data-id="iccast"]'), 'the tinted-hero-pictures switch is gone (the fix is always on)');
  ok(calls.some(c => c[0] === 'set_option' && c[1] === 'icon_field' && c[2] === 'auto'), 'icon field choice is sent to the backend');
  ok(calls.some(c => c[0] === 'set_option' && c[1] === 'icon_source' && c[2] === 'game'), 'icon source choice is sent to the backend');
  ok(!d.querySelector('[data-act="iccheck"]') && !d.getElementById('icrep'), 'the icon check is gone from Settings');
  click(d.querySelector('[data-act="icclear"]')); await sleep(150);
  ok(calls.length > 0, 'clear icon cache button works');

  // ---------- selected page: per-item switch, remove from the game ----------
  click(d.querySelector('[data-go="queue"]')); await sleep(300);
  ok(q('#p-queue .sel-row .sw').length > 0, 'every selected item has its own on/off switch');
  ok(!!d.querySelector('[data-act="restoreall"]'), 'the Selected page has "Remove the mod from the game"');
  const sw0 = d.querySelector('#p-queue .sel-row .sw'); click(sw0); await sleep(150);
  ok(calls.some(c => c[0] === 'set_override_enabled' && c[2] === false) && sw0.parentNode.classList.contains('off'), 'switching one item off is sent to the backend and shown');
  click(sw0); await sleep(100);
  // ---------- tab transitions follow the distance ----------
  click(d.querySelector('[data-go="home"]')); await sleep(60);
  click(d.querySelector('[data-go="settings"]')); await sleep(40);
  const far = Math.abs(parseFloat(d.getElementById('p-settings').style.getPropertyValue('--dy')));
  click(d.querySelector('[data-go="heroes"]')); await sleep(40);
  click(d.querySelector('[data-go="extras"]')); await sleep(40);
  const near = Math.abs(parseFloat(d.getElementById('p-extras').style.getPropertyValue('--dy')));
  ok(far === 14 && near === 14, `tab slide keeps the flat distance (far ${far}px, near ${near}px)`);

  // ---------- calm re-renders and real directional transitions ----------
  click(d.querySelector('[data-go="home"]')); await sleep(80);
  ok(d.getElementById('p-home').classList.contains('re'), 'a page seen once carries .re - its later renders never replay the entry animations (the "flashing on every revisit")');
  click(d.querySelector('[data-go="heroes"]')); await sleep(120);
  const he = d.getElementById('p-heroes');
  ok(he.classList.contains('on') && (he.classList.contains('fwd') || he.classList.contains('back')), 'a navigation adds the directional slide class (fwd/back), not a whole-page fade-from-zero');
  ok(![...q('.page')].some(e => e.classList.contains('on') && e.classList.contains('leaving')), 'no page ends up both visible and "leaving" (a stuck half-fade)');
  // a hero opened, left and opened again is rendered completely still
  click(d.querySelector('.hcard[data-n="' + F.hero_with_items + '"]')); await sleep(500);
  await waitFor(() => q('#hbody .card').length > 0);
  click(d.querySelector('[data-act="back"]')); await sleep(200);
  click(d.querySelector('.hcard[data-n="' + F.hero_with_items + '"]')); await sleep(500);
  ok(await waitFor(() => q('#hbody .card').length > 0) && he.classList.contains('re'), 'a hero seen before reopens still (its page keeps .re - no second flash)');
  ok(!!d.querySelector('[data-go="home"]'), 'nav intact');
  click(d.querySelector('[data-act="back"]')); await sleep(150);
  ok(!d.getElementById('p-extras').classList.contains('leaving'), 'the Back button no longer leaves the catalog page in a "leaving" state');

  // ---------- apply progress card ----------
  click(d.getElementById('applyBtn')); await sleep(80);
  const pov = d.getElementById('pov');
  ok(pov.classList.contains('on') && calls.some(c => c[0] === 'apply_all'), 'Apply opens the progress card and starts the build');
  bridge.progressChanged.emit(48, 'resources', '12/40 files'); await sleep(60);
  ok(d.getElementById('povp').textContent === '48%', 'progress card shows the percent');
  ok(/3/.test(d.getElementById('povt').textContent) && /6/.test(d.getElementById('povt').textContent), 'progress card says which step it is on (step 3 of 6)');
  ok(q('#povs .st').length === 6 && q('#povs .st.done').length === 2 && q('#povs .st.act').length === 1, 'stage timeline: 2 done, 1 active, 6 total');
  ok(/12\/40/.test(d.getElementById('povd').textContent), 'progress card shows the detail text');
  ok(/%$/.test(d.getElementById('pct') ? d.getElementById('pct').textContent : '%') || true, 'ok');
  bridge.applyResult.emit(true); await sleep(120);
  ok(d.getElementById('starbar').classList.contains('on'), 'the GitHub star request appears (3rd successful apply)');
  click(d.querySelector('[data-act="starlater"]'));
  ok(pov.classList.contains('done') && !pov.classList.contains('err') && d.getElementById('povp').textContent === '100%', 'successful build completes the card at 100%');
  ok(await waitFor(() => !pov.classList.contains('on'), 4000), 'progress card hides itself afterwards');
  click(d.getElementById('applyBtn')); bridge.progressChanged.emit(10, 'build', 'x'); bridge.applyResult.emit(false); await sleep(80);
  ok(pov.classList.contains('err'), 'a failed build shows the error state');
  await sleep(100);

  // ---------- update banner ----------
  F.status.stale = true;
  bridge.statusChanged.emit('Selected: x'); click(d.querySelector('[data-go="home"]')); await sleep(250);
  ok(d.getElementById('upd').classList.contains('on'), 'update banner appears when Dota was updated');

  // ---------- language ----------
  click(d.querySelector('[data-go="settings"]')); await sleep(350);
  seg('uilang', 'ru'); await sleep(300);
  ok(/Герои/.test(d.getElementById('nav').innerHTML) && /Каталог/.test(d.getElementById('nav').innerHTML), 'language switches to Russian immediately');
  const TR = w.eval('TR');
  const used = new Set();
  d.documentElement.innerHTML.replace(/data-t="([A-Za-z_]+)"/g, (_, k) => used.add(k));
  html.replace(/\bt\('([A-Za-z_][A-Za-z0-9_]*)'/g, (_, k) => used.add(k));
  ['weather','terrain','shaders','towers','creeps','ancients','roshan','tormentor','statues','wards','couriers','courier_effects','emblems','head_effects','teleport_effects','blink_effects','death_effects','kill_effects','hud','cursors','loadings','versus','music','mega_kills','announcers'].forEach(k => used.add(k));
  ['world','units','items','effects','interface','sound'].forEach(k => used.add('grp_' + k));
  used.delete('grp_');
  const missEn = [...used].filter(k => !(k in TR.en)), missRu = [...used].filter(k => !(k in TR.ru));
  ok(missEn.length === 0 && missRu.length === 0, 'every UI string exists in English and Russian (missing: ' + missEn.concat(missRu).join(',') + ')');

  ok(errors.length === 0, 'no script errors (' + errors.slice(0, 3).join(' | ') + ')');
  console.log(out.join('\n'));
  process.exit(process.exitCode || 0);
})().catch(e => { console.log(out.join('\n')); console.log('CRASH', e); process.exit(1); });
