/* ================= home ================= */
let featuredRequest=0;

function homeBanner(){
  const layers=['crystal_maiden','faceless_void','razor'].map(hero=>
    '<img data-kind="art" data-ik="art_'+hero+'" data-n="'+hero+'" alt="">'
  ).join('');
  return '<section class="hero-banner" aria-labelledby="homeTitle">'
    +'<div class="home-art" aria-hidden="true">'+layers+'</div>'
    +'<div class="home-copy"><h1 id="homeTitle">'+esc(t('homeTitle'))+' <span>'+esc(t('homeLine'))+'</span></h1>'
    +'<button class="btn pri" data-go="extras">'+esc(t('openCatalog'))+ic('i-back','sm')+'</button></div></section>';
}
function stat(page,icon,n,label,id){
  return '<button class="stat" data-go="'+page+'"><span class="stat-icon">'+ic(icon)+'</span><span class="stat-copy"><span class="n" id="'+id+'">'+esc(n)+'</span><span class="l">'+esc(t(label))+'</span></span>'+ic('i-back','sm')+'</button>';
}
function drawFeatured(shuffle=false){
  const g=$('fgrid'),req=++featuredRequest;
  if(!g)return;
  g.classList.remove('recent');
  if(S.shelf==='recent'){
    const recent=recentHeroes();
    if(recent.length){
      releaseGrid(g);g.classList.add('recent');
      g.innerHTML=recent.map(x=>'<button class="fcard" data-act="hero" data-n="'+esc(x.name)+'">'+ph('hero',x)+
        '<div class="cap"><b>'+esc(x.display_name)+'</b></div></button>').join('');
      lazy(g);return;
    }
  }
  const draw=list=>{
    if(req!==featuredRequest||S.page!=='home'||!g.isConnected)return;
    S.featured=list;
    releaseGrid(g);
    g.innerHTML=list.map((x,i)=>{
      S.reg[x.name]=x;
      const rarity=x.is_arcana?t('arcana'):x.is_persona?t('persona'):String(x.rarity||'').replace('rarity_','');
      return '<div class="fcard" tabindex="0" role="button" title="'+esc(nameOf(x))+'" style="--seq:'+i+';--fr:'+rc(x)+'" data-act="featured" data-n="'+esc(x.name)+'">'
        +'<span class="rar">'+esc(rarity.toUpperCase())+'</span>'+ph('item',x)
        +'<div class="cap"><b>'+esc(nameOf(x))+'</b><span>'+esc(x.hero_name||'')+'</span></div></div>';
    }).join('')||emptyState('i-box','noItems','noItemsD');
    lazy(g);
  };
  if(!shuffle&&S.featured.length)draw(S.featured);
  else cham.get_featured().then(data=>draw(J(data)||[]));
}
function recentHeroes(){
  return (S.recent||[]).map(name=>S.heroes.find(x=>x.name===name)).filter(Boolean);
}
function visitHero(name){
  S.recent=[name,...(S.recent||[]).filter(n=>n!==name)].slice(0,12);
  try{localStorage.setItem('chameleon.recent',JSON.stringify(S.recent))}catch{}
}
function chooseShelf(value){
  if(S.shelf===value)return;
  S.shelf=value;
  for(const btn of document.querySelectorAll('.shelf-tab'))btn.setAttribute('aria-pressed',String(btn.dataset.v===value));
  $('shuffle').hidden=value==='recent';
  drawFeatured();
}
function renderHome(){
  if(!S.recent){
    try{const names=JSON.parse(localStorage.getItem('chameleon.recent'));S.recent=Array.isArray(names)?names.slice(0,12):[]}catch{S.recent=[]}
  }
  const recent=recentHeroes().length>0;
  if(!recent||!S.shelf)S.shelf='featured';
  modPill();
  $('p-home').innerHTML=homeBanner()
    +'<div class="home-tools"><div class="stats">'+stat('heroes','i-heroes',S.heroes.length,'statHeroes','statH')
    +stat('extras','i-box',S.itemTotal?S.itemTotal.toLocaleString(LANG):'—','statItems','statI')
    +stat('queue','i-apply',totalSelected(),'statSelected','statSel')+'</div></div>'
    +'<div class="row feature-head"><div class="grow shelf-head">'+(recent?
      ['featured','recent'].map(k=>'<button class="shelf-tab" data-act="shelf" data-v="'+k+'" aria-pressed="'+(k===S.shelf)+'">'+esc(t(k))+'</button>').join(''):
      '<h2>'+esc(t('featured'))+'</h2>')+'</div><button class="btn" id="shuffle" data-act="shuffle"'+(S.shelf==='recent'?' hidden':'')+'>'
    +ic('i-shuffle','sm')+esc(t('shuffle'))+'</button></div><div class="fgrid" id="fgrid"></div>';
  lazy($('p-home').querySelector('.home-art'));
  drawFeatured();
}
