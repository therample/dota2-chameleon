/* ================= heroes ================= */
const heroCount=n=>(S.counts.heroes||{})[n]||0;
const attributes=[['','attrAll'],['str','attrStr'],['agi','attrAgi'],['int','attrInt'],['uni','attrUni']];
function positionAttrTrack(){
  const active=document.querySelector('.hero-attrs .on'),track=$('attrTrack');
  if(!active||!track)return;
  track.style.width=active.offsetWidth+'px';
  Motion.travel(track,'X',active.offsetLeft);
}
function attributeFilter(){
  return '<div class="hero-view-switch hero-attrs" role="group" aria-label="'+esc(t('heroes'))+'">'+attributes.map(([id,label])=>{
    const alt=esc(t(label)),icon=S.attributeIcons[id];
    const inside=icon?'<img alt="" src="data:image/png;base64,'+icon+'">':alt;
    return '<button title="'+alt+'" aria-label="'+alt+'" data-act="attr" data-v="'+id+'" class="hero-view-btn'+(S.attr===id?' on':'')+'" aria-pressed="'+(S.attr===id)+'">'+inside+'</button>';
  }).join('')+'<i class="attr-track" id="attrTrack"></i></div>';
}
function renderHeroes(o){
  if(S.cur)return renderHero(o);
  $('p-heroes').innerHTML=head('i-heroes',t('heroes'),'')+'<div class="row hero-toolbar" style="margin-bottom:12px"><input class="search" id="hq" placeholder="'+esc(t('searchHeroes'))+'" value="'+esc(S.hq)+'" data-inp="hq">'+attributeFilter()+'<div class="hero-view-switch" role="group" aria-label="'+esc(t('heroView'))+'"><button class="hero-view-btn'+(S.heroView==='compact'?' on':'')+'" data-act="heroView" data-v="compact" title="'+esc(t('heroViewCompact'))+'"><svg class="i sm"><use href="#i-heroes"/></svg><span>'+esc(t('heroViewCompact'))+'</span></button><button class="hero-view-btn'+(S.heroView==='portrait'?' on':'')+'" data-act="heroView" data-v="portrait" title="'+esc(t('heroViewPortrait'))+'"><svg class="i sm" viewBox="0 0 24 24"><rect x="4.5" y="2.5" width="15" height="19" rx="3"/><circle cx="12" cy="9.5" r="2.5"/><path d="M8 17.5a4.5 4.5 0 0 1 8 0"/></svg><span>'+esc(t('heroViewPortrait'))+'</span></button></div><span class="sub" id="hcount" style="margin:0"></span></div><div class="hgrid'+(S.heroView==='portrait'?' portrait-view':'')+'" id="hgrid"></div>';

  drawHeroGrid();
}
function drawHeroGrid(){
  const q=S.hq.toLowerCase().trim();let h='',i=0;
  S.heroes.forEach(x=>{
    if(S.attr&&S.attr!==x.attribute)return;
    if(q&&!x.display_name.toLowerCase().includes(q)&&!x.name.replace('npc_dota_hero_','').replace(/_/g,' ').includes(q))return;
    const c=heroCount(x.name);
    const portrait=S.heroView==='portrait';
    const visual=portrait?ph('heroPortrait',x,'hero-art'):ph('hero',x);
    h+='<div role="button" tabindex="0" title="'+esc(x.display_name)+'" class="hcard'+(c?' has':'')+'" style="--i:'+(i++)+'" data-act="hero" data-n="'+esc(x.name)+'">'+(c?'<span class="cnt">'+c+'</span>':'')+visual+'<div class="nm">'+esc(x.display_name)+'</div></div>';
  });
  const g=$('hgrid');if(!g)return;releaseGrid(g);settle(g);Motion.changeGrid(g);g.innerHTML=h||emptyState('i-search','noItems','noItemsD');lazy(g);
  const hc=$('hcount');if(hc)hc.textContent=i+' / '+S.heroes.length;
}
function openHero(n,focusItem=null){
  const request=++pageRevision;
  S.page='heroes';stopPreview();
  moveNavPill('heroes',false);
  clearTimeout(S._ht);clearTimeout(S._hst);S.cur=n;S.slot='all';S.hs='';S.catalog=null;S.rt++;

  cham.get_hero_catalog(n).then(s=>{
    if(request!==pageRevision||S.page!=='heroes'||S.cur!==n)return;
    S.catalog=J(s)||{slots:[],arcanas:[],personas:[],taunts:[],gems:[],kinetics:[]};if(!S.catalog.gems)S.catalog.gems=[];if(!S.catalog.kinetics)S.catalog.kinetics=[];if(S.catalog.color_gem===undefined)S.catalog.color_gem=false;
    const c=S.catalog;const ng=c.gems.length+c.kinetics.length+(c.color_gem?1:0);S.group=c.slots.length?'cosmetics':(c.arcanas.length?'arcanas':(c.personas.length?'personas':(ng?'gems':'cosmetics')));
    if(focusItem){
      if(c.arcanas.some(it=>it.name===focusItem.name))S.group='arcanas';
      else if(c.personas.some(it=>it.name===focusItem.name))S.group='personas';
      else S.slot=c.slots.find(g=>g.items.some(it=>it.name===focusItem.name))?.slot||'all';
      S.hs=nameOf(focusItem);
    }
    visitHero(n);
    go('heroes');
  });
}
/* the hero's own model is read in the BACKGROUND (never on a click) - when its
   gems are ready the open hero page absorbs them WITHOUT a re-render: the Gems badge
   counts them in place and only the NEW cards join the Gems grid. The cards already on
   screen keep their DOM nodes. */
