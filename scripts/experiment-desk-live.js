const get = id => document.getElementById(id);
const zone = get('live-control-zone');
const phaseNames = {ready:'可采集',recording:'正在录制',saving:'正在保存',closed:'已关闭'};
const storageKey = 'srtp.live.owner';
let owner;
try{owner = sessionStorage.getItem(storageKey) || crypto.randomUUID();sessionStorage.setItem(storageKey,owner);}catch{owner=crypto.randomUUID();}
let session = null, viewer = null, viewerURI = null;
let armed = false, generation = 0, sequence = 0, sending = false, changing = false;
let online = false, lastFrame = null, lastFrameAt = 0, lastStateAt = 0, savedSession = null;
const keys = new Set();
// Matched to the local keyboard controller; only these keys are forwarded.
const allowedKeys = new Set('w a s d z x g t y h u j i k o l p ;'.split(' '));
const saved = [];

function message(text){get('live-message').textContent=text;}
function error(text){get('live-error').textContent=text || '';get('live-error').hidden=!text;}
function active(){return session && session.state?.phase !== 'closed';}
function fresh(){
  return online && lastFrame !== null &&
    performance.now()-lastStateAt<1500 && performance.now()-lastFrameAt<1200;
}
function render(){
  const state=session?.state || {}, phase=state.phase;
  get('live-status').textContent=active() ? phaseNames[phase] || phase || '连接中' : '尚未启动';
  zone.dataset.controlled=String(armed);
  zone.textContent=armed ? `键盘控制中 · ${keys.size ? [...keys].join(' + ').toUpperCase() : '等待按键'} · 移开焦点即停轮` : '未取得控制。点击“取得键盘控制”后，在此区域按键。';
  get('live-open').disabled=changing || Boolean(active());
  get('live-close').disabled=changing || !active() || phase==='saving';
  get('live-acquire').disabled=changing || !active() || !fresh() || armed || phase==='saving' || Boolean(state.controller && state.controller!==owner);
  get('live-stop').disabled=!active();
  get('live-start-recording').disabled=changing || !active() || !online || phase!=='ready';
  get('live-stop-recording').disabled=changing || !active() || phase!=='recording';
  get('live-reset').disabled=changing || !active() || !online || phase!=='ready';
  if(active()){
    const [vx,vy,yaw] = state.base_velocity ?? [0,0,0];
    get('live-telemetry').textContent =
      `仿真 ${Number(state.sim_time || 0).toFixed(2)} s · 本段 ${Number(state.recording_seconds || 0).toFixed(1)} s · ` +
      `${armed ? '本页控制' : state.controller ? '控制已被占用' : '无按键控制'} · ` +
      `实测底盘 ${Math.hypot(vx,vy).toFixed(3)} m/s、${yaw.toFixed(1)} °/s` +
      (!fresh() ? ' · 等待画面更新' : '');
  }else{
    get('live-telemetry').textContent='等待仿真状态';
  }
}
async function api(action,extra={},keepalive=false){
  const timeout = action === 'input' ? 1500 : action === 'open' ? 60000 : 24000;
  const response=await fetch('/api/live',{method:'POST',headers:{'Content-Type':'application/json','X-SRTP-Desk':'1'},body:JSON.stringify({action,owner,...extra}),keepalive,signal:keepalive ? undefined : AbortSignal.timeout(timeout)});
  const data=await response.json();
  if(!response.ok) throw new Error(data.error || `请求失败（${response.status}）`);
  return data;
}
function release(reason='已释放键盘控制',keepalive=false){
  const wasArmed=armed;
  armed=false;generation++;keys.clear();render();
  if(wasArmed){
    message(reason);
    // Ownership is also checked by the server: late input cannot reacquire control.
    api('release',{seq:++sequence},keepalive).catch(cause=>error(`停轮请求未确认：${cause.message}。保持释放状态，请恢复连接后手动取得控制。`));
  }
}
function mountViewer(uri){
  if(uri===viewerURI) return;
  viewerURI=uri;
  get('live-viewer').replaceChildren();
  viewer=null;
  if(!uri) return;
  const port=/^rerun\+http:\/\/127\.0\.0\.1:(\d+)\/proxy$/.exec(uri)?.[1];
  if(!port){
    error('预览地址无效。');
    return;
  }
  // Removing this frame also discards the pinned viewer's WASM callbacks.
  viewer=document.createElement('iframe');
  viewer.title='LeKiwi 实时画面';
  viewer.src=`/live/preview?port=${port}`;
  get('live-viewer').append(viewer);
}

