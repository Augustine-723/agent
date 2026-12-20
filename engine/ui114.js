const shared114=location.protocol!=='file:'
const cacheKey114='duo114-cache'
const outboxPrefix114='duo114-write-'
const writer114=key114()
let revisions114=Object.create(null), writes114=new Map(), sync114Task, poll114, save114Timer
let chatView114=null, sending114=null, retry114=null, syncConflict114=false
let activeTopics114=new Set(), menuSignature114='', cacheSignature114=''
const chatActive114=new Set(['queued','running','stopping'])

function key114(){
 return Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)
}
function parseStore114(key,fallback){
 try{return JSON.parse(localStorage.getItem(key)||'null')??fallback}catch{return fallback}
}
function setStore114(key,value){
 try{localStorage.setItem(key,JSON.stringify(value));return true}catch{return false}
}
function pendingTopic114(id){
 return [...writes114.values()].some(item=>item.id===id)
}
function busyChat114(){
 return (chatView114?.topic===current&&chatActive114.has(chatView114.state))||sending114?.topic===current
}
function topicMenu114(){
 const chooser=el('topics')
 const labels=Object.entries(book).map(([id,topic])=>[id,topic.title+(activeTopics114.has(id)?' · 回覆中':'')])
 const signature=JSON.stringify(labels)
 if(menuSignature114!==signature){
  chooser.replaceChildren(...labels.map(([id,title])=>new Option(title,id)))
  menuSignature114=signature
 }
 chooser.value=current
}
function syncMessage114(message,problem=false){
 const indicator=el('syncStatus114')
 if(indicator.textContent!==message)indicator.textContent=message
 indicator.title=message
 indicator.dataset.state=problem?'attention':'ready'
}
function cache114(){
 const signature=JSON.stringify([current,revisions114])
 if(cacheSignature114===signature)return
 if(setStore114(cacheKey114,{book,revisions:revisions114,current}))cacheSignature114=signature
 else
  syncMessage114('主機資料已同步，瀏覽器快取無法更新',true)
}
function schedule114(delay=180){
 clearTimeout(save114Timer)
 save114Timer=setTimeout(()=>refresh114(),delay)
}
function syncWrite114(id,body,legacy=false){
 const key=outboxPrefix114+writer114+'-'+id
 const item={id,revision:legacy?0:(revisions114[id]||0),legacy,body:body==null?null:JSON.parse(JSON.stringify(body))}
 writes114.set(key,item)
 if(!setStore114(key,item))syncMessage114('變更等待連線，請保持頁面開啟',true)
 schedule114()
 return true
}
function acceptTopic114(record){
 if(!record.id)return
 const id=record.id
 revisions114[id]=record.revision
 if(pendingTopic114(id))return
 if(record.body===null)delete book[id]
 else book[id]=record.body
}

function paintChat114(job){
 chatView114=job?.topic===current?job:null
 const here=chatView114, active=busyChat114()
 if(here?.calls?.length){
  let changed=false
  for(const [index, call] of here.calls.entries()){
   const id=here.id+'-'+index
   if(!events6.some(event=>event.id===id)){events6.push({...call,id});changed=true}
  }
  if(changed){events6=events6.slice(-2000);writeEvents();if(!el('usage').hidden)drawEvents()}
 }
 const pending=sending114?.topic===current
 const box=el('chatFeedback114')
 box.hidden=!(active||here&&['error','interrupted','stopped'].includes(here.state))
 const label=pending?'正在送出…':here?.hint||''
 if(el('chatState114').textContent!==label)el('chatState114').textContent=label
 const timer=el('chatElapsed114')
 timer.hidden=!(active&&here?.started)
 if(!timer.hidden){
  const secs=Math.max(0,Math.floor((Date.now()-here.started)/1000))
  timer.textContent=Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0')
 }
 el('chatCancel114').hidden=!here||!['queued','running'].includes(here.state)
 el('chatSpinner114').hidden=!active
 const preview=here?.preview||''
 const pane=el('chatText114')
 pane.hidden=!preview
 if(pane.textContent!==preview){pane.textContent=preview;pane.scrollTop=pane.scrollHeight}
 el('chatSkeleton114').hidden=!active||!!preview
 el('rename').disabled=active
 el('clear').disabled=active
 el('deleteRound').disabled=active||!el('session').value
 window.refreshComposer?.(false)
}
function updateView114(before,oldCurrent,keyBefore){
 if(!book[current]){
  const id=[...activeTopics114].find(id=>book[id])||(book['intersection-drqn-r2d2']?'intersection-drqn-r2d2':Object.keys(book)[0])
  if(id)selectTopic(id)
  else createTopic('研究筆記 01',revisions114['research-notebook-01']?'research-notebook-'+key114():'research-notebook-01')
 }else{
  topicMenu114()
  if(before!==book[current]&&oldCurrent===current&&!running){
   const topic=book[current]
   heading()
   if(JSON.stringify(before?.rows)!==JSON.stringify(topic.rows)||
      before?.previous!==topic.previous||JSON.stringify(before?.pins)!==JSON.stringify(topic.pins)){
    const selected=el('session').value
    const oldCount=(before?.rows||[]).filter(startsRound).length
    const offset=el('feed').scrollTop
    replaceConversationRows(topic)
    if(selected&&Number(selected)<oldCount&&Array.from(el('session').options).some(option=>option.value===selected)){
     el('session').value=selected;filterCards();el('feed').scrollTop=offset
    }
   }
   if(before?.objective!==topic.objective&&el('objective')!==document.activeElement)el('objective').value=topic.objective||''
   for(const p of 'ogc'){
    const field=el('role'+p)
    if(field!==document.activeElement)field.value=topic.roles?.[p]||field.defaultValue||''
   }
  }
 }
 if(keyBefore!==current)paintChat114(null)
}
async function syncNow114(){
 const oldCurrent=current, before=book[current]
 // Each write has a frozen base version. A later edit made during a request uses
 // the acknowledged version of its own earlier write.
 for(const [outboxKey,item] of [...writes114]){
  if(writes114.get(outboxKey)!==item)continue
  const result=await local('chat114',{action:'write',...item})
  const updated=writes114.get(outboxKey)
  if(updated===item){
   writes114.delete(outboxKey)
   try{localStorage.removeItem(outboxKey)}catch{}
  }else if(updated){
   updated.revision=result.record.revision
   updated.legacy=false
   if(result.copy?.body&&updated.body){
    writes114.delete(outboxKey)
    try{localStorage.removeItem(outboxKey)}catch{}
    const copyKey=outboxPrefix114+writer114+'-'+result.copy.id
    updated.id=result.copy.id
    updated.body.title=result.copy.body.title
    updated.revision=result.copy.revision
    writes114.set(copyKey,updated);setStore114(copyKey,updated)
   }else setStore114(outboxKey,updated)
  }
  acceptTopic114(result.record)
  if(result.copy?.body)acceptTopic114(result.copy)
  if(result.copy||result.conflict)syncConflict114=true
 }
 const topic=current
 const result=await local('chat114',{action:'sync',topic,known:revisions114})
 activeTopics114=new Set(result.active||[])
 for(const entry of result.changes){
  if(!running||entry.id!==current)acceptTopic114(entry)
 }
 updateView114(before,oldCurrent,topic)
 paintChat114(topic===current?result.chat:null)
 if(syncConflict114){
  syncMessage114('同步完成 · 已保留同時修改的版本',true)
  syncConflict114=false
 }else syncMessage114(writes114.size?'正在同步…':'與 Duo 主機同步')
 cache114()
}
async function refresh114({strict=false}={}){
 if(!shared114)return
 if(!sync114Task)sync114Task=syncNow114().finally(()=>{sync114Task=null})
 try{await sync114Task}
 catch(e){
  syncMessage114('與主機連線中斷 · 稍後重試',true)
  if(strict)throw e
 }
}

