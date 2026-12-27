// One interruptible outgoing surface. The previous frame stays opaque below the
// incoming surface so that the background cannot flash through a crossfade.
const Motion = (() => {
  const tokens=getComputedStyle(document.documentElement);
  const duration=name=>parseFloat(tokens.getPropertyValue('--time-'+name));
  const ease=tokens.getPropertyValue('--ease-enter').trim();
  const running=new Map();
  let outgoing=null, lastSwitch=-Infinity;
  function cancel(node){
    const old=running.get(node);
    if(old){running.delete(node);old.cancel()}
  }
  function play(node,frames,time='control',done=null,delay=0){
    if(!node)return;
    cancel(node);
    if(reduceMotion.matches||!node.animate){done?.();return}
    const anim=node.animate(frames,{duration:typeof time==='number'?time:duration(time),delay,easing:ease,fill:'backwards'});
    running.set(node,anim);
    anim.onfinish=()=>{
      if(running.get(node)!==anim)return;
      running.delete(node);done?.();
    };
  }
  function clear(){
    if(outgoing){cancel(outgoing);outgoing.remove();outgoing=null}
    for(const node of running.keys())if(!node.isConnected||node.classList.contains('page'))cancel(node);
  }
  function park(page){
    clear();
    const y=page.scrollTop;
    const layer=document.createElement('div');
    layer.className=page.className.replace(/\bon\b/,'leaving');layer.inert=true;layer.setAttribute('aria-hidden','true');
    // Move rather than clone decoded images. Never duplicate queryable page ids.
    layer.append(...page.childNodes);
    for(const element of layer.querySelectorAll('[id]'))element.removeAttribute('id');
    page.before(layer);layer.scrollTop=y;outgoing=layer;
  }
  function reveal(page,previous,axis,sign,still){
    const now=performance.now(), fast=now-lastSwitch<150;
    lastSwitch=now;
    const moving=!still&&!reduceMotion.matches;
    if(previous&&previous!==page){
      if(moving)park(previous);else previous.replaceChildren();
      previous.classList.remove('on');
    }
    page.classList.add('on');
    if(!moving||!outgoing){clear();return}
    const layer=outgoing;
    const ms=fast?180:duration('page');
    const move=px=>'translate'+axis+'('+(sign*px)+'px)';
    play(layer,[{transform:'none'},{transform:move(-9)+' scale(.994)'}],ms);
    play(page,[{opacity:0,transform:move(fast?4:axis==='X'?22:14)+' scale(.997)'},
      {opacity:1,transform:move(1),offset:.8},{opacity:1,transform:'none'}],ms,()=>{
      if(layer===outgoing)clear();
    });
    if(!fast){
      const section=page.querySelector('.feature-head,.hgrid,.tbar,.panel,.sel-row');
      if(section)play(section,[{transform:'translateY(6px)'},{transform:'none'}],'panel',null,72);
    }
  }
  function changeGrid(grid,dir=0){
    if(!grid||!grid.isConnected)return;
    const shift=dir?'translateX('+dir*13+'px)':'translateY(5px)';
    play(grid,[{opacity:.52,transform:shift},{opacity:1,transform:'none'}],'filter');
  }
  reduceMotion.addEventListener('change',()=>{
    if(!reduceMotion.matches)return;
    for(const animation of running.values())animation.finish();
  });
  // Measure the on-screen position before interrupting an earlier move. Stretch
  // along travel, then settle to the exact target without timer-based resets.
  function travel(node,axis,to,instant=false){
    const horizontal=axis==='X', target='translate'+axis+'('+to+'px)';
    if(!instant&&node.dataset.pos===String(to))return;
    const start=getComputedStyle(node).transform;
    const xy=new DOMMatrixReadOnly(start==='none'?'':start);
    const from=horizontal?xy.m41:xy.m42;
    const distance=Math.abs(to-from);
    node.style.transform=target;
    node.style.opacity='1';
    const initial=!node.dataset.pos;
    node.dataset.pos=String(to);
    if(instant||initial||distance<1){cancel(node);return}
    const stretch=Math.min(1.24,1.10+distance/1400);
    const grow=horizontal?'scale('+stretch+',.96)':'scale(.955,'+stretch+')';
    play(node,[{transform:start,offset:0},
      {transform:'translate'+axis+'('+(from+(to-from)*.55)+'px) '+grow,offset:.46},
      {transform:target+' scale(1,1)',offset:1}],Math.min(480,335+distance*.3));
  }
  return {clear,park,reveal,changeGrid,play,cancel,travel};
})();
