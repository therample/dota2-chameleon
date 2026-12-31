/* ================= settings ================= */
const sw=(id,on)=>'<button class="sw'+(on?' on':'')+'" role="switch" aria-checked="'+on+'" data-act="sw" data-id="'+id+'"></button>';
const sel3=(act,cur,opts)=>{
  const has=opts.some(o=>o[0]===cur);
  return '<div class="sgm" role="group" data-act="'+act+'"><i class="thumb"></i>'+
    opts.map((o,i)=>{
      const on=o[0]===cur||(!has&&i===0);
      return '<button data-v="'+esc(o[0])+'" aria-pressed="'+on+'"'+(on?' class="on"':'')+'>'+esc(t(o[1]))+'</button>';
    }).join('')+'</div>';
};

function placeThumbs(root){
  (root||document).querySelectorAll('.sgm').forEach(g=>{
    const on=g.querySelector('button.on');
    if(!on||!on.offsetWidth)return;
    g.style.setProperty('--x',(on.offsetLeft-3)+'px');
    g.style.setProperty('--w',on.offsetWidth+'px');
  });
}


function syncRanges(root){
  (root||document).querySelectorAll('input[type=range]').forEach(r=>{
    const min=Number(r.min||0),max=Number(r.max||100),val=Number(r.value||0);
    const p=Math.max(0,Math.min(100,((val-min)/((max-min)||1))*100));
    r.style.setProperty('--p',p+'%');
  });
}

