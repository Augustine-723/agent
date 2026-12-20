function initRuntimeWorkspace19(){
 const main=document.querySelector('main')
 if(!main||document.getElementById('runtime19View'))return
 const section=document.createElement('section')
 section.id='runtime19View'
 section.hidden=true
 section.setAttribute('aria-label','DuoAI Workspace')
 main.append(section)
 const style=document.createElement('style')
 style.textContent=`
 main[data-runtime19] > :not(header):not(#runtime19View){display:none!important}
 main[data-runtime19] header .runtime19-launch{display:none!important}
 #runtime19View{padding:.75rem 0}
 .dw-shell{display:grid;grid-template-columns:13rem minmax(0,1fr) 18.5rem;gap:.9rem;align-items:start}
 .dw-shell.dw-activity-collapsed{grid-template-columns:13rem minmax(0,1fr)}
 .dw-shell.dw-activity-collapsed .dw-activity{display:none}
 .dw-panel{background:var(--paper,#fff);border:1px solid var(--line,#a4a4a455);border-radius:12px;padding:.85rem;min-width:0}
 .dw-panel h2{margin:0 0 .65rem;font-size:.98rem;font-weight:700;letter-spacing:.01em}
 .dw-rail{position:sticky;top:64px;display:flex;flex-direction:column;gap:.25rem}
 .dw-rail-group{font-size:.72rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted,#666);margin:.6rem .25rem .2rem}
 .dw-nav-btn{width:100%;text-align:left;padding:.45rem .6rem;border-radius:8px;border:1px solid transparent;background:transparent;color:var(--ink,inherit);font-size:.88rem;cursor:pointer;margin:0}
 .dw-nav-btn:hover{background:var(--subtle,#0000000d)}
 .dw-nav-btn[aria-current="page"]{background:var(--tint,#e4f3ec);color:var(--accent,#006e64);font-weight:600}
 .dw-topbar{display:flex;align-items:center;justify-content:space-between;gap:.5rem;margin-bottom:.65rem;flex-wrap:wrap}
 .dw-topbar-left,.dw-topbar-right{display:flex;align-items:center;gap:.4rem;flex-wrap:wrap}
 .dw-topbar button{margin:0;padding:.35rem .65rem;font-size:.85rem}
 .dw-panel form{display:grid;gap:.5rem}
 .dw-panel textarea,.dw-panel input:not([type=checkbox]){width:100%;box-sizing:border-box}
 .dw-panel pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.82rem}
 .dw-panel article{padding:.6rem 0;border-top:1px solid var(--line,#a4a4a444);overflow-wrap:anywhere}
 .dw-panel article small{display:block;margin-top:.2rem;color:var(--muted,#666);font-size:.78rem}
 .dw-meta{display:flex;flex-wrap:wrap;gap:.35rem;margin:.35rem 0}
 .dw-badge{font-size:.75rem;padding:.1rem .45rem;border:1px solid var(--line,#a4a4a455);border-radius:6px;color:var(--muted,#555);background:var(--subtle,#00000006)}
 .dw-notice{border:1px solid var(--line,#a4a4a455);border-radius:8px;padding:.75rem .9rem;margin-bottom:.75rem;line-height:1.45;background:var(--subtle,#00000005)}
 .dw-notice strong{display:block;margin-bottom:.25rem}
 .dw-notice p{margin:.25rem 0 .5rem;opacity:.9;font-size:.9rem}
 .dw-controls{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center}
 .dw-controls select,.dw-controls input:not([type=checkbox]){width:auto;min-width:7.2rem;flex:1 1 7.2rem;margin:0}
 .dw-controls select[aria-label="模型選擇"]{min-width:14rem;flex:2 1 14rem}
 .dw-controls label{display:inline-flex;align-items:center;gap:.35rem;cursor:pointer;white-space:nowrap;flex:0 0 auto;font-size:.88rem}
 .dw-controls input[type=checkbox]{width:auto!important;min-width:0!important;flex:0 0 auto;margin:0}
 .dw-empty{color:var(--muted,#666);font-size:.88rem;margin:.45rem 0}
 .dw-proj-list{display:flex;flex-direction:column;gap:.25rem;margin:.25rem 0 .5rem}
 .dw-proj-btn{width:100%;text-align:left;padding:.4rem .55rem;border-radius:8px;border:1px solid var(--line,#a4a4a444);background:transparent;color:var(--ink,inherit);font-size:.84rem;cursor:pointer;margin:0}
 .dw-proj-btn[aria-pressed="true"]{border-color:var(--accent,#006e64);background:var(--tint,#e4f3ec);font-weight:600}
 .dw-divider{border:0;border-top:1px solid var(--line,#a4a4a444);margin:.5rem 0}
 @media(max-width:1100px){
  .dw-shell{grid-template-columns:12rem minmax(0,1fr)}
  .dw-activity{grid-column:1 / -1}
 }
 @media(max-width:760px){
  .dw-shell,.dw-shell.dw-activity-collapsed{grid-template-columns:minmax(0,1fr)}
  .dw-rail{position:static;flex-direction:row;flex-wrap:wrap;gap:.3rem;padding:.55rem}
  .dw-rail-group{display:none}
  .dw-divider{width:100%;margin:.25rem 0}
  .dw-proj-list{width:100%;flex-direction:row;flex-wrap:wrap;margin:0}
  .dw-proj-btn{width:auto;flex:1 1 auto}
  .dw-nav-btn{width:auto;white-space:nowrap;padding:.35rem .55rem;flex:0 0 auto}
 }
 `
 document.head.append(style)
 const node=(tag,text)=>{
  const item=document.createElement(tag)
  if(text!=null)item.textContent=text
  return item
 }
 const button=(name,handler,cls)=>{
  const item=node('button',name)
  item.type='button'
  if(cls)item.className=cls
  item.onclick=handler
  return item
 }
 let selected=null
 let draft=''
 let requestId=null
 let version=0
 let pollTimer=null
 let pollErrors=0
 let activityCollapsed=false
 let activeView='conversation'
 const launch=button('工作區',()=>open(),'runtime19-launch')
 const title=main.querySelector('header')
 title?.append(launch)
 const stopPoll=()=>{if(pollTimer){clearTimeout(pollTimer);pollTimer=null}}
 const schedulePoll=(hasActive)=>{
  stopPoll()
  if(section.hidden||document.hidden||!hasActive)return
  const delay=pollErrors?Math.min(20000,4000*(2**pollErrors)):4000
  pollTimer=setTimeout(()=>refresh(),delay)
 }
 const close=(tabId)=>{
  stopPoll()
  section.hidden=true
  delete main.dataset.runtime19
  if(tabId)window.goTab?.(tabId)
 }
 const open=()=>{
  activeView='conversation'
  main.dataset.runtime19='true'
  section.hidden=false
  return refresh()
 }
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden)stopPoll()
  else if(!section.hidden)refresh()
 })
 const refresh=async()=>{
  const readVersion=++version
  try{
   const response=await local('runtime19',{action:'workspace',project_id:selected})
   pollErrors=0
   if(!section.hidden&&readVersion===version){
    render(response)
    const active=(response.tasks||[]).some(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state))
    schedulePoll(active)
   }
  }catch(error){
   pollErrors=Math.min(pollErrors+1,4)
   if(!section.hidden&&readVersion===version){
    section.replaceChildren(button('返回對話',()=>close('talk')),node('p',error.message))
    schedulePoll(true)
   }
  }
 }
 // Keep persistent top-bar shortcut inside legacy views so switching back is 1 click
 const navItems=[
  {group:'工作區'},
  {id:'conversation',label:'對話',action:()=>open()},
  {id:'talk',label:'討論與檔案',action:()=>close('talk')},
  {id:'agent8',label:'Terminal 與 Git',action:()=>close('agent8')},
  {group:'研究與資源'},
  {id:'studio',label:'研究任務',action:()=>close('studio')},
  {id:'evidence',label:'審查與證據',action:()=>close('evidence')},
  {id:'orchestrator16',label:'主機與資源',action:()=>close('orchestrator16')},
  {id:'usage',label:'額度與用量',action:()=>close('usage')},
 ]
 const render=(data)=>{
  selected=data.project?.id||null
  const status=node('span')
  status.setAttribute('role','status')
  status.className='dw-empty'
  const topbar=node('div')
  topbar.className='dw-topbar'
  const leftBar=node('div')
  leftBar.className='dw-topbar-left'
  leftBar.append(node('strong',data.project?data.project.name:'DuoAI Workspace'))
  if(data.project){
   const b1=node('span',data.project.mode||'unknown');b1.className='dw-badge'
   const b2=node('span',data.project.owner||'unknown');b2.className='dw-badge'
   leftBar.append(b1,b2)
  }
  const rightBar=node('div')
  rightBar.className='dw-topbar-right'
  rightBar.append(status,button('重新整理',refresh),button(activityCollapsed?'展開活動':'收合活動',()=>{
   activityCollapsed=!activityCollapsed
   render(data)
  }))
  topbar.append(leftBar,rightBar)

  const shell=node('div')
  shell.className='dw-shell'+(activityCollapsed?' dw-activity-collapsed':'')

  // Left persistent navigation rail + project switcher
  const rail=node('nav')
  rail.className='dw-panel dw-rail'
  rail.setAttribute('aria-label','主導覽')
  for(const item of navItems){
   if(item.group){
    const g=node('div',item.group);g.className='dw-rail-group';rail.append(g)
   }else{
    const btn=button(item.label,item.action,'dw-nav-btn')
    if(item.id===activeView)btn.setAttribute('aria-current','page')
    rail.append(btn)
   }
  }
  rail.append(node('hr'))
  rail.lastChild.className='dw-divider'
  const pGroup=node('div','專案');pGroup.className='dw-rail-group';rail.append(pGroup)
  const pList=node('div');pList.className='dw-proj-list'
  for(const project of data.projects){
   const item=button(project.name,()=>{
    selected=project.id;draft='';requestId=null;refresh()
   },'dw-proj-btn')
   item.setAttribute('aria-pressed',String(project.id===selected))
   pList.append(item)
  }
  rail.append(pList)
  const add=node('details')
  add.append(node('summary','建立專案'))
  const setup=node('form')
  const projectId=node('input');projectId.placeholder='專案識別碼';projectId.setAttribute('aria-label','專案識別碼');projectId.required=true
  const name=node('input');name.placeholder='專案名稱';name.setAttribute('aria-label','專案名稱');name.required=true
  const goal=node('textarea');goal.placeholder='研究或工作目標';goal.setAttribute('aria-label','專案目標');goal.required=true
  const mode=node('select');mode.setAttribute('aria-label','授權模式')
  for(const type of ['AUTONOMOUS','SUPERVISED','MANUAL'])mode.append(node('option',type))
  const create=node('button','建立');create.type='submit'
  setup.append(projectId,name,goal,mode,create)
  setup.onsubmit=async(event)=>{
   event.preventDefault();create.disabled=true
   try{
    selected=await local('runtime19',{action:'project',project_id:projectId.value,title:name.value,goal:goal.value,mode:mode.value})
    await refresh()
   }catch(error){status.textContent=error.message;create.disabled=false}
  }
  add.append(setup)
  rail.append(add)

  // Center unified conversation workspace
  const center=node('section')
  center.className='dw-panel'
  center.append(node('h2','對話與任務'))
  if(data.project?.goal){
   const g=node('p',data.project.goal);g.className='dw-empty';center.append(g)
  }
  const openCreate=()=>{add.open=true;projectId.focus()}
  if(!data.project){
   const notice=node('div');notice.className='dw-notice'
   notice.append(node('strong','尚未選擇專案'),node('p','建立一個 Duo 管理的專案即可開始交付任務。'),button('建立可寫專案',openCreate))
   center.append(notice)
  }else if(data.project.skills.includes('structured-analysis')){
   const form=node('form')
   const input=node('textarea',draft)
   input.placeholder='描述你希望 Agent 完成的工作'
   input.setAttribute('aria-label','Agent 指令')
   input.required=true;input.maxLength=6000
   input.oninput=()=>{draft=input.value;requestId=null}
   const mc=data.model_control||{}
   const defaults=data.project.model_defaults||{}
   const enabled=data.project.enabled_agents||['codex','agy','claude']
   const role=node('select');role.setAttribute('aria-label','執行角色')
   for(const item of ['investigator',...data.roles.filter(v=>v!=='investigator')])role.append(node('option',item))
   const agentSel=node('select');agentSel.setAttribute('aria-label','執行後端')
   const autoOpt=node('option','後端：Auto');autoOpt.value='';agentSel.append(autoOpt)
   for(const prov of enabled){const o=node('option',prov);o.value=prov;agentSel.append(o)}
   if(defaults.agent&&enabled.includes(defaults.agent))agentSel.value=defaults.agent
   const modelSel=node('select');modelSel.setAttribute('aria-label','模型選擇')
   const autoModel=node('option','模型：Auto');autoModel.value='';modelSel.append(autoModel)
   const catProvs=(mc.catalogue?.providers)||{}
   for(const prov of enabled){
    for(const item of (catProvs[prov]?.models||[])){
     const o=node('option',`${item.label} (${prov})`);o.value=item.id;modelSel.append(o)
    }
   }
   if(defaults.model){
    if(![...modelSel.options].some(o=>o.value===defaults.model)){
     const c=node('option',defaults.model);c.value=defaults.model;modelSel.append(c)
    }
    modelSel.value=defaults.model
   }
   const effortSel=node('select');effortSel.setAttribute('aria-label','推理強度')
   const autoEff=node('option','強度：Auto');autoEff.value='';effortSel.append(autoEff)
   for(const ef of (mc.all_efforts||['low','medium','high','xhigh'])){
    const o=node('option',ef);o.value=ef;effortSel.append(o)
   }
   if(defaults.effort)effortSel.value=defaults.effort
   const execModeSel=node('select');execModeSel.setAttribute('aria-label','協作模式')
   for(const em of (mc.execution_modes||['adaptive','single','multi-review'])){
    const o=node('option',em);o.value=em;execModeSel.append(o)
   }
   if(defaults.execution_mode)execModeSel.value=defaults.execution_mode
   const ctrlRow=node('div');ctrlRow.className='dw-controls'
   ctrlRow.append(role,agentSel,modelSel,effortSel,execModeSel)
   const send=node('button','送出任務');send.type='submit'
   form.append(input,ctrlRow,send)
   form.onsubmit=async(event)=>{
    event.preventDefault();send.disabled=true;requestId=requestId||crypto.randomUUID()
    try{
     await local('runtime19',{action:'submit',project_id:data.project.id,instruction:input.value,role:role.value,
      agent:agentSel.value||null,model:modelSel.value||null,effort:effortSel.value||null,
      execution_mode:execModeSel.value||'adaptive',request_id:requestId})
     draft='';requestId=null;await refresh()
    }catch(error){status.textContent=error.message;send.disabled=false}
   }
   center.append(form)
   const adv=node('details');adv.append(node('summary','模型、額度與專案預設設定'))
   const advForm=node('form')
   const provBox=node('div');provBox.className='dw-controls'
   const checks={}
   for(const prov of ['codex','agy','claude']){
    const lbl=node('label')
    const cb=node('input');cb.type='checkbox';cb.checked=enabled.includes(prov)
    checks[prov]=cb;lbl.append(cb,node('span',prov));provBox.append(lbl)
   }
   const quota=mc.quota||{}
   const qLabels={o:'Codex',g:'Gemini',c:'Claude'}
   const qText=quota.available
    ?Object.entries(quota.available).map(([k,v])=>`${qLabels[k]||k}: ${v===true?'可用':v===false?'暫停/用盡':'未知'}`).join(' · ')
    :'額度狀態未取得'
   const fresh=quota.cached_at?`（${quota.cached?'快取':'即時'} ${new Date(quota.cached_at*1000).toLocaleTimeString()}）`:''
   const qInfo=node('p',`額度：${qText}${quota.all_exhausted?'（已全部耗盡，自動暫停派發）':''}${fresh}`);qInfo.className='dw-empty'
   const saveBtn=node('button','儲存專案預設');saveBtn.type='submit'
   advForm.append(provBox,qInfo,saveBtn)
   advForm.onsubmit=async(event)=>{
    event.preventDefault();saveBtn.disabled=true
    try{
     const nextAgents=Object.entries(checks).filter(([,cb])=>cb.checked).map(([k])=>k)
     await local('runtime19',{action:'configure-models',project_id:data.project.id,agents:nextAgents,
      default_agent:agentSel.value||'',default_model:modelSel.value||'',
      default_effort:effortSel.value||'',execution_mode:execModeSel.value||'adaptive'})
     status.textContent='已儲存模型設定';await refresh()
    }catch(error){status.textContent=error.message;saveBtn.disabled=false}
   }
   adv.append(advForm);center.append(adv)
  }else{
   const notice=node('div');notice.className='dw-notice'
   const isReadOnly=data.project.mode==='read_only'
   const owner=data.project.owner||'external'
   notice.append(node('strong',isReadOnly?'唯讀專案 — 已停用任務派發':'尚未啟用對話技能'))
   notice.append(node('p',isReadOnly
    ?`此專案由 ${owner} 擁有（read_only），為避免干擾外部工作，DuoAI 不會自動派發任務或修改此專案。`
    :`此專案未授權 structured-analysis 技能（mode: ${data.project.mode}，owner: ${owner}）。`))
   const actions=node('div');actions.className='dw-meta'
   actions.append(button('建立可寫專案',openCreate))
   const writable=data.projects.find(item=>item.skills.includes('structured-analysis'))
   if(writable)actions.append(button(`切換至 ${writable.name}`,()=>{selected=writable.id;draft='';requestId=null;refresh()}))
   notice.append(actions);center.append(notice)
  }

  // Right collapsible activity panel (use <section> so legacy zen15 aside drawer CSS never hides it)
  const activity=node('section')
  activity.className='dw-panel dw-activity'
  activity.setAttribute('aria-label','執行活動')
  activity.append(node('h2','執行活動'))
  const mcQuota=(data.model_control?.quota)||{}
  if(mcQuota.available){
   const qLabels={o:'Codex',g:'Gemini',c:'Claude'}
   const qLine=Object.entries(mcQuota.available).map(([k,v])=>`${qLabels[k]||k}:${v===true?'OK':v===false?'暫停':'?'}`).join(' · ')
   const qEl=node('small',qLine);qEl.className='dw-empty';activity.append(qEl)
  }
  if(data.project?.tools?.length){
   const tools=node('details');tools.append(node('summary','已授權工具'))
   const toolForm=node('form')
   const choice=node('select');choice.setAttribute('aria-label','工具')
   for(const key of data.project.tools)choice.append(node('option',key))
   const args=node('textarea','{}');args.setAttribute('aria-label','工具 JSON 參數')
   const schema=node('pre')
   const updateSchema=()=>{schema.textContent=JSON.stringify(data.tool_catalogue[choice.value].schema,null,2)}
   let toolRequestId=null
   choice.onchange=()=>{toolRequestId=null;updateSchema()}
   args.oninput=()=>{toolRequestId=null}
   updateSchema()
   const run=node('button','提交工具');run.type='submit'
   toolForm.append(choice,schema,args,run)
   toolForm.onsubmit=async(event)=>{
    event.preventDefault();run.disabled=true
    try{
     await local('runtime19',{action:'submit-tool',project_id:data.project.id,tool_id:choice.value,
      arguments:JSON.parse(args.value),request_id:toolRequestId||(toolRequestId=crypto.randomUUID())})
     await refresh()
    }catch(error){status.textContent=error.message;run.disabled=false}
   }
   tools.append(toolForm);activity.append(tools)
  }
  for(const task of data.tasks){
   const msg=node('article')
   msg.append(node('strong',task.role||task.skill||'Agent'))
   msg.append(node('p',task.prompt))
   if(task.result){msg.append(node('p',task.result.finding));msg.append(node('p',task.result.next_step))}
   center.append(msg)
   const row=node('article')
   row.append(node('strong',[task.state,task.agent_id].filter(Boolean).join(' · ')))
   if(task.requested_model||task.requested_effort||task.execution_mode){
    const reqParts=[task.requested_model?`請求 ${task.requested_model}`:null,
     task.requested_effort?`強度 ${task.requested_effort}`:null,
     task.execution_mode?`模式 ${task.execution_mode}`:null].filter(Boolean)
    row.append(node('small',reqParts.join(' · ')))
   }
   if(task.reason)row.append(node('p',task.reason))
   if(task.session_id)row.append(node('small',task.session_id))
   const ctrl=(label,op)=>button(label,async()=>{
    try{await local('runtime19',{action:'control',project_id:data.project.id,task:task.task_id,operation:op});await refresh()}
    catch(error){status.textContent=error.message}
   })
   if(task.skill==='structured-analysis'){
    if(task.state==='BLOCKED_APPROVAL'&&task.approval_state==='PENDING')row.append(ctrl('核准','approve'))
    if(task.state==='QUEUED')row.append(ctrl('暫停','pause'))
    if(task.state==='PAUSED')row.append(ctrl('恢復','resume'))
    if(['BLOCKED_APPROVAL','QUEUED','PAUSED'].includes(task.state)||(task.cancellable&&task.state==='RUNNING'))row.append(ctrl('取消','cancel'))
   }
   if(task.result?.tool_receipt){
    const proof=node('details')
    proof.append(node('summary','工具收據與證據'),node('pre',JSON.stringify(task.result.tool_receipt,null,2)))
    const files=[...(task.result.artifacts||[]),...(task.result.tool_receipt.result.evidence||[])]
    for(const file of files)proof.append(button(file.path,async()=>{
     try{const body=await local('runtime19',{action:'artifact',project_id:data.project.id,task:task.task_id,path:file.path});proof.append(node('pre',body.content))}
     catch(error){status.textContent=error.message}
    }))
    row.append(proof)
   }
   activity.append(row)
  }
  if(!data.tasks.length){
   const ec=node('p','尚無任務或對話紀錄。');ec.className='dw-empty';center.append(ec)
   const ea=node('p','目前無執行中或歷史任務。');ea.className='dw-empty';activity.append(ea)
  }
  const ranked=data.rankings||[]
  if(ranked.length){
   const ranking=node('details');ranking.append(node('summary','配對評估與排名'))
   for(const r of ranked)ranking.append(node('p',`${r.plan} · ${r.agent} · MSE ${r.mean_mse.toPrecision(5)} · ${r.paired_count} 組`))
   activity.append(ranking)
  }
  const details=node('details');details.append(node('summary','活動歷史'))
  for(const event of data.events)details.append(node('p',`${event.seq} · ${event.kind} · ${event.body.state||event.body.agent||''}`))
  activity.append(details)

  shell.append(rail,center,activity)
  section.replaceChildren(topbar,shell)
 }
 if(new URLSearchParams(location.search).get('runtime19')==='1')open()
}

initRuntimeWorkspace19()
