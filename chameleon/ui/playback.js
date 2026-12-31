/* ================= apply progress card ================= */
const STAGES=['scan','build','resources','extras','write','register'],STN={scan:'stScan',build:'stBuild',resources:'stResources',extras:'stExtras',write:'stWrite',register:'stRegister'};
let povTimer=0,povHide=0,povFrame=0,povPending=null,povStage='',povPercent=-1;
function povSteps(cur,done){
  const ci=STAGES.indexOf(cur);
  $('povs').innerHTML=STAGES.map((x,i)=>'<div class="st'+(done||i<ci?' done':(i===ci?' act':''))+'"><i></i>'+esc(t(STN[x]))+'</div>').join('');
}
function povSet(pct){
  const p=Math.max(0,Math.min(100,pct));
  if(p===povPercent)return;
  povPercent=p;
  $('povp').textContent=Math.round(p)+'%';$('povb').style.width=Math.max(2,p)+'%';
  $('povring').style.strokeDashoffset=String(201.06*(1-p/100));
  $('pfill').style.width=Math.max(2,p)+'%';
}
function cancelProgressFrame(){
  if(povFrame)cancelAnimationFrame(povFrame);
  povFrame=0;povPending=null;
}
function onProgress(pct,stage,detail){
  if(stage!==povStage||pct===100){
    cancelProgressFrame();drawProgress(pct,stage,detail);return;
  }
  povPending=[pct,stage,detail];
  if(!povFrame)povFrame=raf(()=>{
    const update=povPending;povFrame=0;povPending=null;
    if(update)drawProgress(...update);
  });
}
function drawProgress(pct,stage,detail){
  const o=$('pov');
  if(!o.classList.contains('on')||o.classList.contains('done')){
    clearTimeout(povHide);S.t0=Date.now();o.classList.remove('done','err');o.classList.add('on');clearInterval(povTimer);
    povTimer=setInterval(()=>{$('povtm').textContent=t('elapsed')+' '+((Date.now()-S.t0)/1000).toFixed(1)+'s'},200)}
  if(stage!==povStage){
    povStage=stage;
    const stepN=Math.max(0,STAGES.indexOf(stage))+1;
    $('povt').textContent=t('building')+' · '+t('stepOf',{n:stepN,m:STAGES.length});
    povSteps(stage,false);
  }
  const text=detail||t('working');
  for(const id of ['povd','ptxt'])if($(id).textContent!==text)$(id).textContent=text;
  povSet(pct);
}
function povFinish(ok,problems=0){
  cancelProgressFrame();povStage='';povPercent=-1;
  const o=$('pov');clearInterval(povTimer);o.classList.add('done');if(!ok||problems)o.classList.add('err');
  $('povt').textContent=t(problems?'buildPartial':ok?'buildDone':'buildFail');
  if(problems)$('povd').textContent=t('someNotApplied',{n:problems});
  if(ok){povSet(100);povSteps('register',true)}
  $('povtm').textContent=t('elapsed')+' '+((Date.now()-S.t0)/1000).toFixed(1)+'s';
  clearTimeout(povHide);
  povHide=setTimeout(()=>o.classList.remove('on'),ok&&!problems?1900:4200);
}
function progress(msg){
  $('ptxt').textContent=msg;
  if(/^(Error|Failed)/.test(msg)){$('povd').textContent=msg}
}

let previewId=0;
function voiceCatalog(){
  return S.page==='extras' && isVoicePack('cat:'+S.cat);
}
function nextVoiceLine(){
  const name=$('nextLine')?.dataset.n;
  if(!name||!voiceCatalog())return;
  const play=$('cgrid')?.querySelector('.play[data-n="'+CSS.escape(name)+'"]');
  if(play && play.closest('.card')?.dataset.ctx==='cat:'+S.cat)preview(play,name,true);
}
function showVoicePosition(name,position,total){
  if(!$('voiceStrip')){
    $('ccount').insertAdjacentHTML('beforebegin','<div class="voice-strip" id="voiceStrip"><span class="wave" aria-hidden="true"><i></i><i></i><i></i><i></i></span><span id="voiceProgress" aria-live="polite"></span><button class="btn" data-act="nextLine" id="nextLine">'+esc(t('voiceNext'))+ic('i-back','sm')+'</button></div>');
  }
  $('voiceStrip').classList.add('playing');
  $('voiceProgress').textContent=t('voiceCount',{position,total});
  $('nextLine').dataset.n=name;
}
function stopPreview(keepPosition=false){
  previewId++;
  cancelPageRequest('preview');
  const strip=$('voiceStrip');
  if(strip){
    if(keepPosition && voiceCatalog())strip.classList.remove('playing');
    else strip.remove();
  }
  if(S._aud){
    const audio=S._aud;S._aud=null;
    audio.onended=null;audio.onerror=null;
    audio.pause();audio.removeAttribute('src');audio.load();
  }
  document.querySelectorAll('.play.on').forEach(el=>{
    el.classList.remove('on');el.setAttribute('aria-pressed','false');el.innerHTML=ic('i-play','sm');
  });
}
async function preview(btn,name,next=false){
  const voice=voiceCatalog() && btn.closest('.card')?.dataset.ctx==='cat:'+S.cat;
  if(next && (!voice || $('nextLine')?.dataset.n!==name))return;
  const wasPlaying=btn.classList.contains('on');
  stopPreview(voice && (next||wasPlaying));
  if(wasPlaying&&!next)return;
  const id=previewId;
  btn.classList.add('on');btn.setAttribute('aria-pressed','true');
  btn.innerHTML='<svg class="i sm" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor"/></svg>';
  try{
    const d=J(await pageData('preview',name));
    if(id!==previewId||!btn.isConnected)return;
    if(!d)throw new Error('preview');
    const hasLines=voice && Number.isInteger(d.total) && Number.isInteger(d.position)
      && d.position>0 && d.position<=d.total;
    if(hasLines)showVoicePosition(name,d.position,d.total);
    else $('voiceStrip')?.remove();
    const audio=S._aud=new Audio('data:'+d.mime+';base64,'+d.b64);
    audio.volume=.6;
    audio.onended=()=>{if(id===previewId)stopPreview(hasLines)};
    await audio.play();
  }catch(e){
    if(id!==previewId)return;
    stopPreview();
    toast(t(e.name==='NotAllowedError'?'previewBlocked':e.message==='preview'?'noPreview':'previewFailed'),'err');
  }
}
