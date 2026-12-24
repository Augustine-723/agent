function initRuntimeWorkspace19(){
 const main=document.querySelector('main')
 if(!main||document.getElementById('runtime19View'))return
 const legacyWorkspace=document.querySelector('.layout .workspace')
 const section=document.createElement('section')
 section.id='runtime19View'
 section.hidden=true
 section.setAttribute('aria-label','Duo Autonomous Agent Workspace')
 main.append(section)

 const style=document.createElement('style')
 style.textContent=`
main[data-runtime19]{padding:0!important;margin:0!important;max-width:none!important;width:100%!important}
main[data-runtime19] > :not(#runtime19View){display:none!important}
#runtime19View .dw-rail{display:flex!important;flex-direction:column!important;align-items:stretch!important;overflow-x:hidden;min-width:0;width:232px;max-width:232px}
#runtime19View .dw-rail *{min-width:0}
#runtime19View .dw-rail button,#runtime19View .dw-rail .dw-topic-title,#runtime19View .dw-rail span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#runtime19View{margin:0;padding:0;min-height:100vh;background:var(--page);color:var(--ink);border:0;border-radius:0;box-shadow:none;font-family:var(--font-sans)}
#runtime19View details{border:0!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;padding:0!important;margin:0!important}
#runtime19View details > summary{list-style:revert;padding:.25rem 0!important;margin:0!important;border:0!important;background:transparent!important;font-weight:500;cursor:pointer}
#runtime19View .dw-conversation,#runtime19View .dw-activity{border:0;border-radius:0;padding:0;margin:0;box-shadow:none}
#runtime19View .dw-conversation{background:var(--page)}
#runtime19View .dw-activity{border-left:1px solid var(--line);background:var(--subtle)}
html.night #runtime19View .dw-send-circle{background:#e7ecf3!important;color:#12161d!important}
html.night #runtime19View .dw-recent-btn,html.night #runtime19View .dw-nav-btn{border:0!important;background:transparent!important;box-shadow:none!important}
html.night #runtime19View .dw-nav-btn[aria-current="page"]{background:var(--paper)!important}
#runtime19View .dw-recent-btn{text-align:left!important;justify-content:flex-start!important}
.dw-shell-wrap{display:grid;grid-template-rows:1fr;min-height:100vh}
.dw-shell{display:grid;grid-template-columns:14.5rem minmax(0,1fr) 18rem;align-items:stretch;min-height:100vh}
.dw-shell.dw-activity-collapsed{grid-template-columns:14.5rem minmax(0,1fr)}
.dw-shell.dw-activity-collapsed .dw-activity{display:none}
.dw-rail{background:var(--subtle);border-right:1px solid var(--line);padding:.9rem .7rem;display:flex;flex-direction:column;gap:.25rem;min-width:0;position:sticky;top:0;height:100vh;box-sizing:border-box;overflow-y:auto}
.dw-brand-row{display:flex;align-items:center;justify-content:space-between;padding:.1rem .35rem .55rem;box-sizing:border-box;width:100%;max-width:100%;min-width:0;overflow:hidden}
.dw-brand{font-size:1.25rem;font-weight:750;letter-spacing:-.02em}
.dw-new-chat{width:100%;display:flex;align-items:center;gap:.45rem;text-align:left!important;padding:.45rem .55rem;margin:.1rem 0 .4rem;border:0!important;border-radius:7px;background:transparent;color:var(--ink);font-size:.86rem;font-weight:600;cursor:pointer;box-shadow:none!important}
.dw-new-chat:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
.dw-rail-group{font-size:.7rem;font-weight:600;letter-spacing:.03em;color:var(--muted);padding:.7rem .55rem .25rem;text-align:left!important}
.dw-nav-btn{width:100%;display:flex;align-items:center;gap:.55rem;text-align:left!important;padding:.46rem .58rem;border-radius:7px;border:0!important;box-shadow:none!important;background:transparent;color:var(--ink);font-size:.85rem;font-weight:450;cursor:pointer;margin:0}
.dw-nav-btn:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
.dw-nav-btn[aria-current="page"]{background:var(--paper)!important;color:var(--ink)!important;font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.04)!important}
.dw-nav-btn:focus-visible,.dw-new-chat:focus-visible{outline:2px solid var(--accent);outline-offset:-1px}
.dw-nav-ico{width:1rem;text-align:center;font-size:.9rem;opacity:.8;flex:0 0 1rem}
.dw-recent-list{display:flex;flex-direction:column;gap:1px;width:100%;max-width:100%;min-width:0;box-sizing:border-box}
.dw-recent-row{display:flex;align-items:center;gap:2px;position:relative;border-radius:6px;width:100%;max-width:100%;min-width:0;box-sizing:border-box}
.dw-recent-row:hover{background:color-mix(in srgb,var(--ink) 5%,transparent)}
.dw-recent-btn{flex:1 1 auto;min-width:0;text-align:left!important;padding:.34rem .45rem;border:0!important;border-radius:6px;background:transparent!important;color:var(--ink);font-size:.82rem;cursor:pointer;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-shadow:none!important}
.dw-recent-more{flex:0 0 1.65rem;width:1.65rem;height:1.65rem;border:0!important;border-radius:5px;padding:0;margin:0;background:transparent!important;color:var(--muted);cursor:pointer;font-size:.95rem;display:inline-grid;place-items:center;box-shadow:none!important}
.dw-recent-more:hover{color:var(--ink);background:color-mix(in srgb,var(--ink) 8%,transparent)!important}
.dw-recent-menu{position:absolute;right:0;top:100%;z-index:40;min-width:8.5rem;padding:.25rem;background:var(--paper);border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 24px rgba(15,23,42,.12);display:grid;gap:1px}
.dw-recent-menu button{width:100%;text-align:left!important;padding:.36rem .55rem;border:0!important;border-radius:5px;background:transparent!important;color:var(--ink);font-size:.8rem;cursor:pointer;margin:0;box-shadow:none!important}
.dw-recent-menu button:hover{background:var(--subtle)!important}
.dw-recent-menu button.dw-danger{color:var(--danger)!important}
.dw-attach-bar{display:flex;flex-wrap:wrap;gap:.35rem;padding:0 .15rem}
.dw-attach-chip{display:inline-flex;align-items:center;gap:.35rem;padding:.2rem .5rem;border:1px solid var(--line);border-radius:999px;background:var(--subtle);font-family:var(--font-mono);font-size:.72rem}
.dw-attach-chip button{border:0;background:transparent;color:var(--muted);cursor:pointer;padding:0;margin:0;font-size:.82rem;line-height:1}
.dw-state-chip{display:inline-flex;align-items:center;gap:.4rem;padding:.26rem .65rem;border:1px solid var(--line);border-radius:999px;background:var(--subtle);font-family:var(--font-mono);font-size:.74rem;width:fit-content}
.dw-state-chip[data-state="error"]{border-color:var(--danger);color:var(--danger)}
.dw-progress-row{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}
.dw-collab-item{border-top:1px solid var(--line);padding:.4rem 0;font-size:.74rem}
.dw-collab-item pre{margin:.2rem 0 0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:var(--font-mono);font-size:.71rem;max-height:14rem;overflow:auto}
.dw-search-box{width:100%;box-sizing:border-box;padding:.36rem .55rem;margin:0 0 .35rem;border:0;border-radius:7px;background:transparent;color:var(--ink);font-size:.84rem;outline:none}
.dw-search-box:focus{background:var(--paper);box-shadow:inset 0 0 0 1px var(--line)}
.dw-divider{border:0;border-top:1px solid var(--line);margin:.55rem .35rem}
.dw-rail-spacer{flex:1 1 auto}
.dw-main-col{min-width:0;display:grid;grid-template-rows:3rem minmax(0,1fr);background:var(--page)}
.dw-topbar{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:.65rem;height:3rem;padding:0 1.25rem!important;margin:0!important;background:var(--page)!important;border:0!important;border-bottom:1px solid transparent!important;border-radius:0!important;box-sizing:border-box;position:sticky;top:0;z-index:20}
.dw-topbar-left{display:flex;align-items:center;gap:.55rem;min-width:0}
.dw-topbar-right{display:flex;align-items:center;gap:.4rem;flex:0 0 auto}
.dw-icon-btn{width:2rem;height:2rem;display:inline-grid;place-items:center;padding:0;margin:0;border:0;border-radius:6px;background:transparent;color:var(--muted);cursor:pointer;font-size:.95rem}
.dw-icon-btn:hover{background:var(--subtle);color:var(--ink)}
.dw-icon-btn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.dw-mobile-menu-btn{display:none}
.dw-dot{width:6px;height:6px;border-radius:50%;display:inline-block;flex:0 0 6px;background:var(--muted)}
.dw-dot.ok{background:var(--ok)}.dw-dot.err{background:var(--danger)}.dw-dot.pulse{background:var(--accent)}
.dw-outlet{min-width:0;display:flex;flex-direction:column;background:var(--page)}
.dw-conversation{display:grid;grid-template-rows:minmax(0,1fr) auto;min-height:calc(100vh - 3rem)}
.dw-hero-center{
display:flex;flex-direction:column;align-items:center;justify-content:center;padding:2rem 1.5rem 6rem;max-width:740px;width:100%;margin:0 auto;box-sizing:border-box;gap:1.25rem
}
.dw-hero-title{margin:0;font-size:1.85rem;font-weight:700;letter-spacing:-.025em;color:var(--ink);text-align:center}
.dw-composer-card{width:100%;max-width:700px;background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:.75rem .85rem .6rem;box-sizing:border-box;box-shadow:0 2px 12px rgba(15,23,42,.04);display:grid;gap:.55rem}
.dw-composer-card:focus-within{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));box-shadow:0 0 0 2px var(--tint)}
.dw-composer-card textarea{width:100%;box-sizing:border-box;min-height:2.6rem;max-height:12rem;resize:vertical;border:0;background:transparent;color:var(--ink);font-family:var(--font-sans);font-size:.94rem;line-height:1.5;padding:.2rem .25rem;margin:0;outline:none}
.dw-composer-foot{display:flex;align-items:center;justify-content:space-between;gap:.5rem}
.dw-composer-tools{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap}
.dw-pill-btn{border:0;background:transparent;color:var(--muted);font-size:.82rem;font-weight:500;padding:.28rem .5rem;border-radius:6px;cursor:pointer;display:inline-flex;align-items:center;gap:.35rem;margin:0}
.dw-pill-btn:hover{background:var(--subtle);color:var(--ink)}
.dw-composer-select{border:0;background:transparent;color:var(--muted);font-size:.82rem;font-weight:500;padding:.25rem .4rem;border-radius:6px;cursor:pointer;margin:0}
.dw-composer-select:hover{background:var(--subtle);color:var(--ink)}
.dw-send-circle{width:2rem;height:2rem;border-radius:999px;border:0;padding:0;margin:0;background:var(--ink);color:var(--page);font-size:1rem;font-weight:700;display:inline-grid;place-items:center;cursor:pointer;flex:0 0 2rem}
.dw-send-circle:disabled{opacity:.38;cursor:not-allowed}
.dw-msg-user{align-self:flex-end;max-width:82%;padding:.62rem .9rem;background:var(--subtle);border-radius:14px 14px 4px 14px;font-size:.9rem;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere}
.dw-msg-agent{display:grid;gap:.45rem;overflow-wrap:anywhere}
.dw-msg-head{display:flex;align-items:center;gap:.45rem;font-family:var(--font-mono);font-size:.72rem;color:var(--muted)}
.dw-msg-agent p{margin:0;font-size:.91rem;line-height:1.65;white-space:pre-wrap}
.dw-md{display:grid;gap:.3rem;font-size:.91rem;line-height:1.62;overflow-wrap:anywhere}
.dw-md h3{margin:.5rem 0 .1rem;font-size:.98rem;font-weight:700}
.dw-md code{font-family:var(--font-mono);font-size:.82em;background:var(--subtle);padding:.08rem .3rem;border-radius:4px}
.dw-md table{border-collapse:collapse;width:100%;font-size:.82rem;margin:.25rem 0}
.dw-md th,.dw-md td{border:1px solid var(--line);padding:.3rem .45rem;text-align:left}
.dw-md pre{margin:.25rem 0;padding:.6rem .75rem;background:var(--subtle);border:1px solid var(--line);border-radius:6px;overflow:auto;font-size:.78rem}
.dw-artifact-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:.5rem;margin-top:.2rem}
.dw-artifact-card{display:grid;gap:.2rem;padding:.55rem .7rem;border:1px solid var(--line);border-radius:8px;background:var(--paper);text-align:left;cursor:pointer;margin:0;color:var(--ink)}
.dw-artifact-card:hover{border-color:var(--accent)}
.dw-artifact-card strong{font-size:.78rem;font-family:var(--font-mono);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dw-artifact-card small{font-size:.69rem;color:var(--muted)}
.dw-sem-view{padding:1.25rem 1.75rem 2.5rem;display:grid;gap:1.15rem;min-width:0;max-width:100%;box-sizing:border-box;align-content:start}
.dw-sem-head{display:flex;align-items:center;justify-content:space-between;gap:.75rem;flex-wrap:wrap;padding-bottom:.65rem;border-bottom:1px solid var(--line)}
.dw-sem-head h1{margin:0;font-size:1.3rem;font-weight:700;letter-spacing:-.015em}
.dw-sem-sub{font-family:var(--font-mono);font-size:.73rem;color:var(--muted)}
.dw-sem-sec{display:grid;gap:.5rem;min-width:0}
.dw-sem-sec-title{margin:0;font-size:.72rem;font-weight:650;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.dw-kv-grid{display:grid;border-top:1px solid var(--line)}
.dw-kv-wide{display:grid;grid-template-columns:10rem minmax(0,1fr);gap:.75rem;padding:.55rem 0;border-bottom:1px solid var(--line);font-size:.84rem;align-items:center}
.dw-kv-wide>span:first-child{color:var(--muted)}
.dw-conv-scroll{padding:1rem 1.75rem 1.25rem;overflow-y:auto}
.dw-measure{max-width:740px;margin:0 auto;display:flex;flex-direction:column;gap:1.1rem}
.dw-dock{border-top:1px solid var(--line);background:var(--page);padding:.75rem 1.75rem 1.1rem;display:flex;justify-content:center}
.dw-notice{border-left:3px solid var(--warn);background:var(--subtle);padding:.75rem .95rem;border-radius:0 6px 6px 0;max-width:700px;width:100%;box-sizing:border-box}
.dw-notice strong{display:block;font-size:.86rem;margin-bottom:.18rem}
.dw-notice p{margin:.1rem 0 .45rem;font-size:.82rem;color:var(--muted);line-height:1.5}
.dw-ghost{margin:0;padding:.28rem .65rem;border:1px solid var(--line);border-radius:6px;background:transparent;color:var(--ink);font-size:.78rem;font-weight:500;cursor:pointer;white-space:nowrap}
.dw-ghost:hover{background:var(--subtle)}
.dw-pre{margin:0;padding:.75rem .85rem;background:var(--subtle);border:1px solid var(--line);border-radius:6px;font-family:var(--font-mono);font-size:.75rem;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere;max-height:24rem;overflow:auto;font-variant-numeric:tabular-nums}
.dw-subtabs{display:flex;gap:.25rem;border-bottom:1px solid var(--line);padding-bottom:.4rem;margin-bottom:.85rem}
.dw-subtab{border:0;background:transparent;color:var(--muted);font-size:.82rem;font-weight:550;padding:.32rem .75rem;border-radius:6px;cursor:pointer;margin:0}
.dw-subtab:hover{background:var(--subtle);color:var(--ink)}
.dw-subtab[aria-pressed="true"]{background:var(--tint);color:var(--accent);font-weight:600}
.dw-lifecycle{display:flex;align-items:center;gap:.4rem;flex-wrap:wrap;font-family:var(--font-mono);font-size:.78rem}
.dw-stage-pill{padding:.22rem .6rem;border:1px solid var(--line);border-radius:999px;background:var(--paper);color:var(--ink)}
.dw-legacy-outlet{min-width:0;width:100%;padding:1rem 1.6rem 2.2rem;box-sizing:border-box;overflow-x:auto}
.dw-legacy-outlet .workspace{margin:0;padding:0;max-width:100%!important;width:100%}
.dw-legacy-outlet .card,.dw-legacy-outlet .panel{box-shadow:none!important;border-radius:6px!important;border-color:var(--line)!important}
main[data-runtime19] .zen-back-btn15,main[data-runtime19] .orch16-modes,main[data-runtime19] #flow128,main[data-runtime19] #heading,main[data-runtime19] #printTitle,main[data-runtime19] #managementStatus,main[data-runtime19] .workspace > .chips{display:none!important}
.dw-activity{position:sticky;top:0;height:100vh;overflow-y:auto;display:flex;flex-direction:column}
.dw-kv-h{padding:.55rem .85rem;font-size:.66rem;font-weight:650;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);border-bottom:1px solid var(--line);background:var(--page)}
.dw-kv{display:grid;grid-template-columns:5.25rem minmax(0,1fr);gap:.45rem;padding:.38rem .85rem;border-bottom:1px solid var(--line);font-size:.76rem;align-items:center}
.dw-kv>span:first-child{color:var(--muted)}
.dw-kv>span:last-child{font-family:var(--font-mono);font-size:.73rem;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dw-act-sec{padding:.6rem .85rem;border-bottom:1px solid var(--line)}
.dw-task-row{padding:.6rem .85rem;border-bottom:1px solid var(--line);display:grid;gap:.24rem;font-size:.76rem}
.dw-task-row strong{display:flex;align-items:center;gap:.35rem;font-family:var(--font-mono);font-size:.73rem;font-weight:600;color:var(--ink)}
.dw-task-row small{font-family:var(--font-mono);font-size:.69rem;color:var(--muted);overflow-wrap:anywhere}
.dw-task-row p{margin:0;font-size:.75rem;color:var(--muted);overflow-wrap:anywhere}
.dw-empty{color:var(--muted);font-size:.8rem;margin:0}
.dw-empty-pad{padding:.7rem .85rem}
dialog.dw-cmdk{width:min(34rem,92vw);padding:0;border:1px solid var(--line);border-radius:10px;background:var(--paper);color:var(--ink);box-shadow:0 12px 36px rgba(15,23,42,.18)}
dialog.dw-cmdk::backdrop{background:rgba(15,23,42,.32)}
.dw-cmdk-in{display:grid;grid-template-rows:auto minmax(0,22rem)}
.dw-cmdk input{width:100%;box-sizing:border-box;border:0;border-bottom:1px solid var(--line);background:transparent;color:var(--ink);font-size:.9rem;padding:.75rem .9rem;outline:none;margin:0;border-radius:0}
.dw-cmdk-list{overflow-y:auto;padding:.35rem}
.dw-cmdk-item{width:100%;display:flex;align-items:center;justify-content:space-between;gap:.5rem;border:0;background:transparent;color:var(--ink);padding:.48rem .65rem;border-radius:6px;font-size:.83rem;cursor:pointer;text-align:left;margin:0}
.dw-cmdk-item[data-active="true"],.dw-cmdk-item:hover{background:var(--tint);color:var(--accent)}
.dw-cmdk-item small{font-family:var(--font-mono);font-size:.7rem;color:var(--muted)}
@media(max-width:1080px){
.dw-shell{grid-template-columns:13.5rem minmax(0,1fr)}
.dw-activity{grid-column:1 / -1;position:static;height:auto;border-left:0;border-top:1px solid var(--line)}
}
@media(max-width:760px){
.dw-shell,.dw-shell.dw-activity-collapsed{grid-template-columns:minmax(0,1fr)}
.dw-rail{display:none;position:static;height:auto;border-right:0;border-bottom:1px solid var(--line)}
.dw-shell.dw-nav-open .dw-rail{display:flex}
.dw-mobile-menu-btn{display:inline-grid}
.dw-hero-center{padding:1.5rem 1rem 3rem}
.dw-sem-view,.dw-legacy-outlet{padding:.85rem .85rem 1.8rem}
}
`
 document.head.append(style)

 const node=(tag,text)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;return el}
 const button=(name,handler,cls)=>{const el=node('button',name);el.type='button';if(cls)el.className=cls;el.onclick=handler;return el}

 const wrap=node('div');wrap.className='dw-shell-wrap'
 const shell=node('div');shell.className='dw-shell'
 const rail=node('nav');rail.className='dw-rail';rail.setAttribute('aria-label','主導覽')
 const mainCol=node('div');mainCol.className='dw-main-col'
 const topbar=node('header');topbar.className='dw-topbar'
 const topLeft=node('div');topLeft.className='dw-topbar-left'
 const topRight=node('div');topRight.className='dw-topbar-right'
 const outlet=node('div');outlet.className='dw-outlet'
 const convPane=node('section');convPane.className='dw-conversation'
 const semPane=node('section');semPane.className='dw-sem-view';semPane.hidden=true
 const legacyOutlet=node('div');legacyOutlet.className='dw-legacy-outlet';legacyOutlet.hidden=true
 const subBar=node('div');subBar.className='dw-subtabs';subBar.hidden=true
 if(legacyWorkspace)legacyOutlet.append(subBar,legacyWorkspace)
 outlet.append(convPane,semPane,legacyOutlet)
 topbar.append(topLeft,topRight)
 mainCol.append(topbar,outlet)
 const activity=node('section');activity.className='dw-activity';activity.setAttribute('aria-label','執行活動')
 shell.append(rail,mainCol,activity)
 wrap.append(shell)
 section.append(wrap)

 const cmdDialog=node('dialog');cmdDialog.className='dw-cmdk';cmdDialog.setAttribute('aria-label','指令面板')
 const cmdWrap=node('div');cmdWrap.className='dw-cmdk-in'
 const cmdInput=node('input');cmdInput.type='search';cmdInput.placeholder='跳至視圖、專案或指令…';cmdInput.setAttribute('aria-label','搜尋指令')
 const cmdList=node('div');cmdList.className='dw-cmdk-list'
 cmdWrap.append(cmdInput,cmdList);cmdDialog.append(cmdWrap);section.append(cmdDialog)

 let activityCollapsed=(()=>{try{return localStorage.getItem('duo.activity.open')!=='1'}catch{return true}})()
 shell.classList.toggle('dw-activity-collapsed',activityCollapsed)

 let selected=null
 let chatTopics=[]
 let chatSearch=''
 let showArchived=false
 let openMenuTopicId=null
 let activeChatTopic=null
 let activeChatJob=null
 let chatPollTimer=null
 let chatMountedId=null
 let chatRefs=null
 let chatLoadedRec=null
 let chatFetchingId=null
 let chatLastJobState=null
 let convDeliverables={}
 const resolveConvProject=(rec)=>{
  const list=lastData?.projects||[],b=rec?.body||{}
  if(b.project_id&&list.some(p=>p.id===b.project_id))return b.project_id
  const hay=`${b.objective||''}\n${b.title||''}`.toLowerCase()
  const hit=list.find(p=>p.id&&hay.includes(String(p.id).toLowerCase()))
  return hit?hit.id:null
 }
 const renderMd=(el,txt)=>{
  el.classList.add('dw-md')
  if(typeof format==='function')format(el,String(txt||''))
  else el.textContent=String(txt||'')
 }
 const splitTechLines=(txt)=>{
  const main=[],tech=[]
  let skipArtList=false
  for(const line of String(txt||'').split('\n')){
   if(/^#{2,4}\s*四份已驗證交付產物/.test(line)){skipArtList=true;tech.push(line);continue}
   if(skipArtList&&(/^#{1,4}\s/.test(line)||line.trim()===''))skipArtList=false
   if(skipArtList||/(sha256|cli\.git-inspect|memory_handoff|\/home\/|b382a7f|0391e6ac)/i.test(line))tech.push(line)
   else main.push(line)
  }
  return [main.join('\n').trim(),tech.join('\n').trim()]
 }
 const renderDeliverables=(projId)=>{
  const files=convDeliverables[projId]||[]
  if(!files.length)return null
  const wrap=node('div'),grid=node('div');grid.className='dw-artifact-grid'
  const pw=node('div');pw.hidden=true;pw.style.marginTop='.45rem'
  const ph=node('div');ph.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:.5rem;margin-bottom:.25rem'
  const pm=node('small','');pm.style.cssText='font-family:var(--font-mono);color:var(--muted)'
  const dl=button('下載',null,'dw-ghost'),po=node('div')
  ph.append(pm,dl);pw.append(ph,po)
  const mk=(f)=>{
   const b=button('',async()=>{
    pw.hidden=false;pm.textContent='載入中…';po.replaceChildren();dl.disabled=true
    try{
     const body=await local('runtime19',{action:'deliverable',project_id:projId,name:f.name})
     pm.textContent=`${body.name} · ${(body.bytes/1024).toFixed(1)} KB`;po.replaceChildren()
     if(body.previewable)renderMd(po,body.content)
     else po.textContent=body.kind==='binary'?'二進位檔案或圖片，請直接下載檢視。':'檔案超過預覽上限（64 KB），請直接下載完整檔案。'
     dl.disabled=false
     dl.onclick=()=>{const a=document.createElement('a');a.href=body.download_url||f.download_url;a.download=body.name;document.body.append(a);a.click();a.remove()}
    }catch(e){pm.textContent=f.name;po.textContent=e.message||'無法下載';dl.disabled=true}
   },'dw-artifact-card')
   b.append(node('strong',f.name),node('small',`${(f.bytes/1024).toFixed(1)} KB · 預覽/下載`))
   return b
  }
  for(const f of files.slice(0,4))grid.append(mk(f))
  wrap.append(grid)
  if(files.length>4){const more=node('details');more.append(node('summary',`顯示其餘 ${files.length-4} 個產物`));const mg=node('div');mg.className='dw-artifact-grid';for(const f of files.slice(4))mg.append(mk(f));more.append(mg);wrap.append(more)}
  wrap.append(pw);return wrap
 }
 const loadDeliverables=async(projId)=>{
  if(!projId)return
  try{convDeliverables[projId]=await local('runtime19',{action:'deliverables',project_id:projId})}catch{}
 }
 let submitting=false
 let attachments=[]
 let draft=''
 let requestId=null
 let version=0
 let pollTimer=null
 let pollErrors=0
 let navOpen=false
 let lastData=null
 let activeView='conversation'
 let researchSub='studio'
 let resourcesSub='hosts'
 let statusMsg=''
 let cmdItems=[]
 let cmdIndex=0

 const CANONICAL_VIEWS=['conversation','tasks','research','knowledge','resources','evolution','settings']
 const VIEW_ALIASES={talk:'conversation',files:'tasks',terminal:'tasks',agent8:'tasks',git:'evolution',studio:'research',experiment:'research',evidence:'research',library:'knowledge',hosts:'resources',orchestrator16:'resources',models:'resources',usage:'resources'}
 const syncSub=(r)=>{if(r==='experiment'||r==='evidence'||r==='studio')researchSub=r;if(r==='models'||r==='usage')resourcesSub='models';if(r==='hosts'||r==='orchestrator16')resourcesSub='hosts'}
 const readHashView=()=>{const m=/^#view=([a-z0-9]+)$/.exec(location.hash);if(!m)return 'conversation';syncSub(m[1]);return CANONICAL_VIEWS.includes(m[1])?m[1]:(VIEW_ALIASES[m[1]]||'conversation')}

 const wsItems=[{id:'conversation',label:'對話',ico:'○'},{id:'tasks',label:'任務',ico:'≡'},{id:'research',label:'研究與實驗',ico:'Δ'},{id:'knowledge',label:'知識與記憶',ico:'◈'}]
 const sysItems=[{id:'resources',label:'資源與額度',ico:'▤'},{id:'evolution',label:'系統演進',ico:'⑂'},{id:'settings',label:'設定',ico:'⚙'}]

 const launch=button('工作區',()=>navigate('conversation'),'runtime19-launch')
 main.querySelector('header')?.append(launch)

 const stopPoll=()=>{if(pollTimer){clearTimeout(pollTimer);pollTimer=null}}
 const schedulePoll=(hasActive)=>{
  stopPoll()
  if(section.hidden||document.hidden||!hasActive||activeView!=='conversation')return
  const delay=pollErrors?Math.min(20000,4000*(2**pollErrors)):4000
  pollTimer=setTimeout(()=>refresh(),delay)
 }

 const toggleTheme=()=>{
  const legacyTheme=document.getElementById('theme')
  if(legacyTheme)legacyTheme.click()
  else document.documentElement.classList.toggle('night')
 }

 const toggleActivity=()=>{
  activityCollapsed=!activityCollapsed
  try{localStorage.setItem('duo.activity.open',activityCollapsed?'0':'1')}catch{}
  shell.classList.toggle('dw-activity-collapsed',activityCollapsed)
  if(!activityCollapsed&&lastData)renderActivity(lastData)
  renderTopbar()
 }

 const buildCmdEntries=()=>[
  ...[...wsItems,...sysItems].map(i=>({label:i.label,meta:'視圖',run:()=>navigate(i.id)})),
  ...(lastData?.projects||[]).map(p=>({label:`切換專案：${p.name}`,meta:p.mode==='read_only'?'RO':'Auto',run:()=>{selected=p.id;draft='';requestId=null;navigate('conversation')}})),
  {label:'新對話',meta:'動作',run:()=>{draft='';requestId=null;statusMsg='';activeChatTopic=null;activeChatJob=null;chatLastJobState=null;stopChatPoll();navigate('conversation')}},
  {label:'切換深淺主題',meta:'外觀',run:toggleTheme},
  {label:activityCollapsed?'展開活動面板':'收合活動面板',meta:'版面',run:toggleActivity}]
 const renderCmdList=()=>{
  const q=cmdInput.value.trim().toLowerCase()
  cmdItems=buildCmdEntries().filter(e=>!q||e.label.toLowerCase().includes(q)||e.meta.toLowerCase().includes(q))
  cmdIndex=Math.min(cmdIndex,Math.max(0,cmdItems.length-1));cmdList.replaceChildren()
  if(!cmdItems.length){const e=node('p','無符合指令');e.className='dw-empty dw-empty-pad';cmdList.append(e);return}
  cmdItems.forEach((it,i)=>{const r=button('',()=>{cmdDialog.close();it.run()},'dw-cmdk-item');r.dataset.active=String(i===cmdIndex);r.append(node('span',it.label),node('small',it.meta));cmdList.append(r)})
 }
 const openCmdPalette=()=>{
  cmdInput.value='';cmdIndex=0;renderCmdList()
  if(typeof cmdDialog.showModal==='function'&&!cmdDialog.open)cmdDialog.showModal()
  cmdInput.focus()
 }
 cmdInput.addEventListener('input',()=>{cmdIndex=0;renderCmdList()})
 cmdInput.addEventListener('keydown',e=>{
  if(e.key==='ArrowDown'){e.preventDefault();cmdIndex=Math.min(cmdItems.length-1,cmdIndex+1);renderCmdList()}
  else if(e.key==='ArrowUp'){e.preventDefault();cmdIndex=Math.max(0,cmdIndex-1);renderCmdList()}
  else if(e.key==='Enter'&&cmdItems[cmdIndex]){e.preventDefault();cmdDialog.close();cmdItems[cmdIndex].run()}
 })
 cmdDialog.addEventListener('click',e=>{if(e.target===cmdDialog)cmdDialog.close()})
 document.addEventListener('keydown',e=>{
  if(!section.hidden&&(e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){
   e.preventDefault();openCmdPalette()
  }
 })

 const loadChatTopics=async()=>{
  try{const res=await local('chat114',{action:'topics'});chatTopics=Array.isArray(res)?res:[]}
  catch{chatTopics=[]}
 }

 const renderTopbar=()=>{
  const menuBtn=button('☰',()=>{navOpen=!navOpen;shell.classList.toggle('dw-nav-open',navOpen)},'dw-icon-btn dw-mobile-menu-btn')
  menuBtn.setAttribute('aria-label','切換選單')
  const hasActive=Boolean(activeChatJob&&['queued','running','stopping'].includes(activeChatJob.state))||(lastData?.tasks||[]).some(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state))
  const actBtn=button('◫',toggleActivity,'dw-icon-btn'),al=activityCollapsed?'展開活動與產物':'收合活動與產物'
  actBtn.setAttribute('aria-label',al);actBtn.title=al
  if(hasActive)actBtn.style.color='var(--accent)'
  topLeft.replaceChildren(menuBtn)
  topRight.replaceChildren(actBtn)
 }

 const chatStageText=(j)=>{
  if(!j)return ''
  if(j.provider==='runtime19'&&j.stage)return j.stage
  const st=j.state||'queued',s=String(j.stage||'')
  const map={queued:'排隊分析中',stopping:'正在停止',interrupted:'服務曾重啟',error:j.error||j.hint||'執行失敗'}
  if(map[st])return map[st]
  if(s.includes('互評')||s.includes('審查'))return '審查方案中'
  if(s.includes('結論')||s.includes('綜合'))return '整理結論中'
  if(s.includes('規劃'))return '設計方案中'
  if(s.includes('額度'))return '等待額度'
  if(s.includes('獨立分析'))return '獨立分析中'
  return j.hint||'執行中'
 }
 const isNearBottom=()=>{
  const el=document.scrollingElement||document.documentElement
  return el.scrollHeight-el.scrollTop-el.clientHeight<90
 }
 const updateChatProgress=()=>{
  if(!chatRefs)return
  const j=activeChatJob,st=j?.state||''
  const show=['queued','running','stopping','interrupted','error'].includes(st)||(!j&&!!statusMsg)
  chatRefs.progressRow.hidden=!show
  if(!show)return
  const txt=j?chatStageText(j):statusMsg
  const ns=st||'error'
  if(chatRefs.chip.dataset.state!==ns)chatRefs.chip.dataset.state=ns
  chatRefs.dot.className=`dw-dot ${ns==='error'?'err':'pulse'}`
  if(chatRefs.chipText.textContent!==txt)chatRefs.chipText.textContent=txt
  chatRefs.stopBtn.hidden=!['queued','running'].includes(st)
 }
 const renderChatRows=(rec)=>{
  if(!chatRefs||!rec)return
  const stick=isNearBottom(),el=document.scrollingElement||document.documentElement,prevTop=el.scrollTop
  const rows=rec.body?.rows||[],visible=[],projId=resolveConvProject(rec)||selected
  let lastUser=''
  for(const row of rows){
   const lbl=String(row[0]||''),txt=String(row[1]||''),role=String(row[2]||'')
   const isFinal=lbl.includes('綜合結論')||txt.startsWith('## 【共識】')
   if((role==='s'||lbl==='研究問題')&&!isFinal){if(txt===lastUser)continue;lastUser=txt;visible.push(['dw-msg-user',txt,false])}
   else if(isFinal)visible.push(['dw-msg-agent',txt,true])
  }
  if(!visible.length&&rows.length){const l=rows[rows.length-1];visible.push([l[2]==='s'?'dw-msg-user':'dw-msg-agent',String(l[1]||''),false])}
  const frag=document.createDocumentFragment()
  visible.forEach(([cls,txt,isFinal],idx)=>{
   const m=node('div');m.className=cls
   if(isFinal){
    const [mainTxt,techTxt]=splitTechLines(txt)
    renderMd(m,mainTxt||txt)
    if(idx===visible.length-1){const dc=renderDeliverables(projId);if(dc)m.append(dc)}
    if(techTxt){const d=node('details');d.append(node('summary','技術細節與執行收據'));const p=node('pre',techTxt);p.className='dw-pre';d.append(p);m.append(d)}
   }else if(cls==='dw-msg-user')m.textContent=txt
   else renderMd(m,txt)
   frag.append(m)
  })
  if(!activeChatJob&&rows.length===1){
   const w=node('div','尚未派發後台執行工作。');w.className='dw-notice'
   const rb=button('立即派發',async()=>{
    rb.disabled=true
    try{activeChatJob=await local('chat114',{action:'submit',id:'j-'+crypto.randomUUID().slice(0,12),topic:activeChatTopic,question:rows[0][1],models:{o:'gpt-6.2-sol',g:'gemini-4-neon-high'},judge:'o',rounds:1,plan:false,early:false,style:'adaptive',evidence:'',excerpt:''});updateChatProgress();syncActiveChatJob(activeChatTopic)}
    catch(e){rb.disabled=false;statusMsg=e.message;updateChatProgress()}
   },'dw-ghost')
   w.append(rb);frag.append(w)
  }
  chatRefs.thread.replaceChildren(frag)
  el.scrollTop=stick?el.scrollHeight:prevTop
 }
 const fetchChatRecord=async(tid,force=false)=>{
  if(!tid||chatFetchingId===tid)return
  if(!force&&chatLoadedRec&&chatLoadedRec.id===tid)return
  chatFetchingId=tid
  try{
   const rec=await local('chat114',{action:'get',id:tid})
   if(activeChatTopic!==tid)return
   chatLoadedRec={id:tid,rec}
   const pid=resolveConvProject(rec)
   if(pid){
    if(selected!==pid){selected=pid;await refresh().catch(()=>{})}
    await loadDeliverables(pid)
   }
   renderChatRows(rec)
  }catch{}finally{if(chatFetchingId===tid)chatFetchingId=null}
 }
 const stopChatPoll=()=>{if(chatPollTimer){clearTimeout(chatPollTimer);chatPollTimer=null}}
 const syncActiveChatJob=async(tid)=>{
  stopChatPoll()
  if(!tid||activeView!=='conversation')return
  try{
   if(activeChatJob&&activeChatJob.topic===tid&&activeChatJob.provider==='runtime19'&&activeChatJob.task_id){
    const pid=activeChatJob.project_id||'system-inspection'
    const ws=await local('runtime19',{action:'workspace',project_id:pid})
    if(activeChatTopic!==tid)return
    const task=(ws?.tasks||[]).find(t=>t.task_id===activeChatJob.task_id)
    if(task){
     const map={QUEUED:'queued',DISPATCHED:'running',RUNNING:'running',COMPLETED:'done',FAILED:'error',CANCELLED:'stopped'}
     const st=map[task.state]||'queued'
     const label=task.state==='QUEUED'?'等待排程執行…':task.state==='DISPATCHED'?'已派發執行…':task.state==='RUNNING'?`執行中${task.agent_id?' · '+task.agent_id:''}…`:task.state==='COMPLETED'?'已完成':task.state==='CANCELLED'?'已取消':(task.reason||'執行失敗')
     const prevState=chatLastJobState
     activeChatJob={...activeChatJob,state:st,stage:label,agent_id:task.agent_id||null,result:task.result||null}
     chatLastJobState=st
     if(chatMountedId!==tid||!chatRefs)renderConversation(lastData)
     else updateChatProgress()
     renderTopbar()
     if(prevState!==st&&['done','stopped','error'].includes(st)){
      chatMountedId=null
      renderConversation(lastData)
      await fetchChatRecord(tid,true)
      if(!activityCollapsed&&lastData)renderActivity(lastData)
     }
     if(['queued','running','stopping'].includes(st)){
      chatPollTimer=setTimeout(()=>syncActiveChatJob(tid),2000)
     }
     return
    }
   }
   const res=await local('chat114',{action:'sync',topic:tid,known:{}})
   if(activeChatTopic!==tid)return
   const prevState=chatLastJobState
   activeChatJob=res?.chat||null
   if(!activeChatJob){
    try{
     const ws=await local('runtime19',{action:'workspace',project_id:selected||'system-inspection'})
     const marker=`[conversation:${tid}]`
     const live=(ws?.tasks||[]).find(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state)&&(t.conversation_id===tid||String(t.prompt||'').includes(marker)))
     if(live){
      const map={QUEUED:'queued',DISPATCHED:'running',RUNNING:'running'}
      activeChatJob={id:live.task_id,task_id:live.task_id,project_id:ws?.project?.id||selected||'system-inspection',topic:tid,state:map[live.state]||'queued',stage:live.state==='RUNNING'?`執行中${live.agent_id?' · '+live.agent_id:''}…`:'等待排程執行…',provider:'runtime19',agent_id:live.agent_id||null}
     }
    }catch{}
   }
   chatLastJobState=activeChatJob?.state||null
   if(chatMountedId!==tid||!chatRefs)renderConversation(lastData)
   else updateChatProgress()
   renderTopbar()
   if(prevState&&prevState!==chatLastJobState&&['done','stopped','error'].includes(chatLastJobState)){
    await fetchChatRecord(tid,true)
    if(!activityCollapsed&&lastData)renderActivity(lastData)
   }else if(!chatLoadedRec||chatLoadedRec.id!==tid){
    fetchChatRecord(tid,false)
   }
   if(activeChatJob&&['queued','running','stopping'].includes(activeChatJob.state)){
    chatPollTimer=setTimeout(()=>syncActiveChatJob(tid),2500)
   }
  }catch{}
 }

 const renderArtifacts=(task,projId)=>{
  const files=[...(task.result?.artifacts||[]),...(task.result?.tool_receipt?.result?.evidence||[])]
  if(!files.length)return null
  const wrap=node('div'),grid=node('div');grid.className='dw-artifact-grid'
  const pw=node('div');pw.hidden=true;pw.style.marginTop='.4rem'
  const ph=node('div');ph.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:.5rem;margin-bottom:.25rem'
  const pm=node('small','');pm.style.cssText='font-family:var(--font-mono);color:var(--muted)'
  const dl=button('下載',null,'dw-ghost'),po=node('pre');po.className='dw-pre'
  ph.append(pm,dl);pw.append(ph,po)
  const mk=(f)=>{
   const b=button('',async()=>{
    pw.hidden=false;pm.textContent='驗證中…';po.textContent='載入中…';dl.disabled=true
    try{
     const body=await local('runtime19',{action:'artifact',project_id:projId,task:task.task_id,path:f.path})
     pm.textContent=`${f.path} · sha256:${body.sha256.slice(0,12)}…`;po.textContent=body.content;dl.disabled=false
     dl.onclick=()=>{const u=URL.createObjectURL(new Blob([body.content],{type:'text/plain;charset=utf-8'})),a=document.createElement('a');a.href=u;a.download=f.path.split('/').pop()||'artifact.txt';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000)}
    }catch(e){pm.textContent=f.path;po.textContent=e.message||'無法預覽';dl.disabled=true}
   },'dw-artifact-card')
   b.append(node('strong',f.path.split('/').pop()||f.path),node('small',f.path))
   return b
  }
  for(const f of files.slice(0,4))grid.append(mk(f))
  wrap.append(grid)
  if(files.length>4){
   const more=node('details');more.style.marginTop='.35rem'
   more.append(node('summary',`顯示其餘 ${files.length-4} 個交付產物`))
   const mg=node('div');mg.className='dw-artifact-grid'
   for(const f of files.slice(4))mg.append(mk(f))
   more.append(mg);wrap.append(more)
  }
  wrap.append(pw);return wrap
 }

 const buildComposer=(data,compact=false)=>{
  const card=node('form');card.className='dw-composer-card'
  const canSubmit=Boolean(data?.project?.skills?.includes('structured-analysis'))
  const jobActive=Boolean(activeChatTopic&&activeChatJob&&activeChatJob.topic===activeChatTopic&&['queued','running','stopping'].includes(activeChatJob.state))
  const input=node('textarea',draft)
  input.placeholder='描述你的目標...'
  input.setAttribute('aria-label','描述你的目標')
  input.maxLength=6000
  input.oninput=()=>{draft=input.value;requestId=null}

  const fileInput=node('input');fileInput.type='file';fileInput.multiple=true;fileInput.hidden=true
  fileInput.accept='.txt,.md,.py,.json,.csv,.yaml,.yml,.log,.png,.jpg,.jpeg,.webp'
  const attachBar=node('div');attachBar.className='dw-attach-bar'
  const renderAttachChips=()=>{
   attachBar.replaceChildren()
   attachments.forEach((att,idx)=>{
    const chip=node('span');chip.className='dw-attach-chip'
    chip.append(document.createTextNode(`${att.name} (${(att.size/1024).toFixed(1)}K)`))
    const rm=button('×',()=>{attachments.splice(idx,1);renderAttachChips()})
    rm.setAttribute('aria-label',`移除附件 ${att.name}`)
    chip.append(rm);attachBar.append(chip)
   })
   attachBar.hidden=!attachments.length
  }
  fileInput.onchange=async()=>{
   for(const f of Array.from(fileInput.files||[]).slice(0,5)){
    const isText=/\.(txt|md|py|json|csv|ya?ml|log)$/i.test(f.name)||f.type.startsWith('text/')
    let text=''
    if(isText&&f.size<=65536){try{text=(await f.text()).slice(0,16000)}catch{}}
    attachments.push({name:f.name,size:f.size,type:f.type||'file',text})
   }
   fileInput.value=''
   renderAttachChips()
  }
  renderAttachChips()

  const foot=node('div');foot.className='dw-composer-foot'
  const tools=node('div');tools.className='dw-composer-tools'
  const attachBtn=button('📎',()=>fileInput.click(),'dw-pill-btn')
  attachBtn.setAttribute('aria-label','附加檔案或圖片');attachBtn.title='附加檔案或圖片'
  const execSel=node('select');execSel.className='dw-composer-select';execSel.setAttribute('aria-label','協作模式')
  for(const [val,lbl] of [['adaptive','Adaptive'],['single','Single'],['multi-review','Peer Review']]){
   const o=node('option',lbl);o.value=val;execSel.append(o)
  }
  if(data?.project?.model_defaults?.execution_mode)execSel.value=data.project.model_defaults.execution_mode
  tools.append(attachBtn,execSel)
  const sendBtn=button(jobActive?'■':submitting?'…':'↑',null,'dw-send-circle')
  sendBtn.type=jobActive?'button':'submit'
  sendBtn.setAttribute('aria-label',jobActive?'停止任務':'送出目標')
  sendBtn.title=jobActive?'停止任務':'送出目標'
  sendBtn.disabled=submitting
  if(jobActive){
   sendBtn.onclick=async()=>{
    if(!activeChatJob)return
    sendBtn.disabled=true
    try{
     if(activeChatJob.task_id&&activeChatJob.provider==='runtime19'){
      await local('runtime19',{action:'control',project_id:activeChatJob.project_id||'system-inspection',task:activeChatJob.task_id,operation:'cancel'})
      activeChatJob={...activeChatJob,state:'stopping',stage:'正在停止任務…'}
      updateChatProgress()
     }else{
      await local('chat114',{action:'stop',topic:activeChatTopic,id:activeChatJob.id});syncActiveChatJob(activeChatTopic)
     }
    }
    catch(e){statusMsg=e.message;updateChatProgress();sendBtn.disabled=false}
   }
  }
  foot.append(tools,sendBtn)
  card.append(fileInput,attachBar,input,foot)
  card.onsubmit=async(event)=>{
   event.preventDefault()
   const text=input.value.trim()
   if(!text||submitting||jobActive)return
   submitting=true;sendBtn.disabled=true;statusMsg='Sending · 送出中…'
   const excerpt=attachments.filter(a=>a.text).map(a=>`[${a.name}]\n${a.text}`).join('\n\n').slice(0,40000)
   const attMeta=attachments.filter(a=>!a.text).map(a=>`[附件] ${a.name} (${a.size} bytes)`).join('\n')
   const fullPrompt=attMeta?`${text}\n\n${attMeta}`:text
   try{
    if(canSubmit){
     requestId=requestId||crypto.randomUUID()
     const d=data.project.model_defaults||{}
     const ctxPrompt=activeChatTopic?`[conversation:${activeChatTopic}]\n${fullPrompt}`:fullPrompt
     await local('runtime19',{action:'submit',project_id:data.project.id,instruction:ctxPrompt,
      role:'investigator',agent:d.agent||null,model:d.model||null,effort:d.effort||null,
      execution_mode:execSel.value||'adaptive',request_id:requestId})
     draft='';requestId=null;attachments=[];statusMsg='';await refresh()
    }else{
     const tid=activeChatTopic||('conv-'+crypto.randomUUID().slice(0,8))
     if(!activeChatTopic){
      const body={title:text.slice(0,60),archived:false,rows:[],previous:'',objective:text.slice(0,1800),proof:'',roles:{},notes:[],runs:[],pins:[]}
      await local('chat114',{action:'write',id:tid,revision:0,body})
     }
     const jobId='j-'+crypto.randomUUID().slice(0,12)
     const rounds=execSel.value==='multi-review'?1:0
     const job=await local('chat114',{
      action:'submit',id:jobId,topic:tid,question:fullPrompt,
      models:{o:'gpt-6.2-sol',g:'gemini-4-neon-high'},judge:'o',
      rounds,plan:false,early:false,style:execSel.value||'adaptive',
      evidence:'',excerpt,
     })
     activeChatTopic=tid
     activeChatJob=(job&&job.task_id&&!job.state)
      ?{id:job.task_id,task_id:job.task_id,topic:tid,state:'queued',stage:'已排入系統檢查…',provider:'runtime19'}
      :job
     draft='';attachments=[];statusMsg='';submitting=false
     await loadChatTopics()
     renderRail();renderConversation(data)
     syncActiveChatJob(tid)
    }
   }catch(err){
    statusMsg=`Failed · ${err.message||'送出失敗'}`
    renderConversation(data)
   }finally{
    submitting=false
    if(!activeChatJob||!['queued','running','stopping'].includes(activeChatJob.state))sendBtn.disabled=false
   }
  }
  return card
 }

 const renderConversation=(data)=>{
  if(activeChatTopic){
   const cur=chatTopics.find(t=>t.id===activeChatTopic)
   if(chatMountedId===activeChatTopic&&chatRefs){
    if(cur&&chatRefs.titleEl.textContent!==cur.title)chatRefs.titleEl.textContent=cur.title
    updateChatProgress()
    if(!chatLoadedRec||chatLoadedRec.id!==activeChatTopic)fetchChatRecord(activeChatTopic,false)
    return
   }
   chatMountedId=activeChatTopic
   const scroll=node('div');scroll.className='dw-conv-scroll'
   const measure=node('div');measure.className='dw-measure'
   const titleEl=node('h2',cur?cur.title:'');titleEl.style.margin='0'
   const thread=node('div');thread.className='dw-thread'
   const progressRow=node('div');progressRow.className='dw-progress-row';progressRow.dataset.dwProgress='1'
   const chip=node('div');chip.className='dw-state-chip'
   const dot=node('i');dot.className='dw-dot pulse'
   const chipText=node('span','')
   chip.append(dot,chipText)
   const stopBtn=button('停止任務',async()=>{
    if(!activeChatJob)return
    try{
     if(activeChatJob.task_id&&activeChatJob.provider==='runtime19'){
      await local('runtime19',{action:'control',project_id:activeChatJob.project_id||'system-inspection',task:activeChatJob.task_id,operation:'cancel'})
      activeChatJob={...activeChatJob,state:'stopping',stage:'正在停止任務…'}
      updateChatProgress()
     }else{
      await local('chat114',{action:'stop',topic:activeChatTopic,id:activeChatJob.id});syncActiveChatJob(activeChatTopic)
     }
    }
    catch(e){statusMsg=e.message;updateChatProgress()}
   },'dw-ghost')
   progressRow.append(chip,stopBtn);measure.append(titleEl,thread,progressRow)
   chatRefs={measure,titleEl,progressRow,chip,dot,chipText,stopBtn,thread}
   updateChatProgress()
   if(chatLoadedRec?.id===activeChatTopic)renderChatRows(chatLoadedRec.rec)
   else fetchChatRecord(activeChatTopic,false)
   scroll.append(measure)
   const dock=node('div');dock.className='dw-dock';dock.append(buildComposer(data,true))
   convPane.replaceChildren(scroll,dock)
   return
  }
  chatMountedId=null;chatRefs=null;chatLoadedRec=null;chatLastJobState=null
  const tasks=data?.tasks||[]
  if(!tasks.length){
   const hero=node('div');hero.className='dw-hero-center'
   hero.append(node('h1','今天要完成什麼？'));hero.lastChild.className='dw-hero-title'
   hero.append(buildComposer(data,false))
   if(statusMsg){const n=node('p',statusMsg);n.className='dw-empty';hero.append(n)}
   convPane.replaceChildren(hero)
   return
  }
  const scroll=node('div');scroll.className='dw-conv-scroll'
  const measure=node('div');measure.className='dw-measure'
  for(const task of tasks){
   const um=node('div',task.prompt);um.className='dw-msg-user';measure.append(um)
   const am=node('article');am.className='dw-msg-agent'
   const mh=node('div');mh.className='dw-msg-head'
   const dot=node('i');dot.className=`dw-dot ${['COMPLETED','DONE','SUCCEEDED'].includes(task.state)?'ok':(['FAILED','ERROR','CANCELLED'].includes(task.state)?'err':'pulse')}`
   mh.append(dot,node('span',[task.state,task.agent_id||'Duo',task.execution_mode].filter(Boolean).join(' · ')))
   am.append(mh)
   if(task.result?.finding)am.append(node('p',task.result.finding))
   else if(task.reason)am.append(node('p',task.reason))
   const art=renderArtifacts(task,data.project.id)
   if(art)am.append(art)
   const detail=node('details')
   detail.append(node('summary','檢視協作與執行細節'))
   const meta=[`task=${task.task_id}`,task.requested_model?`model=${task.requested_model}`:null,task.requested_effort?`effort=${task.requested_effort}`:null,task.session_id?`session=${task.session_id}`:null].filter(Boolean).join(' · ')
   detail.append(node('p',meta))
   if(task.result?.tool_receipt)detail.append(node('pre',JSON.stringify(task.result.tool_receipt,null,2)))
   am.append(detail)
   measure.append(am)
  }
  scroll.append(measure)
  const dock=node('div');dock.className='dw-dock';dock.append(buildComposer(data,true))
  convPane.replaceChildren(scroll,dock)
 }

 const loadTasksView=()=>{
  semPane.replaceChildren()
  const proj=lastData?.project
  const h=node('div');h.className='dw-sem-head';h.append(node('h1','任務'),node('span',proj?proj.name:''));h.lastChild.className='dw-sem-sub';semPane.append(h)
  const tasks=lastData?.tasks||[],sec=node('div');sec.className='dw-sem-sec'
  sec.append(node('h2','目標與交付'));sec.lastChild.className='dw-sem-sec-title'
  if(proj){
   const okTools=new Set(tasks.filter(t=>t.state==='COMPLETED'&&t.tool_id).map(t=>t.tool_id))
   const doneCnt=tasks.filter(t=>t.state==='COMPLETED').length
   const openFail=tasks.filter(t=>t.state==='FAILED'&&!(t.tool_id&&okTools.has(t.tool_id))).length
   const grp=node('div');grp.className='dw-task-row';grp.style.cssText='border:1px solid var(--line);border-radius:8px;gap:.45rem'
   const gState=openFail?'需處理':doneCnt?'已完成':'進行中'
   const gd=node('i');gd.className=`dw-dot ${openFail?'err':doneCnt?'ok':'pulse'}`
   const gh=node('strong');gh.append(gd,document.createTextNode(`${proj.name} · ${gState}`))
   grp.append(gh,node('p',proj.goal||''))
   const dc=renderDeliverables(proj.id);if(dc)grp.append(dc)
   if(tasks.length){
    const det=node('details');det.append(node('summary',`執行紀錄與工具收據（${tasks.length} 筆）`))
    for(const t of tasks){
     const recov=t.state==='FAILED'&&t.tool_id&&okTools.has(t.tool_id)
     const r=node('div');r.className='dw-collab-item'
     r.append(node('div',`${recov?'已恢復':t.state} · ${t.tool_id||t.agent_id||'Duo'}${t.reason?` · ${t.reason}`:''}`))
     const art=renderArtifacts(t,proj.id);if(art)r.append(art)
     det.append(r)
    }
    grp.append(det)
   }
   sec.append(grp)
   loadDeliverables(proj.id).then(()=>{if(activeView==='tasks'&&!dc&&(convDeliverables[proj.id]||[]).length)loadTasksView()})
  }else{sec.append(node('p','目前尚無專案。'));sec.lastChild.className='dw-empty'}
  semPane.append(sec)
  const tools=proj?.tools||[],tf=node('details');tf.style.cssText='border-top:1px solid var(--line);padding-top:.5rem'
  tf.append(node('summary',`進階：授權工具操作（${tools.length}）`))
  if(!tools.length)tf.append(node('p',proj?.mode==='read_only'?'唯讀專案未授權工具。':'尚未授權工具。'))
  else{
   const f=node('form');f.style.cssText='display:grid;gap:.45rem;margin-top:.5rem'
   const ch=node('select');ch.setAttribute('aria-label','已授權工具');for(const k of tools)ch.append(node('option',k))
   const args=node('textarea','{}');args.rows=3;args.setAttribute('aria-label','工具 JSON 參數')
   const rb=button('執行授權工具',null,'dw-ghost');rb.type='submit';rb.style.justifySelf='start'
   const out=node('span','');out.className='dw-sem-sub';f.append(ch,args,rb,out)
   f.onsubmit=async(e)=>{e.preventDefault();rb.disabled=true;try{await local('runtime19',{action:'submit-tool',project_id:proj.id,tool_id:ch.value,arguments:JSON.parse(args.value),request_id:crypto.randomUUID()});out.textContent='已排入執行。';await refresh();loadTasksView()}catch(err){out.textContent=err.message;rb.disabled=false}}
   tf.append(f)
  }
  semPane.append(tf)
 }

 const loadEvolutionView=async()=>{
  semPane.replaceChildren()
  const h=node('div');h.className='dw-sem-head';h.append(node('h1','系統演進'),node('span','Augustine-723/agent · 受控自我演進'));h.lastChild.className='dw-sem-sub';semPane.append(h)
  try{
   const ev=await local('orchestrator16',{action:'evolution'})
   const life=node('div');life.className='dw-lifecycle'
   ev.lifecycle.forEach((st,i)=>{life.append(node('span',st));life.lastChild.className='dw-stage-pill';if(i<ev.lifecycle.length-1)life.append(node('span','→'))})
   semPane.append(life)
   const kv=node('div');kv.className='dw-kv-grid'
   const add=(k,v)=>{const r=node('div');r.className='dw-kv-wide';r.append(node('span',k),node('code',v));kv.append(r)}
   add('目前版本',`${ev.current_branch} @ ${ev.current_commit}`);add('演進狀態',ev.status_label);add('隔離工作區',`${ev.worktree_count} 個 worktrees`);add('優先權原則','使用者任務優先；額度耗盡自動暫停 AI 演進');add('已驗證試點',`${ev.pilot.commit} — ${ev.pilot.summary}`)
   semPane.append(kv)
   const bS=node('div');bS.className='dw-sem-sec';bS.append(node('h2','限制與閘門'));bS.lastChild.className='dw-sem-sec-title'
   const bN=node('div');bN.className='dw-notice';for(const b of ev.blockers||[])bN.append(node('p','• '+b));bS.append(bN);semPane.append(bS)
   const rS=node('div');rS.className='dw-sem-sec';rS.append(node('h2','近期版本歷史'));rS.lastChild.className='dw-sem-sec-title'
   const pre=node('pre',(ev.release_history||[]).join('\n')||'無紀錄');pre.className='dw-pre';rS.append(pre);semPane.append(rS)
  }catch(e){semPane.append(node('p',`無法載入系統演進狀態：${e.message||e}`))}
 }

 const loadSettingsView=()=>{
  semPane.replaceChildren()
  const h=node('div');h.className='dw-sem-head';h.append(node('h1','設定'),node('span','外觀、活動面板偏好與專案管理'));h.lastChild.className='dw-sem-sub';semPane.append(h)
  const kv=node('div');kv.className='dw-kv-grid'
  const rT=node('div');rT.className='dw-kv-wide';rT.append(node('span','外觀主題'),button('切換深淺色',toggleTheme,'dw-ghost'))
  const rA=node('div');rA.className='dw-kv-wide';rA.append(node('span','活動面板預設'),button(activityCollapsed?'預設收合（點此展開）':'展開中（點此收合）',()=>{toggleActivity();loadSettingsView()},'dw-ghost'))
  const rP=node('div');rP.className='dw-kv-wide';const pSel=node('select');pSel.setAttribute('aria-label','切換目前專案')
  for(const p of (lastData?.projects||[])){const o=node('option',`${p.name} (${p.mode==='read_only'?'read_only':'managed'} · ${p.owner||'duo'})`);o.value=p.id;pSel.append(o)}
  if(selected)pSel.value=selected
  pSel.onchange=()=>{selected=pSel.value||null;activeChatTopic=null;activeChatJob=null;chatLastJobState=null;stopChatPoll();refresh().then(loadSettingsView)}
  rP.append(node('span','專案綁定與權限'),pSel);kv.append(rT,rA,rP);semPane.append(kv)
  const cS=node('div');cS.className='dw-sem-sec';cS.append(node('h2','建立新專案'));cS.lastChild.className='dw-sem-sec-title'
  const f=node('form');f.style.cssText='display:grid;gap:.5rem;max-width:420px'
  const pid=node('input');pid.placeholder='專案識別碼';pid.required=true
  const pn=node('input');pn.placeholder='專案名稱';pn.required=true
  const pg=node('textarea');pg.placeholder='目標描述';pg.required=true;pg.rows=2
  const pm=node('select');for(const m of ['AUTONOMOUS','SUPERVISED','MANUAL'])pm.append(node('option',m))
  const sb=button('建立專案',null,'dw-ghost');sb.type='submit';sb.style.justifySelf='start'
  f.append(pid,pn,pg,pm,sb)
  f.onsubmit=async(e)=>{e.preventDefault();sb.disabled=true;try{selected=await local('runtime19',{action:'project',project_id:pid.value,title:pn.value,goal:pg.value,mode:pm.value});await refresh();navigate('conversation')}catch(err){semPane.append(node('p',err.message));sb.disabled=false}}
  cS.append(f);semPane.append(cS)
 }

 const renderSubBar=(items,cur,onPick)=>{subBar.replaceChildren();for(const [id,l] of items){const b=button(l,()=>onPick(id),'dw-subtab');b.setAttribute('aria-pressed',String(cur===id));subBar.append(b)}}

 const navigate=(viewId,{pushHistory=true}={})=>{
  syncSub(viewId)
  const resolved=CANONICAL_VIEWS.includes(viewId)?viewId:(VIEW_ALIASES[viewId]||'conversation')
  activeView=resolved;navOpen=false;shell.classList.remove('dw-nav-open')
  main.dataset.runtime19='true';main.dataset.dwView=resolved;section.hidden=false
  if(pushHistory&&location.hash!==`#view=${resolved}`)history.pushState({dwView:resolved},'',`#view=${resolved}`)
  convPane.hidden=true;semPane.hidden=true;legacyOutlet.hidden=true;subBar.hidden=true
  if(resolved==='conversation'){
   convPane.hidden=false
   if(!activeChatTopic&&lastData)renderConversation(lastData)
   loadChatTopics().then(()=>{if(!activeChatTopic)refresh();else renderConversation(lastData)})
  }else if(resolved==='tasks'){
   stopPoll();semPane.hidden=false;if(!lastData)refresh().then(loadTasksView);else loadTasksView()
  }else if(resolved==='evolution'){
   stopPoll();semPane.hidden=false;loadEvolutionView()
  }else if(resolved==='settings'){
   stopPoll();semPane.hidden=false;loadSettingsView()
  }else{
   stopPoll();legacyOutlet.hidden=false;if(!lastData)refresh()
   if(resolved==='research'){
    subBar.hidden=false
    const rTabs=[['studio','研究任務'],['experiment','配對實驗'],['evidence','證據與審查']]
    const pickR=(id)=>{
     researchSub=id
     renderSubBar(rTabs,researchSub,pickR)
     window.goTab?.(id)
    }
    renderSubBar(rTabs,researchSub,pickR)
    window.goTab?.(researchSub)
   }else if(resolved==='knowledge'){
    window.goTab?.('library')
   }else if(resolved==='resources'){
    subBar.hidden=false
    const tabMap={hosts:'orchestrator16',models:'usage'}
    const pick=(id)=>{
     resourcesSub=id
     renderSubBar([['hosts','主機與資源'],['models','模型與額度']],resourcesSub,pick)
     window.goTab?.(tabMap[id])
    }
    renderSubBar([['hosts','主機與資源'],['models','模型與額度']],resourcesSub,pick)
    window.goTab?.(tabMap[resourcesSub])
   }
  }
  renderRail();renderTopbar()
 }

 window.addEventListener('popstate',()=>{if(!section.hidden)navigate(readHashView(),{pushHistory:false})})
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stopPoll();else if(!section.hidden&&activeView==='conversation')refresh()})

 const openTopic=(id)=>{openMenuTopicId=null;stopChatPoll();activeChatTopic=id;activeChatJob=null;chatLastJobState=null;navigate('conversation');syncActiveChatJob(id)}
 const renderRail=()=>{
  const bnb=(i)=>{const b=button('',()=>navigate(i.id),'dw-nav-btn');b.dataset.dwNav=i.id;if(i.id===activeView)b.setAttribute('aria-current','page');const c=node('span',i.ico);c.className='dw-nav-ico';c.setAttribute('aria-hidden','true');b.append(c,node('span',i.label));return b}
  rail.replaceChildren()
  const br=node('div');br.className='dw-brand-row'
  const bt=node('span','Duo');bt.className='dw-brand'
  const actBtn=button('◫',toggleActivity,'dw-icon-btn'),al=activityCollapsed?'展開活動面板':'收合活動面板'
  actBtn.setAttribute('aria-label',al);actBtn.title=al
  br.append(bt,actBtn);rail.append(br)

  const newBtn=button('✎  新對話',()=>{draft='';requestId=null;statusMsg='';activeChatTopic=null;activeChatJob=null;chatLastJobState=null;stopChatPoll();navigate('conversation')},'dw-new-chat')
  rail.append(newBtn)

  const searchInput=node('input');searchInput.type='search';searchInput.className='dw-search-box'
  searchInput.placeholder='搜尋對話';searchInput.setAttribute('aria-label','搜尋對話')
  searchInput.value=chatSearch
  searchInput.oninput=()=>{chatSearch=searchInput.value;renderRecentList()}
  rail.append(searchInput)

  const hr1=node('hr');hr1.className='dw-divider';rail.append(hr1)
  for(const i of wsItems.filter(x=>x.id!=='conversation'))rail.append(bnb(i))

  rail.append(node('div','近期對話'));rail.lastChild.className='dw-rail-group'
  const rList=node('div');rList.className='dw-recent-list'
  const renderRecentList=()=>{
   rList.replaceChildren()
   const q=chatSearch.trim().toLowerCase()
   const visible=chatTopics.filter(t=>(showArchived||!t.archived)&&(!q||(t.title||'').toLowerCase().includes(q)))
   const archivedCount=chatTopics.filter(t=>t.archived).length
   for(const t of visible){
    const row=node('div');row.className='dw-recent-row'
    const rb=button(t.title||t.id,()=>openTopic(t.id),'dw-recent-btn')
    rb.title=t.title||t.id
    const moreBtn=button('⋯',(e)=>{
     e.stopPropagation();openMenuTopicId=openMenuTopicId===t.id?null:t.id;renderRecentList()
    },'dw-recent-more')
    moreBtn.setAttribute('aria-label',`${t.title||t.id} 更多操作`)
    row.append(rb,moreBtn)
    if(openMenuTopicId===t.id){
     const menu=node('div');menu.className='dw-recent-menu'
     menu.append(button('開啟',()=>openTopic(t.id)))
     const mut=async(fn)=>{openMenuTopicId=null;const rec=await local('chat114',{action:'get',id:t.id});const next=fn(rec.body);if(next!==false)await local('chat114',{action:'write',id:t.id,revision:rec.revision,body:next});await loadChatTopics();renderRail()}
     menu.append(button('重新命名',()=>{const n=window.prompt('輸入新對話名稱：',t.title||t.id);if(n&&n.trim())mut(b=>(b.title=n.trim(),b))}))
     menu.append(button(t.archived?'取消封存':'封存',()=>mut(b=>(b.archived=!t.archived,b))))
     menu.append(button('刪除',async()=>{if(!window.confirm(`確定要刪除對話「${t.title||t.id}」？\n（不會刪除專案、研究產物或 Git 儲存庫）`))return;try{await mut(()=>null);if(activeChatTopic===t.id){activeChatTopic=null;activeChatJob=null;chatLastJobState=null;stopChatPoll()}if(activeView==='conversation')renderConversation(lastData)}catch(e){window.alert(e.message||'無法刪除（可能仍有執行中工作）')}},'dw-danger'))
     row.append(menu)
    }
    rList.append(row)
   }
   if(archivedCount>0){
    rList.append(button(showArchived?'隱藏已封存':`顯示已封存 (${archivedCount})`,()=>{showArchived=!showArchived;renderRecentList()},'dw-recent-btn'))
   }
   if(!visible.length){const emp=node('p','無符合對話');emp.className='dw-empty';rList.append(emp)}
  }
  renderRecentList()
  rail.append(rList)

  const sp=node('div');sp.className='dw-rail-spacer';rail.append(sp)
  const hr=node('hr');hr.className='dw-divider';rail.append(hr)
  for(const i of sysItems)rail.append(bnb(i))
 }

 const kvRow=(l,v,d)=>{const r=node('div');r.className='dw-kv';const s=node('span');if(d){const i=node('i');i.className=`dw-dot ${d}`;i.style.marginRight='5px';s.append(i)}s.append(document.createTextNode(v==null||v===''?'—':String(v)));r.append(node('span',l),s);return r}

 const renderActivity=(data)=>{
  if(activityCollapsed)return
  activity.replaceChildren()
  if(activeChatTopic){
   const cs=node('div');cs.className='dw-act-sec'
   const cd=node('details'),body=node('div')
   cd.append(node('summary','後端協作紀錄'),body)
   let loaded=false
   cd.ontoggle=async()=>{
    if(!cd.open||loaded)return
    loaded=true;body.textContent='載入中…'
    try{
     const rec=chatLoadedRec?.id===activeChatTopic?chatLoadedRec.rec:await local('chat114',{action:'get',id:activeChatTopic})
     body.replaceChildren()
     for(const c of (activeChatJob?.calls||[])){const ci=node('div',`${c.model||c.p} · ${c.title||''} · ${c.duration||0}s`);ci.className='dw-collab-item';body.append(ci)}
     for(const r of (rec.body?.rows||[])){const ri=node('div');ri.className='dw-collab-item';ri.append(node('div',`${r[0]||r[2]}`),node('pre',String(r[1]||'')));body.append(ri)}
    }catch(e){body.textContent=e.message||'載入失敗'}
   }
   cs.append(cd);activity.append(cs)
  }
  const latest=(data.tasks&&data.tasks.length)?data.tasks[0]:null
  activity.append(node('div','Execution'));activity.lastChild.className='dw-kv-h'
  if(latest){
   const dot=['COMPLETED','DONE','SUCCEEDED'].includes(latest.state)?'ok':(['FAILED','ERROR','CANCELLED'].includes(latest.state)?'err':'pulse')
   activity.append(kvRow('Status',latest.state,dot),kvRow('Backend',latest.agent_id||'—'),kvRow('Model',latest.requested_model||'Auto'))
  }else{
   activity.append(kvRow('Status','IDLE'),kvRow('Backend','—'))
  }
  const q=(data.model_control?.quota)||{}
  activity.append(node('div','Quota Snapshot'));activity.lastChild.className='dw-kv-h'
  const lbl={o:'Codex',g:'Gemini',c:'Claude'}
  if(q.available)for(const [k,v] of Object.entries(q.available))activity.append(kvRow(lbl[k]||k,v===true?'可用':v===false?'暫停':'未知',v===true?'ok':v===false?'err':''))
  else for(const k of ['Codex','Gemini','Claude'])activity.append(kvRow(k,'未取得'))
  const ranked=data.rankings||[]
  if(ranked.length){
   const rs=node('div');rs.className='dw-act-sec'
   const d=node('details');d.append(node('summary','配對評估與排名'))
   for(const r of ranked)d.append(node('p',`${r.plan} · ${r.agent} · MSE ${r.mean_mse.toPrecision(5)}`))
   rs.append(d);activity.append(rs)
  }
  const es=node('div');es.className='dw-act-sec'
  const ed=node('details');ed.append(node('summary','活動歷史'))
  for(const ev of (data.events||[]))ed.append(node('p',`${ev.seq} · ${ev.kind} · ${ev.body.state||ev.body.agent||''}`))
  es.append(ed);activity.append(es)
 }

 const refresh=async()=>{
  const readVersion=++version
  try{
   const response=await local('runtime19',{action:'workspace',project_id:selected})
   pollErrors=0
   if(!section.hidden&&readVersion===version){
    lastData=response
    selected=response.project?.id||null
    renderRail();renderTopbar();renderActivity(response)
    if(activeView==='conversation'&&!activeChatTopic)renderConversation(response)
    else if(activeView==='tasks')loadTasksView()
    const active=(response.tasks||[]).some(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state))
    schedulePoll(active)
   }
  }catch(err){
   pollErrors=Math.min(pollErrors+1,4)
   if(!section.hidden&&readVersion===version){statusMsg=err.message;schedulePoll(true)}
  }
 }

 if(new URLSearchParams(location.search).get('runtime19')!=='0'){
  navigate(readHashView(),{pushHistory:false})
 }
}

initRuntimeWorkspace19()
