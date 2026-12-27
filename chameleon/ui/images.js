/* ================= icons (lazy) ================= */
let io=null;
function ph(kind,it,cls,over){
  if(kind==='item'&&it.presentation){
    const text=it.presentation==='text'?'<span class="unavailable">'+esc(t('noArt'))+'</span>':'';
    return '<div class="ph artless">'+text+(over||'')+'</div>';
  }
  let key,data;
  if(kind==='hero'||kind==='heroPortrait'){key=(kind==='heroPortrait'?'hero_portrait_':'hero_')+it.name.replace('npc_dota_hero_','');data=' data-kind="'+(kind==='heroPortrait'?'heroPortrait':'hero')+'" data-n="'+esc(it.name)+'"'}
  else{key=it.is_kinetic?'item_kinetic_gem_icon':'item_'+(it.item_id!=null?it.item_id:String(it.name).replace(/[^a-zA-Z0-9_]/g,'_'));data=' data-kind="item" data-n="'+esc(it.name)+'" data-path="'+esc(it.icon_path||'')+'"'}

  const imgClass=kind==='heroPortrait'?' class="hero-art-img"':'';
  return '<div class="ph '+(cls||'')+'"><span class="ini">'+esc(initials(it.display_name||it.name))+'</span><img'+imgClass+' data-ik="'+esc(key)+'"'+data+' alt="">'+(over||'')+'</div>';
}
// Limit the number of QWebChannel calls and image decodes in any one frame.
const iconQueue=new Set();
const awaitingIcons=new Map();
let iconFrame=0,iconGeneration=0;
function forgetIcon(img,dropped){
  iconQueue.delete(img);
  const key=img.dataset.ik,waiting=awaitingIcons.get(key);
  if(!waiting||!waiting.delete(img))return;
  if(!waiting.size){awaitingIcons.delete(key);dropped?.add(key)}
}
function releaseGrid(root){
  if(!root)return;
  const dropped=new Set();
  root.querySelectorAll('img[data-q]:not([src])').forEach(img=>{
    io?.unobserve(img);forgetIcon(img,dropped);
  });
  if(dropped.size)cham.discard_icon_requests([...dropped]);
}
function drainIcons(){
  iconFrame=0;
  let left=8;
  for(const img of iconQueue){
    iconQueue.delete(img);
    if(!img.isConnected||img.hasAttribute('src'))continue;
    const key=img.dataset.ik;
    if(!awaitingIcons.has(key))awaitingIcons.set(key,new Set());
    awaitingIcons.get(key).add(img);
    fetchIcon(img);
    if(--left===0)break;
  }
  if(iconQueue.size)iconFrame=raf(drainIcons);
}
function lazy(root){
  if(!io)io=new IntersectionObserver(entries=>{
    const dropped=new Set();
    for(const entry of entries){
      const img=entry.target;
      if(!img.isConnected||!entry.isIntersecting)forgetIcon(img,dropped);
      else if(!img.hasAttribute('src'))iconQueue.add(img);
    }
    if(dropped.size)cham.discard_icon_requests([...dropped]);
    if(iconQueue.size&&!iconFrame)iconFrame=raf(drainIcons);
  },{rootMargin:'180px'});
  (root||document).querySelectorAll('img[data-ik]:not([src]):not([data-q])').forEach(img=>{
    img.dataset.q='1';
    const cached=S.icons[img.dataset.ik];
    if(cached)showIcon(img,cached,true);
    else io.observe(img);
  });
}
function showIcon(img,b64,cached=false){
  io?.unobserve(img);forgetIcon(img);
  img.decoding='async';
  if(img.dataset.kind==='art'){
    img.classList.toggle('cached',cached);
    img.onload=()=>img.classList.add('loaded');
  }else{
    img.parentNode?.classList.toggle('cached',cached);
    img.onload=()=>img.parentNode?.classList.add('loaded');
  }
  img.src='data:image/png;base64,'+b64;
}
const _iconOrder=[];
function keepIcon(k,b64){                        // a long session scrolls past thousands of items:
  if(!(k in S.icons)){_iconOrder.push(k);          // bound the encoded picture cache
    if(_iconOrder.length>1000)_iconOrder.splice(0,100).forEach(old=>{delete S.icons[old]})}
  S.icons[k]=b64}
function fetchIcon(img){
  const k=img.dataset.ik,generation=iconGeneration;
  if(S.icons[k]){showIcon(img,S.icons[k]);return}
  const {kind,n,path}=img.dataset;
  let p;
  switch(kind){
    case 'art':p=cham.get_home_art(n);break;
    case 'hero':p=cham.get_hero_icon(n,128);break;
    case 'heroPortrait':p=cham.get_hero_portrait_icon(n,256);break;
    default:p=cham.get_item_icon(n,path||'',256);
  }
  p.then(b=>{if(b&&generation===iconGeneration&&img.isConnected){keepIcon(k,b);showIcon(img,b)}});
}
function onIconReady(key,b64){
  if(!b64)return;
  keepIcon(key,b64);
  const waiting=awaitingIcons.get(key);
  awaitingIcons.delete(key);
  waiting?.forEach(img=>{if(img.isConnected&&!img.hasAttribute('src'))showIcon(img,b64)});
}
function resetIcons(){iconGeneration++;iconQueue.clear();awaitingIcons.clear();io?.disconnect();S.icons={};_iconOrder.length=0;document.querySelectorAll('img[data-ik]').forEach(i=>{i.removeAttribute('src');i.removeAttribute('data-q');i.classList.remove('loaded','cached');i.parentNode.classList.remove('loaded')});lazy(document)}