window.addEventListener('message',event=>{
  if(event.origin!==location.origin || event.source!==viewer?.contentWindow ||
      !event.data?.srtpPreview) return;
  const {frame,error:previewError}=event.data;
  if(previewError){
    release('画面连接失败，键盘控制已释放');
    error(`画面无法打开：${previewError}`);
  }
  if(Number.isFinite(frame) && (lastFrame===null || frame>lastFrame)){
    lastFrame=frame;
    lastFrameAt=performance.now();
    get('live-viewer').dataset.displayedFrame=String(frame);
  }
});
function accept(data){
  const previous=session?.id;
  const previousPhase=session?.state?.phase;
  session=data.session || null;online=true;lastStateAt=performance.now();
  if(previous!==session?.id){
    lastFrame=null;
    delete get('live-viewer').dataset.displayedFrame;
    release('仿真实例已变化，请重新取得控制');
  }
  const state=session?.state || {};
  if(session && savedSession!==session.id){
    savedSession=session.id;
    saved.length=0;
    get('live-saved').replaceChildren();
    get('live-saved-empty').hidden=false;
  }
  for(const capture of session?.captures ?? []) addSaved(capture);
  if(armed && (state.controller!==owner || !active())) release('控制已释放，请手动重新取得控制');
  if(session?.error){release('仿真报告错误，控制已释放');error(session.error);}
  if(state.phase==='ready' && ['recording','saving'].includes(previousPhase)){
    addSaved(data.record_id || session.record_id);message('本段已保存，可在同一实例继续录制。');
  }
  mountViewer(active() ? session.viewer_uri : null);
  render();
}
function addSaved(capture){
  const id = typeof capture === 'string' ? capture : capture?.id;
  if(!id || saved.some(item=>item.id===id)) return;
  saved.push({id});
  const item=document.createElement('li');item.textContent=(capture.label || `第 ${saved.length} 段已保存`) + ' ';
  const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='评价与训练';button.dataset.recordId=id;
  button.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('srtp-live-saved',{detail:{record_id:id,navigate:true}})));
  item.append(button);get('live-saved').append(item);get('live-saved-empty').hidden=true;
  window.dispatchEvent(new CustomEvent('srtp-live-saved',{detail:{record_id:id,navigate:false}}));
}
function parameters(){
  const mapping={target_distance:'target-distance',lateral_tolerance:'lateral-tolerance',seed:'seed',trial_seconds:'trial-seconds'},result={};
  for(const [name,id] of Object.entries(mapping)){
    if(!get(id).reportValidity()) throw new Error('请检查实验参数。');
    result[name]=Number(get(id).value);
  }
  return result;
}
async function action(name){
  if(changing) return;
  changing=true;error('');render();
  try{
    generation++;
    if(['close','reset','stop_recording'].includes(name)) release('控制已释放');
    if(name==='acquire' && (!fresh() || !active())) throw new Error('等待画面恢复更新后再取得控制。');
    if(name==='acquire'){
      owner=crypto.randomUUID();
      try{sessionStorage.setItem(storageKey,owner);}catch{}
    }
    const data=await api(name,['open','start_recording'].includes(name) ? parameters() : {});
    accept(data);
    if(name==='acquire'){
      if(session?.state?.controller!==owner) throw new Error('尚未取得控制，请检查是否被其他页面占用。');
      keys.clear();generation++;armed=true;zone.focus();message('控制区已就绪，按住按键移动；松开或失焦即停轮。');
      input();
    }else if(name==='stop_recording'){
      if(session?.state?.phase==='saving') message('正在保存本段，请等待保存完成后再录制。');
      else{addSaved(data.record_id || session?.record_id);message('本段已停止并保存，可继续录制下一段。');}
    }else if(name==='close'){
      addSaved(data.record_id);message('仿真已关闭，已有保存记录仍可评价和训练。');
    }else if(name==='start_recording') message('本段正在录制，点击“停止并保存”结束本段。');
    else if(name==='open') message('仿真已打开。可以先试操作，也可以开始本段录制。');
    else if(name==='reset') message('场景已复位，可继续录制下一段。');
  }catch(cause){release('请求未完成，控制已释放');error(cause.message);}
  finally{changing=false;render();}
}
async function input(){
  if(!armed || sending) return;
  if(document.activeElement!==zone || document.hidden || !fresh()){release('焦点或画面更新已丢失，请手动重新取得控制');return;}
  sending=true;const current=generation;
  try{
    const data=await api('input',{seq:++sequence,keys:[...keys]});
    if(current===generation) accept(data);
  }catch(cause){if(current===generation){online=false;release('控制连接中断，请手动重新取得控制');error(cause.message);}}
  finally{sending=false;}
}
zone.addEventListener('keydown',event=>{
  if(event.key==='Escape' || event.code==='Space'){event.preventDefault();release('已停轮并释放控制');return;}
  const key=event.key.toLowerCase();
  if(!armed || !allowedKeys.has(key) || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  event.preventDefault();keys.add(key);render();input();
});
zone.addEventListener('keyup',event=>{
  const key=event.key.toLowerCase();
  if(!allowedKeys.has(key)) return;
  if(armed) event.preventDefault();keys.delete(key);render();input();
});
zone.addEventListener('blur',()=>release('控制区已失焦，键盘控制已释放'));
window.addEventListener('blur',()=>release('窗口已失焦，键盘控制已释放',true));
document.addEventListener('visibilitychange',()=>{if(document.hidden) release('页面已隐藏，键盘控制已释放',true);});
window.addEventListener('pagehide',()=>release('页面已离开，键盘控制已释放',true));
for(const name of ['open','close','acquire','reset','start_recording','stop_recording']) get('live-'+name.replaceAll('_','-')).addEventListener('click',()=>action(name));
get('live-stop').addEventListener('click',()=>{
  release('已停轮并释放控制');
  // Send explicitly even if local ownership was already lost.
  api('release',{seq:++sequence}).then(accept).catch(cause=>error(cause.message));
});
get('live-shortcuts').textContent='W/S 前后 · A/D 横移 · Z/X 转向。机械臂 G/T、Y/H、U/J、I/K、O/L、P/;。空格或 Esc 停轮并释放控制。仅在控制区生效，松开即停止。';
async function poll(){
  const current=generation;
  try{
    const response=await fetch('/api/live',{cache:'no-store',signal:AbortSignal.timeout(2000)});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || `状态读取失败（${response.status}）`);
    if(current===generation) accept(data);
  }catch(cause){if(current===generation){online=false;release('连接中断，请恢复后手动重新取得控制');error(cause.message);render();}}
  setTimeout(poll,500);
}
setInterval(()=>{
  if(armed && !fresh()) release('画面停止更新，键盘控制已释放；恢复后请手动取得控制');
  render();
  input();
},100);
render();poll();
