/* ================= prismatic colour picker ================= */
/* five rows of six, each row one family: fire, nature, water, magic, shades - so the eye finds
   a colour instead of scanning a random rainbow (the old flat list was exactly that) */
const GEM_PALETTE=[
  ['#ff3b30','#ff7a1a','#ffb300','#f5d90a','#b45309','#7c2d12'],
  ['#84cc16','#22c55e','#10b981','#14b8a6','#0d9488','#065f46'],
  ['#22d3ee','#38bdf8','#3b82f6','#4f46e5','#6366f1','#312e81'],
  ['#a78bfa','#a855f7','#d946ef','#ec4899','#f43f5e','#9f1239'],
  ['#ffffff','#e4e4e7','#a1a1aa','#52525b','#27272a','#0a0a0a']
];
const ACT_RU={IDLE:'стойка',RUN:'бег',ATTACK:'атака',CAST:'каст',DEATH:'смерть',TAUNT:'насмешка',ABILITY:'способность',SPAWN:'появление',LOADOUT:'экипировка',VICTORY:'победа',TELEPORT:'телепорт',CHANNEL:'каналинг',IDLE_RARE:'редкая стойка',ATTACK_EVENT:'событие атаки',CAST_ABILITY_1:'каст 1-й',CAST_ABILITY_2:'каст 2-й',CAST_ABILITY_3:'каст 3-й',CAST_ABILITY_4:'каст 4-й'};
const actName=a=>{if(a==='ALL')return t('kinAll');const k=String(a).replace(/^ACT_DOTA_/i,'');const ru=ACT_RU[k.toUpperCase()];if(LANG==='ru'&&ru)return ru;return k.toLowerCase().replace(/_/g,' ')};
function customColorCard(){
  const gc=(S.active.gem_colors||{})[S.cur];
  const col=gc?('rgb('+gc[0]+','+gc[1]+','+gc[2]+')'):'';
  const hex=gc?('#'+gc.map(x=>('0'+Math.round(x).toString(16)).slice(-2)).join('')):'#38bdf8';
  const sets=S.catalog&&S.catalog.gem_sets;
  const sub=(sets&&sets.length>1)?t('gemSetsNote',{list:sets.join(', ')}):t('customColorSub');
  return '<div class="ccard'+(gc?' sel':'')+'" data-act="gemcolor" style="color:'+col+'">'
    +'<div class="big" style="background:'+(gc?col:'conic-gradient(from 20deg,#ff4a3c,#ffb300,#22c55e,#38bdf8,#8b5cf6,#ec4899,#ff4a3c)')+'"></div>'
    +'<div class="grow"><div class="tt">'+esc(t('customColor'))+(gc?' <span style="color:'+col+'">'+hex.toUpperCase()+'</span>':'')+'</div><div class="ss">'+esc(sub)+'</div></div>'
    +'<div class="tick"><svg class="i sm" viewBox="0 0 24 24"><path d="M4.5 12.5l5 5 10-11"/></svg></div></div>';
}
let _cp={h:200,s:.9,v:.9,hero:''};
function hsv2rgb(h,s,v){const c=v*s,x=c*(1-Math.abs((h/60)%2-1)),m=v-c;let r,g,b;
  if(h<60)[r,g,b]=[c,x,0];else if(h<120)[r,g,b]=[x,c,0];else if(h<180)[r,g,b]=[0,c,x];
  else if(h<240)[r,g,b]=[0,x,c];else if(h<300)[r,g,b]=[x,0,c];else[r,g,b]=[c,0,x];
  return [Math.round((r+m)*255),Math.round((g+m)*255),Math.round((b+m)*255)];
}
function rgb2hex(c){return '#'+c.map(x=>('0'+Math.round(x).toString(16)).slice(-2)).join('')}
function hex2rgb(s){const m=/^#?([0-9a-f]{6})$/i.exec((s||'').trim());if(!m)return null;const n=parseInt(m[1],16);return[(n>>16)&255,(n>>8)&255,n&255]}
function rgb2hsv(r,g,b){r/=255;g/=255;b/=255;const mx=Math.max(r,g,b),mn=Math.min(r,g,b),d=mx-mn;let h=0;
  if(d){if(mx===r)h=((g-b)/d)%6;else if(mx===g)h=(b-r)/d+2;else h=(r-g)/d+4;h*=60;if(h<0)h+=360}
  return [h,mx?d/mx:0,mx]}
function cpaint(){
  const c=hsv2rgb(_cp.h,_cp.s,_cp.v),hex=rgb2hex(c);
  const sv=$('cpSv');sv.style.setProperty('--ch',_cp.h);
  $('cpKnob').style.left=(_cp.s*100)+'%';$('cpKnob').style.top=((1-_cp.v)*100)+'%';
  $('cpHKnob').style.left=(_cp.h/360*100)+'%';
  $('cpKnob').style.background=hex;$('cpHKnob').style.background=hex;
  const sw=$('cpSw');sw.style.background=hex;sw.style.color=hex;sw.style.boxShadow='0 0 14px -2px '+hex;
  if(document.activeElement!==$('cpHex'))$('cpHex').value=hex.slice(1).toUpperCase();
  // the palette swatch that IS the current colour gets a ring, so a picked colour is findable later
  const hx=hex.toLowerCase();
  document.querySelectorAll('#cpPal .pal').forEach(p=>p.classList.toggle('on',p.getAttribute('data-hx')===hx));
  _cp.rgb=c;
}
function openGemPicker(hero){
  _cp.hero=hero;
  const cur=(S.active.gem_colors||{})[hero];
  if(cur)_cp.h=rgb2hsv(cur[0],cur[1],cur[2]);else _cp={h:200,s:.85,v:.9,hero:hero};
  $('cpTitle').textContent=t('pickColor');
  $('cpOk').innerHTML=ic('i-apply','sm')+esc(t('applyColor'));
  $('cpEye').title=t('pipette');
  $('cpPal').innerHTML=GEM_PALETTE.map(row=>'<div class="prow">'+row.map(hx=>'<div class="pal" data-hx="'+hx+'" title="'+hx.toUpperCase()+'" style="background:'+hx+'"></div>').join('')+'</div>').join('');
  $('cpick').classList.add('on');cpaint();
}
function closeGemPicker(){$('cpick').classList.remove('on')}
function cpDrag(el,f){
  let on=false;
  const move=e=>{if(!on)return;const r=el.getBoundingClientRect();f(r,e)};
  el.addEventListener('pointerdown',e=>{on=true;try{el.setPointerCapture(e.pointerId)}catch(_){}e.preventDefault();move(e)});
  el.addEventListener('pointermove',move);
  el.addEventListener('pointerup',()=>on=false);
  el.addEventListener('pointercancel',()=>on=false);
  el.addEventListener('lostpointercapture',()=>on=false);
}
cpDrag($('cpSv'),(r,e)=>{const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;_cp.s=Math.max(0,Math.min(1,x));_cp.v=Math.max(0,Math.min(1,1-y));cpaint()});
cpDrag($('cpHue'),(r,e)=>{const x=(e.clientX-r.left)/r.width;_cp.h=Math.max(0,Math.min(359.9,x*360));cpaint()});
$('cpHex').addEventListener('input',()=>{const c=hex2rgb($('cpHex').value);if(c){const h=rgb2hsv(c[0],c[1],c[2]);_cp.h=h[0];_cp.s=h[1];_cp.v=h[2];cpaint()}});
$('cpPal').addEventListener('click',e=>{const p=e.target.closest('.pal');if(!p)return;const c=hex2rgb(p.getAttribute('data-hx'));const h=rgb2hsv(c[0],c[1],c[2]);_cp.h=h[0];_cp.s=h[1];_cp.v=h[2];cpaint()});
$('cpEye').addEventListener('click',async()=>{
  try{const ED=window.EyeDropper||window.EyeDropper;if(!ED)throw 0;
    const res=await new ED().open();const c=hex2rgb(res.sRGBHex);if(c){const h=rgb2hsv(c[0],c[1],c[2]);_cp.h=h[0];_cp.s=h[1];_cp.v=h[2];cpaint()}
  }catch(err){toast(t('pipetteNA'),'err')}
});
$('cpOk').addEventListener('click',()=>{
  const c=_cp.rgb||hsv2rgb(_cp.h,_cp.s,_cp.v);
  cham.set_gem_color(_cp.hero,c.join(',')).then(ok=>{if(!ok)toast(t('noArcanaColor'),'err');else{toast(t('colorSet'));closeGemPicker();afterChange()}});
});
$('cpick').addEventListener('click',e=>{if(e.target===$('cpick'))closeGemPicker()});
