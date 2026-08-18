const STATUS = {
  inbox:{label:'Radar',color:'#2a9da2'}, approved:{label:'Fila aprovada',color:'#366fb3'},
  processing:{label:'Em produção',color:'#e58d2c'}, ready_review:{label:'Revisar materiais',color:'#b36e9a'},
  ready_record:{label:'Pronto para gravar',color:'#4d9c72'}, published:{label:'Publicado',color:'#193651'}
};
const state={items:[],sources:[],events:[],stats:{counts:{}},query:'',view:'news',selected:null,drawerDirty:false,drawerBaseUpdatedAt:null,drawerConflict:false,drawerConflictLatest:null,drawerSavePending:false,drawerReturnFocus:null,drawerReturnItemId:null,refreshGeneration:0,newsChannel:'',lab:null};
const $=s=>document.querySelector(s); const $$=s=>[...document.querySelectorAll(s)];

// innerHTML monta apenas a estrutura controlada da interface. Todo valor vindo
// do YouTube, do banco ou do usuário passa por esc() antes da interpolação.
function esc(value=''){return String(value).replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));}
function safeHttpUrl(value,fallback='#'){const raw=String(value||'').trim();return /^https?:\/\//i.test(raw)?raw:fallback;}
function safeNumber(value,min=0,max=Number.MAX_SAFE_INTEGER){const n=Number(value);return Number.isFinite(n)&&n>=min&&n<=max?n:null;}
function fmtViews(value){const n=safeNumber(value);if(n==null)return 'views n/d'; if(n>=1e6)return `${(n/1e6).toFixed(1).replace('.',',')} mi views`; if(n>=1e3)return `${Math.round(n/1e3)} mil views`; return `${Math.round(n)} views`;}
function fmtScore(value){const n=safeNumber(value,0,100);return n==null?0:Math.round(n);}
function fmtDuration(value){if(value==null||value==='')return 'tempo n/d';const n=safeNumber(value,0,86400);if(n==null)return 'tempo n/d';const total=Math.round(n),hours=Math.floor(total/3600),minutes=Math.floor((total%3600)/60),seconds=total%60;if(hours)return `${hours}h ${String(minutes).padStart(2,'0')}min`;if(minutes)return `${minutes}min${seconds?` ${String(seconds).padStart(2,'0')}s`:''}`;return `${seconds}s`;}
function evaluation(item){const raw=item.editorial_evaluation||{},total=fmtScore(raw.total??item.priority_score),fallback=total>=75?'A':total>=55?'B':total>=35?'C':'D',grade=/^[ABCD]$/.test(raw.grade)?raw.grade:fallback;return {total,grade,label:String(raw.label||({A:'Muito forte',B:'Boa oportunidade',C:'Acompanhar',D:'Baixa aderência'}[grade])),components:{relevance:fmtScore(raw.components?.relevance),traction:fmtScore(raw.components?.traction),freshness:fmtScore(raw.components?.freshness),clarity:fmtScore(raw.components?.clarity)}};}
function age(iso){if(!iso)return 'data n/d'; const d=new Date(iso),days=Math.max(0,Math.floor((Date.now()-d)/86400000)); if(days===0)return 'hoje'; if(days===1)return 'ontem'; if(days<30)return `${days} dias`; return d.toLocaleDateString('pt-BR',{day:'2-digit',month:'short'});}
function stamp(iso){if(!iso)return 'aguardando'; return new Date(iso).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});}
function toast(message,error=false){const el=$('#toast');el.textContent=message;el.className=`toast show${error?' error':''}`;clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.className='toast',2800);}
async function api(path,opts={}){const res=await fetch(path,{headers:{'Content-Type':'application/json',...(opts.headers||{})},...opts});let data={};try{data=await res.json()}catch{}if(!res.ok){const error=new Error(data.error||`Erro ${res.status}`);error.status=res.status;error.data=data;throw error;}return data;}
function shouldRefreshDrawer(){return !state.drawerDirty;}
function expectedVersionForPatch(id,changes){if(Object.prototype.hasOwnProperty.call(changes,'decision_notes')&&state.drawerDirty&&state.selected?.id===id)return state.drawerBaseUpdatedAt;return state.items.find(item=>item.id===id)?.updated_at;}
function shouldApplyRefresh(generation){return generation===state.refreshGeneration;}
function fmtViewsPerDay(value){return safeNumber(value)!=null?`${fmtViews(value).replace(' views','')}/dia`:'velocidade n/d';}
function setDrawerSavePending(pending){state.drawerSavePending=Boolean(pending);const notes=$('#drawer-notes'),save=$('#save-notes');if(notes)notes.disabled=state.drawerSavePending;if(save)save.disabled=state.drawerSavePending;}
function replaceLatestItem(latest){state.items=state.items.map(item=>item.id===latest.id?latest:item);state.selected=latest;state.drawerConflictLatest=latest;}
async function fetchLatestItem(id){const items=await api('/api/items');return items.find(item=>item.id===id)||null;}
function requestCloseDrawer(){if(state.drawerSavePending){toast('Aguarde o salvamento terminar.',true);return false;}if(state.drawerDirty&&!window.confirm('Descartar as alterações não salvas?'))return false;closeDrawer();return true;}
function renderDrawerPreservingFocus(item){const drawer=$('#detail-drawer'),active=document.activeElement,focusId=drawer.contains(active)?active.id:null,start=active?.selectionStart,end=active?.selectionEnd;renderDrawer(item);if(active?.isConnected)return;const replacement=focusId?document.getElementById(focusId):null;if(replacement){replacement.focus();if(typeof replacement.setSelectionRange==='function'&&Number.isInteger(start)&&Number.isInteger(end))replacement.setSelectionRange(start,end);}else drawer.focus();}

