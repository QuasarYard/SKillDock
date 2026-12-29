'use strict'
const $ = selector => document.querySelector(selector)
const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const repos = {cursor:'cursor/plugins',matt:'mattpocock/skills'}
const statusMap = {local:['仅本机','folder'],candidate:['待核实','shield'],watchOnly:['仅跟踪','clock'],current:['已同步','good'], modified:['本地改动','shield'], error:['检查失败','warn'], unknown:['未检查','clock'], update:['可更新','download'], missing:['未安装','download'],uninstalled:['未安装','download'],bundled:['已安装','good']}
const views = {local:'本机已装',all:'全局技能库', custom:'链接安装',pending:'待更新', manual:'手动调用', auto:'允许自动调用', deps:'关联依赖', attention:'需要处理', ...repos}
const pad = n=>String(n).padStart(2,'0')
const fmt = (value,full=false) => {
  if(!value) return '未检查'
  const t=new Date(value)
  return (full? t.getFullYear()+'/'+pad(t.getMonth()+1)+'/'+pad(t.getDate())+' ' : '')+pad(t.getHours())+':'+pad(t.getMinutes())+(full?'':':'+pad(t.getSeconds()))
}
const sourceLogo = repo => `<i class="source ${repo}">${icon(repo,16)}</i>`
const badge = (item,large=false) => `<i class="skill-icon c${item.group} ${large?'large':''}">${icon(item.icon,large?24:19)}</i>`
const manual = item => item.manual==null?'<span class="mode">待安装</span>':item.disabled?`<span class="mode">${icon('shield',15)}已停用</span>`:`<span class="mode ${item.manual?'':'automatic'}">${icon(item.manual?'keyboard':'bolt',15)}${item.manual?'手动':'可自动'}</span>`
const label = item => item.shared&&item.status==='local'?'<span class="status bundled">随库文件</span>':`<span class="status ${item.status}">${icon(statusMap[item.status][1],15)}${statusMap[item.status][0]}</span>`
let api, data, active='all', group='', selected='in-your-own-words', tab='usage', query='', rows=[], busy='', toastTimer, pendingRequest, lastData=''
const main = item => item.group!==4
const todo = item => item.status==='update'
const problem = item => ['modified','error','unknown'].includes(item.status)
const getItem = key => data.items.find(i=>i.key===key)
const list = view => data.items.filter(i=>repos[view]?main(i)&&repos[i.repo]?.toLowerCase()===repos[view].toLowerCase():({
  all:i.shared,local:i.exists,custom:i.custom&&i.exists, manual:main(i)&&!i.disabled&&i.manual, auto:main(i)&&!i.disabled&&i.manual===false, deps:!main(i), pending:todo(i),
  attention:problem(i)
})[view])
function toast(text,fail=false){
  if(fail&&$('#modal').open){
    let message=$('#modal .formError')
    if(!message){message=document.createElement('p');message.className='notice formError';$('#modal .middle').append(message)}
    message.textContent=text;message.scrollIntoView({block:'nearest'});return
  }
  const el=$('#toast')
  el.innerHTML=icon(fail?'warn':'good',18)+esc(text)
  el.classList.toggle('fail',fail)
  el.hidden=false
  clearTimeout(toastTimer)
  toastTimer=setTimeout(()=>el.hidden=true,fail?6200:2400)
}
function rpc(op,args={}){
  return new Promise((resolve,reject)=>api.request(JSON.stringify({op,...args}),raw=>{
    const r=JSON.parse(raw)
    if(r.error) reject(new Error(r.error))
    else resolve(r)
  }))
}
async function load(force=true){
  const result=await rpc('state'), raw=JSON.stringify(result)
  if(!force && lastData===raw) return
  lastData=raw
  data=result
  for(const key of Object.keys(repos))if(!['matt','cursor'].includes(key)){delete repos[key];delete views[key]}
  for(const item of data.items.filter(i=>i.custom||i.tracked||(i.libraryOnly&&i.slug)))views[item.repo]=repos[item.repo]=item.slug
  busy=data.busy
  render()
}
function nav(view,ic){
  const n=list(view).length
  return `<button data-act="view" data-key="${view}" class="nav ${active===view&&!query?'active':''}">
      ${repos[view]?sourceLogo(view):icon(ic,17)}<span title="${esc(views[view])}">${esc(views[view])}</span>
      <small class="${n&&view==='pending'?'counter':''}">${n}</small></button>`
}
function renderSidebar(){
  const issues=list('attention').length
  const slugs=new Set()
  const repoLinks=Object.keys(repos).filter(key=>{
    const slug=repos[key].toLowerCase()
    if(slugs.has(slug))return false
    slugs.add(slug)
    return true
  }).map(key=>nav(key)).join('')
  const scroll=$('.navscroll')?.scrollTop||0
  $('#sidebar').innerHTML=`
    <div class="navscroll">
      <h4>技能库</h4>${nav('all','grid')}${nav('local','folder')}${list('custom').length?nav('custom','box'):''}${nav('pending','download')}${issues?nav('attention','warn'):''}
      <h4>调用方式</h4>${nav('manual','keyboard')}${nav('auto','bolt')}
      <h4>上游仓库</h4>${repoLinks}
      <h4>管理</h4>${nav('deps','blocks')}
      <button class="nav" data-act="transfer">${icon('send',17)}换机迁移</button>
      <button class="nav" data-act="history">${icon('history',17)}更新记录</button>
    </div>
    <button class="watch" data-act="settings">
      <span class="lamp ${data.running&&data.watch?'on':''}"></span><span>后台检查<small>${data.watch?(data.running?'每 6 小时':'等待启动'):'已关闭'}</small></span>${icon('settings',17)}
    </button>`
  $('.navscroll').scrollTop=scroll
}
const localFilter={all:'全部',local:'未入库',shared:'已入库',tracked:'已跟踪',candidate:'待核实'}
let localGroup='all'
const inLocalGroup=(i,key)=>key==='all'||(key==='local'?!i.shared:key==='shared'?i.shared:key==='tracked'?(i.tracked||i.custom||i.builtin):i.status===key)
function renderHead(){
  const cats=[...new Set(list(active).map(i=>i.category))]
  const names=query?'搜索结果':views[active]
  const menu=!query && cats.length>1 && !['pending','local'].includes(active)
  const updates=rows.filter(todo)
  const local=active==='local'&&!query
  const disk=list('local')
  $('#localTools').hidden=!local||!disk.length
  if(local)$('#localTools').innerHTML=Object.entries(localFilter).map(([key,label])=>
    `<button data-act="localGroup" data-key="${key}" class="${key===localGroup?'chosen':''}">${label} <b>${disk.filter(i=>inLocalGroup(i,key)).length}</b></button>`).join('')
  const missingBriefs=active==='custom'&&rows.some(i=>i.custom&&!i.localized&&i.installed.ref)
  $('#list-head').innerHTML=`<h1>${esc(names)}</h1><span class="count">${rows.length}</span><div class="spacer"></div>
    ${local&&data.codex&&disk.some(i=>i.local&&!i.localized)?`<button class="outline small" data-act="localMissing" ${busy?'disabled':''}>${icon('spark',15)}补全简述</button>`:''}
    ${local?`<button class="outline small" data-act="scan" ${busy?'disabled':''}>${icon('refresh',15)}扫描本机</button>`:''}
    ${missingBriefs&&data.codex?`<button class="outline small" data-act="briefAll" ${busy?'disabled':''}>${icon('spark',15)}补全中文简述</button>`:''}
    ${updates.length&&!local?`<button class="primary small" data-act="batch" ${busy?'disabled':''}>${icon('download',15)}${active==='pending'?'全部更新':'更新所列'} (${updates.length})</button>`:''}
    ${menu?`<label class="chooser"><select aria-label="按类别筛选" id="group">
    <option value="">全部分类</option>${cats.map(c=>`<option ${c===group?'selected':''}>${c}</option>`).join('')}</select>${icon('down',14)}</label>`:''}`
  $('#columns').innerHTML=`<span>${pickBox()}技能 / 能力</span><span>调用方式</span><span>状态</span>`
}
function renderInstall(){
  const banner=$('#onboarding')
  const library=list('all')
  const missing=library.filter(installable)
  banner.hidden=active!=='all'||(!missing.length&&!data.libraryError)
  $('#pull').hidden=missing.length===library.length
  $('#pull').disabled=!!busy
  $('#pull').innerHTML=busy==='pull'?icon('refresh',16,'spin')+'拉取中…':icon('download',16)+'拉取更新'
  if(data.libraryError){banner.innerHTML=`<p>${esc(data.libraryError)}</p>`;return}
  if(!missing.length)return
  const n=missing.filter(main).length, first=missing.length===library.length
  const label=first?'一键安装到 Codex':'一键补齐缺失项'
  banner.innerHTML=`<i class="setup-brand">${icon('box',23)}</i>
    <div><strong>${first?'在这台电脑安装技能':'还有 '+missing.length+' 项未安装'}</strong>
    <p title="${esc(data.path)}">${n} 个技能和 ${missing.length-n} 个依赖 · ${missing.some(i=>i.libraryUrl)?'链接需联网':'可离线安装'} · 保留已有文件</p>
    <code title="${esc(data.path)}">${esc(data.path)}</code></div>
    <button class="primary" data-act="install" ${busy?'disabled':''}>${busy==='install'?icon('refresh',16,'spin')+'正在安装…':icon('download',16)+label}</button>`
}
function rowHtml(i){
  return `<div tabindex="0" role="button" data-key="${esc(i.key)}" data-act="select" class="row ${i.key===selected?'selected':''}" title="${esc(i.summary)}">
    <span class="skill-data">${pickBox(i)}${badge(i)}<span class="key"><strong>${esc(i.displayName||i.key)}</strong><small>${esc(i.title)}</small></span></span>
    ${manual(i)}${label(i)}</div>`
}
function empty(){
  if(active==='local'&&!query&&localGroup!=='all')return `<div class="empty"><h3>暂无${localFilter[localGroup]}的技能</h3><button data-act="localGroup" data-key="all" class="outline">查看全部</button></div>`
  if(active==='local'&&!query)return `<div class="empty"><i>${icon('folder',32)}</i><h3>未发现其他本机技能</h3><p>扫描 Codex 用户目录和 .agents/skills，跳过系统、插件和已安装的重复项。</p><button class="primary" data-act="scan">扫描本机</button></div>`
  if(active==='custom'&&!query)return `<div class="empty"><i>${icon('box',32)}</i><h3>添加第一个 GitHub 技能</h3><p>粘贴仓库、技能目录或 SKILL.md 链接。安装后会自动纳入更新检查和换机包。</p><button class="primary" data-act="new">＋ 添加技能</button></div>`
  const update=active==='pending'&&!query, n=list('attention').length
  const ready=data.items.filter(i=>i.exists&&(!i.local||i.tracked)).every(i=>i.status==='current')
  const title=update?(ready?'已跟踪的技能均为最新':'暂无可直接更新的技能'):(query?'未找到匹配的技能':'当前没有匹配项')
  const tip=update?(n?`有 ${n} 项需要处理，请查看检查结果或本地改动。`:ready?`已检查 ${data.items.filter(i=>i.exists&&(!i.local||i.tracked)).length} 个技能和依赖。发现新版本时会列在这里。`:'安装后点击「检查更新」即可与上游比较。'):'换一个关键词，或返回全局技能库。'
  return `<div class="empty"><i>${icon(update?(n?'warn':'good'):'search',32)}</i><h3>${title}</h3><p>${tip}</p>
    <button class="outline" data-act="view" data-key="${update&&n?'attention':'all'}">${update&&n?'查看详情':'返回全局技能库'}</button></div>`
}
function renderFooter(){
  const n=list('pending').length,attention=list('attention').length
  const latest = Object.values(data.repos).map(r=>r.attempt).sort().pop()
  const newCount=list('all').filter(installable).length, offline=data.items.some(i=>i.status==='bundled')
  const progress={review:'正在核对选择…',manage:'正在处理所选技能…',addGlobal:'正在写入全局库…',installGlobal:'正在安装全局技能…',scan:'正在核实本机来源…',localBrief:'正在生成中文简述…',bindLocal:'正在比对上游…',check:'正在检查上游…',pull:'正在拉取更新…',install:'正在安装…',apply:'正在更新…',preview:'正在读取 GitHub…',brief:'正在生成中文简述…',add:'正在安装技能…',export:'正在导出…',import:'正在导入…',location:'正在迁移技能…'}
  const sources=[...new Set(Object.values(data.repos).map(r=>r.transport).filter(Boolean))]
  const channel=sources.includes('https')?(sources.includes('git')?'Git + HTTPS':'HTTPS 备用'):sources.includes('git')?'Git fetch':data.gitOnly?'仅 Git':'Git 优先'
  $('footer').innerHTML=`<button data-act="folder" title="${esc(data.path)}" ${newCount===data.items.length?'disabled':''}>${icon('folder',15)}${data.customHome?'本机目录':'~/.codex/skills'}</button><b></b>
    <button data-act="view" data-key="${attention?'attention':'pending'}" class="${attention?'amber':''}">${icon(attention?'warn':n?'download':'good',14)}
    ${attention?attention+' 项需要处理':n?n+' 项待更新':newCount?newCount+' 项未安装':offline?'已安装离线版':'已跟踪的技能均已同步'}</button>
    <div class="spacer"></div><button data-act="settings" title="查看拉取方式和后台设置">${icon('branch',14)}${channel}${getItem(selected)?.local&&!getItem(selected)?.tracked?'':' · '+esc(getItem(selected)?.branch||'main')}</button><b></b>
    <span title="${fmt(latest,true)}">${icon('clock',14)}${progress[busy]||(latest?'最近检查 '+fmt(latest):'尚未联网检查')}</span>`
  $('#check').disabled=!!busy
  $('#check').innerHTML=icon('refresh',16,busy==='check'?'spin':'')+(busy==='check'?'检查中…':'检查更新')
}
function render(){
  renderInstall()
  renderSidebar()
  $('#clear').hidden=!query
  $('kbd').hidden=!!query
  rows=query? (['all','local'].includes(active)?list(active):data.items).filter(i=>[i.key,i.displayName,i.original,i.title,i.category,i.summary,i.example,repos[i.repo],i.path,i.manual?'手动':'自动'].join(' ').toLowerCase().includes(query.toLowerCase())) : list(active).filter(i=>!group||i.category===group)
  if(!query&&active==='local')rows=rows.filter(i=>inLocalGroup(i,localGroup))
  if(!rows.some(i=>i.key===selected)){
    selected=rows[0]?.key||''
    tab=selected&&todo(rows[0])?'diff':'usage'
    $('#inspector').scrollTop=0
  }
  renderHead()
  const scroll=$('#rows').scrollTop
  $('#rows').innerHTML=rows.length?rows.map(rowHtml).join(''):empty()
  $('#rows').scrollTop=scroll
  renderSelection()
  renderInspector()
  renderFooter()
}
function version(i){
  if(i.libraryOnly)return `<div class="version"><h3>安装来源</h3><p class="mono">${esc(i.libraryUrl||'随工具保存的技能文件')}</p></div>`
  if(i.local&&!i.tracked)return `<div class="version"><h3>更新来源</h3>
    <p>${i.candidate?'找到候选链接，尚未通过文件核对。':'暂无已核实的 GitHub 来源。'}</p>
    ${i.candidate?`<p class="mono">${esc(i.candidate)}</p><p>${esc(i.reason)}</p>`:''}
    <div class="filelinks">
      <button data-act="folder" data-key="${i.key}">${icon('folder',15)}本地目录</button>
      <button data-act="bindLocal">${icon('branch',15)}关联 GitHub</button>
    </div></div>`
  const sha = snap => snap?.sha ? `<code title="${snap.sha}">${snap.sha.slice(0,8)}</code>`:'—'
  return `<div class="version">
    ${i.tracked?`<p>${esc(i.reason)} · 文件已核实，已加入更新检查</p>`:''}
    <div><h3>版本信息</h3><span class="branch">${icon('branch',14)}${esc(i.branch||'main')}</span></div>
    <div class="hashes"><span>${icon('git',16)}本地安装 ${i.exists?sha(i.installed):'—'}</span><span>${icon('cloud',16)}${i.latest.offline?'离线版本':'上游提交'} ${sha(i.latest)}</span></div>
    ${i.status==='current'&&i.latest.sha!==i.installed.sha?'<p>仓库有新提交，此技能的文件没有变化。</p>':''}
    <div class="filelinks">
      <button data-act="folder" data-key="${i.key}" ${!i.exists?'disabled':''}>${icon('folder',15)}本地目录</button>
      <button data-act="source" data-key="${i.key}">${icon('external',14)}查看上游</button>
    </div></div>`
}
function renderInspector(){
  const pane=$('#inspector'), i=getItem(selected)
  if(!i){
    pane.innerHTML=`<div class="reposummary"><h2>上游仓库</h2><p>按技能目录比较文件内容。其他目录的提交不影响更新状态。</p>${Object.entries(repos).map(([key,repo])=>{
      const r=data.repos[key]||{}
      return `<div class="repocard"><strong>${sourceLogo(key)}${repo}</strong>
        <p>${icon('branch',15)} ${esc(data.items.find(i=>i.repo===key)?.branch||'main')} &nbsp; ${r.sha?.slice(0,8)||'—'}</p>
        <p>${r.error?esc(r.error):'上次成功检查 '+fmt(r.checked,true)}</p></div>`
    }).join('')}</div>`
    return
  }
  const pending=todo(i)
  pane.innerHTML=`<div class="detail-heading"><div class="name-line">${badge(i,true)}
     <div><h2>${esc(i.displayName||i.key)}</h2><span class="repo-link">${i.hasFiles?'随库文件':i.local&&!i.tracked?'Codex 用户目录':`<button data-act="source" data-key="${i.key}">${esc(repos[i.repo])}${icon('external',13)}</button>`} <b>·</b> ${i.category}</span></div></div>
     <div class="tags">${label(i)}${manual(i)}<span class="file-count">${i.shared?(i.builtin?'内置':'已入库'):'未入库'}${i.count?' · '+i.count+' 个文件':''}</span>${installable(i)?`<button class="primary small" data-act="installOne" ${busy?'disabled':''}>安装到本机</button>`:pending?`<button class="primary small" data-act="update" ${busy?'disabled':''}>${icon('download',15)}${i.exists?'更新':'安装'}</button>`:''}</div></div>
     ${i.libraryConflict?'<div class="problem">本机同名技能的来源或内容不同，保留本机内容。请核对此项。</div>':''}
     ${i.error?`<div class="problem">检查异常 · ${esc(i.error)}。上游信息可能已过期。</div>`:''}
     ${i.status==='modified'?'<div class="problem">本地文件与安装记录不同，已暂停覆盖。请先备份并合并本地修改。</div>':''}
     <div class="tabs"><button data-act="tab" data-key="usage" class="${tab==='usage'?'chosen':''}">使用说明</button>
    <button data-act="tab" data-key="diff" class="${tab==='diff'?'chosen':''}" ${i.latest.ref?'':'disabled'}>文件差异${pending?' <i></i>':''}</button></div>
     <div id="tabbody">${tab==='usage'?usage(i):'<p>正在读取差异…</p>'}</div>${version(i)}`
  if(tab==='diff') fillDiff(i)
}
function usage(i){
  return `<h3>技能能力</h3><p>${esc(i.summary)}</p>
    ${i.custom||i.local?`<div class="briefMeta"><span>${icon(i.localized?'spark':'box',14)}${i.localized?'Codex 中文简述':i.local?'本机原文':'上游原文'}</span>
    ${i.installed.ref||i.local?`<button data-act="brief" title="调用本机 Codex，可能联网并消耗账号额度" ${busy?'disabled':''}>${i.localized?'重新生成':'生成中文简述'}</button>`:''}</div>
    ${i.localized?`<details class="original"><summary>查看${i.local?'本机':'上游'}原文</summary><p>${esc(i.original)}</p></details>`:''}`:''}
    ${i.canShareBrief?'<button class="outline small" data-act="shareBrief">将中文说明保存到全局库</button>':''}
    <div class="subhead"><h3>调用示例</h3><button data-act="copy" data-key="example">${icon('copy',14)}复制示例</button></div>
    <div class="sample"><button class="command" data-act="copy" data-key="command" title="仅复制调用命令"><code>$${esc(i.displayName||i.key)}</code>${icon('copy',13)}</button><p>${esc(i.example)}</p></div>
    <div class="method">${icon(i.manual?'keyboard':'bolt',16)}<span>${i.manual==null?'安装后读取技能的调用设置。':i.disabled?'此技能已在 Codex 中停用。SkillDock 不会改变停用状态。':i.manual?'仅手动调用，在 Codex 中输入上方命令。':'允许 Codex 按任务自动匹配，也可以手动指定。'}</span></div>
    <h3>使用提示</h3><p>${esc(i.tip)}</p>
    ${i.deps.length?`<div class="links">${i.deps.map(dep=>`<button data-act="dep" data-key="${dep}">${icon('blocks',13)}${dep}${icon('right',12)}</button>`).join('')}</div>`:''}`
}
async function fillDiff(i){
  const body=$('#tabbody')
  try{
    const r=await rpc('diff',{key:i.key})
    if(body!==$('#tabbody')) return
    if(!r.rows.length){
      body.innerHTML=`<div class="no-diff">${icon('good',30)}<h3>文件内容一致</h3><p>本地文件与最近一次成功检查的上游快照一致。</p></div>`
      return
    }
    body.innerHTML=`<h3>${r.rows.length} 个文件有差异</h3><p class="hint">红色为本地内容，绿色为上游版本（含 Codex 适配）。</p>`+r.rows.map((row,n)=>`
      <details ${n===0?'open':''}><summary>${esc(row.name)} <small>${row.status}</small></summary><pre>${row.diff.split('\n').map(line=>`<span class="${line.startsWith('+')?'add':line.startsWith('-')?'remove':line.startsWith('@@')?'chunk':''}">${esc(line)||' '}</span>`).join('')}</pre></details>`).join('')
  }catch(e){body.textContent=e.message}
}
function dialog(title,body,actions=''){
  const d=$('#modal')
  d.innerHTML=`<div class="top"><h2>${title}</h2><button title="关闭" data-act="close">${icon('x',19)}</button></div><div class="middle">${body}</div>${actions?`<div class="actions">${actions}</div>`:''}`
  if(!d.open)d.showModal()
}
function scanResults(r){
  const local=list('local').filter(i=>i.local), pending=local.filter(i=>!i.localized).length
  const candidate=local.filter(i=>i.status==='candidate').length
  const disabled=local.filter(i=>i.disabled).length
  const stat=(n,label)=>`<div><strong>${n}</strong><small>${label}</small></div>`
  dialog('本机扫描结果',`<div class="localStats">${stat(r.found,'本机技能')}${stat(r.tracked,'已跟踪')}${stat(candidate,'待核实')}${stat(r.found-r.tracked-candidate,'仅本机')}</div>
    <p>已跳过系统、插件和 SkillDock 安装的技能。${disabled?'其中 '+disabled+' 项已停用，状态保持不变。':''}</p>
    <p>已核实的来源会定期检查。也可在技能详情中选择「关联 GitHub」，手动核对来源。</p>
    <p class="localNote">${icon('spark',15)} ${pending?'有 '+pending+' 项可生成中文简述。':'现有简述均已就绪。'}</p>
    ${(r.issues||[]).slice(0,8).map(x=>`<p class="notice">${esc(x)}</p>`).join('')}`,
    '<button class="outline" data-act="close">查看技能</button>'+(pending?'<button class="primary" data-act="localMissing">补全中文简述</button>':''))
}
function localBrief(keys,force){
  if(!data.codex)return toast('请先安装并登录 Codex。',true)
  dialog('用 Codex 生成中文简述',`<p>将 ${keys.length} 个本机技能的名称和描述交给本机 Codex 生成中文说明，可能联网并消耗账号额度。不会发送正文、脚本或项目文件。</p>
    <p>简述仅保存在 SkillDock，技能文件保持原样。</p>`,'<button class="outline" data-act="close">取消</button><button class="primary" id="generateLocal">生成简述</button>')
  $('#generateLocal').onclick=()=>task('localBrief','生成中文简述',{keys,force}).catch(fail)
}
function bindDialog(){
  const item=getItem(selected)
  dialog('关联 GitHub 来源',`<p>为 ${esc(item.displayName)} 提供准确的 GitHub 技能目录或 SKILL.md 链接。核对全部文件后才纳入更新，不会覆盖本机文件。</p>
    <label class="field">GitHub 技能链接<input id="bindUrl" type="url" value="${esc(item.candidate)}" placeholder="https://github.com/作者/仓库/tree/main/技能目录"></label>`,
    '<button class="outline" data-act="close">取消</button><button class="primary" data-act="verifyLocal">核实并关联</button>')
  $('#bindUrl').focus()
}
function briefSwitch(){
  const on=!!data.codex&&data.autoBrief
  return `<div class="briefSettings"><div class="switchrow"><strong>${icon('spark',17)}自动生成中文简述</strong>
    <button role="switch" aria-checked="${on}" aria-label="自动生成中文简述" class="switch ${on?'on':''}" data-act="autoBrief" ${busy||!data.codex?'disabled':''}><i></i></button></div>
    <p title="${esc(data.codex)}">${!data.codex?'未检测到 Codex。安装并登录后重启管理器即可使用。':on?'预览或更新时，用本机 Codex 总结公开技能说明。可能联网并消耗账号额度。':'优先使用已有中文简述，缺失时显示原文。你仍然可以手动生成。'}</p></div>`
}
function settings(){
  const transport=Object.entries(repos).map(([key,slug])=>{
    const repo=data.repos[key]||{}
    const source=repo.transport==='git'?'Git fetch':repo.transport==='https'?'HTTPS 备用':'未检查'
    return `<div class="record"><span>${slug}${repo.fallback?`<small>${esc(repo.fallback)}</small>`:''}</span><code>${source}${repo.error?' · 失败':''}</code></div>`
  }).join('')
  dialog('更新设置',`<div class="switchrow"><strong>仅使用 Git</strong><button role="switch" aria-checked="${data.gitOnly}" aria-label="仅使用 Git" class="switch ${data.gitOnly?'on':''}" data-act="gitOnly" ${busy?'disabled':''}><i></i></button></div>
  <p>${data.gitOnly?'Git 拉取失败时保留本地版本，不使用压缩包。':'优先执行 git fetch。仅在 Git 不可用或拉取失败时通过 HTTPS 获取上游版本。'}</p>
  <p class="mono">${esc(data.git||'未检测到 Git')}</p>${transport}<hr>
  <div class="switchrow"><strong>登录后每 6 小时检查</strong><button role="switch" aria-checked="${data.watch}" aria-label="自动检查" class="switch ${data.watch?'on':''}" data-act="watch"><i></i></button></div>
  <p>关闭窗口后仍可检查上游。后台只下载快照。「拉取更新」会立即更新已安装且未修改的技能。也可先「检查更新」，预览后再按需更新。</p>
  <p>运行状态　${data.watch?data.running?'正在监听':'正在启动':'已关闭'}</p>
  ${briefSwitch()}
  <hr><div class="switchrow"><h3>技能存放目录</h3><button class="outline small" data-act="choose" data-key="location">更改目录</button></div><p class="mono">${esc(data.path)}</p>
  <p>更改目录会迁移受管技能。自定义存放位置时，Codex 通过默认目录中的连接读取文件。</p>`,
  `<button class="outline" data-act="folder">${icon('folder')}打开技能目录</button><button class="primary" data-act="close">完成</button>`)
}
function history(){
  const content=data.history.map(h=>`<div class="record"><span><strong>${esc(h.key)}</strong><small>${fmt(h.at,true)}</small></span>
      <code>${h.backup?'更新':'安装'} · ${h.new.slice(0,8)}</code></div>`).join('')
  dialog('更新记录',content||'<p>暂无安装或更新记录。</p>',`<button class="outline" data-act="backups" ${data.history.some(h=>h.backup)?'':'disabled'}>${icon('folder')}打开备份目录</button><button class="primary" data-act="close">完成</button>`)
}
function confirmUpdate(items){
  pendingRequest=Object.fromEntries(items.map(i=>[i.key,i.latest.ref]))
  dialog('确认安装或更新',`<p>将写入以下 ${items.length} 项。替换前会备份旧目录，检测到本地修改时会跳过该项。</p>
    ${items.map(i=>`<div class="record"><span><strong>${i.key}</strong><small>${repos[i.repo]} · ${i.latest.manual?'手动调用':'允许自动调用'}</small></span><code>${i.latest.sha.slice(0,8)}</code></div>`).join('')}`,
    '<button class="outline" data-act="close">取消</button><button class="primary" data-act="confirm">确认更新</button>')
}
function navigate(view,key=''){
  marks.clear()
  localGroup='all'
  query=group=''
  active=view
  selected=key
  $('#search').value=''
  tab='usage'
  render()
  $('#rows').scrollTop=0
  $('#inspector').scrollTop=0
  $('.row.selected')?.scrollIntoView({block:'nearest'})
}
function select(key){
  if(key===selected) return
  selected=key
  tab=todo(getItem(key))?'diff':'usage'
  $('.row.selected')?.classList.remove('selected')
  const el=$( `.row[data-key="${key}"]`)
  el.classList.add('selected')
  el.scrollIntoView({block:'nearest'})
  $('#inspector').scrollTop=0
  renderInspector()
  renderFooter()
}
async function perform(op,expected){
  if(busy)return
  busy=op;render()
  try{await rpc(op,{expected})}
  catch(e){busy='';render();throw e}
}
async function completed(raw){
  const r=JSON.parse(raw)
  await load()
  if(r.error) {
    if($('#modal .waiting'))dialog('操作未完成',`<p>${esc(r.error)}</p>`,r.op==='preview'?'<button class="primary" data-act="new">重新输入链接</button>':'<button class="outline" data-act="close">关闭</button>')
    else toast(r.error,true)
    return
  }
  if(r.op==='review')return reviewDialog(r)
  if(['manage','installGlobal','addGlobal'].includes(r.op))return libraryResult(r)
  if(r.op==='preview')return showPreview(r)
  if(r.op==='scan'||r.op==='bindLocal'){
    $('#modal').close()
    navigate('local',r.op==='bindLocal'?selected:'')
    if(r.op==='scan')return scanResults(r)
    return toast('已核实全部文件，已纳入更新检查。')
  }
  if(r.op==='brief'||r.op==='localBrief'){
    if($('#modal .waiting'))$('#modal').close()
    return toast(r.warning||`已生成 ${r.count} 条中文简述。`,!!r.warning)
  }
  if($('#modal .generating'))$('#modal').close()
  if(['add','export','import','location'].includes(r.op)){
    $('#modal').close()
    if(r.op==='add'){
      if(r.done.length)navigate('custom',r.key)
      if(Object.keys(r.failed).length)return dialog('安装结果',`<p>已安装 ${r.done.length} 项。以下技能未安装。</p>`+Object.entries(r.failed).map(([k,v])=>`<p>${esc(k)} · ${esc(v)}</p>`).join(''),'<button class="outline" data-act="close">关闭</button><button class="primary" data-act="revise">返回链接</button>')
      return toast((r.done.length===1?'已安装 $'+r.key:'已安装 '+r.done.length+' 项技能')+'，已加入更新检查和换机包。')
    }
    if(r.op==='location')return toast('技能目录已更改，迁移了 '+r.moved+' 项。')
    if(r.op==='export')return dialog('已导出 '+r.count+' 项',`<p class="mono">${esc(r.path)}</p><p>在新电脑上运行源码目录里的「启动管理器.cmd」，再通过「换机迁移 → 导入换机包」选择这个文件。</p>`,'<button class="primary" data-act="close">完成</button>')
    const failures=Object.entries(r.failed)
    return dialog('换机包导入结果',`<p>已安装 ${r.done.length} 项，保留已有 ${r.skipped.length} 项，失败 ${failures.length} 项。</p>${failures.map(([k,v])=>`<p>${esc(k)} · ${esc(v)}</p>`).join('')}<p>已恢复来源信息，可使用「检查更新」查看上游变化。</p>`,'<button class="primary" data-act="close">完成</button>')
  }
  if(r.op==='check'){
    const count=list('pending').length, failed=data.items.filter(i=>i.error).length
    if(failed) toast(`有 ${failed} 项检查失败，请查看「需要处理」。`,true)
    else if(list('attention').length) toast(`有 ${list('attention').length} 项需手动处理，已保护本地文件。`)
    else toast(count?`发现 ${count} 项可更新`:data.items.some(i=>i.available)?'检查完成，可一键补齐未安装的技能和依赖。':'检查完成，所有技能和依赖均为最新。')
  }else{
    const failures=Object.entries(r.failed)
    const verb=r.op==='install'?'安装':'更新'
    const kept=r.protected?.length?`，保留 ${r.protected.length} 项本地改动`:''
    if(failures.length) dialog('部分操作未完成',`<p>已${verb} ${r.done.length} 项${kept}。</p>`+failures.map(([k,v])=>`<p>${esc(k)} · ${esc(v)}</p>`).join(''))
    else if(r.done.length) toast(`已${verb} ${r.done.length} 项${kept}。`+(r.warning||''),!!r.warning)
    else toast(`没有需要${verb}的技能${kept}。`)
  }
}
async function click(el){
  const {act,key}=el.dataset
  switch(act){
    case 'shareBrief': return task('review','核对中文说明',{action:'shareBrief',keys:[selected]})
    case 'mark': case 'markAll': case 'resetMarks': return mark(el)
    case 'promote': case 'removeLocal': case 'unshare': return reviewMarked(act)
    case 'install': return installSelection(list('all'))
    case 'installMarked': return installSelection(markedRows())
    case 'installOne': return installSelection([getItem(selected)])
    case 'addGlobal': return installPreviews(true)
    case 'new': return newSkill()
    case 'revise': return newSkill(lastLinks)
    case 'preview': return lookup($('#githubUrl').value)
    case 'readChosen': return lookup([...document.querySelectorAll('.pickFolder:checked')].map(x=>x.value).join('\n'))
    case 'add': return installPreviews()
    case 'autoBrief':
      await rpc('autoBrief',{value:!data.autoBrief});await load()
      if($('.briefSettings'))$('.briefSettings').outerHTML=briefSwitch()
      return
    case 'brief': return getItem(selected).local?localBrief([selected],true):requestBrief([selected],true)
    case 'localGroup': marks.clear();localGroup=key;render();$('#rows').scrollTop=0;return
    case 'scan': return task('scan','核对本机技能和 GitHub 来源',{})
    case 'localMissing': return localBrief(list('local').filter(i=>i.local&&!i.localized).map(i=>i.key),false)
    case 'bindLocal': return bindDialog()
    case 'verifyLocal': return task('bindLocal','正在核对技能目录',{key:selected,url:$('#bindUrl').value.trim()})
    case 'briefAll': return requestBrief(rows.filter(i=>i.custom&&!i.localized&&i.installed.ref).slice(0,20).map(i=>i.key),false)
    case 'skipBrief':el.disabled=true;return rpc('skipBrief')
    case 'transfer': return transfers()
    case 'choose': return chooseFile(key)
    case 'execute': return task(key,key==='import'?'正在导入换机包':'正在迁移技能',{path:chosenPath})
    case 'view': return navigate(key)
    case 'select': return select(key)
    case 'dep': return navigate('deps',key)
    case 'clear': return navigate(active)
    case 'tab': tab=key;return renderInspector()
    case 'check': case 'pull': return perform(act)
    case 'source': case 'folder': case 'backups': return rpc(act,{key})
    case 'copy':
      await rpc('copy',{text:'$'+(getItem(selected).displayName||selected)+(key==='command'?'':' '+getItem(selected).example)})
      return toast('已复制，可粘贴到 Codex')
    case 'history': return history()
    case 'settings': return settings()
    case 'gitOnly':
      await rpc('gitOnly',{value:!data.gitOnly});await load();settings();return
    case 'watch':
      el.disabled=true
      try{await rpc('watch',{value:!data.watch});await load();settings()
        setTimeout(async()=>{await load();if($('#modal[open] .switch'))settings()},1200)
      }finally{el.disabled=false}
      return
    case 'update': return confirmUpdate([getItem(selected)])
    case 'batch': return confirmUpdate(rows.filter(todo))
    case 'confirm': $('#modal').close();return perform('apply',pendingRequest)
    case 'close': return $('#modal').close()
  }
}
function fail(e){toast(e.message||String(e),true)}
let chosenPath=''
let lastLinks=''
function newSkill(prior=''){
  dialog('从链接添加技能',`<div class="linksForm">
    <label class="field">GitHub 或说明页链接 <small>每行一个，最多 20 个</small>
    <textarea rows="4" id="githubUrl" spellcheck="false" placeholder="https://github.com/作者/仓库/tree/main/技能目录&#10;https://github.com/作者/仓库/blob/main/目录/SKILL.md"></textarea></label>
    <p>支持 GitHub 仓库、技能目录、SKILL.md 和 README。其他公开说明页会列出 GitHub 链接，供你选择。</p>
    ${briefSwitch()}<p class="trust">请只安装可信来源的技能。技能可能包含脚本，或由 Codex 自动调用。</p></div>`,
    '<button class="outline" data-act="close">取消</button><button class="primary" data-act="preview">读取链接</button>')
  const input=$('#githubUrl')
  input.value=prior?prior+'\n':''
  input.focus()
  if(!prior)input.addEventListener('paste',()=>setTimeout(()=>{if(input.isConnected&&input.value.trim())lookup(input.value).catch(fail)},0))
  input.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.ctrlKey){e.preventDefault();lookup(input.value).catch(fail)}})
}
function requestBrief(keys,force){
  if(!data.codex)return toast('请安装并登录 Codex 后重启 SkillDock。',true)
  if(!data.autoBrief){
    dialog('生成中文简述',`<p>使用本机 Codex 总结 ${keys.length} 个技能的上游安装快照，可能联网并消耗账号额度。不会读取本地手改内容。</p>`,
      '<button data-act="close" class="outline">取消</button><button id="runBrief" class="primary">开始生成</button>')
    $('#runBrief').onclick=()=>task('brief','生成中文简述',{keys,force}).catch(fail)
    return
  }
  return task('brief','生成中文简述',{keys,force})
}
async function task(op,title,options){
  if(busy)return toast('请等待当前操作完成。',true)
  dialog(title,`<p class="waiting">${icon('refresh',18,'spin')} 请稍候…</p>`)
  await perform(op,options)
}
function lookup(value){
  const urls=[...new Set((value.match(/https:\/\/[^\s<>"\]\)）]+/gi)||[]).map(s=>s.replace(/[。；，,]+$/,'')))]
  if(!urls.length)return toast('请填写 HTTPS 链接。',true)
  if(urls.length>20)return toast('每次最多读取 20 个链接。',true)
  lastLinks=urls.join('\n')
  return task('preview','读取技能信息',{urls})
}
function previewCard(r,n){
  const content=r.brief
  const locked=!!r.tracked
  return `<section class="candidate" data-token="${esc(r.token)}">
    <label class="candidateHead"><input type="checkbox" class="include" ${locked?'disabled':'checked'}>
    <strong>${esc(r.key)}</strong>${content?`<small>${icon('spark',13)}Codex 中文简述</small>`:''}
    <span class="spacer"></span>${manual(r)}</label>
    <p class="origin" title="${esc(r.url)}">${esc(r.slug)} · ${r.source==='git'?'Git':'HTTPS 备用'} · ${esc(r.sha.slice(0,8))} · ${r.count} 个文件</p>
    ${content?`<h3>${esc(content.title)}</h3><p>${esc(content.summary)}</p>
      <details class="original"><summary>上游原文与调用示例</summary><p>${esc(r.description)}</p><p>示例　${esc(content.example)}</p><p>提示　${esc(content.tip)}</p></details>`:`<p>${esc(r.description)}</p>`}
    ${locked?`<p class="trust">已由 $${esc(r.tracked)} 管理，可在「本机已装」中查看。</p>`:
      `<label class="localName">本地调用名<input class="callName" maxlength="64" id="${n?'callName'+n:'callName'}" value="${esc(r.key)}"></label>
      ${r.conflict?'<p class="notice">已有同名技能，请更换本地调用名。</p>':''}`}
    ${r.scripts.length?`<p class="notice">包含 ${r.scripts.length} 个脚本或程序，安装前请确认来源可信。</p>`:''}
    </section>`
}
function showPreview(r){
  if(!$('#modal[open] .waiting'))return
  const errors=r.errors.map(x=>`<p class="notice">${esc(x.url)}<br>${esc(x.message)}</p>`).join('')
  const back='<button class="outline" data-act="revise">修改链接</button>'
  if(r.choices.length){
    const candidates=[...r.rows,...r.choices]
    dialog('选择要读取的技能',`<div class="candidateList"><p>找到 ${candidates.length} 个候选来源，请核对后选择。仅为选中的技能生成简述。</p>
      ${errors}${candidates.map(x=>`<label class="pick"><input type="checkbox" class="pickFolder" value="${esc(x.url)}" ${x.token?'checked':''}>
      ${icon('folder',15)}<span>${esc(x.path||x.key)}<small>${esc(x.url.split('/').slice(3,5).join('/'))}</small></span></label>`).join('')}</div>`,
      back+'<button data-act="readChosen" class="primary">读取所选</button>')
    return
  }
  if(!r.rows.length)return dialog('没有可安装的技能',errors||'<p>请检查 GitHub 链接。</p>',back)
  const multi=r.rows.length>1
  dialog(multi?`安装 GitHub 技能 · ${r.rows.length} 项`:'安装 GitHub 技能',
    `<div class="candidateList">${errors}${r.warning?`<p class="notice">${esc(r.warning)} 未生成的项目将显示原文。</p>`:''}
    ${r.rows.map(previewCard).join('')}<p class="trust">加入全局库只写入链接和可用的中文简述。安装到本机后自动检查更新。</p></div>`,
    back+'<button class="outline" data-act="addGlobal">加入全局库</button><button class="primary" data-act="add"></button>')
  const updateCount=()=>{
    const n=document.querySelectorAll('.include:checked').length
    const button=$('[data-act=add]')
    $('[data-act=addGlobal]').disabled=button.disabled=!n
    button.innerHTML=icon('download')+(multi?'安装到本机 ('+n+')':'安装到本机')
  }
  document.querySelectorAll('.include').forEach(el=>el.onchange=updateCount)
  updateCount()
}
function installPreviews(global=false){
  const picks=[],names=new Set()
  for(const box of document.querySelectorAll('.include:checked')){
    const card=box.closest('.candidate'), input=card.querySelector('.callName')
    const key=input.value.trim()
    if(!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(key)||key.length>64){
      input.focus();return toast('请使用小写字母、数字或单连字符，最多 64 个字符。',true)
    }
    if(names.has(key)||getItem(key)){
      input.focus();return toast(key+' 已存在或重复，请更换本地调用名。',true)
    }
    names.add(key)
    picks.push({key,token:card.dataset.token})
  }
  if(!picks.length)return toast('请至少选择一个技能。',true)
  return global?task('addGlobal','加入全局库',{picks}):task('add','正在安装技能',{picks})
}
function transfers(){
  dialog('换机迁移',`<p>日常换机可同步项目的 Git 清单，在全局技能库点击一键安装。下面的离线换机包会额外包含已核实来源的本机技能。只包含安装快照、更新来源和中文简述。未关联或停用的本机技能、私有文件与手动改动不打包。</p>
    <button class="pick transfer" data-act="choose" data-key="export">${icon('send',19)}<span><strong>导出离线换机包</strong><small>保存为 SkillDock.skills，带到新电脑</small></span>${icon('right')}</button>
    <button class="pick transfer" data-act="choose" data-key="import">${icon('download',19)}<span><strong>导入换机包</strong><small>恢复技能和更新来源，跳过已有同名目录</small></span>${icon('right')}</button>`)
}
async function chooseFile(kind){
  const {path}=await rpc('choose',{kind})
  if(!path)return
  chosenPath=path
  if(kind==='export')return task('export','正在生成换机包',{path})
  dialog(kind==='import'?'确认导入换机包':'迁移技能目录',`<p class="mono">${esc(path)}</p><p>${kind==='import'?'只导入可信来源的换机包。已有同名技能将保留，其他技能会直接安装。':'将迁移受管技能，并在 Codex 默认目录为它们建立连接。会保留原始内容，遇到同名冲突会停止。'}</p>`,
  `<button class="outline" data-act="close">取消</button><button class="primary" data-act="execute" data-key="${kind}">${kind==='import'?'确认导入':'迁移到此目录'}</button>`)
}
document.addEventListener('click',e=>{
  const el=e.target.closest('[data-act]')
  if(el) click(el).catch(fail)
})
$('#search').addEventListener('input',e=>{
  marks.clear();query=e.target.value.trim(); group=''
  render();$('#rows').scrollTop=0
})
document.addEventListener('change',e=>{
  if(e.target.id==='group'){marks.clear();group=e.target.value;render();$('#rows').scrollTop=0}
})
document.addEventListener('keydown',e=>{
  if($('#modal').open)return
  if(e.target.matches('.row')&&['Enter',' '].includes(e.key)){e.preventDefault();select(e.target.dataset.key);return}
  if(e.ctrlKey&&e.key.toLowerCase()==='k'){e.preventDefault();$('#search').select()}
  else if(e.key==='Escape'&&query)navigate(active)
  else if(e.key==='F5'){e.preventDefault();perform('check').catch(fail)}
  else if(['ArrowDown','ArrowUp'].includes(e.key)&&rows.length&&e.target.tagName!=='SELECT'){
    e.preventDefault()
    const next=rows.findIndex(i=>i.key===selected)+(e.key==='ArrowDown'?1:-1)
    if(rows[next])select(rows[next].key)
  }
})
new QWebChannel(qt.webChannelTransport,async channel=>{
  api=channel.objects.backend
  api.event.connect(raw=>completed(raw).catch(fail))
  api.summarizing.connect(count=>{
    if(busy==='preview'&&!$('#modal').open)return rpc('skipBrief')
    dialog('生成中文简述',`<div class="generating"><p class="waiting">${icon('refresh',18,'spin')} 本机 Codex 正在整理 ${count} 个技能…</p>
      <p>生成短句、能力说明、调用示例和使用提示。跳过后仍可查看原文。</p></div>`,
      '<button class="outline" data-act="skipBrief">跳过生成</button>')
  })
  try{
    await load()
    const last=Object.values(data.repos).map(r=>new Date(r.attempt).getTime())
    if(!data.running && last.length && Date.now()-Math.min(...last)>600000)await perform('check')
    setInterval(()=>{if(!busy&&!document.hidden)load(false).catch(fail)},12000)
    document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!busy)load(false).catch(fail)})
  }catch(e){fail(e)}
})
