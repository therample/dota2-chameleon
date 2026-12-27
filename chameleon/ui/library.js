/* ================= favorites ================= */
function renderFavs(){
  return cham.get_favorites().then(s=>{
    if(S.page!=='favs')return;
    const l=J(s)||[];
    $('p-favs').innerHTML=head('i-star',t('favs'),t('favSub'))+(l.length?'<div class="igrid d-'+S.dens+'" id="favgrid"></div>':emptyState('i-star','favNoneT','favNone'));
    const g=$('favgrid');
    if(g&&S.page==='favs'){
      S.rt++;
      fillGrid(g,l,x=>x.category?'cat:'+x.category:'hero:'+x.used_by_hero);
    }
  });
}

/* ================= world ================= */
const riverLabel=c=>c==='default'?t('def'):c.replace(/_/g,' ');
const bgLabel=()=>{const b=S.active.background||'';return b?b.split(/[\\/]/).pop():t('def')};
function renderWorld(){
  $('p-world').innerHTML=head('i-world',t('world'),t('worldSub'))+'<div class="two">'
   +'<div class="panel"><h3>'+esc(t('river'))+'</h3><div class="sub" style="margin-top:-4px">'+esc(t('riverSub'))+'</div><div class="chips" id="riv"></div></div>'
   +'<div class="panel"><h3>'+esc(t('bg'))+'</h3><div class="sub" style="margin-top:-4px">'+esc(t('bgHint'))+'</div>'
   +'<div class="frow"><div><div class="l" id="bgcur">'+esc(bgLabel())+'</div><div class="d" id="bgff"></div></div><div class="row"><button class="btn" data-act="bgbrowse">'+ic('i-folder','sm')+esc(t('bgPick'))+'</button><button class="btn dng" data-act="bgreset">'+ic('i-trash','sm')+'</button></div></div>'
   +'<div class="frow"><div class="l">'+esc(t('bgBlur'))+'</div><div class="row"><input type="range" id="bgblur" min="0" max="30" step="1" data-inp="bgblur"><span class="sub" id="bgblurv" style="margin:0;min-width:28px">0</span></div></div>'
   +'<div class="frow"><div class="l">'+esc(t('bgDim'))+'</div><div class="row"><input type="range" id="bgdim" min="0" max="90" step="5" data-inp="bgdim"><span class="sub" id="bgdimv" style="margin:0;min-width:34px">10%</span></div></div></div></div>';
  cham.get_river_colors().then(s=>{const l=J(s)||[],cur=S.active.river_color||'default',el=$('riv');if(!el)return;
    el.innerHTML=l.map(c=>'<span class="chip'+((cur||'default')===c?' on':'')+'" data-act="river" data-v="'+esc(c)+'">'+esc(riverLabel(c))+'</span>').join('');
  });
  cham.get_background_state().then(s=>{const d=J(s)||{};if(!$('bgff'))return;
    $('bgff').textContent=d.ffmpeg?t('bgFfOk'):t('bgFfNo');
    $('bgblur').value=d.blur||0;$('bgblurv').textContent=d.blur||0;$('bgdim').value=d.dim==null?10:d.dim;$('bgdimv').textContent=(d.dim==null?10:d.dim)+'%';syncRanges(document)});
}

/* ================= selected ================= */
function label(k,title){const p=k.split('::');
  if(p[0]==='cat')return t(p[1])+' · '+(p[2]||'').replace(/_/g,' ');
  if(p[0]==='hero')return (S.heroes.find(h=>h.name===p[1])?.display_name||p[1].replace('npc_dota_hero_','').replace(/_/g,' '))+' · '+(title||(p[2]||'').replace(/_/g,' '));
  if(p[0]==='taunt')return p[1].replace('npc_dota_hero_','').replace(/_/g,' ')+' · '+t('taunt');
  if(p[0]==='gem')return p[1].replace('npc_dota_hero_','').replace(/_/g,' ')+' · '+t('gem');
  if(p[0]==='kinetic')return p[1].replace('npc_dota_hero_','').replace(/_/g,' ')+' · '+t('kinetic2');
  return k.replace(/_/g,' ')}