async function refresh(){
  const generation=++state.refreshGeneration;
  try{
    const [items,stats,sources]=await Promise.all([api('/api/items'),api('/api/stats'),api('/api/sources')]);
    if(!shouldApplyRefresh(generation))return;
    state.items=items;state.stats=stats;state.sources=sources;renderStats();renderBoard();renderNews();renderLabOptions();
    if(state.view==='references')renderReferences();
    if(state.selected){const current=items.find(x=>x.id===state.selected.id);if(current&&shouldRefreshDrawer()){state.selected=current;renderDrawerPreservingFocus(current);}else if(current){state.selected=current;if(state.drawerConflict){state.drawerConflictLatest=current;showDrawerConflict();}}}
  }catch(err){if(shouldApplyRefresh(generation))toast(err.message,true);}
}
function renderStats(){const c=state.stats.counts||{};$('#stat-inbox').textContent=c.inbox||0;$('#stat-production').textContent=(c.processing||0)+(c.approved||0);$('#stat-review').textContent=c.ready_review||0;$('#stat-ready').textContent=c.ready_record||0;$('#last-check').textContent=stamp(state.stats.last_check);}
function visibleItems(){const q=state.query.trim().toLowerCase();return state.items.filter(i=>!q||`${i.title} ${i.channel}`.toLowerCase().includes(q));}
function card(item){
  const processing=item.status==='processing';
  const rating=evaluation(item);
  return `<article class="content-card" draggable="${processing?'false':'true'}" data-id="${item.id}" tabindex="0">
    <div class="card-thumb"><img src="${esc(safeHttpUrl(item.thumbnail_url,''))}" alt="" loading="lazy"><span class="priority grade-${rating.grade.toLowerCase()}" title="Potencial editorial: ${rating.total}/100">${rating.grade} · ${rating.total}</span></div>
    <div class="card-body"><div class="card-channel">${esc(item.channel||'URL manual')}</div><div class="card-title">${esc(item.title)}</div>
      <div class="card-meta"><span>${age(item.published_at)}</span><span>${fmtDuration(item.duration_seconds)}</span><span>${fmtViews(item.views)}</span></div></div>
    ${processing?'<div class="worker-line" title="Produção em andamento"></div>':''}
    <div class="card-actions">${cardActions(item)}</div></article>`;
}
function cardActions(i){
  if(i.status==='processing')return `<button disabled>Hermes trabalhando</button>`;
  const buttons=touchTransitions(i.status).map(entry=>`<button class="${entry.kind||''}" data-action="to:${entry.target}">${entry.label}</button>`).join('');
  const open=['ready_review','ready_record','published'].includes(i.status)?'<button data-action="open">Abrir</button>':'';
  return buttons+open;
}
function touchTransitions(status){return ({inbox:[{target:'approved',label:'Aprovar',kind:'approve'},{target:'rejected',label:'Rejeitar',kind:'reject'}],approved:[{target:'inbox',label:'Retirar da fila'},{target:'rejected',label:'Rejeitar',kind:'reject'}],ready_review:[{target:'ready_record',label:'Pronto para gravar',kind:'approve'},{target:'approved',label:'Voltar à fila'},{target:'rejected',label:'Rejeitar',kind:'reject'}],ready_record:[{target:'published',label:'Marcar publicado',kind:'approve'},{target:'ready_review',label:'Voltar à revisão'}],published:[{target:'ready_record',label:'Reabrir gravação'}]}[status]||[]);}
function renderBoard(){
  const items=visibleItems();$('#board-count').textContent=`${items.filter(i=>STATUS[i.status]).length} cards visíveis`;
  $('#board').innerHTML=Object.entries(STATUS).map(([key,s])=>{
    const group=items.filter(i=>i.status===key);
    return `<section class="column" data-status="${key}"><header class="column-head"><div class="column-title"><i class="status-dot" style="background:${s.color}"></i>${s.label}</div><span class="column-count">${group.length}</span></header><div class="column-cards">${group.length?group.map(card).join(''):'<div class="empty-column">Nenhum card nesta etapa</div>'}</div></section>`;
  }).join('');
  const archive=items.filter(i=>['rejected','error'].includes(i.status));
  $('#archive-list').innerHTML=archive.length?archive.map(i=>`<div class="archive-row"><strong>${esc(i.title)}</strong><span>${esc(i.channel||'Manual')} · ${i.status==='error'?'Falha no worker':'Rejeitado'}</span><button class="button small secondary" data-restore="${i.id}">Restaurar para o radar</button></div>`).join(''):'<div class="empty-column">Arquivo vazio</div>';
  bindCards();bindImageFallbacks();
}
function bindImageFallbacks(){document.querySelectorAll('img').forEach(img=>img.addEventListener('error',()=>{img.style.display='none'},{once:true}));}
function bindCards(){
  $$('.content-card').forEach(el=>{
    const id=Number(el.dataset.id),item=state.items.find(i=>i.id===id);
    el.addEventListener('click',e=>{const action=e.target.closest('[data-action]')?.dataset.action;if(action){e.stopPropagation();act(item,action)}else openDrawer(item);});
    el.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.target.closest('button,a,input,textarea,select'))openDrawer(item)});
    el.addEventListener('dragstart',e=>{el.classList.add('dragging');e.dataTransfer.setData('text/plain',id)});
    el.addEventListener('dragend',()=>el.classList.remove('dragging'));
  });
  $$('.column').forEach(col=>{
    col.addEventListener('dragover',e=>{e.preventDefault();col.classList.add('drag-over')});
    col.addEventListener('dragleave',()=>col.classList.remove('drag-over'));
    col.addEventListener('drop',async e=>{e.preventDefault();col.classList.remove('drag-over');const id=Number(e.dataTransfer.getData('text/plain'));await patchItem(id,{status:col.dataset.status});});
  });
  $$('[data-restore]').forEach(btn=>btn.onclick=()=>patchItem(Number(btn.dataset.restore),{status:'inbox'}));
}
async function act(item,action){
  if(action.startsWith('to:'))return patchItem(item.id,{status:action.slice(3)});
  if(action==='open')return openProject(item.id);
}
async function patchItem(id,changes){
  const editsNotes=Object.prototype.hasOwnProperty.call(changes,'decision_notes');
  if(editsNotes&&state.drawerSavePending){toast('Um salvamento já está em andamento.',true);return;}
  const expected=expectedVersionForPatch(id,changes);
  if(!expected){toast('Card desatualizado. Atualize a tela e tente novamente.',true);return;}
  const submittedNotes=editsNotes?String(changes.decision_notes??''):null;
  if(editsNotes)setDrawerSavePending(true);
  try{
    const result=await api(`/api/items/${id}`,{method:'PATCH',body:JSON.stringify({...changes,expected_updated_at:expected})});
    if(result?.id===id){state.items=state.items.map(item=>item.id===id?result:item);if(state.selected?.id===id)state.selected=result;}
    if(editsNotes){
      const changedAfterSubmit=$('#drawer-notes')?.value!==submittedNotes;
      state.drawerDirty=changedAfterSubmit;
      state.drawerConflict=false;
      state.drawerConflictLatest=null;
      state.drawerBaseUpdatedAt=result.updated_at||expected;
    }
    await refresh();
    toast(state.drawerDirty?'Notas salvas; a edição mais recente continua pendente.':'Card atualizado.');
  }catch(err){
    if(editsNotes&&err.status===409){
      state.drawerConflict=true;
      let latest=null;
      try{latest=await fetchLatestItem(id);if(latest)replaceLatestItem(latest);}catch(fetchError){toast(`Conflito detectado; falha ao buscar versão atual: ${fetchError.message}`,true);}
      toast(err.message,true);
      if(latest)showDrawerConflict();
    }else{
      toast(err.message,true);
      await refresh();
    }
  }finally{
    if(editsNotes)setDrawerSavePending(false);
  }
}
async function openProject(id){try{await api(`/api/items/${id}/open`,{method:'POST',body:'{}'});toast('Pasta aberta.');}catch(err){toast(err.message,true);}}

