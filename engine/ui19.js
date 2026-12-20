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
 .dw-topbar-right{display:flex;align-items:center;gap:.45rem;min-width:0;flex:0 0 auto}
 .dw-brand{display:inline-flex;align-items:center;gap:.42rem;font-weight:700;font-size:.86rem;letter-spacing:-.01em;color:var(--ink);white-space:nowrap}
 .dw-logo{width:1.18rem;height:1.18rem;border-radius:4px;background:var(--accent);color:#fff;display:inline-grid;place-items:center;font-size:.72rem;font-weight:700;line-height:1}
 .dw-sep{color:var(--line);font-size:.8rem;user-select:none}
 .dw-top-proj{font-size:.84rem;font-weight:600;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:14rem;min-width:0}
 .dw-scope{font-family:var(--font-mono);font-size:.72rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .dw-cmdk-btn{
  display:inline-flex;align-items:center;justify-content:space-between;gap:.85rem;
  height:1.75rem;min-width:13rem;padding:0 .55rem;margin:0;
  background:var(--paper);border:1px solid var(--line);border-radius:5px;
  color:var(--muted);font-size:.76rem;cursor:pointer;font-family:var(--font-sans)
 }
 .dw-cmdk-btn:hover{border-color:var(--muted);color:var(--ink)}
 .dw-kbd{font-family:var(--font-mono);font-size:.66rem;border:1px solid var(--line);border-radius:3px;padding:0 .28rem;color:var(--muted);line-height:1.35}
 .dw-ghost{
  margin:0;padding:.24rem .58rem;border:1px solid var(--line);border-radius:5px;
  background:transparent;color:var(--ink);font-size:.76rem;font-weight:500;cursor:pointer;white-space:nowrap
 }
 .dw-ghost:hover{background:var(--paper)}
 .dw-mobile-menu-btn{display:none}
 .dw-status{font-family:var(--font-mono);font-size:.72rem;color:var(--muted);max-width:14rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

 .dw-shell{
  display:grid;grid-template-columns:13.5rem minmax(0,1fr) 17.75rem;
  align-items:stretch;min-height:calc(100vh - 2.625rem)
 }
 .dw-shell.dw-activity-collapsed{grid-template-columns:13.5rem minmax(0,1fr)}
 .dw-shell.dw-activity-collapsed .dw-activity{display:none}

 .dw-rail{
  background:var(--subtle);border-right:1px solid var(--line);
  padding:.6rem .5rem;display:flex;flex-direction:column;gap:2px;min-width:0;
  position:sticky;top:2.625rem;max-height:calc(100vh - 2.625rem);overflow-y:auto
 }
 .dw-rail-group{
  font-size:.66rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;
  color:var(--muted);padding:.65rem .45rem .25rem;text-align:left!important
 }
 .dw-nav-btn{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:.4rem;
  text-align:left!important;padding:.36rem .5rem;border-radius:5px;border:0!important;box-shadow:none!important;
  background:transparent;color:var(--ink);font-size:.82rem;font-weight:450;cursor:pointer;margin:0
 }
 .dw-nav-btn:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
 .dw-nav-btn[aria-current="page"]{background:var(--tint)!important;color:var(--accent)!important;font-weight:600}
 .dw-divider{border:0;border-top:1px solid var(--line);margin:.5rem .25rem}
 .dw-proj-list{display:flex;flex-direction:column;gap:2px}
 .dw-proj-btn{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:.35rem;
  text-align:left!important;padding:.35rem .5rem;border-radius:5px;border:0!important;box-shadow:none!important;
  background:transparent;color:var(--ink);font-size:.8rem;cursor:pointer;margin:0;overflow:hidden
 }
 .dw-proj-btn:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
 .dw-proj-btn[aria-pressed="true"]{background:var(--tint)!important;color:var(--accent)!important;font-weight:600}
 .dw-proj-name{display:flex;align-items:center;gap:.38rem;flex:1 1 auto;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
 .dw-proj-text{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .dw-mode-tag{font-family:var(--font-mono);font-size:.64rem;color:var(--muted);border:1px solid var(--line);border-radius:3px;padding:0 .28rem;flex:0 0 auto}
 .dw-dot{width:6px;height:6px;border-radius:50%;display:inline-block;flex:0 0 6px;background:var(--muted)}
 .dw-dot.ok{background:var(--ok)}
 .dw-dot.ro{background:var(--warn)}
 .dw-dot.err{background:var(--danger)}
 .dw-rail details{margin-top:.4rem;border-top:1px solid var(--line);padding:.45rem .25rem 0}
 .dw-rail summary{font-size:.78rem;font-weight:500;color:var(--muted);cursor:pointer;padding:.2rem .25rem}
 .dw-rail summary:hover{color:var(--ink)}
 .dw-rail details form{display:grid;gap:.38rem;margin-top:.4rem}

 .dw-outlet{min-width:0;display:flex;flex-direction:column;background:var(--page)}
 .dw-conversation{
  display:grid;grid-template-rows:minmax(0,1fr) auto;
  min-width:0;min-height:calc(100vh - 2.625rem)
 }
 .dw-conv-scroll{padding:1.5rem 1.75rem 1.25rem;overflow-y:auto}
 .dw-measure{max-width:720px;margin:0 auto;display:flex;flex-direction:column;gap:1.15rem}
 .dw-view-title{
  display:flex;align-items:baseline;justify-content:space-between;gap:.75rem;flex-wrap:wrap;
  padding-bottom:.65rem;border-bottom:1px solid var(--line)
 }
 .dw-view-title h1{margin:0;font-family:var(--font-serif);font-size:1.25rem;font-weight:700;letter-spacing:-.01em;color:var(--ink)}
 .dw-view-title span{font-family:var(--font-mono);font-size:.74rem;color:var(--muted)}
 .dw-goal{margin:-.55rem 0 0;color:var(--muted);font-size:.86rem;line-height:1.55}

 .dw-thread{display:flex;flex-direction:column;gap:1.05rem}
 .dw-msg-user{
  align-self:flex-end;max-width:86%;padding:.62rem .88rem;
  background:var(--subtle);border:1px solid var(--line);
  border-radius:10px 10px 3px 10px;font-size:.88rem;line-height:1.58;
  white-space:pre-wrap;overflow-wrap:anywhere
 }
 .dw-msg-agent{
  border-left:2px solid var(--accent);padding-left:.85rem;
  display:flex;flex-direction:column;gap:.32rem;overflow-wrap:anywhere
 }
 .dw-msg-head{
  display:flex;align-items:center;gap:.4rem;flex-wrap:wrap;
  font-family:var(--font-mono);font-size:.72rem;color:var(--muted)
 }
 .dw-msg-agent h2{margin:0;font-family:var(--font-serif);font-size:.98rem;font-weight:700;color:var(--ink)}
 .dw-msg-agent p{margin:0;font-size:.89rem;line-height:1.68;color:var(--ink)}
 .dw-msg-agent small{font-family:var(--font-mono);font-size:.72rem;color:var(--muted)}

 .dw-dock{
  position:sticky;bottom:0;z-index:10;
  border-top:1px solid var(--line);background:var(--paper);
  padding:.75rem 1.75rem .85rem
 }
 .dw-dock-in{max-width:720px;margin:0 auto;display:grid;gap:.48rem}
 .dw-dock textarea{
  width:100%;box-sizing:border-box;min-height:3.25rem;max-height:11rem;resize:vertical;
  border:1px solid var(--line);border-radius:8px;background:var(--page);color:var(--ink);
  font-family:var(--font-sans);font-size:.88rem;line-height:1.5;padding:.55rem .72rem;margin:0
 }
 .dw-dock textarea:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 2px var(--tint)}
 .dw-dock-bar{display:flex;align-items:center;justify-content:space-between;gap:.5rem;flex-wrap:wrap}
 .dw-controls{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center}
 .dw-controls select{
  margin:0;padding:.28rem .48rem;border:1px solid var(--line);border-radius:5px;
  background:var(--page);color:var(--ink);font-family:var(--font-mono);font-size:.73rem;
  width:auto;min-width:0;max-width:16rem
 }
 .dw-controls select[aria-label="模型選擇"]{max-width:17rem}
 .dw-controls label{display:inline-flex;align-items:center;gap:.32rem;font-size:.8rem;color:var(--ink);cursor:pointer;white-space:nowrap}
 .dw-controls input[type=checkbox]{width:auto!important;min-width:0!important;flex:0 0 auto;margin:0}
 .dw-send{
  margin:0;padding:.36rem 1rem!important;border:0!important;border-radius:6px!important;box-shadow:none!important;
  background:var(--accent)!important;color:#ffffff!important;font-size:.8rem;font-weight:600;cursor:pointer
 }
 .dw-send:hover{background:var(--accent-deep)!important}
 .dw-send:disabled{opacity:.55;cursor:not-allowed}
 .dw-dock details{border-top:1px solid var(--line);padding-top:.4rem}
 .dw-dock details summary{font-size:.74rem;color:var(--muted);cursor:pointer}
 .dw-dock details summary:hover{color:var(--ink)}
 .dw-dock details form{display:grid;gap:.45rem;margin-top:.45rem}

 .dw-notice{
  border:1px solid var(--line);border-left:3px solid var(--warn);
  background:var(--subtle);border-radius:4px;padding:.85rem 1rem
 }
 .dw-notice strong{display:block;font-size:.88rem;margin-bottom:.2rem;color:var(--ink)}
 .dw-notice p{margin:.15rem 0 .65rem;font-size:.84rem;color:var(--muted)}
 .dw-meta{display:flex;flex-wrap:wrap;gap:.45rem}

 /* Full-width engineering / research / legacy outlet */
 .dw-legacy-outlet{min-width:0;width:100%;padding:1rem 1.25rem 2rem;box-sizing:border-box;overflow-x:auto}
 .dw-legacy-outlet .workspace{margin:0;padding:0;max-width:100%!important;width:100%}
 .dw-legacy-outlet .card,.dw-legacy-outlet .panel{box-shadow:none!important;border-radius:6px!important;border-color:var(--line)!important}
 .dw-legacy-outlet h1,.dw-legacy-outlet h2{font-family:var(--font-serif)}
 .dw-legacy-outlet table,.dw-legacy-outlet pre,.dw-legacy-outlet code{font-family:var(--font-mono);font-variant-numeric:tabular-nums}

 /* Semantic UI Consolidation: suppress redundant legacy chrome inside unified .dw-shell */
 main[data-runtime19] .zen-back-btn15{display:none!important}
 main[data-runtime19] .orch16-modes{display:none!important}
 main[data-runtime19][data-dw-view="orchestrator16"] #heading,
 main[data-runtime19][data-dw-view="orchestrator16"] #printTitle,
 main[data-runtime19][data-dw-view="orchestrator16"] #managementStatus,
 main[data-runtime19][data-dw-view="orchestrator16"] .workspace > .chips,
 main[data-runtime19][data-dw-view="studio"] #heading,
 main[data-runtime19][data-dw-view="studio"] #printTitle,
 main[data-runtime19][data-dw-view="studio"] .workspace > .chips,
 main[data-runtime19][data-dw-view="usage"] #heading,
 main[data-runtime19][data-dw-view="usage"] #printTitle,
 main[data-runtime19][data-dw-view="usage"] .workspace > .chips,
 main[data-runtime19][data-dw-view="agent8"] #heading,
 main[data-runtime19][data-dw-view="agent8"] #printTitle,
 main[data-runtime19][data-dw-view="agent8"] .workspace > .chips,
 main[data-runtime19][data-dw-view="library"] #heading,
 main[data-runtime19][data-dw-view="library"] #printTitle,
 main[data-runtime19][data-dw-view="library"] .workspace > .chips,
 main[data-runtime19][data-dw-view="experiment"] #heading,
 main[data-runtime19][data-dw-view="experiment"] #printTitle,
 main[data-runtime19][data-dw-view="experiment"] .workspace > .chips{display:none!important}
 main[data-runtime19] #studio > section,
 main[data-runtime19] #usage .card,
 main[data-runtime19] #usage section{border-radius:4px!important;box-shadow:none!important}

 /* Right collapsible tabular Activity inspector */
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
 .dw-act-sec details summary{font-size:.76rem;font-weight:600;color:var(--ink);cursor:pointer}
 .dw-act-sec form{display:grid;gap:.4rem;margin-top:.4rem}
 .dw-act-sec textarea,.dw-act-sec input,.dw-act-sec select{width:100%;box-sizing:border-box;font-size:.76rem;margin:0}
 .dw-act-sec pre{white-space:pre-wrap;overflow-wrap:anywhere;font-family:var(--font-mono);font-size:.72rem;background:var(--page);border:1px solid var(--line);border-radius:4px;padding:.45rem;margin:.35rem 0}
 .dw-task-row{padding:.55rem .75rem;border-bottom:1px solid var(--line);display:grid;gap:.24rem;font-size:.76rem}
 .dw-task-row strong{display:flex;align-items:center;gap:.35rem;font-family:var(--font-mono);font-size:.73rem;font-weight:600;color:var(--ink)}
 .dw-task-row small{font-family:var(--font-mono);font-size:.69rem;color:var(--muted);overflow-wrap:anywhere}
 .dw-task-row p{margin:0;font-size:.75rem;color:var(--muted);overflow-wrap:anywhere}
 .dw-task-actions{display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.2rem}
 .dw-task-actions button{margin:0;padding:.18rem .48rem;font-size:.72rem;border-radius:4px;border:1px solid var(--line);background:var(--paper);color:var(--ink);cursor:pointer}
 .dw-task-actions button:hover{border-color:var(--accent);color:var(--accent)}
 .dw-empty{color:var(--muted);font-size:.78rem;margin:0}
 .dw-empty-pad{padding:.65rem .75rem}
 .dw-rail input,.dw-rail textarea,.dw-rail select{width:100%;box-sizing:border-box;font-size:.78rem;margin:0;padding:.32rem .45rem;border:1px solid var(--line);border-radius:5px;background:var(--paper);color:var(--ink)}

 /* Command Palette */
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
  .dw-top-proj{max-width:8.5rem}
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
  .dw-legacy-outlet{padding:.75rem .75rem 1.5rem}
  .dw-controls select[aria-label="模型選擇"]{max-width:100%}
 }
 `
 document.head.append(style)

 const node=(tag,text)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;return el}
 const button=(name,handler,cls)=>{const el=node('button',name);el.type='button';if(cls)el.className=cls;el.onclick=handler;return el}

 // Persistent shell structure created ONCE (never torn down on navigation!)
 const wrap=node('div');wrap.className='dw-shell-wrap'
 const topbar=node('header');topbar.className='dw-topbar'
 const topLeft=node('div');topLeft.className='dw-topbar-left'
 const topRight=node('div');topRight.className='dw-topbar-right'
 const statusEl=node('span');statusEl.setAttribute('role','status');statusEl.className='dw-status'
 const shell=node('div');shell.className='dw-shell'
 const rail=node('nav');rail.className='dw-rail';rail.setAttribute('aria-label','主導覽')
 const outlet=node('div');outlet.className='dw-outlet'
 const convPane=node('section');convPane.className='dw-conversation'
 const legacyOutlet=node('div');legacyOutlet.className='dw-legacy-outlet';legacyOutlet.hidden=true
 // Mount the real existing .workspace node directly inside .dw-legacy-outlet (zero iframes, zero cloning!)
 if(legacyWorkspace)legacyOutlet.append(legacyWorkspace)
 outlet.append(convPane,legacyOutlet)
 const activity=node('section');activity.className='dw-activity';activity.setAttribute('aria-label','執行活動')
 shell.append(rail,outlet,activity)
 topbar.append(topLeft,topRight)
 wrap.append(topbar,shell)
 section.append(wrap)

 // Command palette (<dialog>, zero external deps)
 const cmdDialog=node('dialog');cmdDialog.className='dw-cmdk';cmdDialog.setAttribute('aria-label','指令面板')
 const cmdWrap=node('div');cmdWrap.className='dw-cmdk-in'
 const cmdInput=node('input');cmdInput.type='search';cmdInput.placeholder='跳至視圖、專案或指令…';cmdInput.setAttribute('aria-label','搜尋指令')
 const cmdList=node('div');cmdList.className='dw-cmdk-list'
 cmdWrap.append(cmdInput,cmdList);cmdDialog.append(cmdWrap);section.append(cmdDialog)

 let selected=null
 let draft=''
 let requestId=null
 let version=0
 let pollTimer=null
 let pollErrors=0
 let activityCollapsed=false
 let navOpen=false
 let lastData=null
 let activeView='conversation'
 let cmdItems=[]
 let cmdIndex=0
 const VALID_VIEWS=['conversation','talk','agent8','studio','evidence','library','experiment','orchestrator16','usage']
 const readHashView=()=>{
  const m=/^#view=([a-z0-9]+)$/.exec(location.hash)
  return m&&VALID_VIEWS.includes(m[1])?m[1]:'conversation'
 }
 const navItems=[
  {group:'工作區'},
  {id:'conversation',label:'對話'},
  {id:'talk',label:'討論與檔案'},
  {id:'agent8',label:'Terminal 與 Git'},
  {group:'研究與知識'},
  {id:'studio',label:'研究任務'},
  {id:'evidence',label:'審查與證據'},
  {id:'library',label:'記憶與資料'},
  {id:'experiment',label:'配對實驗'},
  {group:'系統與資源'},
  {id:'orchestrator16',label:'主機與資源'},
  {id:'usage',label:'額度與用量'},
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

 const toggleActivity=()=>{
  activityCollapsed=!activityCollapsed
  shell.classList.toggle('dw-activity-collapsed',activityCollapsed)
  const b=topbar.querySelector('[data-dw-act-toggle]')
  if(b)b.textContent=activityCollapsed?'展開活動':'活動'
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
   {label:'重新整理工作區狀態',meta:'動作',run:()=>refresh()},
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

 const navigate=(viewId,{pushHistory=true}={})=>{
  const target=VALID_VIEWS.includes(viewId)?viewId:'conversation'
  activeView=target
  navOpen=false
  shell.classList.remove('dw-nav-open')
  main.dataset.runtime19='true'
  main.dataset.dwView=target
  section.hidden=false
  if(pushHistory&&location.hash!==`#view=${target}`){
   history.pushState({dwView:target},'',`#view=${target}`)
  }
  if(target==='conversation'){
   convPane.hidden=false
   legacyOutlet.hidden=true
   refresh()
  }else{
   stopPoll()
   convPane.hidden=true
   legacyOutlet.hidden=false
   if(!lastData)refresh()
   if(typeof window.goTab==='function'){
    window.goTab(target)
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

  // Topbar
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
  const refBtn=button('重整',refresh,'dw-ghost')
  refBtn.setAttribute('aria-label','重新整理')
  const collapseBtn=button(activityCollapsed?'展開活動':'活動',toggleActivity,'dw-ghost')
  collapseBtn.dataset.dwActToggle='1'
  collapseBtn.setAttribute('aria-label','切換活動面板')
  topRight.replaceChildren(cmdBtn,statusEl,themeBtn,refBtn,collapseBtn)

  // Left persistent rail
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
   const item=button('',()=>{selected=project.id;draft='';requestId=null;navigate('conversation')},'dw-proj-btn')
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

  // Center Conversation Pane (720px reading measure + docked composer)
  const scrollArea=node('div');scrollArea.className='dw-conv-scroll'
  const measure=node('div');measure.className='dw-measure'
  const titleBar=node('div');titleBar.className='dw-view-title'
  titleBar.append(node('h1',data.project?data.project.name:'對話與任務'),node('span',scopeText||'未選擇專案'))
  measure.append(titleBar)
  if(data.project?.goal){
   const g=node('p',data.project.goal);g.className='dw-goal';measure.append(g)
  }
  const thread=node('div');thread.className='dw-thread'
  const openCreate=()=>{navOpen=true;shell.classList.add('dw-nav-open');add.open=true;projectId.focus()}

  let dock=null
  if(!data.project){
   const notice=node('div');notice.className='dw-notice'
   notice.append(node('strong','尚未選擇專案'),node('p','建立一個 Duo 管理的專案即可開始交付任務。'),button('建立可寫專案',openCreate,'dw-ghost'))
   measure.append(notice)
  }else if(data.project.skills.includes('structured-analysis')){
   dock=node('div');dock.className='dw-dock'
   const dockIn=node('div');dockIn.className='dw-dock-in'
   const form=node('form')
   const input=node('textarea',draft)
   input.placeholder='描述你希望 Agent 完成的工作…';input.setAttribute('aria-label','Agent 指令')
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
   const send=node('button','送出任務');send.type='submit';send.className='dw-send'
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
   const saveBtn=node('button','儲存專案預設');saveBtn.type='submit';saveBtn.className='dw-ghost'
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
    ?`此專案由 ${owner} 擁有（read_only），為避免干擾外部工作，DuoAI 不會自動派發任務或修改此專案。`
    :`此專案未授權 structured-analysis 技能（mode: ${data.project.mode}，owner: ${owner}）。`))
   const actions=node('div');actions.className='dw-meta'
   actions.append(button('建立可寫專案',openCreate,'dw-ghost'))
   const writable=data.projects.find(item=>item.skills.includes('structured-analysis'))
   if(writable)actions.append(button(`切換至 ${writable.name}`,()=>{selected=writable.id;draft='';requestId=null;refresh()},'dw-ghost'))
   notice.append(actions);measure.append(notice)
  }

  // Right Collapsible Tabular Activity Inspector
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
    kvRow('Session',latest.session_id||'—'),
   )
  }else{
   activity.append(kvRow('Status','IDLE'),kvRow('Backend','—'),kvRow('Requested','—'),kvRow('Verified','—'))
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

  activity.append(node('div','Authority'));activity.lastChild.className='dw-kv-h'
  for(const p of data.projects.slice(0,5)){
   activity.append(kvRow(p.name,`${p.mode==='read_only'?'read_only':'managed'} / ${p.owner||'duo'}`))
  }

  if(data.project?.tools?.length){
   const toolsSec=node('div');toolsSec.className='dw-act-sec'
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
   const run=node('button','提交工具');run.type='submit';run.className='dw-ghost'
   toolForm.append(choice,schema,args,run)
   toolForm.onsubmit=async(event)=>{
    event.preventDefault();run.disabled=true
    try{
     await local('runtime19',{action:'submit-tool',project_id:data.project.id,tool_id:choice.value,
      arguments:JSON.parse(args.value),request_id:toolRequestId||(toolRequestId=crypto.randomUUID())})
     await refresh()
    }catch(error){statusEl.textContent=error.message;run.disabled=false}
   }
   tools.append(toolForm);toolsSec.append(tools);activity.append(toolsSec)
  }

  activity.append(node('div','Tasks & History'));activity.lastChild.className='dw-kv-h'
  for(const task of data.tasks){
   // Center conversation thread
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

   // Right inspector task row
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
   if(task.session_id)row.append(node('small',task.session_id))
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
    const files=[...(task.result.artifacts||[]),...(task.result.tool_receipt.result.evidence||[])]
    for(const file of files)proof.append(button(file.path,async()=>{
     try{const body=await local('runtime19',{action:'artifact',project_id:data.project.id,task:task.task_id,path:file.path});proof.append(node('pre',body.content))}
     catch(error){statusEl.textContent=error.message}
    },'dw-ghost'))
    row.append(proof)
   }
   activity.append(row)
  }
  if(!data.tasks.length){
   const ec=node('p','尚無任務或對話紀錄。');ec.className='dw-empty';thread.append(ec)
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

 // Always boot directly into the unified persistent shell (honoring #view= hash if present)
 if(new URLSearchParams(location.search).get('runtime19')==='1'||readHashView()!=='conversation'){
  navigate(readHashView(),{pushHistory:false})
 }
}

initRuntimeWorkspace19()