async function flush114(topic){
 while(pendingTopic114(topic)){
  await refresh114({strict:true})
 }
}

async function start114(){
 if(!shared114)return
 const stored=parseStore114(cacheKey114,{})
 if(stored.book&&stored.revisions){
  book=Object.assign(Object.create(null),stored.book)
  revisions114=Object.assign(Object.create(null),stored.revisions)
  if(book[stored.current])selectTopic(stored.current)
 }
 for(let i=0;i<localStorage.length;i++){
  const key=localStorage.key(i)
  if(key?.startsWith(outboxPrefix114)){
   const item=parseStore114(key,null)
   if(item?.id)writes114.set(key,item)
  }
 }
 if(!parseStore114('duo114-imported',false)){
  const legacy=parseStore114('duo2',{})
  for(const [key,value] of Object.entries(legacy)){
   if(!pendingTopic114(key)&&value&&Array.isArray(value.rows)&&/^[A-Za-z0-9][\w.-]{0,119}$/.test(key))
    syncWrite114(key,value,true)
  }
  // The local source remains available to a rolled-back version.
  if(writes114.size===0||[...writes114.keys()].every(key=>parseStore114(key,null)))
   setStore114('duo114-imported',true)
 }
 for(const item of writes114.values())if(item.body)book[item.id]=item.body
 try{await refresh114({strict:true})}
 catch{
  if(!Object.keys(book).length)createTopic('研究筆記 01','research-notebook-'+key114())
  else if(!book[current])selectTopic(Object.keys(book)[0])
 }
 const cycle=async()=>{
  const inConv=document.querySelector('main')?.dataset?.dwView==='conversation'
  if(!document.hidden&&!inConv)await refresh114()
  poll114=setTimeout(cycle,inConv?10000:busyChat114()?850:3500)
 }
 cycle()
 document.addEventListener('visibilitychange',()=>{
  if(!document.hidden){clearTimeout(poll114);cycle()}
 })
 window.addEventListener('focus',()=>refresh114())
 await window.connectIntersection114?.()
}

async function submitChat114(full=false){
 if(!shared114)return false
 const topic=current, question=el('question').value.trim()
 if(!question||busyChat114()||running||topicDeletionPending)return
 const saved=retry114?.topic===topic&&retry114.question===question?retry114:null
 const models={o:el('om').value.trim(),g:el('gm').value.trim(),c:el('third').checked?el('cm').value.trim():''}
 const request=saved||{id:key114(),topic,question,models,judge:el('judge').value,
   rounds:full?Number(el('rounds').value):0,style:el('style').value,plan:el('plan').checked,early:el('early').checked,
   evidence:window.discussionExperimentContext?.()||'',excerpt:el('excerpt').value.trim()}
 sending114=request
 goTab('talk')
 paintChat114(chatView114)
 el('chatFeedback114').scrollIntoView({block:'nearest'})
 try{
  await flush114(topic)
  const value=await local('chat114',{action:'submit',...request})
  retry114=null
  if(current===topic){
   if(el('question').value.trim()===question){el('question').value='';draft()}
   if(!el('keep').checked)detach()
   paintChat114(value)
  }else if(drafts.get(topic)?.trim()===question)drafts.delete(topic)
  await refresh114()
 }catch(e){
  retry114=request
  if(current===topic)paintChat114({topic,state:'error',hint:e.message||'送出中斷，可用原本的內容重試'})
 }finally{
  sending114=null
  paintChat114(chatView114)
  schedule114(350)
 }
}

async function removeShared114(id){
 await flush114(id)
 const result=await local('chat114',{action:'write',id,revision:revisions114[id]||0,body:null})
 if(result.conflict){acceptTopic114(result.record);throw Error('這筆主題已在另一台更新，請確認內容後再刪除。')}
 revisions114[id]=result.record.revision
 return result.released||0
}
el('chatCancel114').onclick=async()=>{
 const job=chatView114
 if(!job)return
 try{
  const value=await local('chat114',{action:'stop',id:job.id,topic:job.topic})
  if(current===job.topic)paintChat114(value)
 }catch(e){syncMessage114(e.message,true)}
}
window.duoChatBusy=busyChat114
window.sharedTopicSelected=()=>{
 if(!shared114)return
 paintChat114(null)
 schedule114(0)
}

