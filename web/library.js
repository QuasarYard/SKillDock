'use strict'
const marks=new Set()
const installable=i=>i.shared&&!i.exists&&(i.available||i.libraryOnly)
const markedRows=()=>rows.filter(i=>marks.has(i.key))
const actions={promote:'加入全局库',removeLocal:'删除本机文件',unshare:'移出全局库',shareBrief:'保存中文说明'}

function pickBox(i){
  if(!['all','local'].includes(active))return ''
  const props=i?`data-act="mark" data-pick="${esc(i.key)}" aria-label="选择 ${esc(i.key)}" ${marks.has(i.key)?'checked':''}`:'data-act="markAll" aria-label="全选当前列表"'
  return `<input type="checkbox" class="tick" ${props} ${busy||!rows.length?'disabled':''}>`
}
function mark(el){
  if(el.dataset.act==='mark')el.checked?marks.add(el.dataset.pick):marks.delete(el.dataset.pick)
  else{
    marks.clear()
    if(el.checked)rows.forEach(i=>marks.add(i.key))
    document.querySelectorAll('[data-pick]').forEach(box=>box.checked=marks.has(box.dataset.pick))
  }
  renderSelection()
}
function renderSelection(){
  const bar=$('#selectionBar'),all=$('[data-act=markAll]')
  if(!all)marks.clear()
  const picked=markedRows()
  const n=picked.length
  if(all){
    all.checked=!!n&&n===rows.length
    all.indeterminate=n>0&&n<rows.length
  }
  bar.hidden=!n
  if(!n){bar.replaceChildren();return}
  const button=(op,label,size,style='outline')=>`<button class="${style} small" data-act="${op}" ${busy||!size?'disabled':''}>${label}${size<n?' ('+size+')':''}</button>`
  const buttons=active==='local'?
    button('promote','加入全局库',picked.filter(i=>!i.shared).length,'primary')+button('removeLocal','删除本机',n,'outline danger'):
    button('installMarked','安装所选',picked.filter(installable).length,'primary')+button('unshare','移出全局库',picked.filter(i=>!i.builtin).length)
  bar.innerHTML=`<strong>已选 ${n} 项</strong><button data-act="resetMarks">取消</button><div class="spacer"></div>${buttons}`
}
function installSelection(items){
  const keys=items.filter(installable).map(i=>i.key)
  if(keys.length)return task('installGlobal','安装到本机',{keys})
}
function reviewMarked(action){
  const keys=markedRows().filter(i=>action==='unshare'?!i.builtin:action==='promote'?!i.shared:true).map(i=>i.key)
  return task('review','核对所选技能',{action,keys})
}
function reviewDialog({token,records,action}){
  if(!$('#modal[open] .waiting'))return
  const promote=action==='promote',remove=action==='removeLocal'
  const allowed=records.filter(i=>!i.error)
  const intro=action==='shareBrief'?'请核对以下中文内容，确认后会写入 Git 清单，供其他电脑使用。':
    remove?'将永久删除下列本机目录及其中的文件，包括本地改动。不会放入回收站或创建备份。全局库保持不变。':
    promote?'已核实来源的技能只保存 GitHub 链接和中文说明。没有核实来源的技能需单独勾选，才会将文件复制到项目。保留本机原件。':
    '从 Git 清单移除下列项目，同时删除随库保存的文件副本。本机已安装的技能会保留。'
  const record=i=>{
    const title=`<strong>${esc(i.name)}</strong>`
    if(i.error)return `<p class="notice">${title} · 跳过<br>${esc(i.error)}</p>`
    if(i.zh)return `<section class="reviewItem">${title}${Object.values(i.zh).map(s=>`<p>${esc(s)}</p>`).join('')}</section>`
    if(i.files)return `<section class="reviewItem">
      <label><input class="allowFiles tick" type="checkbox" value="${esc(i.key)}"> 同意随 Git 保存 ${title} 的文件</label>
      <p class="mono">${esc(i.path)}</p>
      <details><summary>检查 ${i.files.length} 个文件 · ${Math.ceil(i.size/1024)} KB</summary>
        <p class="mono">${i.files.map(esc).join('<br>')}</p></details>
      <small>请先确认没有私密内容。也可先在详情里关联 GitHub。</small></section>`
    const location=remove?i.path:promote?i.url:i.entry.url||'library/files/'+i.key
    return `<section class="reviewItem">${title} · ${remove?i.count+' 个文件':promote?'只存链接和说明':i.entry.url?'链接':'含随库文件'}
      <p class="mono">${esc(location)}</p>${i.git?'<p class="notice">同时删除此目录中的 .git 和本地提交历史。</p>':''}</section>`
  }
  const generate=promote&&data.codex&&allowed.some(i=>!i.localized)
  dialog(actions[action],`<p>${intro}</p>${records.map(record).join('')}
    ${generate?`<label class="genBrief"><input id="genZh" class="tick" type="checkbox" ${data.autoBrief?'checked':''}>用本机 Codex 补齐中文说明</label>
      <p>只提交名称和描述，可能联网并消耗账号额度。</p>`:''}
    ${remove?'':'<p>仅修改项目的 library 目录。提交并同步 Git 后，其他电脑才能获取变更。</p>'}`,
    `<button class="outline" data-act="close">取消</button><button id="manageSelected" class="primary ${remove?'destructive':''}"></button>`)
  const submit=$('#manageSelected')
  const approved=()=>Array.from(document.querySelectorAll('.allowFiles:checked'),el=>el.value)
  const update=()=>{
    const n=allowed.filter(i=>!i.files).length+approved().length
    submit.disabled=!n
    submit.textContent=(remove?'永久删除':actions[action])+' ('+n+')'
  }
  document.querySelectorAll('.allowFiles').forEach(el=>el.onchange=update)
  update()
  submit.onclick=()=>task('manage',actions[action],{token,files:approved(),generate:!!$('#genZh')?.checked,delete:remove}).catch(fail)
}
function libraryResult(r){
  $('#modal').close()
  const failures=Object.entries(r.failed)
  const remove=r.action==='removeLocal',install=r.op==='installGlobal'
  const verb=remove?'已删除本机文件':install?'已安装':r.action==='unshare'?'已移出全局库':r.action==='shareBrief'?'已保存中文说明':'已加入全局库'
  navigate(remove?'local':'all',r.done[0])
  const summary=`${verb} ${r.done.length} 项${r.skipped?.length?'，跳过 '+r.skipped.length+' 项':''}。${remove?'全局库未变。':install?'':'Git 变更尚未提交。'}`
  if(!failures.length&&!r.warning)return toast(summary)
  dialog('操作结果',`<p>${summary}</p>${r.warning?`<p>${esc(r.warning)}</p>`:''}${failures.map(([k,v])=>`<p class="notice">${esc(k)} · ${esc(v)}</p>`).join('')}`,
    '<button class="primary" data-act="close">完成</button>')
}
