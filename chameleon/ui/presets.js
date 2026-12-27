// The bridge owns preset paths, migration and disk access. Only the displayed
// items get thumbnails, through the same bounded queue as the catalog.
let presetRevision=0;
function askBefore(title,detail,action){
  const dialog=document.createElement('dialog');
  dialog.className='confirm';dialog.setAttribute('aria-labelledby','confirmTitle');
  dialog.innerHTML='<h2 id="confirmTitle">'+esc(t(title))+'</h2><p>'+esc(detail)+'</p>'
    +'<div class="row"><button id="confirmCancel" class="btn" autofocus>'+esc(t('cancel'))+'</button>'
    +'<button id="confirmAccept" class="btn pri">'+esc(t(action))+'</button></div>';
  document.body.append(dialog);
  return new Promise(resolve=>{
    let closing=false;
    const finish=value=>{
      if(closing)return;
      closing=true;
      Motion.play(dialog,[{opacity:1,transform:'none'},{opacity:0,transform:'translateY(6px) scale(.992)'}],
        'control',()=>{dialog.close();dialog.remove();resolve(value)});
    };
    dialog.oncancel=e=>{e.preventDefault();finish(false)};
    dialog.onclick=e=>{if(e.target===dialog)finish(false)};
    $('confirmCancel').onclick=()=>finish(false);
    $('confirmAccept').onclick=()=>finish(true);
    dialog.showModal();
    Motion.play(dialog,[{opacity:0,transform:'translateY(10px) scale(.982)'},{opacity:1,transform:'none'}],'panel');
  });
}
function presetRow(row){
  const key=esc(row.name);
  const icons=row.items.map(it=>{
    const title=esc(nameOf(it));
    const picture=it.presentation||!it.icon_path?'<span class="text-preview">'+title+'</span>':ph('item',it);
    return '<li title="'+title+'" aria-label="'+title+'">'+picture+'</li>';
  }).join('');
  const meta=[row.error?'':t('presetCount')+' · '+row.count,row.extra].filter(Boolean).join('   /   ');
  return '<article class="preset-row"><div class="preset-info"><h3 title="'+key+'">'+key+'</h3>'
    +'<p>'+esc(meta)+'</p></div><ul class="preset-items">'+icons+'</ul>'
    +'<div class="preset-actions"><button class="btn" data-act="pload" data-n="'+key+'"'+(row.error?' disabled':'')+'>'
    +esc(t('load'))+'</button><button class="btn" data-act="pdel" title="'+esc(t('deletePreset'))+'" aria-label="'
    +esc(t('deletePreset')+' '+row.name)+'" data-n="'+key+'">'+ic('i-trash','sm')+'</button></div></article>';
}
async function renderPresets(){
  const rev=++presetRevision;
  const rows=J(await cham.get_preset_summaries());
  if(rev!==presetRevision||S.page!=='presets')return;
  const pg=$('p-presets');
  releaseGrid(pg);
  pg.innerHTML=head('i-preset',t('presets'),t('presetsSub'))
    +'<form id="presetForm"><input class="search" id="pn" maxlength="80" autocomplete="off" placeholder="'+esc(t('presetName'))+'" aria-label="'+esc(t('presetName'))+'">'
    +'<button type="submit" class="btn pri" data-act="psave">'+ic('i-preset','sm')+esc(t('saveCurrent'))+'</button></form>'
    +(!rows?emptyState('i-preset','loadError','retryHint'):rows.length?rows.map(presetRow).join(''):emptyState('i-preset','noPresets'));
  $('presetForm').onsubmit=e=>{e.preventDefault();runPreset(e.currentTarget.querySelector('button'),'psave')};
  lazy(pg);
}
async function runPreset(btn,action,name){
  if(btn.disabled)return;
  btn.disabled=true;
  const rev=presetRevision;
  try{
    if(action==='psave'){
      name=await cham.get_preset_name($('pn').value);
      if(rev!==presetRevision||S.page!=='presets')return;
      if(!name){$('pn').focus();toast(t('emptyPreset'),'err');return}
      const exists=[...document.querySelectorAll('#p-presets [data-act="pload"]')].some(b=>b.dataset.n.toLowerCase()===name.toLowerCase());
      if(exists&&!await askBefore('replacePreset',name,'overwrite'))return;
    }
    if(action==='pdel'&&!await askBefore('confirmDelete',name,'deletePreset'))return;
    const method={psave:'save_preset',pload:'load_preset',pdel:'delete_preset'}[action];
    if(!await cham[method](name)){toast(t('presetError'),'err');return}
    toast(t({psave:'savedPreset',pload:'presetLoaded',pdel:'presetRemoved'}[action]),'ok');
    if(action==='pload')afterChange();
    else if(S.page==='presets')await renderPresets();
  }finally{btn.disabled=false}
}
