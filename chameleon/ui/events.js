/* ================= events (one delegated handler) ================= */
document.addEventListener('click',e=>{
  const nav=e.target.closest('[data-go]');
  if(nav){
    const target=nav.dataset.go;
    if(target==='home' && S.page==='home' && $('p-home').classList.contains('on')){
      $('p-home').scrollTo({top:0,behavior:reduceMotion.matches?'instant':'smooth'});
      return;
    }
    S.cur=null;S.catalog=null;go(target);return;
  }
  const w=e.target.closest('[data-win]');if(w){const v=w.getAttribute('data-win');v==='min'?cham.minimize_window():v==='max'?cham.toggle_maximize_window():cham.close_window();return}
  const tt=e.target.closest('[data-act]');if(!tt)return;
  const a=tt.getAttribute('data-act'),v=tt.getAttribute('data-v'),n=tt.getAttribute('data-n');
  if(tt.classList.contains('sgm')){
    const next=e.target.closest('button');
    if(!next||next.classList.contains('on'))return;
    tt.classList.add('changing');
    for(const option of tt.querySelectorAll('button')){
      option.classList.toggle('on',option===next);
      option.setAttribute('aria-pressed',String(option===next));
    }
    placeThumbs(tt.parentNode);
    onChoice(a,next.dataset.v);
    return;
  }
  if(a==='style'){e.stopPropagation();pickStyle(n,parseInt(tt.getAttribute('data-s'),10),tt.getAttribute('data-ctx'));return}
  switch(a){
    case 'pick':pick(n,tt.getAttribute('data-ctx'));break;
    case 'gemcolor':{
      const gc=(S.active.gem_colors||{})[S.cur];
      if(gc){cham.clear_gem_color(S.cur).then(()=>{toast(t('colorOff'));afterChange()})}
      else openGemPicker(S.cur);
    }break;
    case 'hero':openHero(n);break;
    case 'attr':{
      if(v===S.attr)break;
      S.attr=v;
      tt.parentNode.querySelectorAll('button').forEach(btn=>{
        btn.classList.toggle('on',btn===tt);btn.setAttribute('aria-pressed',String(btn===tt));
      });
      positionAttrTrack();
      Motion.play(tt.querySelector('img'),[{transform:'scale(.88)'},{transform:'scale(1.18)',offset:.52},{transform:'scale(1.06)'}],'panel');
      drawHeroGrid();
    }break;
    case 'heroView':{if(S.heroView===v)break;S.heroView=v;try{localStorage.setItem('chameleon.heroView',v)}catch(e){}renderHeroes();positionAttrTrack()}break;
    case 'shelf':chooseShelf(v);break;
    case 'shuffle':drawFeatured(true);break;
    case 'featured':{const item=S.reg[n];if(item)openHero(item.hero,item)}break;
    case 'back':S.cur=null;S.catalog=null;go('heroes');break;
    case 'group':{
      if(S.group===v)break;
      S.group=v;S.slot='all';S.hs='';
      renderHero({still:true});
      $('p-heroes').scrollTop=0;
    }break;
    case 'slot':{
      if(S.slot===v)break;
      S.slot=v;
      tt.parentNode.querySelectorAll('.chip').forEach(x=>x.classList.toggle('on',x===tt));
      drawHeroBody();
    }break;
    case 'grp':{
      if(S.grp===v)break;
      S.grp=v;S.eq='';
      const cur=S.cats.filter(g=>g.id===v)[0];
      tt.parentNode.querySelectorAll('.gtab').forEach(x=>{
        x.classList.toggle('on',x===tt);x.setAttribute('aria-pressed',String(x===tt));
      });
      selectCategory(cur?.cats[0]?.id||'');
    }break;
    case 'cat':{
      if(S.cat===v||isTP(S.cat)&&isTP(v))break;
      const pref=S.cfg.teleport_tab;
      selectCategory(isTP(v)?(tpAvailable().find(c=>c.id===pref)||tpAvailable()[0]).id:v);
    }break;
    case 'tp':pickTeleport(v);break;
    case 'dens':{
      setDens(v);
    }break;

    case 'sort':break;
    case 'preview':preview(tt,n);break;
    case 'nextLine':nextVoiceLine();break;
    case 'newv':cham.open_url(tt.getAttribute('data-url')||'');break;
    case 'tgnews':cham.open_url('https://t.me/chameleontool');break;
    case 'staropen':cham.open_url('https://github.com/therample/dota2-chameleon');cham.star_hide();$('starbar').classList.remove('on');break;
    case 'starlater':$('starbar').classList.remove('on');break;
    case 'starnever':cham.star_hide();$('starbar').classList.remove('on');break;
    case 'fav':e.stopPropagation();cham.toggle_favorite(n).then(on=>{S.favs[n]=on?1:0;document.querySelectorAll('.star[data-n="'+CSS.escape(n)+'"]').forEach(x=>x.classList.toggle('on',!!on));if(S.page==='favs')setTimeout(renderFavs,60)});break;
    case 'lpsel':cham.select_launch_preset(n).then(renderLaunch);break;
    case 'lpdel':e.stopPropagation();cham.delete_launch_preset(n).then(renderLaunch);break;
    case 'lpflag':{
      const inp=$('lpp'),parts=inp.value.split(/\s+/).filter(Boolean);
      const conflicts={'-dx11':['-vulkan'],'-vulkan':['-dx11'],'-windowed':['-fullscreen'],'-fullscreen':['-windowed','-noborder'],'-noborder':['-fullscreen']};
      const next=parts.includes(v)?parts.filter(x=>x!==v):[...parts.filter(x=>!conflicts[v]?.includes(x)),v];
      inp.value=next.join(' ');
      inp.dispatchEvent(new Event('input',{bubbles:true}));
    }break;
    case 'lpsave':{const nn=$('lpn').value.trim();if(nn){cham.save_launch_preset(nn,$('lpp').value).then(renderLaunch)}}break;
    case 'river':cham.set_river_color(v).then(()=>refresh(()=>{
      document.querySelectorAll('#riv .chip').forEach(c=>c.classList.toggle('on',c.dataset.v===(S.active.river_color||'default')));
    }));break;
    case 'bgbrowse':cham.browse_background().then(()=>refresh(renderWorld));break;
    case 'bgreset':clearTimeout(S._bgt);cham.set_background('');setTimeout(()=>refresh(renderWorld),150);break;
    case 'itemsw':{const on=!tt.classList.contains('on');tt.classList.toggle('on',on);tt.setAttribute('aria-checked',String(on));tt.parentNode.classList.toggle('off',!on);cham.set_override_enabled(tt.getAttribute('data-k'),on);setTimeout(()=>refresh(),80)}break;
    case 'restoreall':cham.restore_all().then(()=>refresh(()=>{renderQueue();modPill()}));break;
    case 'rmcolor':cham.clear_gem_color(n).then(afterChange);break;
    case 'rm':cham.remove_override(tt.getAttribute('data-k'),afterChange);break;
    case 'clearall':askBefore('clearPicks',t('clearPicksHint'),'continueAction').then(ok=>{if(ok)cham.clear_all_overrides(afterChange)});break;
    case 'psave':break; // submitted by the form, including Enter
    case 'pload':case 'pdel':runPreset(tt,a,n);break;
    case 'restore':cham.restore_all().then(()=>refresh(()=>{go(S.page,{still:true});modPill()}));break;
    case 'launch':cham.launch_dota();break;
    case 'apply':rpcPage('apply',String(totalSelected()));$('applyBtn').disabled=true;onProgress(2,'scan',t('working'));cham.apply_all();break;
    case 'retryFolder':retryFolder();break;
    case 'dpath':cham.browse_dota_path().then(p=>{if(p&&$('dp')){$('dp').textContent=p;toast(t('restartFolder'),'ok')}});break;
    case 'cclear':cham.clear_cache().then(()=>{if(S.page==='settings')renderSettings()});break;
    case 'icclear':cham.clear_icon_cache().then(()=>{resetIcons();toast(t('icCleared'),'ok');renderSettings()});break;
    case 'rebuild':cham.rebuild_database().then(ok=>{if(ok)toast(t('rebuildToast'),'ok')});break;
    case 'licenses':cham.open_licenses();break;
    case 'sw':{
      tt.classList.toggle('on');const on=tt.classList.contains('on'),id=tt.getAttribute('data-id');
      tt.setAttribute('aria-checked',String(on));
      if(id==='mod')cham.set_mod_enabled(on).then(()=>{modPill();renderSettings()});
      else if(id==='restore')cham.set_option('auto_restore_on_exit',String(on));
      else if(id==='reapply')cham.set_option('auto_reapply',on?'true':'false');
      else if(id==='pack'){syncPackMode(on);cham.set_option('pack_resources',String(on))}
      else if(id==='hmodel')cham.set_option('patch_hero_model',on?'true':'false');
      else if(id==='sig')cham.set_option('patch_signatures',on?'true':'false');
      else if(id==='stock')cham.set_option('stock_models',on?'true':'false');
      else if(id==='software')cham.set_option('software_rendering',on?'true':'false');
      else if(id==='rpc')cham.set_option('discord_rpc',on?'true':'false');
      else if(id==='upd')cham.set_option('check_updates',on?'true':'false');
    }break;
  }
});
function onChoice(a,v){
  if(a==='itemlang'){cham.set_option('item_language',v);toast(t('restartNames'),'ok')}
  else if(a==='sort'){S.sort=v;if(S.page==='heroes')drawHeroBody();else drawCat()}
  else if(a==='packmode')cham.set_option('pack_mode',v);
  else if(a==='swap')cham.set_option('particle_swap',v);
  else if(a==='defmode')cham.set_option('default_mode',v);
  else if(a==='effmode')cham.set_option('effect_mode',v);
  else if(a==='icfield'){cham.set_option('icon_field',v);resetIcons();S.catItems=[];S.screenOrder=null;S.catalog=null;S.featured=[];toast(t('icCleared'),'ok')}
  else if(a==='icsource'){cham.set_option('icon_source',v);resetIcons()}
  else if(a==='icitem'){cham.set_option('icon_item_source',v);resetIcons()}
  else if(a==='rarcolors'){RARITY_COLORS_ON=(v==='colors');cham.set_option('show_rarity_colors',v==='colors'?'true':'false');S.catalog=null;S.catItems=[];S.screenOrder=null;S.featured=[];}
  else if(a==='uilang'){LANG=v;S.cfg.language=v;cham.set_option('language',LANG).then(()=>{retitle();if(S.page==='settings')go('settings',{still:true})})}

}
document.addEventListener('change',e=>{const el=e.target,a=el.getAttribute&&el.getAttribute('data-act');if(a&&el.tagName==='SELECT')onChoice(a,el.value)});
document.addEventListener('input',e=>{
  const el=e.target,k=el.getAttribute&&el.getAttribute('data-inp');if(!k)return;
  if(k==='hq'){S.hq=el.value;clearTimeout(S._ht);S._ht=setTimeout(drawHeroGrid,80)}
  else if(k==='eq'){S.eq=el.value;clearTimeout(S._et);S._et=setTimeout(drawCat,110)}
  else if(k==='hs'){S.hs=el.value;clearTimeout(S._hst);S._hst=setTimeout(drawHeroBody,110)}
  else if(k==='lp'||k==='launch'){
    cham.set_launch_params(el.value);
    if(k==='launch'){
      const flags=el.value.split(/\s+/);
      for(const row of document.querySelectorAll('#p-launch .flag,#p-launch .lp')){
        const on=row.classList.contains('flag')?flags.includes(row.dataset.v):row.querySelector('code').textContent===el.value;
        row.classList.toggle('on',on);row.setAttribute('aria-pressed',String(on));
      }
    }
  }
  else if(k==='bgblur'||k==='bgdim'){
    const bl=parseInt($('bgblur').value,10),dm=parseInt($('bgdim').value,10);
    const lbl=$(k+'v');
    $('bgblurv').textContent=bl;
    $('bgdimv').textContent=dm+'%';
    syncRanges(el.parentNode);
    if(lbl){
      lbl.classList.add('active');
      clearTimeout(lbl._t);
      lbl._t=setTimeout(()=>lbl.classList.remove('active'),220);
    }
    clearTimeout(S._bgt);
    S._bgt=setTimeout(()=>cham.set_background_look(bl,dm),180);
  }

});
document.addEventListener('mousedown',e=>{const r=e.target.closest('[data-rs]');if(r){cham.start_resize(r.getAttribute('data-rs'));return}if(e.target.closest('#drag')&&e.button===0)cham.start_move()});
document.addEventListener('keydown',e=>{
  if(document.querySelector('dialog[open]'))return;
  if((e.key==='Enter'||e.key===' ')&&!e.ctrlKey&&!e.metaKey&&e.target.matches('[role="button"][tabindex="0"]:not(button)')){
    e.preventDefault();e.target.click();return;
  }
  if(e.target.matches('[data-act="tp"]')&&['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
    e.preventDefault();
    pickTeleport(TP[e.key==='Home'?0:e.key==='End'?1:1-TP.indexOf(S.cat)]);
    $('tpSwitch').querySelector('[aria-selected="true"]').focus();return;
  }
  if(e.key==='Escape'&&S.page==='heroes'&&S.cur){S.cur=null;S.catalog=null;go('heroes',{still:true})}
  if(e.key==='/'&&document.activeElement.tagName!=='INPUT'){const q=$('p-'+S.page)?.querySelector('input.search');if(q){e.preventDefault();q.focus()}}
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.repeat&&S.ready&&!$('applyBtn').disabled){e.preventDefault();$('applyBtn').click()}
});