function autoGrowQuestion15(){
 const box=el('question')
 if(!box)return
 const fit=()=>{
  box.style.height='auto'
  box.style.height=Math.min(240,Math.max(78,box.scrollHeight))+'px'
 }
 box.addEventListener('input',fit)
 fit()
}
function formatCadence15(item){
 if(item.daily_at)return '每日 '+item.daily_at
 const sec=Number(item.interval_s||0)
 if(sec>=3600&&sec%3600===0)return '每 '+(sec/3600)+' 小時'
 if(sec>=60&&sec%60===0)return '每 '+(sec/60)+' 分鐘'
 return '每 '+sec+' 秒'
}
function initScheduler15(){
 if(!shared114)return
 const host=document.querySelector('#globalTools128 .support-tools')
 if(!host||el('scheduler15Panel'))return
 const panel=document.createElement('details')
 panel.id='scheduler15Panel'
 panel.className='support-group128'
 const sum=document.createElement('summary')
 sum.textContent='定期排程 (v15)'
 const badge=document.createElement('small')
 badge.id='sched15Count'
 badge.style.marginLeft='6px'
 sum.append(badge)
 const head=document.createElement('div')
 head.className='sched15-head'
 const statusEl=document.createElement('small')
 statusEl.id='sched15Status'
 statusEl.textContent='點擊展開檢視排程'
 const refreshBtn=document.createElement('button')
 refreshBtn.type='button'
 refreshBtn.textContent='重新整理'
 head.append(statusEl,refreshBtn)
 const listEl=document.createElement('div')
 listEl.id='sched15List'
 listEl.className='sched15-list'
 panel.append(sum,head,listEl)
 host.prepend(panel)

 const render=(data)=>{
  const items=data?.schedules||[]
  const runs=data?.history||[]
  const latestById=Object.create(null)
  for(const r of runs){
   if(r.schedule_id&&!latestById[r.schedule_id])latestById[r.schedule_id]=r
  }
  const activeCount=items.filter(s=>s.enabled).length
  badge.textContent=items.length?`(${activeCount}/${items.length})`:''
  statusEl.textContent=items.length?`啟用 ${activeCount} 項 · 共 ${items.length} 項`:'尚無定期排程'
  listEl.replaceChildren()
  if(!items.length){
   const empty=document.createElement('p')
   empty.className='sched15-empty'
   empty.textContent='可用 duoctl.py schedule-add 建立排程任務。'
   listEl.append(empty)
   return
  }
  for(const item of items){
   const card=document.createElement('div')
   card.className='sched15-card'
   const top=document.createElement('div')
   top.className='sched15-top'
   const title=document.createElement('strong')
   title.textContent=item.id
   const statePill=document.createElement('span')
   statePill.className='sched15-badge'
   const lastRun=latestById[item.id]
   if(!item.enabled){
    statePill.dataset.state='paused'
    statePill.textContent='已暫停'
   }else if(lastRun?.status==='error'){
    statePill.dataset.state='error'
    statePill.textContent='異常'
   }else{
    statePill.dataset.state='active'
    statePill.textContent='啟用中'
   }
   top.append(title,statePill)
   const meta=document.createElement('div')
   meta.className='sched15-meta'
   meta.textContent=`${item.kind} · ${formatCadence15(item)}`+(lastRun?.finished_at?` · 最近 ${lastRun.status}`:'')
   card.append(top,meta)
   if(lastRun?.summary){
    const summary=document.createElement('div')
    summary.className='sched15-summary'
    summary.textContent=lastRun.summary
    card.append(summary)
   }
   const actions=document.createElement('div')
   actions.className='sched15-actions'
   const runBtn=document.createElement('button')
   runBtn.type='button'
   runBtn.textContent='立即執行'
   runBtn.onclick=async()=>{
    runBtn.disabled=true
    runBtn.textContent='執行中…'
    statusEl.textContent=`正在執行 ${item.id}…`
    try{
     const res=await local('scheduler15',{action:'run',id:item.id})
     render(res)
     statusEl.textContent=`${item.id} 執行完成 (${res.run?.status||'ok'})`
    }catch(e){
     statusEl.textContent=e.message||'執行失敗'
    }finally{
     runBtn.disabled=false
     runBtn.textContent='立即執行'
    }
   }
   const toggleBtn=document.createElement('button')
   toggleBtn.type='button'
   toggleBtn.textContent=item.enabled?'暫停':'啟用'
   toggleBtn.onclick=async()=>{
    toggleBtn.disabled=true
    try{
     const res=await local('scheduler15',{action:'toggle',id:item.id,enabled:!item.enabled})
     render(res)
    }catch(e){
     statusEl.textContent=e.message||'更新失敗'
    }finally{
     toggleBtn.disabled=false
    }
   }
   actions.append(runBtn,toggleBtn)
   card.append(actions)
   listEl.append(card)
  }
 }
 const load=async()=>{
  statusEl.textContent='讀取排程中…'
  try{
   const res=await local('scheduler15',{action:'list'})
   render(res)
  }catch(e){
   statusEl.textContent=e.message||'無法讀取排程'
  }
 }
 refreshBtn.onclick=load
 panel.addEventListener('toggle',()=>{if(panel.open)load()})
}



