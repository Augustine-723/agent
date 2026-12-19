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
  if(!document.hidden)await refresh114()
  poll114=setTimeout(cycle,busyChat114()?850:3500)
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

if(shared114)start114()
else syncMessage114('瀏覽器本機模式')
