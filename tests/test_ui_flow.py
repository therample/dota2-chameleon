"""Opt-in interaction test for the actual WebChannel and locally installed Dota assets."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
import unittest


@unittest.skipUnless(os.environ.get("CHAMELEON_TEST_UI") == "1" and os.environ.get("CHAMELEON_TEST_DOTA"),
                     "set CHAMELEON_TEST_UI=1 and CHAMELEON_TEST_DOTA for the Qt interaction test")
class InteractionTests(unittest.TestCase):
    def test_controls_and_restart(self):
        # A new process isolates both common.py's import-time paths and Chromium's
        # process-wide motion setting. The second launch reads the first launch's profile.
        with tempfile.TemporaryDirectory() as profile:
            for mode in ("normal", "reduced"):
                result = subprocess.run(
                    [sys.executable, "-X", "faulthandler", str(Path(__file__).resolve()), "--probe", mode],
                    cwd=Path(__file__).resolve().parents[1],
                    env=dict(os.environ, CHAMELEON_HOME=profile, PYTHONUTF8="1"),
                    capture_output=True, encoding="utf-8", timeout=100)
                self.assertEqual(result.returncode, 0, mode + "\n" + (result.stdout + result.stderr)[-2000:])


def run_probe(reduced):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if reduced:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--force-prefers-reduced-motion"
    from chameleon import chromium
    chromium.configure()
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
    from chameleon.qt import QApplication, QWebChannel, QWebEngineView, Qt, QUrl, QPoint
    from chameleon.bridge import ChameleonBridge
    from chameleon.applier import SkinApplier
    from chameleon.icons import IconManager
    from chameleon.database import SkinDatabase
    from chameleon.common import CONFIG_FILE, PRESETS_DIR, clean_config

    errors = []

    class TestPage(QWebEnginePage):
        def javaScriptConsoleMessage(self, level, message, line, source):
            if level == self.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                errors.append(f"{line} {message[:200]}")

    class LocalOnly(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):
            if info.requestUrl().scheme() in ("http", "https"):
                info.block(True)
                errors.append("Unexpected external request to " + info.requestUrl().host())

    class SettingsStore:
        def save_config(self):
            CONFIG_FILE.write_text(json.dumps(clean_config(bridge.config)), encoding="utf-8")

    app = QApplication(["chameleon-interactions"])
    db = SkinDatabase(Path(os.environ["CHAMELEON_TEST_DOTA"]))
    if not db.initialize():
        raise RuntimeError("Cannot read the specified VPKs")
    bridge = ChameleonBridge()
    bridge.set_window(SettingsStore())
    bridge.config.update(language="ru", check_updates=False, discord_rpc=False, auto_reapply=False,
                         auto_restore_on_exit=False, icon_source="game", icon_item_source="game")
    if reduced:
        bridge.config.update(clean_config(json.loads(CONFIG_FILE.read_text(encoding="utf-8"))))
    bridge.rpc.configure(False, "ru")
    bridge.database = db
    bridge.applier = SkinApplier(CONFIG_FILE.parent / "fake-game", db, bridge.config)
    # On a cold start the folder detector can fail before the page connects.
    bridge._db_failed = not reduced
    bridge._db_ready = reduced
    view = QWebEngineView()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.resize(1200, 800)
    profile = QWebEngineProfile(view)  # temporary, with its own localStorage
    interceptor = LocalOnly(profile)
    profile.setUrlRequestInterceptor(interceptor)
    page = TestPage(profile, view)
    page.setAudioMuted(True)
    view.setPage(page)
    channel = QWebChannel(view)
    channel.registerObject("chameleon", bridge)
    page.setWebChannel(channel)
    IconManager.configure("game", True, "game")
    bridge._connect_icons()
    IconManager.set_vpk_readers(db.vpk_readers)

    def pump(ms):
        # Enter the real event loop, releasing the GIL for the Python icon
        # worker. Repeated QTest.qWait calls can starve its first imports.
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def js(expression):
        deadline = monotonic() + 5
        reply = []
        page.runJavaScript("JSON.stringify(" + expression + ")", reply.append)
        while not reply and monotonic() < deadline:
            pump(8)
        if errors or not reply:
            raise AssertionError((expression, errors))
        return json.loads(reply[0]) if reply[0] else None

    def wait(expression):
        deadline = monotonic() + 6
        while monotonic() < deadline:
            if js("Boolean(" + expression + ")"):
                return
            pump(20)
        state = js("[S.page, S.cat, document.querySelector('.page.on')?.innerText.slice(0, 350)]")
        raise AssertionError(f"Timed out on {expression} in {state}")

    def point(selector):
        # Derive coordinates from layout, but always deliver real Qt mouse input.
        target = f"document.querySelector({json.dumps(selector)})"
        wait(target + "?.offsetWidth")
        coords = js(f"""(() => {{
            const el = {target};
            el.scrollIntoView({{block:'nearest',behavior:'instant'}});
            const r = el.getBoundingClientRect();
            return [Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)];
        }})()""")
        return QPoint(*coords)

    def click(selector):
        pos = point(selector)
        QTest.mouseMove(view.focusProxy(), pos)
        QTest.mouseClick(view.focusProxy(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
        QTest.qWait(15)

    def check_button_feedback():
        # A shorthand background on :hover used to drop the white gradient
        # before the base colour had faded in. Check intermediate frames too.
        pos = point(".home-copy button")
        js("""(() => {
            const el=document.querySelector('.home-copy button');
            window.keyFrames=[];
            function sample(){
                const s=getComputedStyle(el);
                keyFrames.push([el.matches(':active'),s.backgroundColor,s.backgroundImage]);
                if(window.watchKey)requestAnimationFrame(sample);
            }
            window.watchKey=true;
            sample();
        })()""")
        QTest.mouseMove(view.focusProxy(), pos)
        QTest.mousePress(view.focusProxy(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
        try:
            wait("keyFrames.some(([active])=>active)")
            QTest.qWait(240)
        finally:
            away = QPoint(84, 48)
            QTest.mouseMove(view.focusProxy(), away)
            QTest.mouseRelease(view.focusProxy(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, away)
        QTest.qWait(250)
        js("window.watchKey=false")
        frames = js("keyFrames")
        for _, color, image in frames:
            if image != frames[0][2] or not color.startswith("rgb(") or int(color[4:].split(",")[0]) < 200:
                raise AssertionError(f"Primary button lost its light surface: {color} {image}")
        wait("S.page==='home'")

    def write(selector, text):
        click(selector)
        wait(f"document.activeElement.matches({json.dumps(selector)})")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        if text:
            QTest.keyClicks(view.focusProxy(), text)
        else:
            QTest.keyClick(view.focusProxy(), Qt.Key.Key_Backspace)

    def visit(name):
        click(f'.nav[data-go="{name}"]')
        wait(f"document.querySelector('#p-{name}.on')?.childElementCount && !document.querySelector('.leaving')")
        wait("document.querySelectorAll('.page.on').length === 1")
        wait("document.querySelector('.page.on').scrollWidth <= document.querySelector('.page.on').clientWidth")

    def enter_tp():
        visit("extras")
        click('[data-act="grp"][data-v="effects"]')
        wait("!document.querySelector('#catchips [data-v=team_teleports]')")
        click('#catchips [data-v="teleport_effects"]')
        wait("document.querySelectorAll('#tpSwitch:not([hidden]) [role=tab]').length === 2")

    def check_tp(category):
        count = len(db.categories[category])
        wait(f"document.querySelector('#tpSwitch [aria-selected=true]')?.dataset.v === '{category}'")
        wait(f"document.querySelectorAll('#cgrid [data-act=pick]').length === {count}")

    try:
        view.setHtml(chromium.interface_html(), QUrl("qrc:///"))
        view.show()
        if not reduced:
            wait("document.querySelector('#loadRetry')?.offsetWidth && $('lstep').textContent===TR.ru.ld_fail")
            bridge._db_failed = False
            bridge._db_ready = True
            bridge.dbLoaded.emit(True)
        wait("document.querySelector('.page.on #homeTitle') && !document.querySelector('#loading').offsetWidth")
        wait("document.querySelectorAll('.home-art[aria-hidden=true] img.loaded').length===3")
        wait("document.querySelectorAll('.hero-banner button').length===1 && !document.querySelector('.hero-banner [data-act]')")
        wait("$('homeTitle').textContent === t('homeTitle')+' '+t('homeLine')")
        if reduced:
            wait("matchMedia('(prefers-reduced-motion: reduce)').matches")
            wait("S.cfg.teleport_tab === 'team_teleports' && S.cfg.language==='en' && S.cfg.ui_density==='l'")
            enter_tp()
            check_tp("team_teleports")
            wait("document.getAnimations().filter(a => a.playState==='running').length === 0")
            return

        check_button_feedback()
        click('.hero-banner button')
        wait("S.page==='extras' && $('cgrid') && !document.querySelector('.leaving')")
        visit("home")
        wait("S.featured.length===12 && new Set(S.featured.map(x=>x.hero)).size===12")
        js("window.firstShowcase=S.featured")
        click("#shuffle")
        wait("S.featured!==window.firstShowcase && $('fgrid').children.length===12")
        click('#fgrid .fcard')
        wait("S.page==='heroes' && S.cur===S.featured[0].hero && $('hs')?.value && !document.querySelector('.leaving')")
        visit("home")
        js("window.shelfTop=$('fgrid').offsetTop")
        click('.shelf-tab[data-v=recent]')
        wait("$('shuffle').hidden && $('fgrid').offsetTop===window.shelfTop && $('fgrid').children.length===1")
        click('.shelf-tab[data-v=featured]')
        wait("!$('shuffle').hidden && $('fgrid').offsetTop===window.shelfTop && $('fgrid').children.length===12")
        visit("heroes")
        click('[data-act="attr"][data-v="str"]')
        wait("document.querySelectorAll('#hgrid .hcard').length === S.heroes.filter(h=>h.attribute==='str').length")
        write("#hq", "axe")
        wait("document.querySelector('#hgrid .hcard[data-n=npc_dota_hero_axe]')")
        write("#hq", "qqqxyz")
        wait("document.querySelector('#hgrid .est')")
        write("#hq", "")
        click('[data-act="attr"][data-v=""]')
        wait("document.querySelectorAll('#hgrid .hcard').length === S.heroes.length")

        enter_tp()
        check_tp("teleport_effects")
        click('#cgrid [data-act="pick"]')
        wait("catCount('teleport_effects') === 1")
        click('#tpSwitch [data-v="team_teleports"]')
        check_tp("team_teleports")
        write("#cq", "radiant")
        wait("document.querySelectorAll('#cgrid .choice-name').length === 1")
        click("#tpSwitch [aria-selected=true]")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_Left)
        wait("S.cat==='teleport_effects' && $('cq').value==='radiant'")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_Right)
        wait("S.cat==='team_teleports' && $('cq').value==='radiant' && document.querySelectorAll('#cgrid .choice-name').length===1")
        write("#cq", "")
        check_tp("team_teleports")
        click("#cgrid .choice-name")
        wait("catCount('teleport_effects')===0 && catCount('team_teleports')===1 && totalSelected()===1")
        click("#cgrid .team-choice .star")
        wait("document.querySelector('#cgrid .team-choice .star.on')")
        visit("favs")
        wait("document.querySelector('#favgrid .team-choice.sel')")
        visit("presets")
        write("#pn", "Test Loadout")
        click('[data-act="psave"]')
        wait("document.querySelector('[data-act=pload]')")
        wait("document.querySelectorAll('.preset-row .preset-items li').length===1")
        stale = "hero::npc_dota_hero_arc_warden::ambient_effects"
        bridge.applier.active_overrides[stale] = next(it.name for it in db.items.values() if it.item_id == 19007)
        bridge.applier.disabled.add(stale)
        js("refresh()")
        wait("totalSelected()===2")
        visit("queue")
        wait("document.querySelector('.sel-row.unavailable .rm') && !document.querySelector('.unavailable .sw')")
        click('.sel-row.unavailable .rm')
        wait("totalSelected()===1 && !document.querySelector('.sel-row.unavailable')")
        click('.sel-row [role=switch]')
        wait("document.querySelector('.sel-row.off [aria-checked=false]')")
        click('.sel-row [role=switch]')
        wait("document.querySelector('.sel-row [aria-checked=true]')")
        click('[data-act="rm"]')
        wait("totalSelected()===0")
        visit("presets")
        click('[data-act="pload"]')
        wait("catCount('team_teleports')===1 && totalSelected()===1")
        click('[data-act="pdel"]')
        click("#confirmCancel")
        wait("!document.querySelector('dialog[open]') && document.querySelector('[data-act=pdel]:enabled')")
        click('[data-act="pdel"]')
        click("#confirmAccept")
        wait("!document.querySelector('[data-act=pdel]')")

        # A long name, a more-than-five-item loadout and a damaged file can
        # coexist. The latter must not disable loading the intact preset.
        picks = {f"cat::{cat}::base": next(iter(db.categories[cat]))
                 for cat in ("weather", "couriers", "wards", "terrain", "creeps", "announcers")}
        if not bridge.preset_manager.save_preset("Очень длинное название " * 3, picks):
            raise RuntimeError("Unable to create the isolated preview fixture")
        (PRESETS_DIR / "broken.json").write_text("{", encoding="utf-8")
        visit("queue")
        view.resize(1000, 640)
        wait("innerWidth===1000 && innerHeight===640")
        visit("presets")
        wait("document.querySelectorAll('.preset-row .preset-items li').length===5")
        wait("document.querySelector('[data-act=pload][data-n=broken]:disabled')")
        wait("document.querySelectorAll('[data-act=pload]:enabled').length===1")
        wait("[...document.querySelectorAll('.preset-row')].every(r=>r.scrollWidth<=r.clientWidth)")

        visit("extras")
        click('[data-act="grp"][data-v="sound"]')
        for category in ("announcers", "mega_kills"):
            click(f'#catchips [data-v="{category}"]')
            write("#cq", "rick")
            wait("document.querySelectorAll('#cgrid .play').length===1")
            click("#cgrid .play")
            wait("S._aud?.currentTime>0 && $('voiceProgress')?.textContent.includes('1 ')")
            if category == "mega_kills":
                js("S._aud.currentTime=S._aud.duration")
                wait("!S._aud && $('nextLine')?.offsetWidth")
            click("#nextLine")
            wait("S._aud?.currentTime>0 && $('voiceProgress')?.textContent.includes('2 ')")
            click('#catchips [data-v="music"]')
            wait("!S._aud && !$('voiceStrip') && document.querySelector('#cgrid [data-ctx=\"cat:music\"] .play')")
            click("#cgrid .play")
            wait("S._aud?.currentTime>0 && !$('nextLine')")
            QTest.qWait(260)
            wait("parseInt(getComputedStyle(document.querySelector('#cgrid .play.on')).color.slice(4))>180")
            if category == "announcers":
                QTest.keyClick(view.focusProxy(), Qt.Key.Key_Tab)
                wait("document.activeElement.matches('#cgrid .star:focus-visible')")
                QTest.qWait(240)
                wait("parseInt(getComputedStyle(document.activeElement).color.slice(4))>180")
                # Even a stale request for the next voice line cannot restart music.
                js("""(() => {
                    const play=document.querySelector('#cgrid .play.on');
                    window.musicPreview=S._aud;
                    preview(play,play.dataset.n,true);
                })()""")
                wait("S._aud===window.musicPreview && !$('nextLine')")
            click("#cgrid .play")
            wait("!S._aud && !$('voiceStrip') && !document.querySelector('.play.on')")
            click("#cgrid .play")
            wait("S._aud?.currentTime>0 && !$('nextLine')")
            js("S._aud.currentTime=S._aud.duration")
            wait("!S._aud && !$('nextLine')")
        wait("totalSelected()===1")

        visit("settings")
        wait("!S._aud")
        wait("$('qBadge').textContent==='1' && document.querySelector('[data-act=packmode] .on').textContent==='Малый'")
        wait("[...document.querySelectorAll('.settings-page .frow')].every(row=>row.scrollWidth<=row.clientWidth+1)")
        click('[data-id="software"]')
        wait("document.querySelector('[data-id=software].on[aria-checked=true]')")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_Space)
        wait("document.querySelector('[data-id=software]:not(.on)[aria-checked=false]')")
        click('[data-act="uilang"] [data-v="en"]')
        wait("document.documentElement.lang === 'en'")
        wait("$('qBadge').textContent==='1' && document.querySelector('.nav[data-go=home]').getAttribute('aria-label')===t('home')")
        wait("document.querySelectorAll('#toasts [data-toast-key=settings]').length<=1 && !$('toasts').textContent.includes('Настройки сохранены')")
        visit("world")
        visit("launch")
        visit("extras")
        click('[data-act="grp"][data-v="items"]')
        wait("document.querySelector('#cgrid .card')")
        # Use the keyboard to change the real select without opening a native popup.
        click("#cq")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_Tab)
        wait("document.activeElement.matches('select[data-act=sort]')")
        QTest.keyClick(view.focusProxy(), Qt.Key.Key_End)
        wait("S.sort==='rarity'")
        click('[data-act="dens"][data-v="l"]')
        wait("document.querySelector('#cgrid.d-l')")
        # Large catalogs must preserve the full scroll range and style buttons, while
        # only keeping a window of rows mounted across density and viewport changes.
        js("""(()=>{S.grp=S.cats.find(g=>g.cats.some(c=>c.id==='loadings')).id;
            S.cat='loadings';S.eq='';go('extras');return true})()""")
        wait("S.catItems.length>1000&&$('cgrid')?.classList.contains('screens')&&!document.querySelector('.leaving')")
        for width, height, density in ((1000, 640, 's'), (1400, 900, 'm'), (1200, 800, 'l')):
            view.resize(width, height)
            js(f"setDens('{density}')")
            wait(f"$('cgrid').classList.contains('d-{density}')&&$('cgrid').children.length>0")
            pump(200)
            js("$('p-extras').scrollTop=$('p-extras').scrollHeight")
            wait("""$('cgrid').lastElementChild?.dataset.n===prepare(S.catItems,'').at(-1).name
                 && $('cgrid').children.length<200 && $('p-extras').scrollWidth<=$('p-extras').clientWidth""")
            wait("""[...$('cgrid').querySelectorAll('img')].some(img=>img.naturalWidth>0)
                 && iconBytes<=iconBudget""")
            js("$('p-extras').scrollTop=0")
            wait("$('cgrid').firstElementChild?.dataset.n===prepare(S.catItems,'')[0].name")
        js("""(()=>{const list=prepare(S.catItems,''),i=list.findIndex(x=>x.styles?.length>1);
            if(i<0)return false;const grid=$('cgrid'),s=getComputedStyle(grid);
            const row=Math.floor(i/s.gridTemplateColumns.split(' ').length);
            $('p-extras').scrollTop=grid.offsetTop+s.gridTemplateRows.split(' ').slice(0,row)
                .reduce((n,r)=>n+parseFloat(r)+parseFloat(s.rowGap),0);return true})()""")
        if js("S.catItems.some(x=>x.styles?.length>1)"):
            wait("""[...$('cgrid').querySelectorAll('.card .styles')].some(el=>
                    el.getBoundingClientRect().bottom<=el.closest('.card').getBoundingClientRect().bottom+1)""")
        visit("settings")
        wait("$('cacheSize')?.textContent.endsWith('B')")
        wait("screenGrid===null && !document.querySelector('.screens')")
        wait("!S.catItems.length && !S.screenOrder && !Object.keys(S.reg||{}).length")
        assert js("""(()=>{
          onProgress(10,'resources','start');
          const first=$('povs').firstChild;
          for(let n=11;n<90;n++)onProgress(n,'resources',String(n));
          const stable=first===$('povs').firstChild&&povPending?.[0]===89;
          onProgress(95,'register','publish');
          povFinish(true,1);
          return stable&&!povFrame&&!povPending&&$('povp').textContent==='100%'&&
                 $('povt').textContent===t('buildPartial')&&$('pov').classList.contains('err')
        })()""")
        for name in ("settings", "heroes", "extras", "queue", "home", "presets", "world", "favs") * 3:
            click(f'.nav[data-go="{name}"]')
            wait("document.querySelectorAll('.page.on').length===1 && document.querySelectorAll('.leaving').length<=1")
        visit("home")
    finally:
        bridge.stop_workers()
        IconManager.stop_worker()
        view.close()
        page.deleteLater()
        view.deleteLater()
        app.processEvents()
        QTest.qWait(50)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--probe"]:
        run_probe(sys.argv[2] == "reduced")
    else:
        unittest.main()
