/* ================= navigation ================= */
function buildNav(){
  document.documentElement.lang=LANG;
  let h='<div id="navPill"></div><div class="logo"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5l8 3.2v5.6c0 5-3.4 8.6-8 10.2-4.6-1.6-8-5.2-8-10.2V5.7z"/><path d="M8.6 12l2.4 2.4 4.4-4.8"/></svg></div>';
  NAV.forEach(n=>{
    if(n[0]==='sp'){h+='<div class="sp"></div>';return}
    h+='<button type="button" class="nav" aria-label="'+esc(t(NAVT[n[0]]))+'" data-go="'+n[0]+'">'+ic(n[1])+'<span class="tip" data-tt="'+NAVT[n[0]]+'">'+t(NAVT[n[0]])+'</span>'+(n[0]==='queue'?'<span class="badge" id="qBadge" style="display:none">0</span>':'')+'</button>';
  });
  $('nav').innerHTML=h;
  const current=$('nav').querySelector('[data-go="'+S.page+'"]');
  current?.classList.add('on');
  current?.setAttribute('aria-current','page');
  moveNavPill(S.page,true);
}

function moveNavPill(page,instant){
  const pill=$('navPill'),btn=document.querySelector('.nav[data-go="'+page+'"]');
  if(!pill||!btn)return;
  Motion.travel(pill,'Y',btn.offsetTop,instant);
}

function afterRender(){
  const page=$('p-'+S.page);
  placeThumbs(page);syncRanges(page);positionAttrTrack();syncTP();
}
function retitle(){
  document.documentElement.lang=LANG;
  for(const tip of document.querySelectorAll('.tip[data-tt]')){
    tip.textContent=t(tip.dataset.tt);
    tip.closest('.nav')?.setAttribute('aria-label',tip.textContent);
  }
  applyStatic();modPill();drawNewV();
}
function drawNewV(){const n=$('newv');if(n&&S.newV)n.innerHTML=ic('i-dl','sm')+'<span>'+esc(t('newVersion',{v:S.newV}))+'</span>'}
function rpcPage(p,d){try{cham.rpc_state(p,d||'')}catch(e){}}
let pageRevision=0;
function go(p,opts={}){
  const revision=++pageRevision;
  stopPreview();
  if(p!=='settings')cancelPageRequest('size');
  clearTimeout(S._hst);clearTimeout(S._ht);clearTimeout(S._et);
  S.page=p;S.rt++;
  if(p==='heroes'&&S.cur)rpcPage('hero',S.heroes.find(x=>x.name===S.cur)?.display_name||'');
  else rpcPage(p,p==='queue'?String(totalSelected()):'');
  const el=$('p-'+p);
  document.querySelectorAll('.nav').forEach(b=>{
    b.classList.toggle('on',b.dataset.go===p);
    if(b.dataset.go===p)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  const previous=document.querySelector('.page.on');
  const same=previous===el,detail=!!el.querySelector('.dhead');
  const drill=same&&p==='heroes'&&detail!==!!S.cur;
  const direction=drill?(S.cur?1:-1):Math.sign(NAV.findIndex(n=>n[0]===p)-NAV.findIndex(n=>previous?.id.slice(2)))||1;
  Motion.clear();
  if(drill&&!reduceMotion.matches)Motion.park(previous);
  moveNavPill(p,false);
  const draw=({home:renderHome,heroes:renderHeroes,extras:renderExtras,world:renderWorld,favs:renderFavs,queue:renderQueue,launch:renderLaunch,presets:renderPresets,settings:renderSettings})[p];
  // An old callback must not hide a newer page. Switch only when the next view has content.
  const reveal=()=>{
    if(revision!==pageRevision||p!==S.page)return;
    Motion.reveal(el,previous,drill?'X':'Y',direction,same&&!drill);
    if(!opts.still)el.scrollTop=0;
    afterRender();
  };
  if(io)io.disconnect();
  if(awaitingIcons.size)cham.discard_icon_requests([...awaitingIcons.keys()]);
  awaitingIcons.clear();
  iconQueue.clear();
  cancelBatch();
  if(p!=='extras'){S.catItems=[];S.screenOrder=null;catRequest++}
  const result=draw(opts);
  if(result?.then)result.then(reveal).catch(err=>{
    if(revision!==pageRevision)return;
    console.error(err);
    el.innerHTML=emptyState('i-undo','loadError','retryHint');
    reveal();
  });else reveal();
}

const head=(icon,title,sub,extra)=>'<div class="phead"><div class="pi">'+ic(icon)+'</div><div class="grow"><h1>'+esc(title)+'</h1>'+(sub?'<div class="sub" style="margin:2px 0 0">'+esc(sub)+'</div>':'')+'</div>'+(extra||'')+'</div>';
