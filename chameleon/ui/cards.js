/* ================= cards / grids ================= */
let RARITY_COLORS_ON=false;
const rc=it=>{const M=RARITY_COLORS_ON?RAR_COLORS:RAR_MONO;let r=String(it.rarity||'').replace('rarity_','').toLowerCase();if(it.is_arcana)r='arcana';return 'var('+(M[r]||'--r-common-mono')+')'};
const effectTones={Corp:'#757575',Exort:'#db5d58',Flam:'#f29c56',Wex:'#e5c25e',Vas:'#65b788',Quas:'#6399ed',Por:'#ad83e5',Sanct:'#e2e5e9',Naked:'#bba395',Ghostly:'#67c6b6'};
function effectButton(it,ctx,i){
  const team=it.presentation==='team_teleports',n=esc(it.name),selected=isSel(it.name),tone=effectTones[it.name.split(' ')[0]]||'#aaa';
  const label=esc(team?it.display_name:nameOf(it));
  return '<div class="effect-choice'+(team?' team-choice':'')+(selected?' sel':'')+'" data-n="'+n+'" style="--tone:'+tone+';--seq:'+Math.min(i,8)+'">'
    +'<button class="choice-name" aria-pressed="'+selected+'" data-act="pick" data-n="'+n+'" data-ctx="'+esc(ctx)+'">'+label+'</button>'
    +'<button class="star'+(S.favs[it.name]?' on':'')+'" data-act="fav" title="'+esc(t('addFav'))+'" aria-label="'+esc(t('addFav'))+'" data-n="'+n+'">'+ic('i-star','sm')+'</button></div>';
}
const isVoicePack=ctx=>ctx==='cat:announcers'||ctx==='cat:mega_kills';
function card(it,ctx,i){
  const sel=isSel(it.name),voice=isVoicePack(ctx);
  const snd=voice||ctx==='cat:music'?'<button type="button" class="play" aria-pressed="false" data-act="preview" data-n="'+esc(it.name)+'" title="'+esc(t(voice?'sampleVoice':'preview'))+'">'+ic('i-play','sm')+'</button>':'';
  if(it.presentation==='courier_effects'||it.presentation==='team_teleports')return effectButton(it,ctx,i);
  const tag=it.is_arcana?'<span class="tag arc">'+esc(t('arcana').toUpperCase())+'</span>':(it.is_persona?'<span class="tag">'+esc(t('persona').toUpperCase())+'</span>':(it.is_kinetic?'<span class="tag">'+esc(t('kineticTag'))+'</span>':''));
  let styles='';
  if(it.styles&&it.styles.length>1){
    const cur=(S.active.styles||{})[it.name];
    styles='<div class="styles">'+it.styles.map((s,ix)=>{const on=cur!=null?String(cur)===String(s.id):ix===0;return '<span class="chip'+(on&&sel?' on':'')+'" data-act="style" data-n="'+esc(it.name)+'" data-s="'+s.id+'" data-ctx="'+esc(ctx)+'">'+esc(s.name||('Style '+(ix+1)))+'</span>'}).join('')+'</div>';
  }
  const rar=String(it.rarity||'').replace('rarity_','');
  const kinLine=it.is_kinetic?('<div class="m">'+esc((it.activities||[]).map(actName).join(' · '))+((it.carriers&&it.carriers.length)?esc(t('kinRides',{list:it.carriers.map(x=>x.item).join(', ')})):'')+'</div>'):'';
  return '<div role="button" tabindex="0" title="'+esc(nameOf(it))+'" class="card'+(sel?' sel':'')+(i>=40?' late':'')+'" style="--i:'+Math.min(i||0,18)+';--rc:'+rc(it)+'" data-act="pick" data-n="'+esc(it.name)+'" data-ctx="'+esc(ctx)+'">'
   +ph('item',it,'','<span class="acts'+(snd?' paired':'')+'">'+snd+'<button type="button" class="star'+(S.favs[it.name]?' on':'')+'" data-act="fav" data-n="'+esc(it.name)+'" title="'+esc(t('addFav'))+'">'+ic('i-star','sm')+'</button></span>'+'<span class="tick">'+CHECK+'</span>'+tag)+'<div class="bar"></div>'
   +'<div class="info"><div class="t">'+(it.gem_color?'<i class="gdot" style="background:rgb('+esc(it.gem_color)+')"></i>':'')+esc(nameOf(it))+'</div>'+(kinLine||(rar&&!it.is_kinetic?'<div class="m">'+esc(rar)+'</div>':''))+styles+'</div></div>';
}
/* fills a grid in small frames so a 600-card tab never blocks the UI */
function settle(el){if(el.dataset.painted)el.classList.add('settled');else{el.dataset.painted='1';setTimeout(()=>el.classList.add('settled'),1200)}}
let nextBatch=null,screenGrid=null;
function cancelBatch(){
  nextBatch?.disconnect();nextBatch=null;
  screenGrid?.stop();screenGrid=null;
}
// Loading screens have a uniform image ratio and at most two lines of text.
// Keep the full scrollbar, with a few rows of overscan for scrolling and Tab.
function windowScreens(grid,items,ctx){
  const page=grid.closest('.page'),mounted=new Map();
  let frame=0,cols=0,layout='',offsets=[];
  grid.classList.add('screens');
  function insert(i,before){
    const template=document.createElement('template');
    template.innerHTML=card(items[i],ctx,i);
    const node=template.content.firstElementChild;
    grid.insertBefore(node,before);
    mounted.set(i,node);
    return node;
  }
  function paint(){
    frame=0;
    if(!grid.isConnected||!grid.clientWidth)return;
    // A resize can arrive before setDens applies its CSS class on the next frame.
    const key=grid.clientWidth+':'+[...grid.classList].find(c=>c.startsWith('d-'));
    if(layout!==key){
      layout=key;
      // Measure one regular card and the uncommon rows that have style chips.
      // An isolated grid prevents stale column positions from affecting a resize.
      const probe=grid.cloneNode(false);
      probe.removeAttribute('id');
      probe.style.cssText='position:absolute;visibility:hidden;width:'+grid.clientWidth+'px';
      const samples=[],regular=items.findIndex(x=>!(x.styles?.length>1));
      if(regular>=0)samples.push(regular);
      items.forEach((x,i)=>{if(x.styles?.length>1)samples.push(i)});
      probe.innerHTML=samples.map(i=>card(items[i],ctx,i)).join('');
      for(const node of probe.children)node.style.gridColumn='1';
      page.append(probe);
      const style=getComputedStyle(probe);
      cols=style.gridTemplateColumns.split(' ').length;
      const gap=parseFloat(style.rowGap);
      const heights=Array(Math.ceil(items.length/cols)).fill(probe.firstElementChild.offsetHeight);
      samples.forEach((i,j)=>{
        const row=Math.floor(i/cols);
        heights[row]=Math.max(heights[row],probe.children[j].offsetHeight);
      });
      probe.remove();
      let top=0;
      offsets=heights.map(h=>{const y=top;top+=h+gap;return y});
      grid.style.gridTemplateRows=heights.join('px ')+'px';
    }
    const y=page.scrollTop-grid.offsetTop;
    let first=0,last=offsets.length;
    while(first+1<last&&offsets[first+1]<y)first++;
    while(last>first+1&&offsets[last-1]>y+page.clientHeight)last--;
    const start=Math.max(0,first-3)*cols;
    const end=Math.min(items.length,(last+3)*cols);
    let before=null;
    for(const [i,node] of mounted){
      if(i>=start&&i<end)continue;
      if(node.contains(document.activeElement)){
        if(i>=end)before=node;
        node.style.gridRowStart=1+Math.floor(i/cols);
        node.style.gridColumnStart=1+i%cols;
      }else{
        releaseGrid(node);node.remove();mounted.delete(i);
      }
    }
    for(let i=end-1;i>=start;i--){
      const node=mounted.get(i)||insert(i,before);
      node.style.gridRowStart=1+Math.floor(i/cols);
      node.style.gridColumnStart=1+i%cols;
      before=node;
    }
    lazy(grid,true);
  }
  function schedule(){if(!frame)frame=raf(paint)}
  const observer=new ResizeObserver(schedule);
  observer.observe(page);observer.observe(grid);
  page.addEventListener('scroll',schedule,{passive:true});
  screenGrid={schedule,stop(){
    observer.disconnect();page.removeEventListener('scroll',schedule);
    if(frame)cancelAnimationFrame(frame);
  }};
  if(grid.clientWidth){
    paint();
  }else{
    // Navigation reveals a hidden page only after rendering. Supply the first
    // batch immediately, then reuse its nodes when ResizeObserver has a width.
    const batch=document.createElement('template');
    batch.innerHTML=items.slice(0,36).map((item,i)=>card(item,ctx,i)).join('');
    Array.from(batch.content.children).forEach((node,i)=>mounted.set(i,node));
    lazy(batch.content,true);
    grid.append(batch.content);
  }
}
function fillGrid(el,items,ctx){
  settle(el);
  if(ctx==='cat:loadings'&&items.length>=240&&items.filter(x=>x.styles?.length>1).length<40){
    windowScreens(el,items,ctx);
    return;
  }
  const tok=S.rt;let i=0;const CH=36;
  (function step(){
    if(tok!==S.rt||!el.isConnected)return;
    const end=Math.min(items.length,i+CH);let h='';
    for(;i<end;i++){
      const it=items[i];
      h+=card(it,typeof ctx==='function'?ctx(it):ctx,i);
    }
    const batch=document.createElement('template');
    batch.innerHTML=h;
    lazy(batch.content,items.length>=240);
    el.append(batch.content);
    if(i>=items.length)return;
    if(items.length<240||i<72){raf(step);return}
    // A long list of loading screens grows only when its last rows are near the viewport.
    const more=new IntersectionObserver(entries=>{
      if(!entries.some(x=>x.isIntersecting))return;
      more.disconnect();
      if(nextBatch===more)nextBatch=null;
      raf(step);
    },{root:el.closest('.page'),rootMargin:'500px 0px'});
    nextBatch=more;
    more.observe(el.lastElementChild);
  })();
}
const itemOrder=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
function prepare(list,q){
  const ql=(q||'').trim().toLowerCase();
  let out=ql?list.filter(x=>nameOf(x).toLowerCase().includes(ql)||x.display_name?.toLowerCase().includes(ql)||x.name?.toLowerCase().includes(ql)||x.aliases?.some(a=>a.toLowerCase().includes(ql))):list.slice();
  const az=(a,b)=>itemOrder.compare(nameOf(a),nameOf(b));
  const rk=x=>{const r=String(x.rarity||'').replace('rarity_','').toLowerCase();return x.is_arcana?7:(RANK[r]||0)};
  if(S.sort==='rarity')out.sort((a,b)=>rk(b)-rk(a)||az(a,b));
  else out.sort(az);
  return out;
}
const toolbar=()=>'<select class="sm" data-act="sort"><option value="az"'+(S.sort==='az'?' selected':'')+'>'+esc(t('sortAz'))+'</option><option value="rarity"'+(S.sort==='rarity'?' selected':'')+'>'+esc(t('sortRarity'))+'</option></select>'
  +'<div class="seg sm densSeg" role="group" aria-label="'+esc(t('cardSize'))+'">'+['s','m','l'].map(d=>
    '<button class="s'+(S.dens===d?' on':'')+'" aria-pressed="'+(S.dens===d)+'" title="'+esc(t('cardSize_'+d))+'" data-act="dens" data-v="'+d+'">'+d.toUpperCase()+'</button>').join('')+'</div>'
  ;
