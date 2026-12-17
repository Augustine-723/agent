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
 const shell=document.querySelector('.layout')
 shell.inert=true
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
 finally{shell.inert=false}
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
if(shared114)start114()
else syncMessage114('瀏覽器本機模式')