function initOrchestrator16(){
 if(!shared114||el('orchestrator16View'))return
 const host=document.querySelector('.dw-legacy-outlet .workspace')||document.querySelector('.layout .workspace')||document.querySelector('main')
 if(!host)return
 const existingTabs=['talk','evidence','library','experiment','tasks','usage','studio','agent8']
 const view=document.createElement('section')
 view.id='orchestrator16View'
 view.hidden=true
 view.setAttribute('aria-label','主機與資源')
 host.append(view)

 const fmtTime=(ts)=>{
  if(!ts)return '—'
  const d=new Date(ts*1000)
  return d.toLocaleTimeString('zh-TW',{hour12:false})
 }
 const fmtIdle=(s)=>{
  if(s==null||!Number.isFinite(s))return '—'
  if(s<60)return `${Math.round(s)}s 前`
  if(s<3600)return `${Math.round(s/60)}m 前`
  return `${(s/3600).toFixed(1)}h 前`
 }
 const toneOf=(status)=>{
  if(status==='online'||status==='ok'||status==='completed'||status==='target_reached')return 'ok'
  if(status==='degraded'||status==='warn'||status==='stagnation'||status==='regression')return 'warn'
  if(status==='fault'||status==='offline'||status==='error'||status==='blocked'||status==='failed')return 'error'
  return ''
 }
 const isUnifiedShell=()=>Boolean(document.querySelector('main[data-runtime19]'))

 const mk=(tag,cls,text)=>{
  const n=document.createElement(tag)
  if(cls)n.className=cls
  if(text!=null)n.textContent=text
  return n
 }
 const badge=(text,tone='')=>{
  const b=mk('span','orch16-status',text)
  if(tone)b.dataset.tone=tone
  const dot=mk('i','orch16-dot')
  if(tone)dot.dataset.tone=tone
  b.prepend(dot)
  return b
 }

 const origGoTab=window.goTab
 if(typeof origGoTab==='function'&&!window.__orch16WrappedGoTab){
  window.__orch16WrappedGoTab=true
  window.goTab=(id)=>{
   if(id==='orchestrator16'){
    for(const k of existingTabs){const node=el(k);if(node)node.hidden=true}
    view.hidden=false
    for(const b of document.querySelectorAll('[data-tab]'))b.setAttribute('aria-pressed','false')
    load(false)
    return
   }
   view.hidden=true
   return origGoTab(id)
  }
 }
 window.openOrchestrator16=()=>window.goTab?.('orchestrator16')

 let lastData=null
 let peerOnly=false
 const render=(data)=>{
  lastData=data
  view.replaceChildren()
  const unified=isUnifiedShell()
  const proj=(data.projects||[])[0]||null
  const hosts=data.hosts||[]
  const queue=data.queue||[]
  const locks=data.locks||[]
  const events=data.events||[]
  const wd=data.watchdog||{}
  const adapters=(data.adapters||{}).adapters||[]
  const modes=data.working_modes||[
   {id:'discussion',zh:'討論',tab:'talk'},
   {id:'research',zh:'研究',tab:'studio'},
   {id:'engineering',zh:'工程',tab:'agent8'},
   {id:'monitor',zh:'監控',tab:'orchestrator16'},
   {id:'review',zh:'審查',tab:'evidence'},
  ]

  // Compact header: "主機與資源" + actions (no back button or legacy OS title in unified shell)
  const head=mk('div','orch16-head')
  const hl=mk('div','orch16-head-left')
  if(!unified){
   const backBtn=mk('button','zen-back-btn15','← 返回對話')
   backBtn.type='button';backBtn.onclick=()=>window.goTab?.('talk')
   hl.append(backBtn)
  }
  hl.append(mk('h2','','主機與資源'))
  if(proj&&!unified)hl.append(badge(proj.mode==='read_only'?'唯讀':'託管',proj.mode==='read_only'?'warn':'ok'))
  const hr=mk('div','orch16-head-right')
  const statusLine=mk('span','orch16-meta-inline',`更新 ${fmtTime(data.generated_at)} · 每 ${wd.schedule?.interval_s||60}s 巡檢（零 LLM）`)
  const runWdBtn=mk('button','orch16-btn-primary','立即巡檢')
  runWdBtn.type='button'
  runWdBtn.onclick=async()=>{
   runWdBtn.disabled=true;runWdBtn.textContent='巡檢中…'
   try{await local('orchestrator16',{action:'watchdog',sync_results:true,dispatch:false});await load(true)}
   catch(e){statusLine.textContent=e.message||'巡檢失敗'}
   finally{runWdBtn.disabled=false;runWdBtn.textContent='立即巡檢'}
  }
  const refBtn=mk('button','orch16-btn','重新整理')
  refBtn.type='button';refBtn.onclick=()=>load(true)
  hr.append(runWdBtn,refBtn)
  head.append(hl,hr)
  view.append(head)
  view.append(statusLine)

  // Standalone fallback only: unified shell already provides primary navigation in .dw-rail.
  if(!unified){
   const modeBar=mk('nav','orch16-modes')
   modeBar.setAttribute('aria-label','工作模式')
   for(const m of modes){
    const mb=mk('button','orch16-mode-btn',m.zh?`${m.zh} (${m.label||m.id})`:m.id)
    mb.type='button'
    mb.setAttribute('aria-pressed',String(m.id==='monitor'))
    mb.onclick=()=>window.goTab?.(m.tab||'talk')
    modeBar.append(mb)
   }
   view.append(modeBar)
  }

  // Primary Attention 1: Host Connectivity vs Watchdog Health vs Scheduling/Exceptions
  const totalH=wd.total_hosts??hosts.length
  const connected=wd.connected_hosts??hosts.filter(h=>h.connectivity==='online'||(h.status==='online'&&h.snapshot)).length
  const healthy=wd.healthy_hosts??hosts.filter(h=>h.status==='online'&&h.fault_class==='ok').length
  const standbyCount=hosts.filter(h=>h.status==='standby').length
  const faultCount=hosts.filter(h=>h.status==='fault'||h.status==='degraded').length
  const activeQueue=queue.filter(t=>['running','queued','ready'].includes(t.status))
  const anomalyEvents=events.filter(e=>['warn','error'].includes(e.severity))

  const strip=mk('div','orch16-strip')
  const makeStat=(label,val,sub,tone='')=>{
   const item=mk('div','orch16-stat')
   item.append(mk('span','orch16-stat-label',label),mk('strong','orch16-stat-val',val))
   const subEl=mk('span','orch16-stat-sub',sub)
   if(tone)subEl.dataset.tone=tone
   item.append(subEl)
   return item
  }
  strip.append(
   makeStat('主機連線',`${connected} / ${totalH}`,standbyCount?`${standbyCount} 台選用待機`:(connected===totalH&&totalH>0?'SSH 與本機皆可達':'部分主機無法連線'),faultCount?'warn':'ok'),
   makeStat('Watchdog 健康',`${healthy} / ${totalH-standbyCount}`,faultCount?`${faultCount} 台需檢視異常`:(standbyCount?'在線主機健康（其餘待機）':'所有主機健康'),faultCount?'warn':'ok'),
   makeStat('排程與異常',`${activeQueue.length} 執行 · ${locks.length} 鎖`,anomalyEvents.length?`近期 ${anomalyEvents.length} 筆警示`:'無近期異常',anomalyEvents.length?'warn':'ok')
  )
  view.append(strip)

  // Primary Attention 2: Resource Utilization Table (compact 5-col, zero horizontal clip at 1440px)
  const resSec=mk('section','orch16-section')
  resSec.append(mk('h3','orch16-sec-title','主機連線與資源使用'))
  if(!hosts.length){
   resSec.append(mk('p','orch16-empty','尚無註冊主機，請執行 duoctl.py orch-bootstrap。'))
  }else{
   const tblWrap=mk('div','orch16-table-wrap')
   const tbl=mk('table','orch16-table')
   const thead=mk('thead')
   const htr=mk('tr')
   for(const col of ['主機','連線 / 健康','CPU · RAM · 儲存','GPU · VRAM · 溫度','tmux / Log 心跳']){
    htr.append(mk('th','',col))
   }
   thead.append(htr);tbl.append(thead)
   const tbody=mk('tbody')
   for(const h of hosts){
    const s=h.snapshot||{}
    const g=(s.gpu?.devices||[])[0]
    const conn=h.connectivity||(h.fault_class?.startsWith('ssh_')?'offline':(s.hostname?'online':'unknown'))
    const healthTxt=h.fault_class==='ok'?'正常':`${h.status} · ${h.fault_class}`
    const tr=mk('tr')
    const nameTd=mk('td')
    const nameBox=mk('div','orch16-cell-stack')
    nameBox.append(mk('strong','',h.label),mk('span','orch16-mono',`${h.transport}${s.latency_ms!=null?` · ${Math.round(s.latency_ms)} ms`:''}`))
    nameTd.append(nameBox)

    const stateTd=mk('td')
    const stateBox=mk('div','orch16-cell-stack')
    const connLabel=conn==='online'?'連線：在線':conn==='standby'?'連線：待機':conn==='offline'?'連線：離線':'連線：未知'
    const healthLabel=h.status==='standby'?'健康：待機（選用節點）':`健康：${healthTxt}`
    stateBox.append(
     badge(connLabel,toneOf(conn)),
     badge(healthLabel,h.status==='standby'?'':toneOf(h.fault_class==='ok'?'ok':h.status))
    )
    const snapAge=s.at?(Date.now()/1000-s.at):null
    if(snapAge!=null&&snapAge>300)stateBox.append(mk('span','orch16-mono',`快取快照 · ${fmtIdle(snapAge)}`))
    if(h.consecutive_failures>0)stateBox.append(mk('span','orch16-mono',`重試 ${h.consecutive_failures}/${(h.config?.max_retries)||3}${h.status==='standby'?'（已暫停）':''}`))
    stateTd.append(stateBox)

    const sysTd=mk('td')
    const sysBox=mk('div','orch16-cell-stack orch16-num')
    sysBox.append(
     mk('div','',`CPU ${s.loadavg?`${s.loadavg[0]} / ${s.cpu_cores||'?'}c`:'—'}`),
     mk('div','',`RAM ${s.ram?`${s.ram.used_gb}/${s.ram.total_gb}G (${s.ram.used_pct}%)`:'—'}`),
     mk('div','',`Disk 剩 ${s.disk?`${s.disk.free_gb}G (${s.disk.used_pct}%)`:'—'}`)
    )
    sysTd.append(sysBox)

    const gpuTd=mk('td')
    const gpuBox=mk('div','orch16-cell-stack orch16-num')
    if(g){
     gpuBox.append(
      mk('div','',`${g.name.replace('NVIDIA GeForce ','')} · ${g.util_pct}%`),
      mk('div','',`${g.mem_used_mib}/${g.mem_total_mib} MiB`),
      mk('div','',`${g.temp_c}°C`)
     )
    }else{
     gpuBox.append(mk('div','orch16-mono',s.gpu?.error||'無 GPU'))
    }
    gpuTd.append(gpuBox)

    const logTd=mk('td')
    const logBox=mk('div','orch16-cell-stack orch16-cell-log')
    logBox.append(mk('div','orch16-mono',`tmux: ${(s.tmux_sessions||[]).join(', ')||'無'}`))
    const logs=s.logs||[]
    const topLog=logs[0]
    if(topLog){
     const isDone=/^DONE/i.test(String(topLog.tail||''))||logs.some(l=>String(l.name||'').endsWith('.status')&&/^DONE/i.test(String(l.tail||'')))
     logBox.append(mk('div','orch16-mono',`${topLog.name} (${fmtIdle(topLog.idle_s)})${isDone?' · 已完成':''}`))
    }
    logTd.append(logBox)
    tr.append(nameTd,stateTd,sysTd,gpuTd,logTd)
    tbody.append(tr)
   }
   tbl.append(tbody);tblWrap.append(tbl);resSec.append(tblWrap)
  }
  view.append(resSec)

  // Primary Attention 3: Scheduling, Ownership Locks & Exceptions
  const schedSec=mk('section','orch16-section')
  schedSec.append(mk('h3','orch16-sec-title','排程、所有權鎖與異常'))

  // Single-owner locks table
  const lockFold=mk('details','orch16-fold')
  lockFold.open=true
  lockFold.append(mk('summary','',`資源鎖與所有權（${locks.length}）`))
  const lockBody=mk('div','orch16-fold-body')
  if(!locks.length){
   lockBody.append(mk('p','orch16-empty','目前無啟用中的資源鎖。'))
  }else{
   const lWrap=mk('div','orch16-table-wrap')
   const lTbl=mk('table','orch16-table')
   const lHead=mk('thead');const lr0=mk('tr')
   for(const col of ['鎖定範圍','持有者','狀態','說明'])lr0.append(mk('th','',col))
   lHead.append(lr0);lTbl.append(lHead)
   const lTbody=mk('tbody')
   for(const lk of locks){
    const tr=mk('tr')
    tr.append(mk('td','orch16-mono',lk.lock_key),mk('td','orch16-mono',`${lk.owner_kind}:${lk.owner_id}`),
     (()=>{const td=mk('td');td.append(badge('LOCKED','warn'));return td})(),
     mk('td','',lk.note||'—'))
    lTbody.append(tr)
   }
   lTbl.append(lTbody);lWrap.append(lTbl);lockBody.append(lWrap)
  }
  lockFold.append(lockBody);schedSec.append(lockFold)

  // Queue / Scheduled Tasks (no unrelated research progress metrics)
  const qFold=mk('details','orch16-fold')
  qFold.open=false
  qFold.append(mk('summary','',`排程任務與佇列（${queue.length}）`))
  const qBody=mk('div','orch16-fold-body')
  if(!queue.length){
   qBody.append(mk('p','orch16-empty','目前無排程任務。'))
  }else{
   const qWrap=mk('div','orch16-table-wrap')
   const qTbl=mk('table','orch16-table')
   const qHead=mk('thead');const qr0=mk('tr')
   for(const col of ['任務','所有權','主機','優先','狀態','Checkpoint'])qr0.append(mk('th','',col))
   qHead.append(qr0);qTbl.append(qHead)
   const qTbody=mk('tbody')
   for(const t of queue.slice(0,25)){
    const tr=mk('tr')
    const titleTd=mk('td');titleTd.append(mk('strong','',t.title),mk('div','orch16-mono',t.id))
    tr.append(titleTd,mk('td','orch16-mono',t.owner),mk('td','orch16-mono',t.host_id||'—'),
     mk('td','orch16-num',String(t.priority)),
     (()=>{const td=mk('td');td.append(badge(t.status,toneOf(t.status)));return td})(),
     mk('td','orch16-mono',t.checkpoint_path?'已記錄':'—'))
    qTbody.append(tr)
   }
   qTbl.append(qTbody);qWrap.append(qTbl);qBody.append(qWrap)
  }
  qFold.append(qBody);schedSec.append(qFold)

  // Watchdog Events & Exceptions
  const eFold=mk('details','orch16-fold')
  eFold.open=anomalyEvents.length>0
  eFold.append(mk('summary','',`Watchdog 事件與異常紀錄（${events.length}）`))
  const eBody=mk('div','orch16-fold-body')
  if(!events.length){
   eBody.append(mk('p','orch16-empty','尚無事件紀錄。'))
  }else{
   for(const ev of events.slice(0,20)){
    const row=mk('div','orch16-log-row')
    const main=mk('div','orch16-log-main')
    main.append(mk('span','',ev.message),mk('span','orch16-mono',`${fmtTime(ev.created)} · ${ev.host_id||ev.kind}${ev.fault_class?` · ${ev.fault_class}`:''}`))
    row.append(main,badge(ev.severity,toneOf(ev.severity)))
    eBody.append(row)
   }
  }
  eFold.append(eBody);schedSec.append(eFold)

  // Authorized Controls: worker coordination / agent dispatch / peer controls (only if present)
  const coordination=data.worker_coordination||{}
  const dispatch=data.agent_dispatch||[]
  const peerRows=data.peer_review||[]
  if(coordination.hosts?.length||coordination.tasks?.length||dispatch.length||peerRows.length){
   const cFold=mk('details','orch16-fold')
   cFold.append(mk('summary','',`授權控制與外部派發狀態`))
   const cBody=mk('div','orch16-fold-body')
   for(const h of coordination.hosts||[])
    cBody.append(mk('div','orch16-log-row',`${h.id} · ${h.state} · ${h.reason}`))
   for(const task of coordination.tasks||[])
    cBody.append(mk('div','orch16-log-row',[`${task.project}/${task.id}`,task.owner,task.state,task.host,task.reason].filter(Boolean).join(' · ')))
   for(const task of dispatch)
    cBody.append(mk('div','orch16-log-row',[`${task.project_id} · 第 ${task.round} 輪`,task.owner,task.agent_id,task.state,task.approval_state,task.reason].filter(Boolean).join(' · ')))
   for(const row of peerRows){
    const pRow=mk('div','orch16-log-row')
    pRow.append(mk('span','',`${row.project} · 第 ${row.iteration} 輪 · ${row.state}`))
    const ctrlWrap=mk('div','orch16-head-right')
    const control=mk('button','orch16-btn',row.paused?'恢復':'暫停')
    control.type='button'
    control.onclick=async()=>{
     try{await local('orchestrator16',{action:row.paused?'peer_resume':'peer_pause',project:row.project});await load(true)}
     catch(error){statusLine.textContent=error.message}
    }
    ctrlWrap.append(control)
    if(row.state==='BLOCKED_APPROVAL'&&row.task){
     const approve=mk('button','orch16-btn-primary','核准派發')
     approve.type='button'
     approve.onclick=async()=>{
      try{await local('orchestrator16',{action:'peer_approve',project:row.project,task:row.task});await load(true)}
      catch(error){statusLine.textContent=error.message}
     }
     ctrlWrap.append(approve)
    }
    pRow.append(ctrlWrap)
    cBody.append(pRow)
   }
   cFold.append(cBody);schedSec.append(cFold)
  }

  // External CLI Adapters (on-demand probe, zero polling)
  const aFold=mk('details','orch16-fold')
  aFold.append(mk('summary','',`外部 Agent CLI 介面（${adapters.length||'按需偵測'}）`))
  const aBody=mk('div','orch16-fold-body')
  if(!adapters.length){
   const probeBtn=mk('button','orch16-btn','偵測官方 CLI 介面')
   probeBtn.type='button'
   probeBtn.onclick=async()=>{
    probeBtn.disabled=true;probeBtn.textContent='偵測中…'
    try{const res=await local('orchestrator16',{action:'adapters',force:true});render({...lastData,adapters:res})}
    catch(e){statusLine.textContent=e.message||'偵測失敗'}
   }
   aBody.append(mk('p','orch16-empty','僅透過官方 CLI 與唯讀檔案協作，不假設控制 Antigravity GUI。'),probeBtn)
  }else{
   aBody.append(mk('p','orch16-empty',data.adapters.gui_control_policy||''))
   for(const a of adapters){
    const row=mk('div','orch16-log-row')
    const main=mk('div','orch16-log-main')
    main.append(mk('strong','',`${a.label} ${a.version?`(${a.version})`:''}`))
    const caps=[a.non_interactive?'非互動':'',a.structured_output?'JSON Schema':'',a.session_resume?'續跑':'',a.quota_api?'額度 API':'','GUI直控:否'].filter(Boolean).join(' · ')
    main.append(mk('span','orch16-mono',`${a.note||''} · ${caps}`))
    row.append(main,badge(a.authenticated?'已登入':a.installed?'未登入':'未安裝',a.authenticated?'ok':'warn'))
    aBody.append(row)
   }
  }
  aFold.append(aBody);schedSec.append(aFold)
  view.append(schedSec)
 }

 const load=async(includeAdapters=false)=>{
  try{
   const res=await local('orchestrator16',{action:'dashboard',include_quota:false,include_adapters:includeAdapters})
   render(res)
  }catch(e){
   view.replaceChildren(mk('p','orch16-empty',`無法載入主機與資源：${e.message||e}`))
  }
 }
}