function renderSettings(){
  return Promise.all([cham.get_config(),cham.get_build_report(),cham.get_icon_stats(),cham.get_item_languages(),cham.get_status()]).then(r=>{
    if(S.page!=='settings')return;
    const c=J(r[0])||{},rep=J(r[1])||{},ist=J(r[2])||{};
    const status=J(r[4])||{};
    const langs=[...new Set(['english',...J(r[3])])];
    const langOptions=langs.map(lang=>'<option value="'+esc(lang)+'"'+(lang===c.item_language?' selected':'')+'>'+esc(lang[0].toUpperCase()+lang.slice(1))+'</option>').join('');
    let rh='';
    if(status.legacy_cursors)rh+='<div class="rep"><span class="bad">'+esc(t('legacyCursors'))+'</span></div>';
    if(rep.error)rh+='<div class="rep"><span class="bad">'+esc(rep.error)+'</span></div>';
    if(rep.total_files)rh+='<div class="rep">'+esc(t('reportFiles',{n:rep.total_files,m:rep.packed_files||0}))+'</div>';
    (rep.overrides||[]).forEach(o=>{
      const voice=rep.voices?.[String(o.key).split('::')[1]];
      const note=[voice?t('voiceDetails',voice):o.note,o.default_icon?t('defaultIconKept'):''].filter(Boolean).join(' · ');
      const m=Object.keys(o.modifiers||{}).map(k=>k+' ×'+o.modifiers[k]).join(', ');
      rh+='<div class="rep"><b>'+esc(o.item)+'</b> <span class="mut">→ '+esc(String(o.key).replace(/npc_dota_hero_/,''))+'</span><br><span class="mut">'+esc(t('targets'))+' '+((o.targets||[]).length)+' · '+esc(m||t('noMods'))+(o.replaces_particles?' · '+o.replaces_particles+' '+esc(t('particleRepl')):'')+(o.hero_model?' · '+esc(t('heroModelTxt'))+' '+esc(String(o.hero_model).split('/').pop()):'')+'</span>'+(note?'<br><span class="nt">'+esc(note)+'</span>':'')+(o.error?'<br><span class="bad">'+esc(o.error)+'</span>':'')+'</div>';
    });
    if(rep.cursors){
      const cu=rep.cursors;
      rh+='<div class="rep"><b>'+esc(t('cursorRepTitle'))+(cu.pack?' · '+esc(cu.pack):'')+'</b>';
      if(cu.warning)rh+='<br><span class="bad">'+esc(t('cursorRepLive',{p:cu.live_pack||cu.pack||'?'}))+'</span>';
      if(cu.error)rh+='<br><span class="bad">'+esc(cu.error)+'</span>';
      if(cu.note)rh+='<br><span class="nt">'+esc(t('cursorRepSame'))+'</span>';
      if(cu.files)rh+='<br><span class="nt">'+esc(t('cursorRepInstalled',{n:cu.files}))+'</span>';
      if(cu.restored)rh+='<br><span class="nt">'+esc(t('cursorRepRestored',{n:cu.restored}))+'</span>';
      rh+='</div>';
    }
    if(rep.background){const bg=rep.background;rh+='<div class="rep"><b>'+esc(bg.replaced&&bg.replaced.length?t('bgReplaced',{n:bg.replaced.length}):t('bgNotReplaced'))+'</b>'+(bg.replaced&&bg.replaced.length?'<br><span class="mut">'+esc(bg.replaced.slice(0,5).join(' · '))+'</span>':'')+(bg.error?'<br><span class="bad">'+esc(bg.error)+'</span>':'')+'</div>'}
    const miss=rep.missing_references||{};let total=0;Object.keys(miss).forEach(k=>{total+=miss[k].length});
    if(total)rh+='<div class="rep"><span class="mut">'+esc(t('stale',{n:total}))+'</span></div>';
    S.cfg=c;
    const fr=(l,d,ctl)=>'<div class="frow"><div><div class="l">'+esc(t(l))+'</div>'+(d?'<div class="d">'+esc(t(d))+'</div>':'')+'</div>'+ctl+'</div>';
    $('p-settings').innerHTML=head('i-settings',t('settings'),'')+'<div class="two">'
    +'<div class="panel"><h3>'+esc(t('language'))+'</h3>'+fr('uiLang','uiLangD',sel3('uilang',LANG,[['en','English'],['ru','Русский']]))
      +fr('itemLang','itemLangD','<select class="search" data-act="itemlang" aria-label="'+esc(t('itemLang'))+'">'+langOptions+'</select>')+'</div>'
    +'<div class="panel"><h3>'+esc(t('icons'))+'</h3>'
      +fr('icField','icFieldD',sel3('icfield',c.icon_field||'inventory',[['inventory','icOwn'],['auto','icAuto'],['preview','icPreview']]))
      +fr('icSource','icSourceD',sel3('icsource',c.icon_source||'auto',[['auto','icSrcAuto'],['game','icSrcGame'],['cdn','icSrcCdn']]))
      +fr('icItemSrc','icItemSrcD',sel3('icitem',c.icon_item_source||'game',[['game','icGame'],['web','icWeb'],['auto','icBoth']]))
      +'<div class="frow"><div><div class="l">'+esc(t('icStats'))+'</div><div class="d" id="icst">'+(ist.from_vpk||0)+' / '+(ist.from_web||0)+' / '+(ist.from_cdn||0)+' / '+(ist.from_disk||0)+' / '+(ist.missing||0)+'</div></div><button class="btn" data-act="icclear">'+esc(t('icClear'))+'</button></div></div>'
    +'<div class="panel"><h3>'+esc(t('game'))+'</h3><div class="frow"><div><div class="l">'+esc(t('dotaFolder'))+'</div><div class="d" id="dp">'+esc(c.dota_path||t('notSet'))+'</div></div><button class="btn" data-act="dpath">'+ic('i-folder','sm')+esc(t('browse'))+'</button></div>'
      +'<div class="frow"><div class="l">'+esc(t('launchParams'))+'</div><input class="search" id="lp" value="'+esc(c.launch_parameters||'')+'" data-inp="lp"></div></div>'
    +'<div class="panel"><h3>'+esc(t('appearance'))+'</h3>'+fr('rarColors','rarColorsD',sel3('rarcolors',c.show_rarity_colors===true?'colors':'mono',[['mono','rarMono'],['colors','rarColorsOn']]))+fr('safeGraphics','safeGraphicsD',sw('software',c.software_rendering===true))+'</div>'
    +'<div class="panel"><h3>'+esc(t('behaviour'))+'</h3>'
      +(status.vpk?fr('modOn','',sw('mod',status.enabled!==false)):'')+fr('restoreExit','restoreExitD',sw('restore',c.auto_restore_on_exit!==false))+fr('autoReapply','autoReapplyD',sw('reapply',c.auto_reapply!==false))+fr('packRes','packResD',sw('pack',c.pack_resources!==false))
      +fr('packMode','packModeD',sel3('packmode',c.pack_mode==='full'?'full':'minimal',[['minimal','packMinimal'],['full','packFull']]))
      +fr('sigTitle','sigD',sw('sig',c.patch_signatures===true))
      +fr('swap','swapD',sel3('swap',c.particle_swap||'hero',[['hero','swapHero'],['all','swapAll'],['off','swapOff']]))
      +fr('defMode','defModeD',sel3('defmode',c.default_mode||'auto',[['auto','defAuto'],['replace','defReplace'],['create','defCreate']]))
      +fr('stockModels','stockModelsD',sw('stock',c.stock_models!==false))
      +fr('rpcTitle','rpcD',sw('rpc',c.discord_rpc!==false))
      +fr('updTitle','updD',sw('upd',c.check_updates!==false))
      +fr('effMode','effModeD',sel3('effmode',c.effect_mode||'slot',[['slot','effSlot'],['hero','effHero'],['both','effBoth']]))
      +fr('heroModel','heroModelD',sw('hmodel',c.patch_hero_model!==false))+'</div>'
    +'<div class="panel"><h3>'+esc(t('report'))+'</h3>'+(rh||'<div class="d" style="color:var(--muted2)">'+esc(t('noReport'))+'</div>')+'</div>'
    +'<div class="panel"><h3>'+esc(t('maint'))+'</h3><div class="frow"><div><div class="l">'+esc(t('cache'))+'</div><div class="d" id="cacheSize">…</div></div><div class="row"><button class="btn" data-act="cclear">'+esc(t('clearCache'))+'</button><button class="btn" data-act="rebuild">'+esc(t('rebuild'))+'</button></div></div>'
    +'<div class="panel"><h3>'+esc(t('about'))+'</h3><div class="frow"><div><div class="l">Chameleon '+esc(status.version)+'</div><div class="d">GPL-3.0-or-later</div></div><button class="btn" data-act="licenses">'+esc(t('licenses'))+'</button></div></div></div></div>';
    for(const control of $('p-settings').querySelectorAll('.frow .sgm,.frow [role=switch]')){
      control.setAttribute('aria-label',control.closest('.frow').querySelector('.l').textContent);
    }
    syncPackMode(c.pack_resources!==false);
    const size=$('cacheSize');
    pageData('size').then(text=>{if(S.page==='settings'&&size.isConnected)size.textContent=text||'—'});
    raf(()=>placeThumbs($('p-settings')));
  });
}

function syncPackMode(on){
  const group=document.querySelector('[data-act=packmode]');
  if(!group)return;
  group.setAttribute('aria-disabled',String(!on));
  group.querySelectorAll('button').forEach(button=>button.disabled=!on);
}