function setPageInert(inert){const shell=$('#app-shell');if(shell)shell.inert=Boolean(inert);}
function openDrawer(item){state.drawerReturnFocus=document.activeElement;state.drawerReturnItemId=item.id;state.selected=item;state.drawerDirty=false;state.drawerConflict=false;state.drawerConflictLatest=null;state.drawerSavePending=false;state.drawerBaseUpdatedAt=null;renderDrawer(item);setPageInert(true);const drawer=$('#detail-drawer');drawer.inert=false;drawer.classList.add('open');$('#drawer-backdrop').classList.add('open');drawer.setAttribute('aria-hidden','false');requestAnimationFrame(()=>$('#drawer-notes')?.focus());}
function closeDrawer(){const returnFocus=state.drawerReturnFocus,returnItemId=state.drawerReturnItemId;state.selected=null;state.drawerDirty=false;state.drawerConflict=false;state.drawerConflictLatest=null;state.drawerSavePending=false;state.drawerBaseUpdatedAt=null;state.drawerReturnFocus=null;state.drawerReturnItemId=null;const drawer=$('#detail-drawer');drawer.classList.remove('open');drawer.inert=true;$('#drawer-backdrop').classList.remove('open');drawer.setAttribute('aria-hidden','true');setPageInert(false);const id=Number(returnItemId),kanban=Number.isInteger(id)?document.querySelector(`.content-card[data-id="${id}"]`):null,news=Number.isInteger(id)?document.querySelector(`[data-news-id="${id}"] [data-news-action="review"]`):null,fallback=state.view==='news'?news||kanban:kanban||news,target=returnFocus?.isConnected?returnFocus:fallback||$('#search');requestAnimationFrame(()=>{if(target?.isConnected)target.focus();else $('#search')?.focus();});}
function renderDrawer(i){
  if(!state.drawerDirty)state.drawerBaseUpdatedAt=i.updated_at;
  const rating=evaluation(i),components=rating.components;
  $('#drawer-content').innerHTML=`<img class="drawer-cover" src="${esc(safeHttpUrl(i.thumbnail_url,''))}" alt=""><div class="drawer-kicker">${esc(i.channel||'URL manual')} · ${esc(STATUS[i.status]?.label||i.status)}</div><h2 id="drawer-title">${esc(i.title)}</h2>
  <div class="drawer-meta"><span>${fmtDuration(i.duration_seconds)}</span><span>${fmtViews(i.views)}</span><span>${fmtViewsPerDay(i.views_per_day)}</span><span>${age(i.published_at)}</span></div>
  <div class="evaluation-panel"><div class="evaluation-head"><strong class="evaluation-grade grade-${rating.grade.toLowerCase()}">${rating.grade}</strong><div><span>Potencial editorial</span><b>${rating.total}/100 · ${esc(rating.label)}</b></div></div><div class="evaluation-components"><span>Relevância <b>${components.relevance}/40</b></span><span>Tração <b>${components.traction}/30</b></span><span>Atualidade <b>${components.freshness}/20</b></span><span>Clareza <b>${components.clarity}/10</b></span></div><p>Nota de aderência ao canal, não previsão garantida de visualizações.</p></div>
  <div class="drawer-section"><h3>Decisão editorial</h3><textarea id="drawer-notes" placeholder="Por que produzir? Qual deve ser o ângulo brasileiro?" ${state.drawerSavePending?'disabled':''}>${esc(i.decision_notes||'')}</textarea><div class="drawer-actions"><button class="button primary small" id="save-notes" ${state.drawerSavePending?'disabled':''}>Salvar notas</button><a class="button secondary small" href="${esc(safeHttpUrl(i.url))}" target="_blank" rel="noreferrer" style="text-decoration:none;display:grid;place-items:center">Abrir fonte</a></div></div>
  <div class="drawer-section"><h3>Produção</h3><p class="drawer-path">${esc(i.project_path||'A pasta será criada quando o card entrar em produção.')}</p><div class="drawer-actions">${i.project_path?'<button class="button secondary small" id="drawer-open">Abrir pasta</button>':''}${i.status==='error'?'<button class="button primary small" id="retry-worker">Tentar novamente</button>':''}</div><p style="font-size:11px;color:var(--muted)">Worker: ${esc(i.worker_status||'idle')}</p></div>`;
  $('#drawer-notes').addEventListener('input',()=>{state.drawerDirty=true;});
  $('#save-notes').onclick=()=>patchItem(i.id,{decision_notes:$('#drawer-notes').value});
  if($('#drawer-open'))$('#drawer-open').onclick=()=>openProject(i.id);
  if($('#retry-worker'))$('#retry-worker').onclick=()=>patchItem(i.id,{status:'approved'});
}
// innerHTML abaixo monta estrutura fixa; os dois valores variáveis passam por esc().
function showDrawerConflict(){const notes=$('#drawer-notes'),latest=state.drawerConflictLatest||state.items.find(item=>item.id===state.selected?.id);if(!notes||!latest)return;state.drawerConflictLatest=latest;$('#drawer-conflict')?.remove();const local=notes.value,panel=document.createElement('div');panel.id='drawer-conflict';panel.className='drawer-conflict';panel.innerHTML=`<strong>Conflito de edição</strong><p>Outra versão foi salva enquanto você editava. Nada foi sobrescrito.</p><div><label>Sua nota local</label><pre>${esc(local)}</pre><label>Versão do servidor</label><pre>${esc(latest.decision_notes||'')}</pre></div><div class="drawer-actions"><button class="button secondary small" id="copy-local-note">Copiar minha nota</button><button class="button primary small" id="reload-server-note">Carregar servidor</button></div>`;notes.insertAdjacentElement('afterend',panel);$('#copy-local-note').onclick=()=>copyText(local);$('#reload-server-note').onclick=()=>{const current=state.drawerConflictLatest||state.items.find(item=>item.id===state.selected?.id);if(!current)return;state.drawerDirty=false;state.drawerConflict=false;state.drawerConflictLatest=null;state.selected=current;renderDrawer(current);};}
function renderNews(){
  const select=$('#news-channel');
  const channels=[...new Set(state.items.map(i=>i.channel).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  select.innerHTML='<option value="">Todos os canais</option>'+channels.map(channel=>`<option value="${esc(channel)}">${esc(channel)}</option>`).join('');
  select.value=channels.includes(state.newsChannel)?state.newsChannel:'';
  const items=visibleItems().filter(i=>!['rejected','error'].includes(i.status)&&(!state.newsChannel||i.channel===state.newsChannel))
    .sort((a,b)=>new Date(b.discovered_at||b.published_at||0)-new Date(a.discovered_at||a.published_at||0)).slice(0,60);
  $('#news-feed').innerHTML=items.length?items.map(i=>{const rating=evaluation(i);return `<article class="news-card" data-news-id="${i.id}">
    <div class="news-thumb"><img src="${esc(safeHttpUrl(i.thumbnail_url,''))}" alt="" loading="lazy"><span class="news-pill ${i.status==='inbox'?'new':''}">${i.status==='inbox'?'NOVIDADE':esc(STATUS[i.status]?.label||'REFERÊNCIA')}</span></div>
    <div class="news-body"><div class="news-channel">${esc(i.channel||'URL manual')}</div><h3>${esc(i.title)}</h3>
      <div class="news-metrics"><span>${age(i.published_at)}</span><span>${fmtDuration(i.duration_seconds)}</span><span>${fmtViews(i.views)}</span><span>${fmtViewsPerDay(i.views_per_day)}</span><span class="metric-rating grade-${rating.grade.toLowerCase()}" title="${esc(rating.label)}">${rating.grade} · ${rating.total}</span></div>
      <div class="news-actions"><a class="watch" href="${esc(safeHttpUrl(i.url))}" target="_blank" rel="noreferrer">Assistir fonte</a><button data-news-action="review">Avaliar</button>${i.status==='inbox'?'<button class="approve" data-news-action="approve">Aprovar</button>':''}</div>
    </div></article>`}).join(''):'<div class="empty-column">Nenhuma novidade corresponde aos filtros atuais.</div>';
  $$('[data-news-id]').forEach(card=>{
    const item=state.items.find(i=>i.id===Number(card.dataset.newsId));
    card.querySelector('[data-news-action="review"]')?.addEventListener('click',()=>openDrawer(item));
    card.querySelector('[data-news-action="approve"]')?.addEventListener('click',()=>patchItem(item.id,{status:'approved'}));
  });
  bindImageFallbacks();
}
function renderReferences(){renderSources();renderReferenceLibrary();}
function renderReferenceLibrary(){
  const items=visibleItems().filter(i=>!['rejected','error'].includes(i.status));
  const channels=[...new Set([...state.sources.map(s=>s.label),...items.map(i=>i.channel).filter(Boolean)])].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  $('#reference-library').innerHTML=channels.map(channel=>{
    const group=items.filter(i=>i.channel===channel).sort((a,b)=>evaluation(b).total-evaluation(a).total||(safeNumber(b.views_per_day)||0)-(safeNumber(a.views_per_day)||0)).slice(0,6);
    return `<section class="reference-group"><header class="reference-head"><div><strong>${esc(channel)}</strong><span>${group.length?'Melhores oportunidades atuais':'Aguardando novos conteúdos'}</span></div><div class="reference-count">${group.length}</div></header><div class="reference-items">${group.length?group.map(i=>{const rating=evaluation(i);return `<div class="reference-item"><div class="reference-score grade-${rating.grade.toLowerCase()}">${rating.grade}<small>${rating.total}</small></div><div class="reference-copy"><strong>${esc(i.title)}</strong><span>${fmtDuration(i.duration_seconds)} · ${fmtViews(i.views)} · ${fmtViewsPerDay(i.views_per_day)}</span></div><a href="${esc(safeHttpUrl(i.url))}" target="_blank" rel="noreferrer">Ver vídeo</a></div>`}).join(''):'<div class="empty-column">Nenhuma pauta ativa deste canal.</div>'}</div></section>`;
  }).join('');
}
function renderLabOptions(){
  const select=$('#lab-item'),current=select.value;
  const candidates=state.items.filter(i=>!['rejected','error'].includes(i.status)).sort((a,b)=>evaluation(b).total-evaluation(a).total);
  select.innerHTML='<option value="">Escolher depois / tema livre</option>'+candidates.map(i=>`<option value="${i.id}">${esc(i.channel||'Manual')} · ${esc(i.title)}</option>`).join('');
  if(candidates.some(i=>String(i.id)===current))select.value=current;
}
function labEvidenceNotice(result){const evidence=result?.evidence;if(!evidence||evidence.available)return '';return `<div class="lab-evidence warning"><strong>Evidência insuficiente</strong><span>${esc(evidence.message||'Nenhuma referência relacionada foi encontrada no radar local.')}</span></div>`;}
function labScoreLabel(result){return result?.evidence?.available===false?'Heurística estrutural':'Pacote geral';}
function labMethodLabel(result){return result?.evidence?.available===false?'Avaliação heurística de estrutura. Não usa sinais do radar porque nenhuma referência lexicalmente relacionada foi encontrada.':`Corpus analisado: ${Number.isFinite(Number(result?.corpus_size))?Number(result.corpus_size):0} vídeos. ${result?.method||''}`;}
function renderLabResult(result){
  state.lab=result;const el=$('#lab-result'),hasEvidence=result?.evidence?.available!==false;el.classList.remove('empty-lab');
  el.innerHTML=`${labEvidenceNotice(result)}<div class="score-grid"><div class="score-card overall"><span>${labScoreLabel(result)}</span><strong>${fmtScore(result.overall_score)}</strong></div><div class="score-card"><span>Título</span><strong>${fmtScore(result.title_score)}</strong></div><div class="score-card"><span>Descrição</span><strong>${fmtScore(result.description_score)}</strong></div></div>
  <div class="lab-block"><h3>${hasEvidence?'Palavras-chave do radar':'Palavras-chave do radar · sem correspondência'}</h3><div class="keyword-list">${result.keywords.map(k=>`<span class="keyword-chip">${esc(k.keyword)} · ${safeNumber(k.references)||0} fontes</span>`).join('')||'<span class="lab-note">O corpus ainda não encontrou termos relacionados.</span>'}</div></div>
  <div class="lab-block"><h3>Diagnóstico do título</h3><ul class="feedback-list">${result.title_feedback.map(text=>`<li>${esc(text)}</li>`).join('')}</ul></div>
  <div class="lab-block"><h3>Diagnóstico da descrição</h3><ul class="feedback-list">${result.description_feedback.map(text=>`<li>${esc(text)}</li>`).join('')}</ul></div>
  <div class="lab-block"><h3>${hasEvidence?'Testes de título':'Testes heurísticos de título'}</h3><div class="title-ideas">${result.title_ideas.map((text,index)=>`<div class="title-idea"><span>${esc(text)}</span><button data-copy-title="${index}">Copiar</button></div>`).join('')}</div></div>
  <div class="lab-block"><h3>Referências relacionadas</h3><div class="related-lab">${result.related_ideas.map(i=>`<a href="${esc(safeHttpUrl(i.url))}" target="_blank" rel="noreferrer"><strong>${esc(i.title)}</strong><span>${esc(i.channel)} · score ${fmtScore(i.priority_score)}</span></a>`).join('')}</div></div>
  <p class="lab-note">${esc(labMethodLabel(result))}</p>`;
  $$('[data-copy-title]').forEach(button=>button.onclick=()=>copyText(result.title_ideas[Number(button.dataset.copyTitle)]));
}
async function copyText(text){try{await navigator.clipboard.writeText(text);toast('Título copiado.')}catch{toast('Não foi possível copiar automaticamente.',true)}}
function renderSources(){
  $('#sources-list').innerHTML=state.sources.map(s=>`<div class="source-row"><div><strong>${esc(s.label)}</strong><span>${esc(s.kind)}</span></div><div><strong>${esc(s.external_id)}</strong><span>${esc(s.url)}</span></div><div class="source-state ${s.last_error?'error':'ok'}">${s.last_error?'Com falha':'Ativo'}</div><div><strong>${stamp(s.last_checked_at)}</strong><span>última coleta</span></div></div>`).join('');
}
async function renderEvents(){state.events=await api('/api/events');$('#events-list').innerHTML=state.events.map(e=>`<div class="event-row"><time>${stamp(e.created_at)}</time><code>${esc(e.event_type)}</code><div>${esc(e.title||'Sistema')}</div></div>`).join('')||'<div class="empty-column">Nenhum evento</div>';}
function switchView(name){state.view=name;$$('.nav-item').forEach(n=>n.classList.toggle('active',n.dataset.view===name));$$('.view').forEach(v=>v.classList.remove('active'));$(`#${name}-view`).classList.add('active');$('#page-title').textContent={news:'Novidades monitoradas',kanban:'Pipeline editorial',references:'Canais e referências',lab:'YouTube Lab',history:'Histórico do sistema'}[name];if(name==='news')renderNews();if(name==='references')renderReferences();if(name==='lab')renderLabOptions();if(name==='history')renderEvents();}

$('#url-form').addEventListener('submit',async e=>{e.preventDefault();const btn=e.submitter;btn.disabled=true;btn.textContent='Lendo vídeo…';try{await api('/api/items',{method:'POST',body:JSON.stringify({url:$('#video-url').value,auto_process:$('#auto-process').checked})});e.target.reset();await refresh();toast('Vídeo adicionado ao sistema.');}catch(err){toast(err.message,true)}finally{btn.disabled=false;btn.textContent='Adicionar';}});
$('#source-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/sources',{method:'POST',body:JSON.stringify({label:$('#source-label').value,external_id:$('#source-channel-id').value,url:$('#source-url').value})});e.target.reset();await refresh();renderReferences();toast('Canal adicionado.');}catch(err){toast(err.message,true);}});
$('#lab-item').addEventListener('change',e=>{const item=state.items.find(i=>i.id===Number(e.target.value));if(item){$('#lab-topic').value=item.title;$('#lab-title').value=item.title;}});
$('#lab-form').addEventListener('submit',async e=>{e.preventDefault();const btn=e.submitter||e.currentTarget.querySelector('button[type="submit"]');btn.disabled=true;btn.textContent='Analisando radar…';try{const result=await api('/api/seo/analyze',{method:'POST',body:JSON.stringify({topic:$('#lab-topic').value,title:$('#lab-title').value,description:$('#lab-description').value})});renderLabResult(result);toast('Diagnóstico atualizado.');}catch(err){toast(err.message,true)}finally{btn.disabled=false;btn.textContent='Analisar pacote';}});
$('#collect-now').onclick=async()=>{try{await api('/api/collect',{method:'POST',body:'{}'});toast('Raspagem iniciada em segundo plano.');setTimeout(refresh,5000);}catch(err){toast(err.message,true)}};
$('#search').addEventListener('input',e=>{state.query=e.target.value;renderBoard();renderNews();if(state.view==='references')renderReferenceLibrary();});
$('#news-channel').addEventListener('change',e=>{state.newsChannel=e.target.value;renderNews();});
$$('.nav-item').forEach(n=>n.onclick=()=>switchView(n.dataset.view));
$('#show-archive').onclick=()=>$('#archive-panel').classList.remove('hidden');$('#close-archive').onclick=()=>$('#archive-panel').classList.add('hidden');
$('#drawer-close').onclick=requestCloseDrawer;$('#drawer-backdrop').onclick=requestCloseDrawer;document.addEventListener('keydown',e=>{const drawer=$('#detail-drawer');if(!drawer.classList.contains('open'))return;if(e.key==='Escape'){requestCloseDrawer();return;}if(e.key==='Tab'){const focusable=$$('#detail-drawer button:not([disabled]),#detail-drawer textarea:not([disabled]),#detail-drawer a[href]');if(!focusable.length)return;const first=focusable[0],last=focusable[focusable.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}}});
refresh();setInterval(refresh,15000);