function setDens(d){
  if(S.dens===d)return;
  S.dens=d;
  for(const x of document.querySelectorAll('.page.on .densSeg .s')){
    x.classList.toggle('on',x.dataset.v===d);x.setAttribute('aria-pressed',String(x.dataset.v===d));
  }
  raf(()=>document.querySelectorAll('.page.on .igrid').forEach(g=>{g.classList.remove('d-s','d-m','d-l');g.classList.add('d-'+d);screenGrid?.schedule()}));
  cham.set_option('ui_density',d);
}
function pick(name,ctx){
  if(isSel(name)){
    const keys=keysFor(name);
    keys.forEach((key,i)=>cham.remove_override(key,i===keys.length-1?afterChange:()=>{}));
    return;
  }
  const [kind,subject]=ctx.split(':');
  const categories={hero:'heroes',taunt:'taunts',gem:'gems',kinetic:'kinetics'};
  if(kind==='cat')cham.apply_skin(subject,'',name,'',afterChange);
  else if(categories[kind])cham.apply_skin(categories[kind],subject,name,'',afterChange);
}
function pickStyle(name,id,ctx){
  cham.apply_style(name,id).then(ok=>{
    if(!ok){toast(t('styleNA'),'err');return}
    if(!isSel(name))pick(name,ctx);else afterChange();
  });
}
