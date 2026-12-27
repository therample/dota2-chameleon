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
  root.querySelectorAll('img[data-q]').forEach(img=>{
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
    const waiting=awaitingIcons.get(key);
    if(waiting){waiting.add(img);continue}
    awaitingIcons.set(key,new Set([img]));
    fetchIcon(img);
    if(--left===0)break;
  }
  if(iconQueue.size)iconFrame=raf(drainIcons);
}
function lazy(root,largeGrid=false){
  if(!io)io=new IntersectionObserver(entries=>{
    const dropped=new Set();
    for(const entry of entries){
      const img=entry.target;
      if(!img.isConnected||!entry.isIntersecting){
        forgetIcon(img,dropped);
        if(img.dataset.recycle&&img.hasAttribute('src')){
          img.onload=null;
          img.removeAttribute('src');
          img.parentNode?.classList.remove('loaded');
        }
      }else if(!img.hasAttribute('src'))iconQueue.add(img);
    }
    if(dropped.size)cham.discard_icon_requests([...dropped]);
    if(iconQueue.size&&!iconFrame)iconFrame=raf(drainIcons);
  },{rootMargin:'180px'});
  (root||document).querySelectorAll('img[data-ik]:not([src]):not([data-q])').forEach(img=>{
    img.dataset.q='1';
    if(largeGrid)img.dataset.recycle='1';
    const cached=!img.dataset.recycle&&cachedIcon(img.dataset.ik);
    if(cached)showIcon(img,cached,true);
    else io.observe(img);
  });
}
function showIcon(img,icon,cached=false){
  if(!img.dataset.recycle)io?.unobserve(img);
  forgetIcon(img);
  img.decoding='async';
  if(img.dataset.kind==='art'){
    img.classList.toggle('cached',cached);
    img.onload=()=>img.classList.add('loaded');
  }else{
    img.parentNode?.classList.toggle('cached',cached);
    img.onload=()=>img.parentNode?.classList.add('loaded');
  }
  img.src=icon.url;
}
// Small object URLs keep large data URIs out of DOM attributes and Chromium's URL cache.
const iconOrder=new Set(),iconBudget=12*1024*1024;
let iconBytes=0;
function cachedIcon(k){
  const value=S.icons[k];
  if(value){iconOrder.delete(k);iconOrder.add(k)}
  return value;
}
function dropIcon(k){
  const icon=S.icons[k];
  URL.revokeObjectURL(icon.url);
  iconBytes-=icon.size;
  delete S.icons[k];iconOrder.delete(k);
}
function keepIcon(k,b64){
  if(S.icons[k])dropIcon(k);
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(b64):Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
  const icon={url:URL.createObjectURL(new Blob([bytes],{type:'image/png'})),size:bytes.length};
  S.icons[k]=icon;iconOrder.add(k);iconBytes+=icon.size;
  while((iconBytes>iconBudget&&iconOrder.size>1)||iconOrder.size>600)dropIcon(iconOrder.values().next().value);
  return icon;
}
function fetchIcon(img){
  const k=img.dataset.ik,generation=iconGeneration;
  const cached=cachedIcon(k);
  if(cached){showIcon(img,cached,true);return}
  const {kind,n,path}=img.dataset;
  let p;
  switch(kind){
    case 'art':p=cham.get_home_art(n);break;
    case 'hero':p=cham.get_hero_icon(n,128);break;
    case 'heroPortrait':p=cham.get_hero_portrait_icon(n,256);break;
    default:p=cham.get_item_icon(n,path||'',256);
  }
  p.then(b=>{
    if(b&&generation===iconGeneration&&awaitingIcons.get(k)?.has(img))onIconReady(k,b);
  });
}
function onIconReady(key,b64){
  const waiting=awaitingIcons.get(key);
  awaitingIcons.delete(key);
  if(!b64)return;
  const icon=keepIcon(key,b64);
  waiting?.forEach(img=>{if(img.isConnected&&!img.hasAttribute('src'))showIcon(img,icon)});
}
function resetIcons(){iconGeneration++;iconQueue.clear();awaitingIcons.clear();io?.disconnect();for(const k of iconOrder)dropIcon(k);document.querySelectorAll('img[data-ik]').forEach(i=>{i.removeAttribute('src');i.removeAttribute('data-q');i.classList.remove('loaded','cached');i.parentNode.classList.remove('loaded')});lazy(document)}