function initZenAgent15(){
 const root=document.documentElement
 root.classList.add('zen15')
 const setDrawer=(open)=>{
  root.classList.toggle('drawer-open',open)
  const bg=el('zenBackdrop15')
  if(bg)bg.hidden=!open
 }

 const header=document.querySelector('main>header')
 const qHeader=el('quota-header')
 const aside=document.querySelector('.layout>aside')
 if(header&&!el('zenMenuBtn15')){
  const menuBtn=document.createElement('button')
  menuBtn.id='zenMenuBtn15'
  menuBtn.type='button'
  menuBtn.className='zen-icon-btn zen-only15'
  menuBtn.setAttribute('aria-label','開啟選單與排程')
  menuBtn.title='選單、主題與排程'
  menuBtn.textContent='☰'
  menuBtn.onclick=()=>setDrawer(!root.classList.contains('drawer-open'))
  header.prepend(menuBtn)
 }
 if(qHeader&&!el('zenNewBtn15')){
  const newBtn=document.createElement('button')
  newBtn.id='zenNewBtn15'
  newBtn.type='button'
  newBtn.className='zen-icon-btn zen-only15'
  newBtn.textContent='＋ 新對話'
  newBtn.onclick=()=>{el('new')?.click();setDrawer(false);el('question')?.focus()}
  const themeBtn=document.createElement('button')
  themeBtn.id='zenThemeBtn15'
  themeBtn.type='button'
  themeBtn.className='zen-icon-btn zen-only15'
  const syncThemeIcon=()=>{themeBtn.textContent=root.classList.contains('night')?'☀':'☾'}
  syncThemeIcon()
  themeBtn.title='切換深淺色主題'
  themeBtn.onclick=()=>{el('theme')?.click();syncThemeIcon()}
  const swapBtn=document.createElement('button')
  swapBtn.id='zenSwapSplit15'
  swapBtn.type='button'
  swapBtn.className='zen-icon-btn zen-only15'
  swapBtn.textContent='⇄ 左右互換'
  swapBtn.title='切換討論與任務的左右位置'
  const applySwap=(swapped)=>{
   root.classList.toggle('split-swap15',swapped)
   try{localStorage.setItem('duo15-split-swap',swapped?'1':'0')}catch{}
  }
  try{if(localStorage.getItem('duo15-split-swap')==='1')root.classList.add('split-swap15')}catch{}
  swapBtn.onclick=()=>applySwap(!root.classList.contains('split-swap15'))
  qHeader.append(swapBtn,newBtn,themeBtn)
 }
 if(!el('zenBackdrop15')){
  const bg=document.createElement('div')
  bg.id='zenBackdrop15'
  bg.hidden=true
  bg.onclick=()=>setDrawer(false)
  document.body.append(bg)
 }
 if(aside&&!el('zenDrawerHead15')){
  const dHead=document.createElement('div')
  dHead.id='zenDrawerHead15'
  dHead.className='zen-drawer-head zen-only15'
  const dTitle=document.createElement('strong')
  dTitle.textContent='Duo 選單'
  const closeBtn=document.createElement('button')
  closeBtn.type='button'
  closeBtn.textContent='✕'
  closeBtn.setAttribute('aria-label','關閉選單')
  closeBtn.onclick=()=>setDrawer(false)
  dHead.append(dTitle,closeBtn)
  aside.prepend(dHead)

  const quick=document.createElement('nav')
  quick.id='zenQuick15'
  quick.className='zen-quick15'
  const addQuick=(label,fn)=>{
   const b=document.createElement('button')
   b.type='button'
   b.textContent=label
   b.onclick=()=>{fn();setDrawer(false)}
   quick.append(b)
  }
  addQuick('研究監控',()=>{window.openOrchestrator16?.()})
  addQuick('模型用量',()=>{goTab?.('usage')})
  addQuick('背景工作',()=>{goTab?.('studio')})
  addQuick('電腦畫面',()=>{
   const proto=location.protocol==='https:'?'https:':'http:'
   const host=location.hostname||'127.0.0.1'
   window.open(`${proto}//${host}:6080/vnc.html?autoconnect=true&resize=scale`,'_blank','noopener')
  })
  addQuick('匯出 MD',()=>{el('save')?.click()})
  const intro=el('intro')
  if(intro)intro.after(quick)
  else aside.append(quick)
  const tools=el('globalTools128')
  if(tools)tools.open=true

  const brandTitle=document.querySelector('main>header strong')
  if(brandTitle){brandTitle.title='回到對話';brandTitle.onclick=()=>goTab?.('talk')}
 }

 const blank=el('blank')
 const emptyLabel=el('emptyLabel')
 if(blank&&emptyLabel&&!el('zenHeroSub15')){
  emptyLabel.textContent='想讓 Duo 幫你做什麼？'
  const sub=document.createElement('p')
  sub.id='zenHeroSub15'
  sub.className='zen-hero-sub zen-only15'
  sub.textContent='輸入需求、貼上網址或拖入檔案，Duo 自動處理。'
  emptyLabel.after(sub)
  const ideasBox=el('ideas')
  if(ideasBox){
   const starters=[
    ['分析檔案 / ZIP','請幫我分析我附上的檔案或 ZIP，整理重點與下一步建議。'],
    ['寫程式並驗證','請幫我寫一段可執行的程式並附上自動測試驗證結果。'],
    ['整理進度與待辦','請幫我整理目前專案進度、待解問題與最優先的下一步。'],
   ]
   ideasBox.replaceChildren(...starters.map(([label,prompt])=>{
    const b=document.createElement('button')
    b.type='button'
    b.dataset.idea=prompt
    b.textContent=label
    b.onclick=()=>{
     const q=el('question')
     if(!q)return
     q.value=prompt
     draft?.()
     q.dispatchEvent(new Event('input'))
     q.focus()
    }
    return b
   }))
  }
 }
 for(const tabId of ['usage','studio']){
  const panel=el(tabId)
  if(panel&&!panel.querySelector('.zen-back-btn15')){
   const back=document.createElement('button')
   back.type='button'
   back.className='zen-back-btn15 zen-only15'
   back.textContent='← 返回對話'
   back.onclick=()=>goTab?.('talk')
   panel.prepend(back)
  }
 }

 const qBox=el('question')
 if(qBox)qBox.placeholder='輸入需求、網址或拖入檔案 / ZIP…'

 const attachBtn=el('attach83')
 if(attachBtn)attachBtn.textContent='＋ 檔案 / ZIP'

 const sendMain=el('sendMain')
 let dispatching15=false
 sendMain?.addEventListener('click',async(ev)=>{
  if(!root.classList.contains('zen15')||dispatching15)return
  const text=qBox?.value?.trim()||''
  if(!text)return
  ev.stopImmediatePropagation()
  dispatching15=true
  try{
   const hasFiles=Boolean(el('names83')?.textContent?.trim()||el('names9')?.textContent?.trim())
   let plan={route:'chat',method:'assistant',prefer:'o',rounds:0}
   if(shared114){
    try{plan=await local('dispatch15',{prompt:text,has_files:hasFiles,topic:current});window.__duoClearDispatchErr15?.()}catch{window.__duoReportDispatchErr15?.()}
   }
   const cMode=el('composerMode'), m9=el('mode9'), p9=el('prefer9')
   if(p9&&plan.prefer)p9.value=plan.prefer
   if(plan.route==='agent'){
    if(m9&&plan.method)m9.value=plan.method
    if(cMode&&cMode.value!=='run'){cMode.value='run';cMode.dispatchEvent(new Event('change'))}
   }else{
    if(cMode&&cMode.value!=='chat'){cMode.value='chat';cMode.dispatchEvent(new Event('change'))}
   }
   sendMain.click()
  }finally{
   dispatching15=false
  }
 },true)

 const modelScope=el('workspaceModelScope'), gmEl=el('gm'), omEl=el('om'), cmEl=el('cm'), schedPanel=el('scheduler15Panel')
 if(aside&&modelScope&&!el('zenModelBox15')){
  const box=document.createElement('div')
  box.id='zenModelBox15'
  box.className='zen-only15'
  const wrap=(text,node)=>{
   const row=document.createElement('div')
   row.className='zen-field15'
   const lbl=document.createElement('label')
   if(node.id)lbl.setAttribute('for',node.id)
   lbl.textContent=text
   row.append(lbl,node)
   return row
  }
  box.append(wrap('模型授權',modelScope))
  const gmRow=gmEl?wrap('Gemini 規格',gmEl):null
  const omRow=omEl?wrap('Codex 規格（留空預設）',omEl):null
  const cmRow=cmEl?wrap('Claude 規格',cmEl):null
  if(gmRow)box.append(gmRow)
  if(omRow)box.append(omRow)
  if(cmRow)box.append(cmRow)
  let fold=el('zenSystemFold15')
  if(!fold){
   fold=document.createElement('details')
   fold.id='zenSystemFold15'
   fold.className='zen-only15'
   const sum=document.createElement('summary')
   sum.textContent='系統與排程'
   const dot=document.createElement('span')
   dot.id='zenSystemDot15'
   dot.className='zen-dot15'
   dot.hidden=true
   sum.append(dot)
   const body=document.createElement('div')
   body.className='zen-fold-body15'
   fold.append(sum,body)
   aside.append(fold)
  }
  const foldBody=fold.querySelector('.zen-fold-body15')
  if(foldBody){
   foldBody.append(box)
   if(schedPanel)foldBody.append(schedPanel)
  }
  const syncModelVisibility=()=>{
   const v=modelScope.value
   if(gmRow)gmRow.hidden=(v==='o'||v==='c'||v==='f')
   if(omRow)omRow.hidden=(v==='g'||v==='c'||v==='f')
   if(cmRow)cmRow.hidden=(v!=='c')
   if(v==='g'){
    if(el('prefer9'))el('prefer9').value='g'
    if(el('judge'))el('judge').value='g'
   }else if(v==='o'){
    if(el('prefer9'))el('prefer9').value='o'
    if(el('judge'))el('judge').value='o'
   }else if(v==='c'){
    if(el('third'))el('third').checked=true
   }
  }
  modelScope.addEventListener('change',()=>{syncModelVisibility();el('saveWorkspace')?.click()})
  syncModelVisibility()
 }

 if(shared114&&header&&!el('zenAuthBanner15')){
  const banner=document.createElement('div')
  banner.id='zenAuthBanner15'
  banner.setAttribute('role','alert')
  banner.hidden=true
  const mainRow=document.createElement('div')
  mainRow.className='zen-auth-row'
  const msg=document.createElement('span')
  msg.className='zen-auth-msg'
  const moreBtn=document.createElement('button')
  moreBtn.type='button'
  moreBtn.className='zen-auth-more'
  moreBtn.hidden=true
  const acts=document.createElement('div')
  acts.className='zen-auth-actions'
  const primaryBtn=document.createElement('button')
  primaryBtn.type='button'
  primaryBtn.hidden=true
  const retryBtn=document.createElement('button')
  retryBtn.type='button'
  retryBtn.textContent='重新檢查'
  acts.append(moreBtn,primaryBtn,retryBtn)
  mainRow.append(msg,acts)
  const extraList=document.createElement('div')
  extraList.className='zen-auth-list'
  extraList.hidden=true
  banner.append(mainRow,extraList)
  header.after(banner)

  let transientAlert=null
  let lastAlerts=[]
  moreBtn.onclick=()=>{extraList.hidden=!extraList.hidden}

  const renderAlerts=(list)=>{
   const all=transientAlert?[transientAlert,...list]:list
   lastAlerts=all
   if(!all.length){
    banner.hidden=true
    extraList.hidden=true
    return
   }
   const top=all[0]
   banner.dataset.level=top.level||'warn'
   msg.textContent=`⚠️ ${top.title} · ${top.message}`
   if(all.length>1){
    moreBtn.hidden=false
    moreBtn.textContent=`+${all.length-1}`
    extraList.replaceChildren(...all.slice(1).map(a=>{
     const row=document.createElement('div')
     row.textContent=`• ${a.title} · ${a.message}`
     return row
    }))
   }else{
    moreBtn.hidden=true
    extraList.hidden=true
   }
   if(top.kind==='auth'){
    const cmd=top.command||'agy login'
    primaryBtn.hidden=false
    primaryBtn.textContent='複製指令'
    primaryBtn.onclick=async()=>{
     try{await navigator.clipboard.writeText(cmd);primaryBtn.textContent='已複製'}
     catch{primaryBtn.textContent=cmd}
     setTimeout(()=>{if(primaryBtn.textContent==='已複製'||primaryBtn.textContent===cmd)primaryBtn.textContent='複製指令'},1800)
    }
   }else if(top.kind==='job'){
    primaryBtn.hidden=false
    primaryBtn.textContent='查看工作'
    primaryBtn.onclick=()=>{goTab?.('studio')}
   }else if(top.kind==='scheduler'){
    primaryBtn.hidden=false
    primaryBtn.textContent='查看排程'
    primaryBtn.onclick=()=>{
     setDrawer(true)
     const fold=el('zenSystemFold15')
     if(fold)fold.open=true
    }
   }else{
    primaryBtn.hidden=true
    primaryBtn.onclick=null
   }
   banner.hidden=false
  }

  window.__duoReportDispatchErr15=()=>{
   transientAlert={kind:'dispatch',level:'warn',title:'自動路由暫時失敗',message:'已改用一般對話'}
   renderAlerts(lastAlerts.filter(a=>a.kind!=='dispatch'))
  }
  window.__duoClearDispatchErr15=()=>{
   if(transientAlert){transientAlert=null;renderAlerts(lastAlerts.filter(a=>a.kind!=='dispatch'))}
  }

  const checkHealth=async(force=false)=>{
   try{
    const res=await local('health15',{force})
    const alerts=res?.alerts||[]
    const dot=el('zenSystemDot15')
    if(dot)dot.hidden=!(res?.scheduler_errors>0)
    if(transientAlert&&transientAlert.kind==='offline')transientAlert=null
    renderAlerts(alerts)
   }catch{
    transientAlert={kind:'offline',level:'error',title:'後端無回應',message:'請確認 duo-engine 服務狀態'}
    renderAlerts([])
   }
  }
  retryBtn.onclick=()=>checkHealth(true)
  setTimeout(()=>checkHealth(false),1200)
  setInterval(()=>{if(!document.hidden)checkHealth(false)},30000)
 }

 document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&root.classList.contains('drawer-open'))setDrawer(false)
 })


}

autoGrowQuestion15()
initScheduler15()
initZenAgent15()
initOrchestrator16()

if(shared114)start114()
else syncMessage114('瀏覽器本機模式')
