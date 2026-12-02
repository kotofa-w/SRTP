const byId = id => document.getElementById(id);
const reviewLabels = {pending:'待审核',keep:'保留',exclude:'排除'};
const sourceLabels = {scripted:'脚本轨迹',keyboard:'键盘采集',keyboard_browser:'网页键盘采集',browser_keyboard:'网页键盘采集'};
const terminationLabels = {manual:'手动停止',stop_recording:'停止并保存',closed:'关闭仿真',timeout:'达到时限',disconnect:'连接断开',error:'运行错误'};
const replayLabels = {idle:'尚未生成回看',running:'正在生成回看…',failed:'回看生成失败',ready:'回看已就绪'};
const exportLabels = {running:'正在导出',completed:'已完成',failed:'失败',pending:'等待导出',interrupted:'已中断'};
let reviewState = {sessions:[],exports:[],busy:false}, connected = false, exporting = false;
let initialized = false, revision = 0, replayId = null, exportSignature = '', trainingId = null;
const selected = new Set(), marking = new Set(), replaying = new Set(), rowElements = new Map();

function currentSession(){return reviewState.sessions.find(session=>session.id===byId('review-session').value);}
function setError(text){byId('review-error').textContent=text || '';byId('review-error').hidden=!text;}
function localURL(value){
  try{const url=new URL(value,location.href);return /^https?:$/.test(url.protocol) && url.origin===location.origin ? url.href : null;}catch{return null;}
}
function notifyRecord(id){window.dispatchEvent(new CustomEvent('srtp-live-saved',{detail:{record_id:id,navigate:true}}));}
function updateSelection(){
  const records=currentSession()?.records || [], kept=new Set(records.filter(record=>record.review==='keep').map(record=>record.id));
  for(const id of selected) if(!kept.has(id)) selected.delete(id);
  const busy=!connected || exporting || reviewState.busy || marking.size>0;
  byId('review-export').disabled=busy || !selected.size;
  byId('review-export').textContent=`导出已选回合（${selected.size}）`;
  byId('review-select-kept').disabled=!connected || !kept.size || exporting;
  byId('review-clear-selection').disabled=!selected.size || exporting;
  byId('review-session').disabled=exporting;
  for(const record of records){
    const row=rowElements.get(record.id);
    if(row){row.checkbox.checked=selected.has(record.id);row.checkbox.disabled=record.review!=='keep' || marking.has(record.id) || exporting || !connected;}
  }
}
function makeRow(record){
  const row=document.createElement('tr');row.dataset.recordId=record.id;
  const cells=Array.from({length:7},()=>{const cell=document.createElement('td');row.append(cell);return cell;});
  const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.setAttribute('aria-label',`导出 ${record.label || record.id}`);
  checkbox.addEventListener('change',()=>{if(checkbox.checked) selected.add(record.id);else selected.delete(record.id);updateSelection();});cells[0].append(checkbox);
  const select=document.createElement('select');select.dataset.recordId=record.id;select.setAttribute('aria-label',`审核 ${record.label || record.id}`);
  for(const [value,label] of Object.entries(reviewLabels)) select.add(new Option(label,value));
  select.addEventListener('change',()=>mark(record.id,select.value));cells[5].append(select);
  const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='回看';button.dataset.recordId=record.id;
  button.addEventListener('click',()=>replay(record.id));cells[6].append(button);
  const error=document.createElement('span');error.className='review-row-error';cells[6].append(error);
  const elements={row,cells,checkbox,select,button,error};rowElements.set(record.id,elements);return elements;
}
function renderRows(){
  const records=currentSession()?.records || [], ids=new Set(records.map(record=>record.id));
  for(const [id,elements] of rowElements) if(!ids.has(id)){elements.row.remove();rowElements.delete(id);}
  for(const record of records){
    const elements=rowElements.get(record.id) || makeRow(record);
    if(elements.row.parentElement!==byId('review-rows')) byId('review-rows').append(elements.row);
    elements.cells[1].textContent=record.label || record.id;
    elements.cells[2].textContent=record.frames ?? '—';
    elements.cells[3].textContent=sourceLabels[record.source] || record.source || '未记录';
    elements.cells[4].textContent=terminationLabels[record.termination] || record.termination || '未记录';
    if(!marking.has(record.id)) elements.select.value=record.review || 'pending';
    elements.select.disabled=!connected || marking.has(record.id);
    elements.button.disabled=!connected || replaying.has(record.id) || record.replay_state==='running' || (reviewState.busy && record.replay_state!=='ready');
    elements.button.textContent=record.replay_state==='running' ? '生成中…' : record.replay_state==='failed' ? '重试回看' : '回看';
    elements.error.textContent=record.error || '';
  }
  byId('review-empty').hidden=records.length>0;
  updateSelection();renderReplay();
  const states=new Map(reviewState.sessions.flatMap(session=>session.records.map(record=>[record.id,record.review])));
  window.dispatchEvent(new CustomEvent('srtp-review-state',{detail:{states,connected,marking}}));
}
function renderReplay(){
  const record=currentSession()?.records.find(record=>record.id===replayId);
  const frame=byId('review-replay');byId('review-preview').hidden=!record;
  if(!record){frame.removeAttribute('src');frame.hidden=true;return;}
  byId('review-preview-title').textContent=`回看 · ${record.label || record.id}`;
  byId('review-replay-status').textContent=record.error || replayLabels[record.replay_state] || '等待回看状态';
  const url=record.replay_state==='ready' && record.replay_url ? localURL(record.replay_url) : null;
  frame.hidden=!url;
  if(url && frame.getAttribute('src')!==url) frame.src=url;
  if(!url) frame.removeAttribute('src');
  if(record.replay_state==='ready' && record.replay_url && !url) byId('review-replay-status').textContent='回看地址不属于本站，无法打开。';
}
function renderExports(){
  const signature=JSON.stringify([reviewState.exports,reviewState.busy,connected,trainingId]);
  if(signature===exportSignature) return;
  exportSignature=signature;
  byId('review-exports').replaceChildren();byId('review-exports-empty').hidden=reviewState.exports.length>0;
  for(const item of reviewState.exports){
    const row=document.createElement('li');row.dataset.exportId=item.id;
    const label=document.createElement('span');
    const runningStage={export:'正在导出',evaluate:'正在评价',train:'正在 GPU 训练'};
    let status=exportLabels[item.status] || item.status;
    if(item.status==='running') status=runningStage[item.stage] || '任务进行中';
    if(item.status==='completed') status=item.trained ? '模型可下载' : '数据集已导出';
    label.textContent=`${item.label || item.id} · ${status} · ${item.source_count ?? '—'} 段`;
    row.append(label);
    if(item.dataset_ready && !item.trained && item.status!=='running'){
      const train=document.createElement('button');
      train.type='button';
      train.dataset.trainRecord=item.record_id;
      train.textContent=['failed','interrupted'].includes(item.status) ? '重试评价与训练' : '评价并训练';
      train.disabled=!connected || reviewState.busy || trainingId!==null;
      train.addEventListener('click',()=>startTraining(item.record_id));
      row.append(train);
    }
    if(item.record_id){const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='查看实验记录';button.addEventListener('click',()=>notifyRecord(item.record_id));row.append(button);}
    for(const artifact of item.artifacts || []){
      const url=artifact.url && localURL(artifact.url);if(!url) continue;
      const link=document.createElement('a');link.textContent=artifact.label || '打开产物';link.href=url;link.target='_blank';link.rel='noopener';row.append(link);
    }
    if(item.error){const failure=document.createElement('span');failure.className='review-row-error';failure.textContent=item.error;row.append(failure);}
    byId('review-exports').append(row);
  }
}
function render(){
  const select=byId('review-session'), previous=select.value;
  const signature=JSON.stringify(reviewState.sessions.map(session=>[session.id,session.label,session.records.length]));
  if(select.dataset.signature!==signature){
    select.dataset.signature=signature;select.replaceChildren();
    if(!reviewState.sessions.length) select.add(new Option('暂无采集会话',''));
    for(const session of reviewState.sessions) select.add(new Option(`${session.label || session.id} · ${session.records.length} 段`,session.id));
    if(reviewState.sessions.some(session=>session.id===previous)) select.value=previous;
  }
  if(!initialized && reviewState.sessions.length){select.value=(reviewState.sessions.find(session=>session.records.length) || reviewState.sessions[0]).id;initialized=true;}
  if(previous && previous!==select.value){selected.clear();replayId=null;}
  byId('review-status').textContent=reviewState.busy ? '后台任务进行中，可继续查看和标记回合。' : `已连接 · 当前会话 ${currentSession()?.records.length || 0} 段`;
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
  }catch(cause){if(version===revision){connected=false;byId('review-status').textContent='审核服务未连接，正在重试…';setError(cause.message);renderRows();renderExports();}}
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
async function replay(id){
  replayId=id;renderReplay();
  const record=currentSession()?.records.find(record=>record.id===id);
  if(!record || record.replay_state==='ready' || record.replay_state==='running') return;
  replaying.add(id);setError('');renderRows();
  try{await post({action:'replay',record_id:id});await refresh();}
  catch(cause){setError(cause.message);}
  finally{replaying.delete(id);renderRows();}
}
byId('review-session').addEventListener('change',()=>{selected.clear();replayId=null;setError('');render();});
byId('review-select-kept').addEventListener('click',()=>{for(const record of currentSession()?.records || []) if(record.review==='keep') selected.add(record.id);updateSelection();});
byId('review-clear-selection').addEventListener('click',()=>{selected.clear();updateSelection();});
byId('review-close-replay').addEventListener('click',()=>{replayId=null;renderReplay();});
window.addEventListener('srtp-review-request',async event=>{
  const {recordId,mode}=event.detail;
  if(mode==='keep' || mode==='exclude'){
    const failure=await mark(recordId,mode);
    window.dispatchEvent(new CustomEvent('srtp-review-result',{detail:{recordId,failure}}));
    return;
  }
  if(mode!=='replay') return;
  await refresh();
  const captureSession=reviewState.sessions.find(session=>session.records.some(record=>record.id===recordId));
  if(!captureSession) return;
  const sessionSelect=byId('review-session');
  if(sessionSelect.value!==captureSession.id){
    sessionSelect.value=captureSession.id;
    sessionSelect.dispatchEvent(new Event('change'));
  }
  const row=rowElements.get(recordId);
  if(!row) return;
  row.button.focus();
  row.row.scrollIntoView({block:'center'});
  if(row.button.disabled) setError('已定位本回合。关闭仿真或等当前任务结束后可生成回看。');
  else await replay(recordId);
});
byId('review-export').addEventListener('click',async()=>{
  const session=currentSession();if(!session || !selected.size || exporting || reviewState.busy || marking.size) return;
  const ids=session.records.filter(record=>record.review==='keep' && selected.has(record.id)).map(record=>record.id);if(!ids.length) return;
  exporting=true;setError('');updateSelection();
  try{await post({action:'export',session_id:session.id,record_ids:ids});selected.clear();await refresh();}
  catch(cause){setError(cause.message);}
  finally{exporting=false;renderRows();}
});
async function poll(){await refresh();setTimeout(poll,800);}
poll();
