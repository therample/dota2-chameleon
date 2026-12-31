/* ================= catalog ================= */
const catCount=cat=>{let n=0;const o=S.active.overrides||{};for(const k in o){const p=k.split('::');if(p[0]==='cat'&&p[1]===cat)n++}return n};
const grpCount=g=>{let n=0;(g.cats||[]).forEach(c=>{n+=catCount(c.id)});return n};
const TP=['teleport_effects','team_teleports'];
const isTP=category=>TP.includes(category);
const tabPositions=new Map();
const tpAvailable=()=>S.cats.find(g=>g.id===S.grp)?.cats.filter(c=>isTP(c.id))||[];
function catChips(){
  const cur=S.cats.find(g=>g.id===S.grp);
  if(!cur)return '';
  const variants=tpAvailable();
  return cur.cats.filter(c=>!isTP(c.id)||variants[0]===c).map(c=>{
    const tp=isTP(c.id),active=tp?isTP(S.cat):S.cat===c.id;
    const count=tp?variants.reduce((n,x)=>n+x.count,0):c.count;
    const k=tp?TP.reduce((n,id)=>n+catCount(id),0):catCount(c.id);
    const id=tp?TP[0]:c.id;
    return '<button class="chip'+(active?' on':'')+'" aria-pressed="'+active+'" data-act="cat" data-v="'+id+'">'
      +esc(t(id))+' <span class="n">'+count+'</span>'+(k?'<span class="ct">'+k+'</span>':'')+'</button>';
  }).join('');
}
function teleportSwitch(){
  return '<div class="tp-switch" id="tpSwitch" role="tablist" aria-label="'+esc(t(TP[0]))+'" hidden>'
    +'<i class="tp-indicator"></i>'+TP.map((v,i)=>'<button type="button" role="tab" data-act="tp" data-v="'+v+'" aria-controls="cgrid">'
    +esc(t(i?'teams':'ordinary'))+'<span></span></button>').join('')+'</div>';
}
function syncTP(){
  const host=$('tpSwitch');
  if(!host)return;
  host.hidden=!isTP(S.cat)||tpAvailable().length!==2;
  host.closest('.tbar').classList.toggle('teleports',!host.hidden);
  if(host.hidden)return;
  host.classList.toggle('teams',S.cat===TP[1]);
  for(const btn of host.querySelectorAll('button')){
    const id=btn.dataset.v;
    btn.setAttribute('aria-selected',String(S.cat===id));
    btn.tabIndex=S.cat===id?0:-1;
    btn.classList.toggle('picked',catCount(id)>0);
    btn.lastElementChild.textContent=tpAvailable().find(c=>c.id===id)?.count||0;
  }
}
function selectCategory(id,keepSearch=false){
  if(isTP(S.cat))tabPositions.set(S.cat,$('p-extras').scrollTop);
  const old=S.cat;
  S.cat=id;
  if(!keepSearch)S.eq='';
  const chips=$('catchips');
  // Preserve focus and running colour transitions inside the current group.
  const key=isTP(id)?TP[0]:id;
  if(chips && [...chips.children].some(b=>b.dataset.v===key)){
    for(const chip of chips.children){
      const on=chip.dataset.v===key;
      chip.classList.toggle('on',on);
      chip.setAttribute('aria-pressed',String(on));
    }
  }else if(chips)chips.innerHTML=catChips();
  if($('cgrid'))$('cgrid').inert=true;
  syncTP();
  loadCategory(keepSearch?TP.indexOf(id)-TP.indexOf(old):0);
}
function pickTeleport(id){
  if(!isTP(id)||id===S.cat)return;
  S.cfg.teleport_tab=id;
  cham.set_option('teleport_tab',id);
  selectCategory(id,true);
}
let catRequest=0,pendingCategory=null;
function categoryData(category){
  const key=[category,LANG,S.cfg.icon_field].join('|');
  if(pendingCategory?.key===key)return pendingCategory.result;
  const result=cham.get_category_items(category).finally(()=>{
    if(pendingCategory?.result===result)pendingCategory=null;
  });
  pendingCategory={key,result};
  return result;
}
function loadCategory(direction=0){
  syncTP();
  stopPreview();
  cancelBatch();
  clearTimeout(S._et);
  const request=++catRequest,category=S.cat;
  S.rt++;
  const input=$('cq');if(input)input.value=S.eq;
  const count=$('ccount');if(count)count.textContent='';
  const show=()=>{
    drawCat(direction);
    const pg=$('p-extras');
    pg.scrollTop=isTP(category)?tabPositions.get(category)||0:0;
  };
  if(category===S.cachedCat&&LANG===S.cachedLang&&S.catItems.length){
    show();return;
  }
  S.catItems=[];S.screenOrder=null;
  return categoryData(category).then(s=>{
    if(request!==catRequest||category!==S.cat||S.page!=='extras')return;
    S.catItems=J(s)||[];
    S.cachedCat=category;S.cachedLang=LANG;
    show();
  }).catch(err=>{
    if(request!==catRequest||S.page!=='extras')return;
    console.error(err);
    const grid=$('cgrid');
    if(grid){grid.inert=false;grid.innerHTML=emptyState('i-undo','loadError','retryHint')}

  });
}
function renderExtras(o){
  const pg=$('p-extras');
  const build=()=>{
    const G=S.cats,cur=G.filter(g=>g.id===S.grp)[0]||G[0];if(!cur)return;S.grp=cur.id;
    if(!cur.cats.some(c=>c.id===S.cat))S.cat=cur.cats[0].id;
    let h=head('i-extras',t('extras'),t('extrasSub'))+'<div class="gtabs" id="exgtabs">'+G.map(g=>{const k=grpCount(g);return '<button class="gtab'+(g.id===S.grp?' on':'')+'" aria-pressed="'+(g.id===S.grp)+'" data-act="grp" data-v="'+g.id+'">'+esc(t('grp_'+g.id))+(k?'<span class="ct" style="margin-left:2px;background:#000;color:#fff;min-width:15px;height:15px;border-radius:8px;display:grid;place-items:center;font-size:9.5px;padding:0 4px">'+k+'</span>':'')+'</button>'}).join('')+'</div>'
      +'<div class="chips" id="catchips" style="margin-bottom:10px">'+catChips()+'</div>';
    pg.innerHTML=h+'<div class="tbar">'+teleportSwitch()+'<input class="search" id="cq" placeholder="'+esc(t('search'))+'" data-inp="eq" value="'+esc(S.eq)+'">'+toolbar()+'<span class="sub" id="ccount" style="margin:0"></span></div><div class="igrid d-'+S.dens+'" id="cgrid"><div class="empty">'+esc(t('loading'))+'</div></div>';
    return loadCategory();
  };
  if(S.cats.length)return build();return cham.get_catalog().then(s=>{S.cats=J(s)||[];if(S.page==='extras')return build()});
}
function drawCat(direction=0){
  stopPreview();
  const g=$('cgrid');if(!g||S.page!=='extras')return;S.rt++;
  cancelBatch();releaseGrid(g);g.inert=false;
  g.classList.remove('screens');g.style.gridTemplateRows='';
  const courier=S.cat==='courier_effects',team=S.cat==='team_teleports';
  g.classList.toggle('effect-grid',courier||team);
  g.classList.toggle('team-grid',team);
  g.parentNode.querySelector('.tbar').classList.toggle('effects-only',courier||team);
  // Reopening the same unfiltered screen list does not change its sort order.
  const reuse=S.cat==='loadings'&&!S.eq;
  const list=reuse&&S.screenOrder?.source===S.catItems&&S.screenOrder.sort===S.sort
    ?S.screenOrder.items:prepare(S.catItems,S.eq);
  if(reuse)S.screenOrder={source:S.catItems,sort:S.sort,items:list};
  if(courier){
    const order=['Air','Ambience','Aura'];
    const rank=x=>x.name.startsWith('Ghostly ')?'zz':x.name.split(' ')[0];
    list.sort((a,b)=>rank(a).localeCompare(rank(b))||order.indexOf(a.name.split(' ')[1])-order.indexOf(b.name.split(' ')[1]));
  }
  Motion.changeGrid(g,direction);
  const cc=$('ccount');if(cc)cc.textContent=list.length+' / '+S.catItems.length;
  g.innerHTML='';
  if(!list.length){g.innerHTML=S.catItems.length?emptyState('i-search','noItems','noItemsD'):emptyState('i-box','catEmpty','catEmptyD');return}
  fillGrid(g,list,'cat:'+S.cat);
}
