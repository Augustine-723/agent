function initRuntimeWorkspace19(){
 const main=document.querySelector('main')
 if(!main||document.getElementById('runtime19View'))return
 const legacyWorkspace=document.querySelector('.layout .workspace')
 const section=document.createElement('section')
 section.id='runtime19View'
 section.hidden=true
 section.setAttribute('aria-label','DuoAI Unified Workspace')
 main.append(section)

 const style=document.createElement('style')
 style.textContent=`
 main[data-runtime19] > :not(#runtime19View){display:none!important}
 #runtime19View{margin:0;padding:0;min-height:100vh;background:var(--page);color:var(--ink);border:0;border-radius:0;box-shadow:none}
 #runtime19View details{border:0!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;padding:0!important;margin:0!important}
 #runtime19View details > summary{list-style:revert;padding:.25rem 0!important;margin:0!important;border:0!important;background:transparent!important;font-weight:500}
 #runtime19View .dw-conversation,#runtime19View .dw-activity{border-top:0;border-bottom:0;border-radius:0;padding:0;margin:0;box-shadow:none}
 #runtime19View .dw-conversation{border-left:0;border-right:0;background:var(--page)}
 #runtime19View .dw-activity{border-right:0;border-left:1px solid var(--line);background:var(--subtle)}
 html.night #runtime19View .dw-send{color:#0d1526!important}
 .dw-shell-wrap{display:grid;grid-template-rows:auto minmax(0,1fr);min-height:100vh}
 .dw-topbar{
  position:sticky;top:0;z-index:30;width:100%!important;box-sizing:border-box!important;
  display:flex!important;align-items:center!important;justify-content:space-between!important;gap:.65rem;
  height:2.625rem;min-height:2.625rem;padding:0 .85rem!important;margin:0!important;
  background:var(--subtle)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important;
  border:0!important;border-bottom:1px solid var(--line)!important;border-radius:0!important;flex-wrap:nowrap;overflow:hidden
 }
 .dw-topbar-left{display:flex;align-items:center;gap:.45rem;min-width:0;flex:1 1 auto;overflow:hidden}
 .dw-topbar-right{display:flex;align-items:center;gap:.4rem;min-width:0;flex:0 0 auto}
 .dw-brand{display:inline-flex;align-items:center;gap:.42rem;font-weight:700;font-size:.86rem;letter-spacing:-.01em;color:var(--ink);white-space:nowrap}
 .dw-logo{width:1.18rem;height:1.18rem;border-radius:4px;background:var(--accent);color:#fff;display:inline-grid;place-items:center;font-size:.72rem;font-weight:700;line-height:1}
 .dw-sep{color:var(--line);font-size:.8rem;user-select:none}
 .dw-top-proj{font-size:.84rem;font-weight:600;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:15rem;min-width:0}
 .dw-scope{font-family:var(--font-mono);font-size:.72rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .dw-cmdk-btn{
  display:inline-flex;align-items:center;justify-content:space-between;gap:.8rem;
  height:1.75rem;min-width:12.5rem;padding:0 .55rem;margin:0;
  background:var(--paper);border:1px solid var(--line);border-radius:5px;
  color:var(--muted);font-size:.76rem;cursor:pointer;font-family:var(--font-sans)
 }
 .dw-cmdk-btn:hover{border-color:var(--muted);color:var(--ink)}
 .dw-kbd{font-family:var(--font-mono);font-size:.66rem;border:1px solid var(--line);border-radius:3px;padding:0 .28rem;color:var(--muted);line-height:1.35}
 .dw-ghost{
  margin:0;padding:.24rem .58rem;border:1px solid var(--line);border-radius:5px;
  background:transparent;color:var(--ink);font-size:.76rem;font-weight:500;cursor:pointer;white-space:nowrap;
  display:inline-flex;align-items:center;gap:.35rem
 }
 .dw-ghost:hover{background:var(--paper)}
 .dw-ghost:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
 .dw-mobile-menu-btn{display:none}
 .dw-status{font-family:var(--font-mono);font-size:.72rem;color:var(--muted);max-width:12rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

 .dw-shell{
  display:grid;grid-template-columns:13.5rem minmax(0,1fr) 17.75rem;
  align-items:stretch;min-height:calc(100vh - 2.625rem)
 }
 .dw-shell.dw-activity-collapsed{grid-template-columns:13.5rem minmax(0,1fr)}
 .dw-shell.dw-activity-collapsed .dw-activity{display:none}

 .dw-rail{
  background:var(--subtle);border-right:1px solid var(--line);
  padding:.55rem .5rem;display:flex;flex-direction:column;gap:2px;min-width:0;
  position:sticky;top:2.625rem;max-height:calc(100vh - 2.625rem);overflow-y:auto
 }
 .dw-rail-group{
  font-size:.66rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;
  color:var(--muted);padding:.62rem .45rem .22rem;text-align:left!important
 }
 .dw-nav-btn{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:.4rem;
  text-align:left!important;padding:.35rem .5rem;border-radius:5px;border:0!important;box-shadow:none!important;
  background:transparent;color:var(--ink);font-size:.82rem;font-weight:450;cursor:pointer;margin:0
 }
 .dw-nav-btn:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
 .dw-nav-btn[aria-current="page"]{background:var(--tint)!important;color:var(--accent)!important;font-weight:600}
 .dw-nav-btn:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
 .dw-divider{border:0;border-top:1px solid var(--line);margin:.5rem .25rem}
 .dw-proj-list{display:flex;flex-direction:column;gap:2px}
 .dw-proj-btn{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:.35rem;
  text-align:left!important;padding:.34rem .5rem;border-radius:5px;border:0!important;box-shadow:none!important;
  background:transparent;color:var(--ink);font-size:.8rem;cursor:pointer;margin:0;overflow:hidden
 }
 .dw-proj-btn:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
 .dw-proj-btn[aria-pressed="true"]{background:var(--tint)!important;color:var(--accent)!important;font-weight:600}
 .dw-proj-name{display:flex;align-items:center;gap:.38rem;flex:1 1 auto;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
 .dw-proj-text{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .dw-mode-tag{font-family:var(--font-mono);font-size:.62rem;color:var(--muted);border:1px solid var(--line);border-radius:3px;padding:0 .26rem;flex:0 0 auto}
 .dw-dot{width:6px;height:6px;border-radius:50%;display:inline-block;flex:0 0 6px;background:var(--muted)}
 .dw-dot.ok{background:var(--ok)}
 .dw-dot.ro{background:var(--warn)}
 .dw-dot.err{background:var(--danger)}
 .dw-dot.pulse{background:var(--accent)}
 .dw-rail details{margin-top:.4rem;border-top:1px solid var(--line);padding:.45rem .25rem 0}
 .dw-rail summary{font-size:.78rem;font-weight:500;color:var(--muted);cursor:pointer;padding:.2rem .25rem}
 .dw-rail summary:hover{color:var(--ink)}
 .dw-rail details form{display:grid;gap:.38rem;margin-top:.4rem}

 .dw-outlet{min-width:0;display:flex;flex-direction:column;background:var(--page)}
 .dw-conversation{
  display:grid;grid-template-rows:minmax(0,1fr) auto;
  min-width:0;min-height:calc(100vh - 2.625rem)
 }
 .dw-conv-scroll{padding:1.35rem 1.75rem 1.25rem;overflow-y:auto}
 .dw-measure{max-width:740px;margin:0 auto;display:flex;flex-direction:column;gap:1.05rem}
 .dw-view-title{
  display:flex;align-items:center;justify-content:space-between;gap:.75rem;flex-wrap:wrap;
  padding-bottom:.6rem;border-bottom:1px solid var(--line)
 }
 .dw-view-title h1{margin:0;font-family:var(--font-serif);font-size:1.22rem;font-weight:700;letter-spacing:-.01em;color:var(--ink)}
 .dw-view-title span{font-family:var(--font-mono);font-size:.72rem;color:var(--muted)}
 .dw-thread-bar{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap}
 .dw-thread-bar select{
  margin:0;padding:.26rem .5rem;border:1px solid var(--line);border-radius:5px;
  background:var(--paper);color:var(--ink);font-size:.76rem;max-width:16rem
 }
 .dw-thread{display:flex;flex-direction:column;gap:1rem}
 .dw-msg-user{
  align-self:flex-end;max-width:86%;padding:.6rem .86rem;
  background:var(--subtle);border:1px solid var(--line);
  border-radius:10px 10px 3px 10px;font-size:.88rem;line-height:1.58;
  white-space:pre-wrap;overflow-wrap:anywhere
 }
 .dw-msg-agent{
  border-left:2px solid var(--accent);padding-left:.85rem;
  display:flex;flex-direction:column;gap:.3rem;overflow-wrap:anywhere
 }
 .dw-msg-head{
  display:flex;align-items:center;gap:.4rem;flex-wrap:wrap;
  font-family:var(--font-mono);font-size:.72rem;color:var(--muted)
 }
 .dw-msg-agent h2{margin:0;font-family:var(--font-serif);font-size:.96rem;font-weight:700;color:var(--ink)}
 .dw-msg-agent p{margin:0;font-size:.88rem;line-height:1.65;color:var(--ink);white-space:pre-wrap}

 .dw-dock{
  position:sticky;bottom:0;z-index:10;
  border-top:1px solid var(--line);background:var(--paper);
  padding:.7rem 1.75rem .8rem
 }
 .dw-dock-in{max-width:740px;margin:0 auto;display:grid;gap:.46rem}
 .dw-dock textarea{
  width:100%;box-sizing:border-box;min-height:3.1rem;max-height:11rem;resize:vertical;
  border:1px solid var(--line);border-radius:7px;background:var(--page);color:var(--ink);
  font-family:var(--font-sans);font-size:.88rem;line-height:1.5;padding:.52rem .7rem;margin:0
 }
 .dw-dock textarea:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 2px var(--tint)}
 .dw-dock-bar{display:flex;align-items:center;justify-content:space-between;gap:.5rem;flex-wrap:wrap}
 .dw-controls{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center}
 .dw-controls select{
  margin:0;padding:.26rem .46rem;border:1px solid var(--line);border-radius:5px;
  background:var(--page);color:var(--ink);font-family:var(--font-mono);font-size:.72rem;
  width:auto;min-width:0;max-width:15rem
 }
 .dw-send{
  margin:0;padding:.34rem .95rem!important;border:0!important;border-radius:5px!important;box-shadow:none!important;
  background:var(--accent)!important;color:#fff!important;font-size:.79rem;font-weight:600;cursor:pointer
 }
 .dw-send:hover{background:var(--accent-deep)!important}
 .dw-send:disabled{opacity:.55;cursor:not-allowed}

 .dw-notice{
  border:0;border-left:3px solid var(--warn);
  background:var(--subtle);border-radius:0;padding:.75rem .95rem
 }
 .dw-notice strong{display:block;font-size:.86rem;margin-bottom:.18rem;color:var(--ink)}
 .dw-notice p{margin:.12rem 0 .55rem;font-size:.83rem;color:var(--muted)}
 .dw-meta{display:flex;flex-wrap:wrap;gap:.45rem}

 /* Canonical semantic views: Files, Terminal, Git, Settings */
 .dw-sem-view{padding:1.25rem 1.5rem 2.5rem;display:grid;gap:1.1rem;min-width:0;max-width:100%;box-sizing:border-box;overflow-x:hidden;align-content:start}
 .dw-sem-head{display:flex;align-items:center;justify-content:space-between;gap:.75rem;flex-wrap:wrap;padding-bottom:.65rem;border-bottom:1px solid var(--line)}
 .dw-sem-head h1{margin:0;font-family:var(--font-serif);font-size:1.22rem;font-weight:700;color:var(--ink)}
 .dw-sem-sub{font-family:var(--font-mono);font-size:.73rem;color:var(--muted);overflow-wrap:anywhere}
 .dw-sem-sec{display:grid;gap:.55rem;padding-top:.2rem;min-width:0}
 .dw-sem-sec-title{margin:0;font-size:.72rem;font-weight:650;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
 .dw-split{display:grid;grid-template-columns:minmax(220px,34%) minmax(0,1fr);gap:1rem;min-width:0}
 .dw-split>*{min-width:0}
 @media(max-width:860px){.dw-split{grid-template-columns:minmax(0,1fr)}}
 .dw-file-list{display:grid;align-content:start;border-top:1px solid var(--line);min-width:0}
 .dw-file-item{
  display:flex;align-items:center;justify-content:space-between;gap:.5rem;
  width:100%;min-width:0;box-sizing:border-box;text-align:left;padding:.45rem .35rem;border:0;border-bottom:1px solid var(--line);
  background:transparent;color:var(--ink);font-family:var(--font-mono);font-size:.75rem;cursor:pointer;margin:0
 }
 .dw-file-item>span:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .dw-file-item>span:last-child{flex:0 0 auto;color:var(--muted)}
 .dw-file-item:hover,.dw-file-item[aria-pressed="true"]{background:var(--tint);color:var(--accent)}
 .dw-pre{
  margin:0;padding:.75rem .85rem;background:var(--subtle);border:1px solid var(--line);border-radius:4px;
  font-family:var(--font-mono);font-size:.75rem;line-height:1.5;color:var(--ink);
  white-space:pre-wrap;overflow-wrap:anywhere;max-height:28rem;overflow:auto;font-variant-numeric:tabular-nums
 }
 .dw-subtabs{display:flex;gap:.25rem;border-bottom:1px solid var(--line);padding-bottom:.4rem;margin-bottom:.85rem}
 .dw-subtab{
  border:0;background:transparent;color:var(--muted);font-size:.82rem;font-weight:550;
  padding:.32rem .75rem;border-radius:4px;cursor:pointer;margin:0
 }
 .dw-subtab:hover{background:var(--subtle);color:var(--ink)}
 .dw-subtab[aria-pressed="true"]{background:var(--tint);color:var(--accent);font-weight:600}
 .dw-kv-grid{display:grid;border-top:1px solid var(--line)}
 .dw-kv-wide{display:grid;grid-template-columns:9rem minmax(0,1fr);gap:.75rem;padding:.55rem 0;border-bottom:1px solid var(--line);font-size:.83rem;align-items:center}
 .dw-kv-wide>span:first-child{color:var(--muted)}

 /* Full-width legacy outlet & strict chrome suppression */
 .dw-legacy-outlet{min-width:0;width:100%;padding:1.1rem 1.4rem 2.2rem;box-sizing:border-box;overflow-x:auto}
 .dw-legacy-outlet .workspace{margin:0;padding:0;max-width:100%!important;width:100%}
 .dw-legacy-outlet .card,.dw-legacy-outlet .panel{box-shadow:none!important;border-radius:4px!important;border-color:var(--line)!important}
 .dw-legacy-outlet h1,.dw-legacy-outlet h2{font-family:var(--font-serif)}
 .dw-legacy-outlet table,.dw-legacy-outlet pre,.dw-legacy-outlet code{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
 main[data-runtime19] .zen-back-btn15,
 main[data-runtime19] .orch16-modes,
 main[data-runtime19] #flow128,
 main[data-runtime19] #heading,
 main[data-runtime19] #printTitle,
 main[data-runtime19] #managementStatus,
 main[data-runtime19] .workspace > .chips{display:none!important}
 main[data-runtime19] #studio > section,
 main[data-runtime19] #usage .card,
 main[data-runtime19] #usage section{border-radius:4px!important;box-shadow:none!important}

 /* Right collapsible Contextual Activity inspector (collapsed by default!) */
 .dw-activity{
  background:var(--subtle);border-left:1px solid var(--line);
  min-width:0;display:flex;flex-direction:column;
  position:sticky;top:2.625rem;max-height:calc(100vh - 2.625rem);overflow-y:auto
 }
 .dw-kv-h{
  padding:.48rem .75rem;font-size:.66rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;
  color:var(--muted);border-bottom:1px solid var(--line);background:var(--page)
 }
 .dw-kv{
  display:grid;grid-template-columns:5.25rem minmax(0,1fr);gap:.45rem;
  padding:.38rem .75rem;border-bottom:1px solid var(--line);font-size:.76rem;align-items:center
 }
 .dw-kv > span:first-child{color:var(--muted)}
 .dw-kv > span:last-child{font-family:var(--font-mono);font-size:.73rem;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .dw-act-sec{padding:.55rem .75rem;border-bottom:1px solid var(--line)}
 .dw-task-row{padding:.55rem .75rem;border-bottom:1px solid var(--line);display:grid;gap:.24rem;font-size:.76rem}
 .dw-task-row strong{display:flex;align-items:center;gap:.35rem;font-family:var(--font-mono);font-size:.73rem;font-weight:600;color:var(--ink)}
 .dw-task-row small{font-family:var(--font-mono);font-size:.69rem;color:var(--muted);overflow-wrap:anywhere}
 .dw-task-row p{margin:0;font-size:.75rem;color:var(--muted);overflow-wrap:anywhere}
 .dw-task-actions{display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.2rem}
 .dw-task-actions button{margin:0;padding:.18rem .48rem;font-size:.72rem;border-radius:4px;border:1px solid var(--line);background:var(--paper);color:var(--ink);cursor:pointer}
 .dw-task-actions button:hover{border-color:var(--accent);color:var(--accent)}
 .dw-empty{color:var(--muted);font-size:.79rem;margin:0}
 .dw-empty-pad{padding:.65rem .75rem}
 .dw-rail input,.dw-rail textarea,.dw-rail select{width:100%;box-sizing:border-box;font-size:.78rem;margin:0;padding:.32rem .45rem;border:1px solid var(--line);border-radius:5px;background:var(--paper);color:var(--ink)}

 dialog.dw-cmdk{
  width:min(34rem,92vw);padding:0;border:1px solid var(--line);border-radius:8px;
  background:var(--paper);color:var(--ink);box-shadow:var(--shadow-md)
 }
 dialog.dw-cmdk::backdrop{background:rgba(15,23,42,.38)}
 .dw-cmdk-in{display:grid;grid-template-rows:auto minmax(0,22rem)}
 .dw-cmdk input{
  width:100%;box-sizing:border-box;border:0;border-bottom:1px solid var(--line);
  background:transparent;color:var(--ink);font-size:.9rem;padding:.75rem .9rem;outline:none;margin:0;border-radius:0
 }
 .dw-cmdk-list{overflow-y:auto;padding:.35rem}
 .dw-cmdk-item{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:.5rem;
  border:0;background:transparent;color:var(--ink);padding:.48rem .65rem;border-radius:5px;
  font-size:.83rem;cursor:pointer;text-align:left;margin:0
 }
 .dw-cmdk-item[data-active="true"],.dw-cmdk-item:hover{background:var(--tint);color:var(--accent)}
 .dw-cmdk-item small{font-family:var(--font-mono);font-size:.7rem;color:var(--muted)}

 @media(max-width:1100px){
  .dw-shell{grid-template-columns:12.5rem minmax(0,1fr)}
  .dw-activity{grid-column:1 / -1;position:static;max-height:none;border-left:0;border-top:1px solid var(--line)}
  .dw-cmdk-btn{min-width:9rem}
  .dw-scope{display:none}
 }
 @media(max-width:760px){
  .dw-topbar{height:auto;flex-wrap:wrap;padding:.4rem .65rem!important;gap:.4rem}
  .dw-cmdk-btn,.dw-sep,.dw-scope{display:none}
  .dw-top-proj{max-width:9rem}
  .dw-mobile-menu-btn{display:inline-flex}
  .dw-shell,.dw-shell.dw-activity-collapsed{grid-template-columns:minmax(0,1fr);min-height:auto}
  .dw-rail{
   display:none;position:static;max-height:none;border-right:0;border-bottom:1px solid var(--line);
   padding:.55rem .65rem
  }
  .dw-shell.dw-nav-open .dw-rail{display:flex}
  .dw-conversation{min-height:auto}
  .dw-conv-scroll{padding:1rem .9rem .85rem}
  .dw-dock{position:static;padding:.65rem .9rem .85rem}
  .dw-legacy-outlet,.dw-sem-view{padding:.75rem .75rem 1.5rem}
 }
 `
 document.head.append(style)

 const node=(tag,text)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;return el}
 const button=(name,handler,cls)=>{const el=node('button',name);el.type='button';if(cls)el.className=cls;el.onclick=handler;return el}

 const wrap=node('div');wrap.className='dw-shell-wrap'
 const topbar=node('header');topbar.className='dw-topbar'
 const topLeft=node('div');topLeft.className='dw-topbar-left'
 const topRight=node('div');topRight.className='dw-topbar-right'
 const statusEl=node('span');statusEl.setAttribute('role','status');statusEl.className='dw-status'
 const shell=node('div');shell.className='dw-shell'
 const rail=node('nav');rail.className='dw-rail';rail.setAttribute('aria-label','主導覽')
 const outlet=node('div');outlet.className='dw-outlet'
 const convPane=node('section');convPane.className='dw-conversation'
 const semPane=node('section');semPane.className='dw-sem-view';semPane.hidden=true
 const legacyOutlet=node('div');legacyOutlet.className='dw-legacy-outlet';legacyOutlet.hidden=true
 const researchSubBar=node('div');researchSubBar.className='dw-subtabs';researchSubBar.hidden=true
 if(legacyWorkspace){
  legacyOutlet.append(researchSubBar,legacyWorkspace)
 }
 outlet.append(convPane,semPane,legacyOutlet)
 const activity=node('section');activity.className='dw-activity';activity.setAttribute('aria-label','執行活動')
 shell.append(rail,outlet,activity)
 topbar.append(topLeft,topRight)
 wrap.append(topbar,shell)
 section.append(wrap)

 // Command palette (<dialog>)
 const cmdDialog=node('dialog');cmdDialog.className='dw-cmdk';cmdDialog.setAttribute('aria-label','指令面板')
 const cmdWrap=node('div');cmdWrap.className='dw-cmdk-in'
 const cmdInput=node('input');cmdInput.type='search';cmdInput.placeholder='跳至視圖、專案或指令…';cmdInput.setAttribute('aria-label','搜尋指令')
 const cmdList=node('div');cmdList.className='dw-cmdk-list'
 cmdWrap.append(cmdInput,cmdList);cmdDialog.append(cmdWrap);section.append(cmdDialog)

 // Contextual Activity collapsed by default; persist explicit user preference.
 let activityCollapsed=(()=>{
  try{return localStorage.getItem('duo.activity.open')!=='1'}catch{return true}
 })()
 shell.classList.toggle('dw-activity-collapsed',activityCollapsed)

 let selected=null
 let selectedChatTopic=''
 let chatTopics=[]
 let draft=''
 let requestId=null
 let version=0
 let pollTimer=null
 let pollErrors=0
 let navOpen=false
 let lastData=null
 let activeView='conversation'
 let researchSub='studio'
 let cmdItems=[]
 let cmdIndex=0

 const CANONICAL_VIEWS=['conversation','files','terminal','git','research','evidence','knowledge','hosts','models','settings']
 const VIEW_ALIASES={
  talk:'conversation',
  agent8:'terminal',
  studio:'research',
  experiment:'research',
  library:'knowledge',
  orchestrator16:'hosts',
  usage:'models',
 }
 const readHashView=()=>{
  const m=/^#view=([a-z0-9]+)$/.exec(location.hash)
  if(!m)return 'conversation'
  const raw=m[1]
  if(raw==='experiment')researchSub='experiment'
  if(raw==='studio')researchSub='studio'
  return CANONICAL_VIEWS.includes(raw)?raw:(VIEW_ALIASES[raw]||'conversation')
 }

 const navItems=[
  {group:'工作區'},
  {id:'conversation',label:'對話'},
  {id:'files',label:'檔案'},
  {id:'terminal',label:'終端機'},
  {id:'git',label:'Git'},
  {group:'研究'},
  {id:'research',label:'研究與實驗'},
  {id:'evidence',label:'證據與審查'},
  {id:'knowledge',label:'知識與記憶'},
  {group:'系統'},
  {id:'hosts',label:'主機與資源'},
  {id:'models',label:'模型與額度'},
  {id:'settings',label:'設定'},
 ]
 const launch=button('工作區',()=>navigate('conversation'),'runtime19-launch')
 main.querySelector('header')?.append(launch)

 const stopPoll=()=>{if(pollTimer){clearTimeout(pollTimer);pollTimer=null}}
 const schedulePoll=(hasActive)=>{
  stopPoll()
  if(section.hidden||document.hidden||!hasActive||activeView!=='conversation')return
  const delay=pollErrors?Math.min(20000,4000*(2**pollErrors)):4000
  pollTimer=setTimeout(()=>refresh(),delay)
 }

 const syncNavButtons=()=>{
  for(const btn of rail.querySelectorAll('.dw-nav-btn')){
   if(btn.dataset.dwNav===activeView)btn.setAttribute('aria-current','page')
   else btn.removeAttribute('aria-current')
  }
 }

 const toggleTheme=()=>{
  const legacyTheme=document.getElementById('theme')
  if(legacyTheme)legacyTheme.click()
  else document.documentElement.classList.toggle('night')
 }

 const updateActivityBtn=()=>{
  const b=topbar.querySelector('[data-dw-act-toggle]')
  if(!b)return
  const hasActive=(lastData?.tasks||[]).some(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state))
  b.replaceChildren()
  if(hasActive){const dot=node('i');dot.className='dw-dot pulse';b.append(dot)}
  b.append(document.createTextNode(activityCollapsed?'活動':'收合活動'))
 }

 const toggleActivity=()=>{
  activityCollapsed=!activityCollapsed
  try{localStorage.setItem('duo.activity.open',activityCollapsed?'0':'1')}catch{}
  shell.classList.toggle('dw-activity-collapsed',activityCollapsed)
  updateActivityBtn()
 }

 const renderResearchSubTabs=()=>{
  researchSubBar.replaceChildren()
  for(const [id,label] of [['studio','研究任務'],['experiment','配對實驗']]){
   const btn=button(label,()=>{
    researchSub=id
    renderResearchSubTabs()
    if(typeof window.goTab==='function')window.goTab(id)
   },'dw-subtab')
   btn.setAttribute('aria-pressed',String(researchSub===id))
   researchSubBar.append(btn)
  }
 }

 const buildCmdEntries=()=>{
  const entries=[]
  for(const item of navItems){
   if(item.id)entries.push({label:item.label,meta:'視圖',run:()=>navigate(item.id)})
  }
  for(const p of (lastData?.projects||[])){
   entries.push({label:`切換專案：${p.name}`,meta:p.mode==='read_only'?'RO':'Auto',run:()=>{selected=p.id;draft='';requestId=null;navigate('conversation')}})
  }
  entries.push(
   {label:'切換深淺主題',meta:'外觀',run:toggleTheme},
   {label:activityCollapsed?'展開活動面板':'收合活動面板',meta:'版面',run:toggleActivity},
  )
  return entries
 }
 const renderCmdList=()=>{
  const q=cmdInput.value.trim().toLowerCase()
  cmdItems=buildCmdEntries().filter(e=>!q||e.label.toLowerCase().includes(q)||e.meta.toLowerCase().includes(q))
  cmdIndex=Math.min(cmdIndex,Math.max(0,cmdItems.length-1))
  cmdList.replaceChildren()
  if(!cmdItems.length){const e=node('p','無符合指令');e.className='dw-empty dw-empty-pad';cmdList.append(e);return}
  cmdItems.forEach((it,i)=>{
   const row=button('',()=>{cmdDialog.close();it.run()},'dw-cmdk-item')
   row.dataset.active=String(i===cmdIndex)
   row.append(node('span',it.label),node('small',it.meta))
   cmdList.append(row)
  })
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
  try{
   const res=await local('chat114',{action:'topics'})
   chatTopics=Array.isArray(res)?res:[]
   if(!selectedChatTopic&&chatTopics.length)selectedChatTopic=chatTopics[0].id
  }catch{chatTopics=[]}
 }

 const loadFilesView=async()=>{
  semPane.replaceChildren()
  const head=node('div');head.className='dw-sem-head'
  head.append(node('h1','檔案'),node('span',lastData?.project?.mode==='read_only'?'唯讀檢視（已停用上傳與修改）':'專案檔案與安全預覽'))
  head.lastChild.className='dw-sem-sub'
  semPane.append(head)
  try{
   const data=await local('orchestrator16',{action:'workspace-files',project_id:selected||'final_cc_2026'})
   if(!data.available){semPane.append(node('p',data.reason||'尚無可檢視檔案'));return}
   const split=node('div');split.className='dw-split'
   const listBox=node('div');listBox.className='dw-file-list'
   const preview=node('pre','選擇左側檔案以預覽內容（僅支援安全文字檔，上限 32 KiB）。');preview.className='dw-pre'
   for(const f of (data.entries||[])){
    const row=button('',async()=>{
     for(const b of listBox.querySelectorAll('.dw-file-item'))b.setAttribute('aria-pressed','false')
     row.setAttribute('aria-pressed','true')
     preview.textContent='載入中…'
     try{
      const p=await local('orchestrator16',{action:'workspace-preview',project_id:data.project_id,path:f.path})
      if(p.binary)preview.textContent=`二進位／模型檔案：${p.path}（${p.bytes} bytes）`
      else preview.textContent=p.content+(p.truncated?'\n\n…（內容已截斷至 32 KiB）':'')
     }catch(err){preview.textContent=err.message||'無法預覽'}
    },'dw-file-item')
    row.append(node('span',f.path),node('span',`${(f.bytes/1024).toFixed(1)}K`))
    listBox.append(row)
   }
   if(!(data.entries||[]).length)listBox.append(node('p','無符合安全規則的檔案。'))
   split.append(listBox,preview)
   const meta=node('span',`根目錄：${data.root} · 已略過 ${data.skipped||0} 個隱藏／機密／不支援項目`);meta.className='dw-sem-sub'
   semPane.append(meta,split)
  }catch(e){semPane.append(node('p',`無法載入檔案：${e.message||e}`))}
 }

 const loadTerminalView=async()=>{
  semPane.replaceChildren()
  const head=node('div');head.className='dw-sem-head'
  head.append(node('h1','終端機'),node('span','授權工具執行、工作目錄與執行中工作階段'))
  head.lastChild.className='dw-sem-sub'
  semPane.append(head)
  try{
   const data=await local('orchestrator16',{action:'workspace-terminal',project_id:selected||'final_cc_2026'})
   if(data.available){
    const notice=node('div');notice.className='dw-notice'
    notice.append(node('strong','最小權限保護'),node('p',data.policy||''))
    semPane.append(notice)
    const kv=node('div');kv.className='dw-kv-grid'
    const r1=node('div');r1.className='dw-kv-wide';r1.append(node('span','工作目錄'),node('code',data.cwd||'—'))
    const r2=node('div');r2.className='dw-kv-wide';r2.append(node('span','tmux sessions'),node('code',(data.tmux_sessions||[]).join(', ')||'無'))
    kv.append(r1,r2);semPane.append(kv)
    const sec=node('div');sec.className='dw-sem-sec'
    sec.append(node('h2','本機程序（唯讀監控，非互動式終端機）'))
    sec.lastChild.className='dw-sem-sec-title'
    const lines=(data.active_processes||[]).map(p=>`PID ${p.pid} · CPU ${p.cpu_pct}% · MEM ${p.mem_pct}% · ${p.etime}  ${p.cmd}`)
    const pre=node('pre',lines.length?lines.join('\n'):'目前無偵測到活躍程序。');pre.className='dw-pre'
    sec.append(pre);semPane.append(sec)
   }else{
    semPane.append(node('p',data.reason||'無法取得終端機資訊'))
   }
  }catch(e){semPane.append(node('p',`無法載入終端機狀態：${e.message||e}`))}

  // Restore authorized Tool Runtime execution (submit-tool) in its canonical Terminal home.
  const tools=lastData?.project?.tools||[]
  const toolSec=node('div');toolSec.className='dw-sem-sec'
  toolSec.append(node('h2','已授權工具執行（Tool Runtime）'))
  toolSec.lastChild.className='dw-sem-sec-title'
  if(!tools.length){
   toolSec.append(node('p',lastData?.project?.mode==='read_only'
    ?'目前為唯讀專案，未授權任何可執行工具。'
    :'目前專案尚未授權 Tool Runtime 工具；如需執行受限指令，請先透過主機授權設定。'))
   toolSec.lastChild.className='dw-empty'
  }else{
   const toolForm=node('form');toolForm.style.display='grid';toolForm.style.gap='0.5rem'
   const choice=node('select');choice.setAttribute('aria-label','已授權工具')
   for(const key of tools)choice.append(node('option',key))
   const args=node('textarea','{}');args.setAttribute('aria-label','工具 JSON 參數');args.rows=3
   args.style.fontFamily='var(--font-mono)';args.style.fontSize='0.76rem'
   const schema=node('pre');schema.className='dw-pre'
   const updateSchema=()=>{schema.textContent=JSON.stringify((lastData.tool_catalogue||{})[choice.value]?.schema||{},null,2)}
   let toolRequestId=null
   choice.onchange=()=>{toolRequestId=null;updateSchema()}
   args.oninput=()=>{toolRequestId=null}
   updateSchema()
   const runBtn=node('button','提交工具');runBtn.type='submit';runBtn.className='dw-send'
   runBtn.style.justifySelf='start'
   const toolStatus=node('span','');toolStatus.className='dw-sem-sub'
   toolForm.append(choice,schema,args,runBtn,toolStatus)
   toolForm.onsubmit=async(event)=>{
    event.preventDefault();runBtn.disabled=true;toolStatus.textContent='送出中…'
    try{
     await local('runtime19',{action:'submit-tool',project_id:lastData.project.id,tool_id:choice.value,
      arguments:JSON.parse(args.value),request_id:toolRequestId||(toolRequestId=crypto.randomUUID())})
     toolStatus.textContent='已排入執行；請於右側「活動」檢視收據與產物。'
     await refresh()
    }catch(error){toolStatus.textContent=error.message;runBtn.disabled=false}
   }
   toolSec.append(toolForm)
  }
  semPane.append(toolSec)
 }

 const loadGitView=async()=>{
  semPane.replaceChildren()
  const head=node('div');head.className='dw-sem-head'
  head.append(node('h1','Git'),node('span','Repository 狀態、分支與近期紀錄'))
  head.lastChild.className='dw-sem-sub'
  semPane.append(head)
  try{
   const data=await local('orchestrator16',{action:'workspace-git',project_id:selected||'final_cc_2026'})
   if(!data.available){
    const notice=node('div');notice.className='dw-notice'
    notice.append(node('strong','尚未綁定 Git repository'),node('p',data.reason||'請確認專案目錄是否為有效的 Git 儲存庫。'))
    semPane.append(notice);return
   }
   const kv=node('div');kv.className='dw-kv-grid'
   const addR=(k,v)=>{const r=node('div');r.className='dw-kv-wide';r.append(node('span',k),node('code',v));kv.append(r)}
   addR('Repository',data.toplevel||data.root)
   addR('目前分支',data.branch||'—')
   addR('權限模式',data.read_only_enforced?'read_only（僅唯讀檢視）':'managed')
   addR('分支清單',(data.branches||[]).join(' · ')||'—')
   semPane.append(kv)
   for(const [title,body] of [['Status',data.status||'clean'],['Recent Commits',data.log||'無提交紀錄'],['Diff Stat',data.diff_stat||'無未提交變更']]){
    const sec=node('div');sec.className='dw-sem-sec'
    sec.append(node('h2',title));sec.lastChild.className='dw-sem-sec-title'
    const pre=node('pre',body);pre.className='dw-pre';sec.append(pre);semPane.append(sec)
   }
  }catch(e){semPane.append(node('p',`無法載入 Git 狀態：${e.message||e}`))}
 }

 const loadSettingsView=()=>{
  semPane.replaceChildren()
  const head=node('div');head.className='dw-sem-head'
  head.append(node('h1','設定'),node('span','外觀、活動面板偏好與授權邊界'))
  head.lastChild.className='dw-sem-sub'
  semPane.append(head)
  const kv=node('div');kv.className='dw-kv-grid'
  const rTheme=node('div');rTheme.className='dw-kv-wide'
  rTheme.append(node('span','外觀主題'),button('切換深淺色',toggleTheme,'dw-ghost'))
  const rAct=node('div');rAct.className='dw-kv-wide'
  rAct.append(node('span','右側活動面板預設'),button(activityCollapsed?'目前：預設收合（點此展開）':'目前：展開（點此收合）',()=>{toggleActivity();loadSettingsView()},'dw-ghost'))
  const rProj=node('div');rProj.className='dw-kv-wide'
  rProj.append(node('span','目前專案權限'),node('code',lastData?.project?`${lastData.project.name} · ${lastData.project.mode} / ${lastData.project.owner}`:'未選擇'))
  const rModels=node('div');rModels.className='dw-kv-wide'
  rModels.append(node('span','模型與額度設定'),button('前往「模型與額度」',()=>navigate('models'),'dw-ghost'))
  const rHosts=node('div');rHosts.className='dw-kv-wide'
  rHosts.append(node('span','CLI 介面與連線'),button('前往「主機與資源」',()=>navigate('hosts'),'dw-ghost'))
  kv.append(rTheme,rAct,rProj,rModels,rHosts)
  semPane.append(kv)
  const note=node('p','個人偏好、備份還原與 CLI 連線設定沿用既有 DuoAI 儲存，未建立額外資料庫。');note.className='dw-empty'
  semPane.append(note)
 }

 const navigate=(viewId,{pushHistory=true}={})=>{
  const resolved=CANONICAL_VIEWS.includes(viewId)?viewId:(VIEW_ALIASES[viewId]||'conversation')
  if(viewId==='experiment')researchSub='experiment'
  if(viewId==='studio')researchSub='studio'
  activeView=resolved
  navOpen=false
  shell.classList.remove('dw-nav-open')
  main.dataset.runtime19='true'
  main.dataset.dwView=resolved
  section.hidden=false
  if(pushHistory&&location.hash!==`#view=${resolved}`){
   history.pushState({dwView:resolved},'',`#view=${resolved}`)
  }
  convPane.hidden=true
  semPane.hidden=true
  legacyOutlet.hidden=true
  researchSubBar.hidden=true

  if(resolved==='conversation'){
   convPane.hidden=false
   loadChatTopics().then(()=>refresh())
  }else if(resolved==='files'){
   stopPoll();semPane.hidden=false;if(!lastData)refresh();loadFilesView()
  }else if(resolved==='terminal'){
   stopPoll();semPane.hidden=false;if(!lastData)refresh();loadTerminalView()
  }else if(resolved==='git'){
   stopPoll();semPane.hidden=false;if(!lastData)refresh();loadGitView()
  }else if(resolved==='settings'){
   stopPoll();semPane.hidden=false;if(!lastData)refresh();loadSettingsView()
  }else{
   stopPoll()
   legacyOutlet.hidden=false
   if(!lastData)refresh()
   if(resolved==='research'){
    researchSubBar.hidden=false
    renderResearchSubTabs()
    window.goTab?.(researchSub)
   }else if(resolved==='evidence'){
    window.goTab?.('evidence')
   }else if(resolved==='knowledge'){
    window.goTab?.('library')
   }else if(resolved==='hosts'){
    window.goTab?.('orchestrator16')
   }else if(resolved==='models'){
    window.goTab?.('usage')
   }
  }
  syncNavButtons()
 }

 window.addEventListener('popstate',()=>{
  if(!section.hidden)navigate(readHashView(),{pushHistory:false})
 })
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden)stopPoll()
  else if(!section.hidden&&activeView==='conversation')refresh()
 })

 const refresh=async()=>{
  const readVersion=++version
  try{
   const response=await local('runtime19',{action:'workspace',project_id:selected})
   pollErrors=0
   if(!section.hidden&&readVersion===version){
    lastData=response
    renderData(response)
    const active=(response.tasks||[]).some(t=>['QUEUED','DISPATCHED','RUNNING'].includes(t.state))
    schedulePoll(active)
   }
  }catch(error){
   pollErrors=Math.min(pollErrors+1,4)
   if(!section.hidden&&readVersion===version){
    statusEl.textContent=error.message
    schedulePoll(true)
   }
  }
 }

 const kvRow=(label,value,dotClass)=>{
  const row=node('div');row.className='dw-kv'
  const k=node('span',label)
  const v=node('span')
  if(dotClass){
   const d=node('i');d.className=`dw-dot ${dotClass}`;d.style.marginRight='5px'
   v.append(d)
  }
  v.append(document.createTextNode(value==null||value===''?'—':String(value)))
  row.append(k,v)
  return row
 }

 const renderData=(data)=>{
  selected=data.project?.id||null
  const isReadOnly=data.project?.mode==='read_only'
  const scopeText=data.project?`${data.project.mode||'unknown'} · owner: ${data.project.owner||'unknown'}`:''

  // Topbar: project identity & permission shown ONCE here. NO global refresh button!
  const brand=node('span');brand.className='dw-brand'
  const logo=node('span','D');logo.className='dw-logo';logo.setAttribute('aria-hidden','true')
  brand.append(logo,document.createTextNode('DuoAI'))
  const menuBtn=button('選單',()=>{navOpen=!navOpen;shell.classList.toggle('dw-nav-open',navOpen)},'dw-ghost dw-mobile-menu-btn')
  menuBtn.setAttribute('aria-label','切換導覽選單')
  const topProj=node('span',data.project?data.project.name:'Workspace');topProj.className='dw-top-proj'
  const sep=node('span','/');sep.className='dw-sep';sep.setAttribute('aria-hidden','true')
  topLeft.replaceChildren(menuBtn,brand,sep,topProj)
  if(scopeText){
   const sc=node('span',scopeText);sc.className='dw-scope';topLeft.append(sc)
  }

  const cmdBtn=button('',openCmdPalette,'dw-cmdk-btn')
  cmdBtn.setAttribute('aria-label','開啟指令面板')
  cmdBtn.append(node('span','跳至視圖、專案或指令…'),node('span','⌘K'))
  cmdBtn.lastChild.className='dw-kbd'
  const themeBtn=button('深淺',toggleTheme,'dw-ghost')
  themeBtn.setAttribute('aria-label','切換深淺主題')
  const collapseBtn=button('',toggleActivity,'dw-ghost')
  collapseBtn.dataset.dwActToggle='1'
  collapseBtn.setAttribute('aria-label','切換活動面板')
  topRight.replaceChildren(cmdBtn,statusEl,themeBtn,collapseBtn)
  updateActivityBtn()

  // Left persistent canonical rail
  rail.replaceChildren()
  for(const item of navItems){
   if(item.group){
    const g=node('div',item.group);g.className='dw-rail-group';rail.append(g)
   }else{
    const btn=button(item.label,()=>navigate(item.id),'dw-nav-btn')
    btn.dataset.dwNav=item.id
    if(item.id===activeView)btn.setAttribute('aria-current','page')
    rail.append(btn)
   }
  }
  const hr=node('hr');hr.className='dw-divider';rail.append(hr)
  const pGroup=node('div','專案');pGroup.className='dw-rail-group';rail.append(pGroup)
  const pList=node('div');pList.className='dw-proj-list'
  for(const project of data.projects){
   const item=button('',()=>{
    selected=project.id;draft='';requestId=null
    if(activeView==='files')loadFilesView()
    else if(activeView==='terminal')loadTerminalView()
    else if(activeView==='git')loadGitView()
    else if(activeView==='settings')refresh().then(loadSettingsView)
    else navigate('conversation')
   },'dw-proj-btn')
   item.title=project.name
   item.setAttribute('aria-pressed',String(project.id===selected))
   const pName=node('span');pName.className='dw-proj-name'
   const dot=node('i');dot.className=`dw-dot ${project.mode==='read_only'?'ro':'ok'}`
   const pText=node('span',project.name);pText.className='dw-proj-text'
   pName.append(dot,pText)
   const tag=node('span',project.mode==='read_only'?'RO':'Auto');tag.className='dw-mode-tag'
   item.append(pName,tag)
   pList.append(item)
  }
  rail.append(pList)
  const add=node('details');add.append(node('summary','建立專案'))
  const setup=node('form')
  const projectId=node('input');projectId.placeholder='專案識別碼';projectId.setAttribute('aria-label','專案識別碼');projectId.required=true
  const name=node('input');name.placeholder='專案名稱';name.setAttribute('aria-label','專案名稱');name.required=true
  const goal=node('textarea');goal.placeholder='研究或工作目標';goal.setAttribute('aria-label','專案目標');goal.required=true
  const mode=node('select');mode.setAttribute('aria-label','授權模式')
  for(const type of ['AUTONOMOUS','SUPERVISED','MANUAL'])mode.append(node('option',type))
  const create=node('button','建立');create.type='submit';create.className='dw-send'
  setup.append(projectId,name,goal,mode,create)
  setup.onsubmit=async(event)=>{
   event.preventDefault();create.disabled=true
   try{
    selected=await local('runtime19',{action:'project',project_id:projectId.value,title:name.value,goal:goal.value,mode:mode.value})
    await refresh()
   }catch(error){statusEl.textContent=error.message;create.disabled=false}
  }
  add.append(setup);rail.append(add)

  // Center Canonical Conversation Pane (unified multi-thread switcher using existing chat114 store!)
  const scrollArea=node('div');scrollArea.className='dw-conv-scroll'
  const measure=node('div');measure.className='dw-measure'
  const titleBar=node('div');titleBar.className='dw-view-title'
  titleBar.append(node('h1','對話'))
  const threadBar=node('div');threadBar.className='dw-thread-bar'
  if(chatTopics.length){
   const tSel=node('select');tSel.setAttribute('aria-label','切換既有討論串')
   const defOpt=node('option','目前專案任務流');defOpt.value='';tSel.append(defOpt)
   for(const t of chatTopics){
    const o=node('option',t.title||t.id);o.value=t.id;tSel.append(o)
   }
   tSel.value=selectedChatTopic||''
   tSel.onchange=()=>{selectedChatTopic=tSel.value;refresh()}
   threadBar.append(tSel)
  }
  threadBar.append(button('檔案預覽',()=>navigate('files'),'dw-ghost'))
  threadBar.append(button('多模型歷史',()=>{
   convPane.hidden=true;legacyOutlet.hidden=false;researchSubBar.hidden=true
   window.goTab?.('talk')
  },'dw-ghost'))
  titleBar.append(threadBar)
  measure.append(titleBar)
  const thread=node('div');thread.className='dw-thread'
  const openCreate=()=>{navOpen=true;shell.classList.add('dw-nav-open');add.open=true;projectId.focus()}

  let dock=null
  if(!data.project){
   const notice=node('div');notice.className='dw-notice'
   notice.append(node('strong','尚未選擇專案'),node('p','建立一個 Duo 管理的專案即可開始對話與交付任務。'),button('建立可寫專案',openCreate,'dw-ghost'))
   measure.append(notice)
  }else if(data.project.skills.includes('structured-analysis')){
   dock=node('div');dock.className='dw-dock'
   const dockIn=node('div');dockIn.className='dw-dock-in'
   const form=node('form')
   const input=node('textarea',draft)
   input.placeholder='輸入問題或希望 Agent 執行的工作…';input.setAttribute('aria-label','對話與任務指令')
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
   const send=node('button','送出');send.type='submit';send.className='dw-send'
   const dockBar=node('div');dockBar.className='dw-dock-bar'
   dockBar.append(ctrlRow,send)
   form.append(input,dockBar)
   form.onsubmit=async(event)=>{
    event.preventDefault();send.disabled=true;requestId=requestId||crypto.randomUUID()
    try{
     await local('runtime19',{action:'submit',project_id:data.project.id,instruction:input.value,role:role.value,
      agent:agentSel.value||null,model:modelSel.value||null,effort:effortSel.value||null,
      execution_mode:execModeSel.value||'adaptive',request_id:requestId})
     draft='';requestId=null;await refresh()
    }catch(error){statusEl.textContent=error.message;send.disabled=false}
   }
   dockIn.append(form)
   // Restore per-project model enable/disable & defaults (configure-models) regression!
   const adv=node('details');adv.append(node('summary','模型、額度與專案預設設定'))
   const advForm=node('form');advForm.style.display='grid';advForm.style.gap='0.45rem';advForm.style.marginTop='0.4rem'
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
   const qInfo=node('p',`額度：${qText}${quota.all_exhausted?'（已全部耗盡，自動暫停派發）':''}`);qInfo.className='dw-empty'
   const saveBtn=node('button','儲存專案預設');saveBtn.type='submit';saveBtn.className='dw-ghost'
   saveBtn.style.justifySelf='start'
   advForm.append(provBox,qInfo,saveBtn)
   advForm.onsubmit=async(event)=>{
    event.preventDefault();saveBtn.disabled=true
    try{
     const nextAgents=Object.entries(checks).filter(([,cb])=>cb.checked).map(([k])=>k)
     await local('runtime19',{action:'configure-models',project_id:data.project.id,agents:nextAgents,
      default_agent:agentSel.value||'',default_model:modelSel.value||'',
      default_effort:effortSel.value||'',execution_mode:execModeSel.value||'adaptive'})
     statusEl.textContent='已儲存模型設定';await refresh()
    }catch(error){statusEl.textContent=error.message;saveBtn.disabled=false}
   }
   adv.append(advForm);dockIn.append(adv)
   dock.append(dockIn)
  }else{
   const notice=node('div');notice.className='dw-notice'
   const owner=data.project.owner||'external'
   notice.append(node('strong',isReadOnly?'唯讀專案 — 已停用任務派發':'尚未啟用對話技能'))
   notice.append(node('p',isReadOnly
    ?`此專案由 ${owner} 擁有，僅支援唯讀檢視（檔案、Git、主機狀態）。為避免干擾外部工作，所有寫入與派發操作均已鎖定。`
    :`此專案未授權 structured-analysis 技能。`))
   const actions=node('div');actions.className='dw-meta'
   actions.append(button('建立可寫專案',openCreate,'dw-ghost'))
   const writable=data.projects.find(item=>item.skills.includes('structured-analysis'))
   if(writable)actions.append(button(`切換至 ${writable.name}`,()=>{selected=writable.id;draft='';requestId=null;refresh()},'dw-ghost'))
   notice.append(actions);measure.append(notice)
  }

  // Right Collapsible Contextual Activity Inspector (no duplicate Authority list!)
  activity.replaceChildren()
  const latest=(data.tasks&&data.tasks.length)?data.tasks[0]:null
  activity.append(node('div','Execution'));activity.lastChild.className='dw-kv-h'
  if(latest){
   const stDot=['COMPLETED','DONE','SUCCEEDED'].includes(latest.state)?'ok':(['FAILED','ERROR','CANCELLED'].includes(latest.state)?'err':'ro')
   activity.append(
    kvRow('Status',latest.state,stDot),
    kvRow('Backend',latest.agent_id||'—'),
    kvRow('Requested',latest.requested_model||'Auto'),
    kvRow('Verified',latest.verified_model||'未回報'),
   )
  }else{
   activity.append(kvRow('Status','IDLE'),kvRow('Backend','—'),kvRow('Model','—'))
  }

  const mcQuota=(data.model_control?.quota)||{}
  activity.append(node('div','Quota Snapshot'));activity.lastChild.className='dw-kv-h'
  const qLabels={o:'Codex',g:'Gemini',c:'Claude'}
  if(mcQuota.available){
   for(const [k,v] of Object.entries(mcQuota.available)){
    activity.append(kvRow(qLabels[k]||k,v===true?'可用':v===false?'暫停':'未知',v===true?'ok':v===false?'err':''))
   }
  }else{
   for(const label of ['Codex','Gemini','Claude'])activity.append(kvRow(label,'未取得'))
  }

  activity.append(node('div','Tasks & History'));activity.lastChild.className='dw-kv-h'
  for(const task of data.tasks){
   const userMsg=node('div',task.prompt);userMsg.className='dw-msg-user'
   thread.append(userMsg)
   if(task.result||task.reason){
    const agentMsg=node('article');agentMsg.className='dw-msg-agent'
    const head=node('div');head.className='dw-msg-head'
    const dot=node('i');dot.className=`dw-dot ${task.result?'ok':'ro'}`
    head.append(dot,node('span',[task.agent_id||'agent',task.role||task.skill||'Agent',task.session_id||task.task_id].filter(Boolean).join(' · ')))
    agentMsg.append(head)
    if(task.result){
     if(task.result.finding)agentMsg.append(node('h2','執行結果'),node('p',task.result.finding))
     if(task.result.next_step)agentMsg.append(node('p',task.result.next_step))
    }else if(task.reason){
     agentMsg.append(node('p',task.reason))
    }
    thread.append(agentMsg)
   }

   const row=node('div');row.className='dw-task-row'
   const rDot=node('i');rDot.className=`dw-dot ${['COMPLETED','DONE','SUCCEEDED'].includes(task.state)?'ok':(['FAILED','ERROR','CANCELLED'].includes(task.state)?'err':'ro')}`
   const rHead=node('strong');rHead.append(rDot,document.createTextNode([task.state,task.agent_id].filter(Boolean).join(' · ')))
   row.append(rHead)
   if(task.requested_model||task.requested_effort||task.execution_mode){
    const reqParts=[task.requested_model?`請求 ${task.requested_model}`:null,
     task.requested_effort?`強度 ${task.requested_effort}`:null,
     task.execution_mode?`模式 ${task.execution_mode}`:null].filter(Boolean)
    row.append(node('small',reqParts.join(' · ')))
   }
   if(task.reason)row.append(node('p',task.reason))
   const actWrap=node('div');actWrap.className='dw-task-actions'
   const ctrl=(label,op)=>button(label,async()=>{
    try{await local('runtime19',{action:'control',project_id:data.project.id,task:task.task_id,operation:op});await refresh()}
    catch(error){statusEl.textContent=error.message}
   })
   if(task.skill==='structured-analysis'){
    if(task.state==='BLOCKED_APPROVAL'&&task.approval_state==='PENDING')actWrap.append(ctrl('核准','approve'))
    if(task.state==='QUEUED')actWrap.append(ctrl('暫停','pause'))
    if(task.state==='PAUSED')actWrap.append(ctrl('恢復','resume'))
    if(['BLOCKED_APPROVAL','QUEUED','PAUSED'].includes(task.state)||(task.cancellable&&task.state==='RUNNING'))actWrap.append(ctrl('取消','cancel'))
   }
   if(actWrap.childNodes.length)row.append(actWrap)
   if(task.result?.tool_receipt){
    const proof=node('details')
    proof.append(node('summary','工具收據與證據'),node('pre',JSON.stringify(task.result.tool_receipt,null,2)))
    const files=[...(task.result.artifacts||[]),...(task.result.tool_receipt.result?.evidence||[])]
    for(const file of files)proof.append(button(file.path,async()=>{
     try{const body=await local('runtime19',{action:'artifact',project_id:data.project.id,task:task.task_id,path:file.path});proof.append(node('pre',body.content))}
     catch(error){statusEl.textContent=error.message}
    },'dw-ghost'))
    row.append(proof)
   }
   activity.append(row)
  }
  if(!data.tasks.length){
   const ec=node('p','尚無任務紀錄。');ec.className='dw-empty';thread.append(ec)
   const ea=node('p','目前無執行中或歷史任務。');ea.className='dw-empty dw-empty-pad';activity.append(ea)
  }

  measure.append(thread)
  scrollArea.append(measure)
  convPane.replaceChildren(scrollArea)
  if(dock)convPane.append(dock)

  const ranked=data.rankings||[]
  if(ranked.length){
   const rSec=node('div');rSec.className='dw-act-sec'
   const ranking=node('details');ranking.append(node('summary','配對評估與排名'))
   for(const r of ranked)ranking.append(node('p',`${r.plan} · ${r.agent} · MSE ${r.mean_mse.toPrecision(5)} · ${r.paired_count} 組`))
   rSec.append(ranking);activity.append(rSec)
  }
  const eSec=node('div');eSec.className='dw-act-sec'
  const details=node('details');details.append(node('summary','活動歷史'))
  for(const event of data.events)details.append(node('p',`${event.seq} · ${event.kind} · ${event.body.state||event.body.agent||''}`))
  eSec.append(details);activity.append(eSec)
 }

 if(new URLSearchParams(location.search).get('runtime19')==='1'||readHashView()!=='conversation'){
  navigate(readHashView(),{pushHistory:false})
 }
}

initRuntimeWorkspace19()