let queueRequest=0;
function renderQueue(){
  const request=++queueRequest;
  return cham.get_selected_items().then(s=>{
    if(S.page!=='queue'||request!==queueRequest)return;
    const entries=J(s)||{};
    Object.values(entries).forEach(({item})=>{if(item)S.reg[item.name]=item});
    drawQueue(entries);
  });
}
function drawQueue(entries){
  const a=S.active;let n=0,i=0;
  let h=head('i-queue',t('selected'),t('selectedSub'),'<button class="btn" data-act="clearall">'+ic('i-trash','sm')+esc(t('clearAll'))+'</button><button class="btn dng" data-act="restoreall">'+ic('i-undo','sm')+esc(t('removeFromGame'))+'</button>');
  const row=(k,v)=>{
    n++;
    const entry=entries[k],unavailable=entry?.unavailable;
    const it=unavailable?null:(entry?.item||S.reg[v]);
    const off=(a.disabled||[]).includes(k);
    const art=it?.presentation||unavailable?'':it?ph('item',it):'<div class="ph loaded"><span class="ini" style="display:block">'+esc(initials(v))+'</span></div>';
    const control=unavailable?'<span class="sub">'+esc(t('unavailableItem'))+'</span>'
      :'<button type="button" class="sw'+(off?'':' on')+'" role="switch" aria-checked="'+!off+'" data-act="itemsw" data-k="'+esc(k)+'" title="'+esc(t('itemOnOff'))+'"></button>';
    return '<div class="sel-row'+(!art?' no-art':'')+(unavailable?' unavailable':off?' off':'')+'" style="animation-delay:'+(Math.min(i++,14)*22)+'ms">'
      +art+'<span class="k">'+esc(label(k,entry?.title))+'</span><span class="v">'+esc(it?nameOf(it):String(v).replace(/_/g,' '))+'</span>'
      +control+'<button class="rm" data-act="rm" title="'+esc(t('removePick'))+'" data-k="'+esc(k)+'">'+ic('i-close','sm')+'</button></div>';
  };
  for(const k in (a.overrides||{}))h+=row(k,a.overrides[k]);
  if(a.river_color&&a.river_color!=='default'){n++;h+='<div class="sel-row"><span class="k">'+esc(t('riverColour'))+'</span><span class="v">'+esc(a.river_color)+'</span></div>'}
  if(a.background){n++;h+='<div class="sel-row"><span class="k">'+esc(t('background'))+'</span><span class="v">'+esc(bgLabel())+'</span></div>'}
  for(const [hero,rgb] of Object.entries(a.gem_colors||{})){
    n++;
    const name=S.heroes.find(x=>x.name===hero)?.display_name||hero;
    h+='<div class="sel-row"><span class="k">'+esc(t('customColor'))+'</span><span class="v"><i class="gdot" style="background:rgb('+rgb.map(Number).join(',')+')"></i>'+esc(name)+'</span><button class="rm" data-act="rmcolor" data-n="'+esc(hero)+'">'+ic('i-close','sm')+'</button></div>';
  }
  if(!n)h+=emptyState('i-queue','nothingSel');
  $('p-queue').innerHTML=h;lazy($('p-queue'));
}

/* ================= presets / launch ================= */
function renderLaunch(){
  return cham.get_launch_presets().then(s=>{
    if(S.page!=='launch')return;
    const d=J(s)||{presets:[],selected:'Default',flags:[]};
    const row=(p,i)=>'<div role="button" tabindex="0" aria-pressed="'+(p.name===d.selected)+'" class="lp'+(p.name===d.selected?' on':'')+'" style="animation-delay:'+(i*25)+'ms" data-act="lpsel" data-n="'+esc(p.name)+'"><span class="dot"></span><span class="nm">'+esc(p.name)+'</span><code>'+esc(p.params)+'</code>'+(p.builtin?'':'<button class="rm" data-act="lpdel" data-n="'+esc(p.name)+'">'+ic('i-close','sm')+'</button>')+'</div>';
    const b=d.presets.filter(p=>p.builtin),c=d.presets.filter(p=>!p.builtin);
    const cur=(d.params||'').split(/\s+/);
    const flags=d.flags.map(f=>'<button type="button" aria-pressed="'+cur.includes(f[0])+'" class="flag'+(cur.indexOf(f[0])>=0?' on':'')+'" data-act="lpflag" data-v="'+esc(f[0])+'" title="'+esc(f[1])+'">'+esc(f[0])+'</button>').join('');
    $('p-launch').innerHTML=head('i-rocket',t('launchp'),t('launchSub'))
     +'<div class="slothead">'+esc(t('lpBuiltin'))+'</div>'+b.map(row).join('')+(c.length?'<div class="slothead">'+esc(t('lpCustom'))+'</div>'+c.map(row).join(''):'')
     +'<div class="panel" style="margin-top:14px"><h3>'+esc(t('lpSave'))+'</h3><div class="row" style="margin-bottom:10px"><span class="sub" style="margin:0">'+esc(t('lpFlags'))+'</span>'+flags+'</div>'
     +'<div class="row"><input class="search" id="lpn" placeholder="'+esc(t('lpName'))+'" style="min-width:160px"><input class="search" id="lpp" data-inp="launch" placeholder="'+esc(t('lpParams'))+'" value="'+esc(d.params||'')+'" style="flex:1;min-width:240px"><button class="btn pri" data-act="lpsave">'+ic('i-apply','sm')+esc(t('lpSave'))+'</button></div></div>';
  });
}
