function initRuntimeWorkspace19(){
 const main=document.querySelector('main')
 if(!main||document.getElementById('runtime19View'))return
 const section=document.createElement('section')
 section.id='runtime19View'
 section.hidden=true
 section.setAttribute('aria-label','DuoAI Runtime')
 main.append(section)
 const style=document.createElement('style')
 style.textContent=`
 main[data-runtime19] > :not(header):not(#runtime19View){display:none!important}
 main[data-runtime19] header .runtime19-launch{display:none!important}
 #runtime19View{padding:1rem 0}
 .runtime19-grid{display:grid;grid-template-columns:minmax(11rem,.7fr) minmax(20rem,1.75fr) minmax(14rem,1fr);gap:1rem;align-items:start}
 .runtime19-area{border:1px solid var(--border,#a4a4a466);border-radius:12px;padding:1rem;min-width:0}
 .runtime19-area h2{margin:0 0 1rem;font-size:1.1rem}
 .runtime19-area button,.runtime19-area select{margin:.25rem .25rem .25rem 0}
 .runtime19-area form{display:grid;gap:.5rem}
 .runtime19-area textarea,.runtime19-area input{width:100%;box-sizing:border-box}
 .runtime19-area pre{white-space:pre-wrap;overflow-wrap:anywhere}
 .runtime19-area article{padding:.65rem 0;border-top:1px solid var(--border,#a4a4a466);overflow-wrap:anywhere}
 .runtime19-area article small{display:block;margin-top:.2rem;opacity:.75;font-size:.82rem}
 .runtime19-meta{display:flex;flex-wrap:wrap;gap:.35rem;margin:.35rem 0}
 .runtime19-badge{font-size:.78rem;padding:.12rem .45rem;border:1px solid var(--border,#a4a4a466);border-radius:6px;opacity:.85}
 .runtime19-notice{border:1px solid var(--border,#a4a4a466);border-radius:8px;padding:.75rem .9rem;margin-bottom:.75rem;line-height:1.45}
 .runtime19-notice strong{display:block;margin-bottom:.25rem}
 .runtime19-notice p{margin:.25rem 0 .5rem;opacity:.9}
 .runtime19-links{display:flex;flex-direction:column;gap:.25rem;margin-top:.75rem;padding-top:.6rem;border-top:1px solid var(--border,#a4a4a466)}
 .runtime19-controls{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center}
 .runtime19-controls select,.runtime19-controls input:not([type=checkbox]){width:auto;min-width:7.5rem;flex:1 1 7.5rem}
 .runtime19-controls select[aria-label="模型選擇"]{min-width:14rem;flex:2 1 14rem}
 .runtime19-controls label{display:inline-flex;align-items:center;gap:.35rem;cursor:pointer;white-space:nowrap;flex:0 0 auto}
 .runtime19-controls input[type=checkbox]{width:auto!important;min-width:0!important;flex:0 0 auto;margin:0}
 .runtime19-empty{opacity:.72;font-size:.9rem;margin:.5rem 0}
 @media(max-width:850px){.runtime19-grid{grid-template-columns:minmax(0,1fr)}}
 `
 document.head.append(style)
 const node=(tag,text)=>{
  const item=document.createElement(tag)
  if(text!=null)item.textContent=text
  return item
 }
 const button=(name,handler)=>{
  const item=node('button',name)
  item.type='button'
  item.onclick=handler
  return item
 }
 let selected=null
 let draft=''
 let requestId=null
 let version=0
 let pollTimer=null
 let pollErrors=0
 const legacy=button('原有工作台',()=>close())
 const launch=button('Agent Runtime',()=>open())
 launch.className='runtime19-launch'
 const title=main.querySelector('header')
 title?.append(launch)
 const stopPoll=()=>{
  if(pollTimer){clearTimeout(pollTimer);pollTimer=null}
 }
 const schedulePoll=(hasActive)=>{
  stopPoll()
  if(section.hidden||document.hidden)return
  if(!hasActive)return
  const delay=pollErrors?Math.min(20000,4000*(2**pollErrors)):4000
  pollTimer=setTimeout(()=>refresh(),delay)
 }
 const close=()=>{
  stopPoll()
  section.hidden=true
  delete main.dataset.runtime19
 }
 const open=()=>{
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
    section.replaceChildren(legacy,node('p',error.message))
    schedulePoll(true)
   }
  }
 }
 const render=(data)=>{
  selected=data.project?.id||null
  const grid=node('div')
  grid.className='runtime19-grid'
  const area=(label)=>{
   const panel=node('section')
   panel.className='runtime19-area'
   panel.append(node('h2',label))
   grid.append(panel)
   return panel
  }
  const projects=area('Projects')
  const conversation=area('Conversation')
  const activity=area('Activity')
  const status=node('p')
  status.setAttribute('role','status')
  section.replaceChildren(legacy,button('重新整理',refresh),status,grid)
  for(const project of data.projects){
   const item=button(project.name,()=>{
    selected=project.id
    draft=''
    requestId=null
    refresh()
   })
   item.setAttribute('aria-pressed',String(project.id===selected))
   projects.append(item)
  }
  const add=node('details')
  add.append(node('summary','建立專案'))
  const setup=node('form')
  const projectId=node('input')
  projectId.placeholder='專案識別碼'
  projectId.setAttribute('aria-label','專案識別碼')
  projectId.required=true
  const name=node('input')
  name.placeholder='專案名稱'
  name.setAttribute('aria-label','專案名稱')
  name.required=true
  const goal=node('textarea')
  goal.placeholder='研究或工作目標'
  goal.setAttribute('aria-label','專案目標')
  goal.required=true
  const mode=node('select')
  mode.setAttribute('aria-label','授權模式')
  for(const type of ['AUTONOMOUS','SUPERVISED','MANUAL'])mode.append(node('option',type))
  const create=node('button','建立')
  create.type='submit'
  setup.append(projectId,name,goal,mode,create)
  setup.onsubmit=async(event)=>{
   event.preventDefault()
   create.disabled=true
   try{
    selected=await local('runtime19',{action:'project',project_id:projectId.value,title:name.value,goal:goal.value,mode:mode.value})
    await refresh()
   }catch(error){status.textContent=error.message;create.disabled=false}
  }
  add.append(setup)
  projects.append(add)
  if(data.project){
   const meta=node('div')
   meta.className='runtime19-meta'
   meta.append(node('span',data.project.mode||'unknown'))
   meta.append(node('span','owner: '+(data.project.owner||'unknown')))
   if(data.project.authorization)meta.append(node('span',data.project.authorization))
   for(const badge of meta.children)badge.className='runtime19-badge'
   projects.append(meta)
   projects.append(node('p',data.project.goal))
  }
  const quick=node('div')
  quick.className='runtime19-links'
  quick.append(button('模型討論與檔案',()=>{close();window.goTab?.('talk')}))
  quick.append(button('工程工作區、Terminal 與 Git',()=>{close();window.goTab?.('agent8')}))
  quick.append(button('研究、主機與額度',()=>{close();window.openOrchestrator16?.()}))
  projects.append(quick)
  const openCreate=()=>{
   add.open=true
   projectId.focus()
  }
  if(!data.project){
   const notice=node('div')
   notice.className='runtime19-notice'
   notice.append(node('strong','尚未選擇專案'))
   notice.append(node('p','建立一個 Duo 管理的專案即可開始交付任務。'))
   notice.append(button('建立可寫專案',openCreate))
   conversation.append(notice)
  }else if(data.project.skills.includes('structured-analysis')){
   const form=node('form')
   const input=node('textarea',draft)
   input.placeholder='描述你希望 Agent 完成的工作'
   input.setAttribute('aria-label','Agent 指令')
   input.required=true
   input.maxLength=6000
   input.oninput=()=>{draft=input.value;requestId=null}
   const role=node('select')
   role.setAttribute('aria-label','執行角色')
   for(const item of ['investigator',...data.roles.filter(value=>value!=='investigator')])role.append(node('option',item))
   const mc=data.model_control||{}
   const defaults=data.project.model_defaults||{}
   const enabled=data.project.enabled_agents||['codex','agy','claude']
   const agentSel=node('select')
   agentSel.setAttribute('aria-label','執行後端')
   const autoOpt=node('option','後端：Auto（智慧路由）')
   autoOpt.value=''
   agentSel.append(autoOpt)
   for(const prov of enabled){
    const opt=node('option',prov)
    opt.value=prov
    agentSel.append(opt)
   }
   if(defaults.agent&&enabled.includes(defaults.agent))agentSel.value=defaults.agent
   const modelSel=node('select')
   modelSel.setAttribute('aria-label','模型選擇')
   const autoModel=node('option','模型：Auto')
   autoModel.value=''
   modelSel.append(autoModel)
   const catProvs=(mc.catalogue?.providers)||{};
   for(const prov of enabled){
    for(const item of (catProvs[prov]?.models||[])){
     const opt=node('option',`${item.label} (${prov})`)
     opt.value=item.id
     modelSel.append(opt)
    }
   }
   if(defaults.model){
    if(![...modelSel.options].some(o=>o.value===defaults.model)){
     const custom=node('option',defaults.model)
     custom.value=defaults.model
     modelSel.append(custom)
    }
    modelSel.value=defaults.model
   }
   const effortSel=node('select')
   effortSel.setAttribute('aria-label','推理強度')
   const autoEff=node('option','強度：Auto')
   autoEff.value=''
   effortSel.append(autoEff)
   for(const ef of (mc.all_efforts||['low','medium','high','xhigh'])){
    const opt=node('option',ef)
    opt.value=ef
    effortSel.append(opt)
   }
   if(defaults.effort)effortSel.value=defaults.effort
   const execModeSel=node('select')
   execModeSel.setAttribute('aria-label','協作模式')
   for(const em of (mc.execution_modes||['adaptive','single','multi-review'])){
    const opt=node('option',em)
    opt.value=em
    execModeSel.append(opt)
   }
   if(defaults.execution_mode)execModeSel.value=defaults.execution_mode
   const ctrlRow=node('div')
   ctrlRow.className='runtime19-controls'
   ctrlRow.append(role,agentSel,modelSel,effortSel,execModeSel)
   const send=node('button','送出任務')
   send.type='submit'
   form.append(input,ctrlRow,send)
   form.onsubmit=async(event)=>{
    event.preventDefault()
    send.disabled=true
    requestId=requestId||crypto.randomUUID()
    try{
     await local('runtime19',{action:'submit',project_id:data.project.id,instruction:input.value,role:role.value,
      agent:agentSel.value||null,model:modelSel.value||null,effort:effortSel.value||null,
      execution_mode:execModeSel.value||'adaptive',request_id:requestId})
     draft=''
     requestId=null
     await refresh()
    }catch(error){status.textContent=error.message;send.disabled=false}
   }
   conversation.append(form)
   const adv=node('details')
   adv.append(node('summary','模型、額度與專案預設設定'))
   const advForm=node('form')
   const provBox=node('div')
   provBox.className='runtime19-controls'
   const checks={}
   for(const prov of ['codex','agy','claude']){
    const lbl=node('label')
    const cb=node('input')
    cb.type='checkbox'
    cb.checked=enabled.includes(prov)
    checks[prov]=cb
    lbl.append(cb,node('span',' '+prov))
    provBox.append(lbl)
   }
   const quota=mc.quota||{}
   const qLabels={o:'Codex',g:'Gemini',c:'Claude'}
   const qText=quota.available
    ?Object.entries(quota.available).map(([k,v])=>`${qLabels[k]||k}: ${v===true?'可用':v===false?'暫停/用盡':'未知'}`).join(' · ')
    :'額度狀態未取得'
   const fresh=quota.cached_at?`（${quota.cached?'快取':'即時'} ${new Date(quota.cached_at*1000).toLocaleTimeString()}）`:''
   const qInfo=node('p',`額度快照：${qText}${quota.all_exhausted?'（已全部耗盡，自動暫停派發）':''}${fresh}`)
   qInfo.className='runtime19-empty'
   const saveBtn=node('button','儲存專案預設')
   saveBtn.type='submit'
   advForm.append(provBox,qInfo,saveBtn)
   advForm.onsubmit=async(event)=>{
    event.preventDefault()
    saveBtn.disabled=true
    try{
     const nextAgents=Object.entries(checks).filter(([,cb])=>cb.checked).map(([k])=>k)
     await local('runtime19',{action:'configure-models',project_id:data.project.id,agents:nextAgents,
      default_agent:agentSel.value||'',default_model:modelSel.value||'',
      default_effort:effortSel.value||'',execution_mode:execModeSel.value||'adaptive'})
     status.textContent='已儲存模型與後端預設設定。'
     await refresh()
    }catch(error){status.textContent=error.message;saveBtn.disabled=false}
   }
   adv.append(advForm)
   conversation.append(adv)
  }else{
   const notice=node('div')
   notice.className='runtime19-notice'
   const isReadOnly=data.project.mode==='read_only'
   const owner=data.project.owner||'external'
   notice.append(node('strong',isReadOnly?'唯讀專案 — 已停用任務派發':'尚未啟用 Agent 對話技能'))
   notice.append(node('p',isReadOnly
    ?`此專案目前由 ${owner} 擁有，模式為 read_only（skills: ${data.project.skills.join(', ')||'無'}）。為避免干擾外部工作，DuoAI 不會自動派發任務或修改此專案。`
    :`此專案未授權 structured-analysis 技能（mode: ${data.project.mode}，owner: ${owner}），因此輸入框已停用。`))
   const actions=node('div')
   actions.className='runtime19-meta'
   actions.append(button('建立可寫專案',openCreate))
   const writable=data.projects.find(item=>item.skills.includes('structured-analysis'))
   if(writable){
    actions.append(button(`切換至 ${writable.name}`,()=>{selected=writable.id;draft='';requestId=null;refresh()}))
   }
   notice.append(actions)
   conversation.append(notice)
  }
  if(data.project?.tools?.length){
   const tools=node('details')
   tools.append(node('summary','已授權工具'))
   const toolForm=node('form')
   const choice=node('select')
   choice.setAttribute('aria-label','工具')
   for(const key of data.project.tools)choice.append(node('option',key))
   const args=node('textarea','{}')
   args.setAttribute('aria-label','工具 JSON 參數')
   const schema=node('pre')
   const updateSchema=()=>{schema.textContent=JSON.stringify(data.tool_catalogue[choice.value].schema,null,2)}
   let toolRequestId=null
   choice.onchange=()=>{toolRequestId=null;updateSchema()}
   args.oninput=()=>{toolRequestId=null}
   updateSchema()
   const run=node('button','提交工具')
   run.type='submit'
   toolForm.append(choice,schema,args,run)
   toolForm.onsubmit=async(event)=>{
    event.preventDefault()
    run.disabled=true
    try{
     await local('runtime19',{action:'submit-tool',project_id:data.project.id,tool_id:choice.value,
      arguments:JSON.parse(args.value),request_id:toolRequestId||(toolRequestId=crypto.randomUUID())})
     await refresh()
    }catch(error){status.textContent=error.message;run.disabled=false}
   }
   tools.append(toolForm)
   activity.append(tools)
  }
  for(const task of data.tasks){
   const msg=node('article')
   msg.append(node('strong',task.role||task.skill||'Agent'))
   msg.append(node('p',task.prompt))
   if(task.result){
    msg.append(node('p',task.result.finding))
    msg.append(node('p',task.result.next_step))
   }
   conversation.append(msg)
   const row=node('article')
   row.append(node('strong',[task.state,task.agent_id].filter(Boolean).join(' · ')))
   if(task.requested_model||task.requested_effort||task.execution_mode){
    const reqParts=[task.requested_model?`請求模型 ${task.requested_model}`:null,
     task.requested_effort?`強度 ${task.requested_effort}`:null,
     task.execution_mode?`模式 ${task.execution_mode}`:null].filter(Boolean)
    row.append(node('small',reqParts.join(' · ')))
   }
   if(task.reason)row.append(node('p',task.reason))
   if(task.session_id)row.append(node('small',task.session_id))
   const control=(label,operation)=>button(label,async()=>{
    try{
     await local('runtime19',{action:'control',project_id:data.project.id,task:task.task_id,operation})
     await refresh()
    }catch(error){status.textContent=error.message}
   })
   if(task.skill==='structured-analysis'){
    if(task.state==='BLOCKED_APPROVAL'&&task.approval_state==='PENDING')row.append(control('核准','approve'))
    if(task.state==='QUEUED')row.append(control('暫停','pause'))
    if(task.state==='PAUSED')row.append(control('恢復','resume'))
    if(['BLOCKED_APPROVAL','QUEUED','PAUSED'].includes(task.state)||(task.cancellable&&task.state==='RUNNING'))row.append(control('取消','cancel'))
   }
   if(task.result?.tool_receipt){
    const proof=node('details')
    proof.append(node('summary','工具收據與證據'),node('pre',JSON.stringify(task.result.tool_receipt,null,2)))
    const files=[...(task.result.artifacts||[]),...(task.result.tool_receipt.result.evidence||[])]
    for(const file of files)proof.append(button(file.path,async()=>{
     try{
      const body=await local('runtime19',{action:'artifact',project_id:data.project.id,task:task.task_id,path:file.path})
      proof.append(node('pre',body.content))
     }catch(error){status.textContent=error.message}
    }))
    row.append(proof)
   }
   activity.append(row)
  }
  if(!data.tasks.length){
   const emptyConv=node('p','尚無任務或對話紀錄。')
   emptyConv.className='runtime19-empty'
   conversation.append(emptyConv)
   const emptyAct=node('p','目前無執行中或歷史任務。')
   emptyAct.className='runtime19-empty'
   activity.append(emptyAct)
  }
  const ranked=data.rankings||[]
  if(ranked.length){
   const ranking=node('details')
   ranking.append(node('summary','配對評估與方案排名'))
   for(const row of ranked)ranking.append(node('p',`${row.plan} · ${row.agent} · MSE ${row.mean_mse.toPrecision(5)} · ${row.paired_count} 組`))
   activity.append(ranking)
  }
  const details=node('details')
  details.append(node('summary','活動歷史'))
  for(const event of data.events)details.append(node('p',`${event.seq} · ${event.kind} · ${event.body.state||event.body.agent||''}`))
  activity.append(details)
 }
 if(new URLSearchParams(location.search).get('runtime19')==='1')open()
}

initRuntimeWorkspace19()
