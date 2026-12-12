import {closeForReplay, liveContext} from './experiment-desk-live.js';

const byId = id => document.getElementById(id);
const reviewLabels = {pending:'待审核',keep:'保留',exclude:'排除'};
const sourceLabels = {scripted:'脚本轨迹',keyboard:'键盘采集',keyboard_browser:'网页键盘采集',browser_keyboard:'网页键盘采集',
  gamepad:'手柄采集','keyboard-gamepad':'键盘＋手柄采集'};
const terminationLabels = {manual:'手动停止',stop_recording:'结束并保存',closed:'关闭仿真',timeout:'达到时限',disconnect:'连接断开',error:'运行错误'};
const replayLabels = {idle:'尚未生成回看',running:'正在生成回看…',failed:'回看生成失败',ready:'回看已就绪'};
const exportLabels = {running:'正在导出',completed:'已完成',failed:'失败',pending:'等待导出',interrupted:'已中断'};
const maxSelection = 100;
let reviewState = {sessions:[],exports:[],busy:false}, connected = false, exporting = false;
let sessionChosen = false, custom = false, revision = 0, replayId = null, exportSignature = '', trainingId = null;
const selected = new Set(), marking = new Set(), replaying = new Set(), rowElements = new Map();

function currentSession(){return reviewState.sessions.find(session=>session.id===byId('review-session').value);}
function setError(text){byId('review-error').textContent=text || '';byId('review-error').hidden=!text;}
function localURL(value){
  try{const url=new URL(value,location.href);return /^https?:$/.test(url.protocol) && url.origin===location.origin ? url.href : null;}catch{return null;}
}
function notifyRecord(id){window.dispatchEvent(new CustomEvent('srtp-experiment-request',{detail:{recordId:id}}));}
function updateSelection(){
  const records=currentSession()?.records || [], kept=new Set(records.filter(record=>record.review==='keep').map(record=>record.id));
  for(const id of selected) if(!kept.has(id)) selected.delete(id);
  const busy=!connected || exporting || reviewState.busy || marking.size>0;
  const tooMany=kept.size>maxSelection;
  byId('review-export-all').disabled=busy || !kept.size || tooMany;
  byId('review-export-all').textContent=`导出全部保留（${kept.size}）`;
  byId('review-custom').disabled=!connected || !currentSession() || exporting;
  byId('review-custom').setAttribute('aria-expanded',String(custom));
  byId('review-custom-actions').hidden=!custom;
  byId('review-export-all').hidden=custom;
  const customLabel=custom ? '退出自定义选集' : '自定义选集';
  if(byId('review-custom').textContent!==customLabel) byId('review-custom').textContent=customLabel;
  byId('review-select-column').hidden=!custom;
  byId('review-export').disabled=busy || !selected.size;
  byId('review-export').textContent=`导出已选回合（${selected.size}）`;
  byId('review-select-kept').disabled=!connected || !kept.size || tooMany || exporting;
  byId('review-clear-selection').disabled=!selected.size || exporting;
  byId('review-session').disabled=exporting;
  byId('review-export-note').textContent=tooMany ?
    `本会话保留 ${kept.size} 段，超过单次导出上限 ${maxSelection} 段。请使用自定义选集。` :
    !kept.size ? '将回合标为「保留」后即可导出。' : '按采集顺序合并，每次最多 100 段。';
  for(const record of records){
    const row=rowElements.get(record.id);
    if(row){
      row.cells[0].hidden=!custom;
      row.checkbox.checked=selected.has(record.id);
      row.checkbox.disabled=record.review!=='keep' || marking.has(record.id) || exporting ||
        !connected || (!row.checkbox.checked && selected.size>=maxSelection);
    }
  }
}
function makeRow(record){
  const row=document.createElement('tr');row.dataset.recordId=record.id;
  const cells=Array.from({length:5},()=>row.insertCell());
  const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.setAttribute('aria-label',`导出 ${record.label || record.id}`);
  checkbox.addEventListener('change',()=>{if(checkbox.checked) selected.add(record.id);else selected.delete(record.id);updateSelection();});cells[0].append(checkbox);
  const label=document.createElement('span'), details=document.createElement('details');
  const summary=document.createElement('summary'), captureInfo=document.createElement('p');
  summary.textContent='详情';captureInfo.className='muted';details.append(summary,captureInfo);cells[1].append(label,details);
  const select=document.createElement('select');select.dataset.recordId=record.id;select.setAttribute('aria-label',`审核 ${record.label || record.id}`);
  for(const [value,label] of Object.entries(reviewLabels)) select.add(new Option(label,value));
  select.addEventListener('change',()=>mark(record.id,select.value));cells[3].append(select);
  const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='回看';button.dataset.recordId=record.id;
  button.addEventListener('click',()=>openReplay(currentSession().id,record.id));cells[4].append(button);
  const error=document.createElement('span');error.className='review-row-error';cells[4].append(error);
  const elements={row,cells,checkbox,label,captureInfo,select,button,error};rowElements.set(record.id,elements);return elements;
}
function replayAction(sessionId,record){
  const live=liveContext();
  if(!connected) return {title:'回看',disabled:true,note:'审核服务未连接。'};
  if(replaying.has(record.id) || record.replay_state==='running') return {title:'正在准备回看…',disabled:true};
  if(record.replay_state==='ready') return {title:'回看'};
  if(reviewState.background_busy) return {title:'回看',disabled:true,note:'实验台正在处理后台任务，完成后可生成回看。'};
  if(live.changing==='stop_recording' || live.phase==='saving') return {
    title:'回看',disabled:true,note:'正在保存当前回合，收到回执后可继续。'
  };
  if(live.changing) return {title:'回看',disabled:true,note:'当前采集操作尚未完成。'};
  if(live.sessionId===sessionId) return {title:'结束采集并回看',
    note:live.pending ? '当前回合须先保存。确认后会保存当前回合，再回看所选回合。' : ''};
  if(reviewState.live_busy || live.sessionId) return {title:'回看',disabled:true,note:'另一个采集会话正在使用仿真，关闭后可生成回看。'};
  return {title:record.replay_state==='failed' ? '重试回看' : '回看'};
}
function renderRows(){
  const session=currentSession(), records=session?.records || [], ids=new Set(records.map(record=>record.id));
  const counts={pending:0,keep:0,exclude:0};
  for(const [id,elements] of rowElements) if(!ids.has(id)){elements.row.remove();rowElements.delete(id);}
  for(const record of records){
    const elements=rowElements.get(record.id) || makeRow(record);
    if(elements.row.parentElement!==byId('review-rows')) byId('review-rows').append(elements.row);
    elements.label.textContent=record.label || record.id;
    elements.cells[2].textContent=Number.isFinite(record.seconds) ?
      `${record.seconds_approximate ? '约 ' : ''}${record.seconds.toFixed(1)} 秒` : '未记录';
    elements.captureInfo.textContent=[
      sourceLabels[record.source] || record.source || '来源未记录',
      terminationLabels[record.termination] || record.termination || '结束原因未记录',
      Number.isFinite(record.frames) ? `${record.frames} 帧` : '帧数未记录',
    ].join(' · ');
    const state=record.review || 'pending';
    counts[state]++;
    elements.select.dataset.state=state;
    if(!marking.has(record.id)) elements.select.value=state;
    elements.select.disabled=!connected || marking.has(record.id);
    const action=replayAction(session.id,record);
    elements.button.disabled=Boolean(action.disabled);
    elements.button.textContent=action.title;
    elements.error.textContent=record.error || action.note || '';
  }
  const totals=`待审核 ${counts.pending} · 保留 ${counts.keep} · 排除 ${counts.exclude}`;
  if(byId('review-counts').textContent!==totals) byId('review-counts').textContent=totals;
  byId('review-empty').hidden=records.length>0;
  updateSelection();renderReplay();
  const states=new Map(), replayActions=new Map();
  for(const session of reviewState.sessions){
    for(const record of session.records){
      states.set(record.id,record.review);
      replayActions.set(record.id,replayAction(session.id,record));
    }
  }
  window.dispatchEvent(new CustomEvent('srtp-review-state',{detail:{states,replayActions,connected,marking}}));
}
function renderReplay(){
  const record=currentSession()?.records.find(record=>record.id===replayId);
  const frame=byId('review-replay');byId('review-preview').hidden=!record;
  if(!record){frame.removeAttribute('src');frame.hidden=true;return;}
  byId('review-preview-title').textContent=`回看 · ${record.label || record.id} · ${reviewLabels[record.review] || '待审核'}`;
  byId('review-replay-status').textContent=record.error || replayLabels[record.replay_state] || '等待回看状态';
  const url=record.replay_state==='ready' && record.replay_url ? localURL(record.replay_url) : null;
  frame.hidden=!url;
  if(url && frame.getAttribute('src')!==url) frame.src=url;
  if(!url) frame.removeAttribute('src');
  if(record.replay_state==='ready' && record.replay_url && !url) byId('review-replay-status').textContent='回看地址不属于本站，无法打开。';
}
function appendFiles(row,actions,item,expanded){
  const groups=new Map([['模型与报告',[]],['数据与来源',[]],['运行日志',[]]]);
  for(const artifact of item.artifacts || []){
    const url=artifact.url && localURL(artifact.url);
    if(!url) continue;
    const key=new URL(url).pathname.split('/').pop();
    const group=key.endsWith('_log') ? '运行日志' :
      ['model','evaluation','training','dataset'].includes(key) ? '模型与报告' : '数据与来源';
    const link=document.createElement('a');
    link.textContent=artifact.label || '打开产物';
    link.href=url;link.target='_blank';link.rel='noopener';
    groups.get(group).push(link);
  }
  const files=document.createElement('div');
  files.className='export-files';files.id='export-files-'+item.id;
  let count=0;
  for(const [name,links] of groups){
    if(!links.length) continue;
    count+=links.length;
    const group=document.createElement('div'), heading=document.createElement('h4');
    heading.textContent=name;group.append(heading,...links);files.append(group);
  }
  if(!count) return;
  const toggle=document.createElement('button');
  toggle.type='button';toggle.className='secondary export-toggle';
  toggle.textContent='文件 '+count;
  toggle.setAttribute('aria-controls',files.id);
  function setOpen(open){
    files.hidden=!open;
    toggle.setAttribute('aria-expanded',String(open));
  }
  setOpen(expanded);
  toggle.addEventListener('click',()=>setOpen(files.hidden));
  actions.append(toggle);row.append(files);
}
function renderExports(){
  const signature=JSON.stringify([reviewState.exports,reviewState.busy,connected,trainingId]);
  if(signature===exportSignature) return;
  exportSignature=signature;
  const list=byId('review-exports');
  const expanded=new Set([...list.children].filter(row=>row.querySelector('.export-files:not([hidden])'))
    .map(row=>row.dataset.exportId));
  byId('review-total').textContent=reviewState.exports.length+' 条';
  list.replaceChildren();byId('review-exports-empty').hidden=reviewState.exports.length>0;
  for(const item of reviewState.exports){
    const row=document.createElement('li');row.dataset.exportId=item.id;
    const label=document.createElement('span');
    const runningStage={export:'正在导出',evaluate:'正在评价',train:'正在 GPU 训练'};
    let status=exportLabels[item.status] || item.status;
    if(item.status==='running') status=runningStage[item.stage] || '任务进行中';
    if(item.status==='completed') status=item.trained ? '模型可下载' : '数据集已导出';
    const line=document.createElement('div'),actions=document.createElement('div');
    const state=document.createElement('span'),size=document.createElement('span');
    line.className='export-row';actions.className='export-actions';
    label.className='export-name';label.textContent=item.label || item.id;
    size.className='export-size';size.textContent=(item.source_count ?? '—')+' 段';
    state.className='export-state';state.textContent=status;
    state.dataset.state=item.status==='completed' && item.trained ? 'trained' : item.status;
    label.append(size);line.append(label,state,actions);row.append(line);
    if(item.dataset_ready && !item.trained && item.status!=='running'){
      const train=document.createElement('button');
      train.type='button';
      train.dataset.trainRecord=item.record_id;
      train.textContent=['failed','interrupted'].includes(item.status) ? '重试评价与训练' : '评价并训练';
      train.disabled=!connected || reviewState.busy || trainingId!==null;
      train.addEventListener('click',()=>startTraining(item.record_id));
      actions.append(train);
    }
    if(item.record_id){const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='查看实验记录';button.addEventListener('click',()=>notifyRecord(item.record_id));actions.append(button);}
    appendFiles(row,actions,item,expanded.has(item.id));
    if(item.error){const failure=document.createElement('span');failure.className='review-row-error';failure.textContent=item.error;row.append(failure);}
    byId('review-exports').append(row);
  }
}
function defaultSession(){
  const sessions=reviewState.sessions;
  return sessions.find(session=>session.id===reviewState.closed_session_id) ||
    sessions.find(session=>session.id!==reviewState.active_session_id) || sessions[0];
}
function render(){
  const select=byId('review-session'), previous=select.value;
  const signature=JSON.stringify(reviewState.sessions.map(session=>[session.id,session.label,session.records.length]));
  if(select.dataset.signature!==signature){
    select.dataset.signature=signature;select.replaceChildren();
    if(!reviewState.sessions.length) select.add(new Option('暂无采集会话',''));
    for(const session of reviewState.sessions) select.add(new Option(`${session.label || session.id} · ${session.records.length} 段`,session.id));
    select.value=reviewState.sessions.some(session=>session.id===previous) ? previous : defaultSession()?.id || '';
  }
  if(previous && previous!==select.value){selected.clear();replayId=null;}
  const status=reviewState.background_busy ? '后台任务进行中，可继续查看和标记回合。' :
    reviewState.live_busy ? '仿真运行中，关闭仿真后可导出。' : '';
  byId('review-status').hidden=!status;
  byId('review-status').textContent=status;
  renderRows();renderExports();
}
async function refresh(){
  const version=revision;
  try{
    const response=await fetch('/api/review',{cache:'no-store',signal:AbortSignal.timeout(4000)});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || `读取审核失败（${response.status}）`);
    if(!Array.isArray(data.sessions) || !Array.isArray(data.exports)) throw new Error('审核状态格式有误');
    if(version!==revision) return;
    if(!connected) setError('');
    reviewState=data;connected=true;render();
  }catch(cause){if(version===revision){connected=false;byId('review-status').hidden=false;byId('review-status').textContent='审核服务未连接，正在重试…';setError(cause.message);renderRows();renderExports();}}
}
async function post(payload, endpoint='/api/review'){
  revision++;
  const response=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json','X-SRTP-Desk':'1'},body:JSON.stringify(payload),signal:AbortSignal.timeout(15000)});
  const data=await response.json();if(!response.ok) throw new Error(data.error || `操作失败（${response.status}）`);return data;
}
async function startTraining(id){
  if(!connected || reviewState.busy || trainingId!==null) return;
  trainingId=id;
  setError('');
  renderExports();
  try{
    await post({action:'pipeline',record_id:id},'/api/run');
    await refresh();
  }catch(cause){
    setError(cause.message);
  }finally{
    trainingId=null;
    renderExports();
  }
}
async function mark(id,review){
  if(marking.has(id)) return;marking.add(id);if(review!=='keep') selected.delete(id);setError('');renderRows();
  let failure='';
  try{await post({action:'mark',record_id:id,review});await refresh();}
  catch(cause){failure=cause.message;setError(failure);}
  finally{marking.delete(id);renderRows();}
  return failure;
}
function showSession(sessionId){
  const select=byId('review-session');
  if(!reviewState.sessions.some(session=>session.id===sessionId)) return false;
  if(select.value!==sessionId){
    select.value=sessionId;selected.clear();replayId=null;
    render();
  }
  return true;
}
function focusReview(target){
  if(location.hash!=='#review-panel') location.hash='review-panel';
  target.focus({preventScroll:true});
  target.scrollIntoView({block:'start'});
}
async function openReplay(sessionId,id){
  const record=reviewState.sessions.find(session=>session.id===sessionId)?.records.find(record=>record.id===id);
  if(!record || replayAction(sessionId,record).disabled) return;
  replaying.add(id);setError('');renderRows();
  try{
    if(record.replay_state!=='ready' && liveContext().sessionId===sessionId){
      const outcome=await closeForReplay(sessionId);
      if(outcome!=='closed'){
        if(outcome==='close-failed' && showSession(sessionId)){
          setError('关闭仿真未确认。请在同一回合重试。');
          const row=rowElements.get(id).row;
          row.tabIndex=-1;
          focusReview(row);
        }
        return;
      }
      await refresh();
    }
    if(!showSession(sessionId)) return;
    sessionChosen=true;
    replayId=id;renderReplay();
    focusReview(byId('review-preview-title'));
    const current=currentSession().records.find(record=>record.id===id);
    if(current.replay_state!=='ready' && current.replay_state!=='running'){
      await post({action:'replay',session_id:sessionId,record_id:id});
      await refresh();
    }
  }catch(cause){setError(cause.message);}
  finally{replaying.delete(id);renderRows();}
}
byId('review-session').addEventListener('change',()=>{sessionChosen=true;selected.clear();replayId=null;setError('');render();});
document.querySelector('nav a[href="#review-panel"]').addEventListener('click',()=>{
  if(!sessionChosen && !exporting && defaultSession()) showSession(defaultSession().id);
});
byId('review-custom').addEventListener('click',()=>{custom=!custom;updateSelection();});
byId('review-select-kept').addEventListener('click',()=>{for(const record of currentSession()?.records || []) if(record.review==='keep') selected.add(record.id);updateSelection();});
byId('review-clear-selection').addEventListener('click',()=>{selected.clear();updateSelection();});
byId('review-close-replay').addEventListener('click',()=>{replayId=null;renderReplay();});
window.addEventListener('srtp-live-state',renderRows);
window.addEventListener('srtp-review-request',async event=>{
  const {sessionId,recordId,mode}=event.detail;
  if(mode==='keep' || mode==='exclude'){
    const failure=await mark(recordId,mode);
    window.dispatchEvent(new CustomEvent('srtp-review-result',{detail:{recordId,failure}}));
    return;
  }
  if(mode==='replay') await openReplay(sessionId,recordId);
  if(mode==='session'){
    await refresh();
    if(showSession(sessionId)){
      sessionChosen=true;
      focusReview(byId('review-heading'));
    }
    else window.dispatchEvent(new CustomEvent('srtp-review-result',{detail:{failure:'暂时无法读取这次采集的审核列表，请重试。'}}));
  }
});
async function exportRecords(allKept){
  const session=currentSession();if(!session || !connected || exporting || reviewState.busy || marking.size) return;
  const ids=session.records.filter(record=>record.review==='keep' && (allKept || selected.has(record.id))).map(record=>record.id);
  if(!ids.length || ids.length>maxSelection) return;
  exporting=true;setError('');updateSelection();
  try{await post({action:'export',session_id:session.id,record_ids:ids});selected.clear();await refresh();}
  catch(cause){setError(cause.message);}
  finally{exporting=false;renderRows();}
}
byId('review-export-all').addEventListener('click',()=>exportRecords(true));
byId('review-export').addEventListener('click',()=>exportRecords(false));
async function poll(){await refresh();setTimeout(poll,800);}
poll();