function onKineticsReady(hero,s){
  if(S.page!=='heroes'||S.cur!==hero||!S.catalog)return;
  const k=J(s)||[];const old=S.catalog.kinetics||[];
  const keyOf=x=>x?(x.name||x.gem_key||''):'';
  const okeys=old.map(keyOf),nkeys=k.map(keyOf);
  if(okeys.join('\u0001')===nkeys.join('\u0001'))return;
  if(nkeys.length<okeys.length)return;        // the merged answer never shrinks - ignore a shorter one
  const omap={};old.forEach(x=>omap[keyOf(x)]=x);
  let grown=0,changed=false;
  k.forEach(x=>{const kk=keyOf(x);if(!kk)changed=true;else if(!(kk in omap))grown++;else if(JSON.stringify(omap[kk])!==JSON.stringify(x))changed=true});
  S.catalog.kinetics=k;
  const c=S.catalog,ng=(c.gems||[]).length+(c.kinetics||[]).length+(c.color_gem?1:0);
  const seg=$('hseg'),gseg=seg?seg.querySelector('.s[data-v="gems"]'):null;
  if(gseg){const nb=gseg.querySelector('.n');if(nb&&nb.textContent!==String(ng))nb.textContent=ng}
  else if(seg&&ng>0)seg.insertAdjacentHTML('beforeend','<div class="s" data-act="group" data-v="gems">'+esc(t('gems'))+'<span class="n">'+ng+'</span>');
  if(S.group!=='gems')return;                 // elsewhere on the page: the badge was the only visible part
  const KIN_ICON='econ/sockets/gem_animation';
  const shape=x=>({name:x.name,display_name:x.display_name,is_kinetic:true,icon_path:KIN_ICON,activities:x.activities,carriers:x.carriers||[],rarity:''});
  const pure=!changed&&grown===k.length-old.length,grid=$('gkin');
  if(pure&&grid&&grown){                      // an addition: the new cards join, nothing drawn is touched
    const ql=(S.hs||'').toLowerCase();
    const fresh=k.filter(x=>{const kk=keyOf(x);return kk&&!(kk in omap)}).map(shape).filter(x=>!ql||nameOf(x).toLowerCase().indexOf(ql)>=0);
    if(fresh.length)fillGrid(grid,fresh,'kinetic:'+S.cur);
  }else drawHeroBody();                       // anything else: redraw ONLY the body, never the whole page
}
const slotCount=slot=>(S.counts.slots||{})[S.cur+'::'+slot]||0;
function slotChips(){
  const c=S.catalog;
  return '<span class="chip'+(S.slot==='all'?' on':'')+'" data-act="slot" data-v="all">'+esc(t('allSlots'))+'</span>'+c.slots.map(g=>{const k=slotCount(g.slot);return '<span class="chip'+(S.slot===g.slot?' on':'')+'" data-act="slot" data-v="'+esc(g.slot)+'">'+esc(g.title)+' <span class="n">'+g.items.length+'</span>'+(k?'<span class="ct">'+k+'</span>':'')+'</span>'}).join('');
}
function renderHero(o){
  o=o||{};
  const hd=S.heroes.filter(x=>x.name===S.cur)[0]||{name:S.cur,display_name:S.cur},c=S.catalog,total=heroCount(S.cur);
  let h='<div class="dhead"><button class="btn" data-act="back">'+ic('i-back','sm')+esc(t('heroes'))+'</button>'+ph('hero',hd)+'<div><h1>'+esc(hd.display_name)+'</h1><div class="meta"><span class="mods" id="modsBadge" style="'+(total?'':'display:none')+'">'+(total?esc(t('modsApplied',{n:total})):'')+'</span></div></div></div>';
  if(!c){$('p-heroes').innerHTML=h+'<div class="empty">'+esc(t('loading'))+'</div>';lazy($('p-heroes'));return}
  let nc=0;c.slots.forEach(g=>{nc+=g.items.length});
  /* the colour palette (color_gem) counts as gem content too - a hero whose only
     gem feature is the palette (Techies: no kinetic gems, an arcana that takes a colour)
     still gets its Gems tab */
  const ng=(c.gems||[]).length+(c.kinetics||[]).length+(c.color_gem?1:0);
  const groups=[['cosmetics','cosmetics',nc],['arcanas','arcana',c.arcanas.length],['personas','persona',c.personas.length],['gems','gems',ng]].filter(g=>g[2]>0);
  if(!groups.length){$('p-heroes').innerHTML=h+emptyState('i-box','nothingHero','nothingHeroD');return}
  if(!groups.some(g=>g[0]===S.group))S.group=groups[0][0];
  h+='<div class="seg" id="hseg">'+groups.map(g=>'<div class="s'+(S.group===g[0]?' on':'')+'" data-act="group" data-v="'+g[0]+'">'+esc(t(g[1]))+'<span class="n">'+g[2]+'</span></div>').join('')+'</div>';
  h+='<div class="tbar"><input class="search" id="hs" data-inp="hs" placeholder="'+esc(t('heroSearch'))+'" value="'+esc(S.hs)+'" style="min-width:210px">'+toolbar()+'</div>';
  if(S.group==='cosmetics')h+='<div class="chips" id="slotchips" style="margin:0 0 2px">'+slotChips()+'</div>';
  h+='<div id="hbody"></div>';
    const pg=$('p-heroes');pg.innerHTML=h;lazy(pg);drawHeroBody();

}
function drawHeroBody(){
  const c=S.catalog,body=$('hbody');if(S.page!=='heroes'||!c||!body)return;S.rt++;releaseGrid(body);body.innerHTML='';
  const ctx='hero:'+S.cur;let any=false;
  if(S.group==='cosmetics'){
    c.slots.forEach((g,gi)=>{
      if(S.slot!=='all'&&S.slot!==g.slot)return;
      const list=prepare(g.items,S.hs);if(!list.length)return;any=true;const k=slotCount(g.slot);
      body.insertAdjacentHTML('beforeend','<div class="slothead" data-slot="'+esc(g.slot)+'">'+esc(g.title)+(k?'<span class="ct">'+esc(t('appliedSlot',{n:k}))+'</span>':'')+'</div><div class="igrid d-'+S.dens+'" id="gs'+gi+'"></div>');
      fillGrid($('gs'+gi),list,ctx);
    });
  }else{
    const src=c[S.group]||[],list=prepare(src,S.hs);
    const cx=S.group==='gems'?'gem:'+S.cur:ctx;
    if(S.group==='gems'){
      if(c.color_gem){
        any=true;body.insertAdjacentHTML('beforeend',customColorCard());
      }
      if(list.length){
        any=true;body.insertAdjacentHTML('beforeend','<div class="slothead" style="margin-top:'+(c.color_gem?'14px':'0')+'">'+esc(t('gemColorsHead'))+'</div><div class="igrid d-'+S.dens+'" id="gs0"></div>');
        fillGrid($('gs0'),list,cx)
      }
      /* every kinetic card carries the game's own kinetic-gem picture - ONE icon for
         all of them, asked once and shared (the backend serves it under item_kinetic_gem_icon) */
      const KIN_ICON='econ/sockets/gem_animation';
      const ks=(c.kinetics||[]).map(k=>({name:k.name,display_name:k.display_name,is_kinetic:true,icon_path:KIN_ICON,activities:k.activities,carriers:k.carriers||[],rarity:''}));
      const klist=prepare(ks,S.hs);
      if(klist.length){
        any=true;body.insertAdjacentHTML('beforeend','<div class="slothead" style="margin-top:14px">'+esc(t('kinHeader'))+'</div><div class="sub" style="margin:-4px 0 8px">'+esc(t('kineticHint'))+'</div><div class="igrid d-'+S.dens+'" id="gkin"></div>');
        fillGrid($('gkin'),klist,'kinetic:'+S.cur);
      }
    }else if(list.length){any=true;body.insertAdjacentHTML('beforeend','<div class="igrid d-'+S.dens+'" id="gs0"></div>');fillGrid($('gs0'),list,ctx)}
  }
  if(!any)body.innerHTML=emptyState('i-search','noItems','noItemsD');
}
