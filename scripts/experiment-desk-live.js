const get = id => document.getElementById(id);
const zone = get('live-control-zone');
const phaseNames = {ready:'可采集',recording:'正在录制',saving:'正在保存',closed:'已关闭'};
const storageKey = 'srtp.live.owner';
let owner;
try{owner = sessionStorage.getItem(storageKey) || crypto.randomUUID();sessionStorage.setItem(storageKey,owner);}catch{owner=crypto.randomUUID();}
let session = null, viewer = null, viewerURI = null;
let armed = false, generation = 0, sequence = 0, sending = false, renewing = false, changing = false;
let focusLosses = 0;
let online = false, lastFrame = null, lastFrameAt = 0, lastStateAt = 0, savedSession = null;
const keys = new Set();
const held = new Map();
const transitions = [];
const inputLifetime = 150;
// Matched to the local keyboard controller; only these keys are forwarded.
const allowedKeys = new Set('w a s d z x g t y h u j i k o l p ;'.split(' '));
const saved = new Map();

function message(text){get('live-message').textContent=text;}
function error(text){get('live-error').textContent=text || '';get('live-error').hidden=!text;}
function active(){return session && session.state?.phase !== 'closed';}
function fresh(){
  return online && lastFrame !== null &&
    performance.now()-lastStateAt<1500 && performance.now()-lastFrameAt<1200;
}
function render(){
  const state=session?.state || {}, phase=state.phase;
  const waitingForSave=phase==='ready' && session?.capture_pending;
  const canRecord=!changing && active() && fresh() && phase==='ready' && !waitingForSave &&
    (!state.controller || state.controller===owner);
  const hasPrevious=active() && Boolean(session?.record_id);
  get('live-status').textContent=active() ? (waitingForSave ? '等待保存确认' :
    phase==='ready' && !fresh() ? '正在等待画面' : phaseNames[phase] || '连接中') : '尚未启动';
  zone.dataset.controlled=String(armed);
  zone.textContent=armed ? `键盘控制中 · ${keys.size ? [...keys].join(' + ').toUpperCase() : '等待按键'} · 移开焦点即停轮` : '未取得控制。点击“取得键盘控制”后，在此区域按键。';
  get('live-open').disabled=changing || Boolean(active());
  get('live-close').disabled=changing || !active() || phase==='saving';
  get('live-acquire').disabled=changing || !active() || !fresh() || armed || phase==='saving' || Boolean(state.controller && state.controller!==owner);
  get('live-stop').disabled=!active();
  get('live-start-recording').disabled=!canRecord;
  get('live-start-recording').textContent=hasPrevious ? '从当前位置续录' : '开始录制并控制';
  get('live-start-recording').classList.toggle('secondary',hasPrevious);
  for(const id of ['live-record-next','live-exclude-retry']){
    get(id).hidden=!hasPrevious;
    get(id).disabled=!hasPrevious || !canRecord;
  }
  get('live-stop-recording').disabled=changing || !active() || (phase!=='recording' && !waitingForSave);
  get('live-stop-recording').textContent=waitingForSave ? '重试保存确认' : '停止并保存';
  get('live-reset').disabled=!canRecord;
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
  const timeout = action === 'input' ? Math.max(1, extra.expires_at_ms-Date.now()) :
    action === 'heartbeat' ? 150 : action === 'open' ? 60000 : 24000;
  const response=await fetch('/api/live',{method:'POST',headers:{'Content-Type':'application/json','X-SRTP-Desk':'1'},body:JSON.stringify({action,owner,session_id:session?.id,...extra}),keepalive,signal:keepalive ? undefined : AbortSignal.timeout(timeout)});
  const data=await response.json();
  if(!response.ok) throw new Error(data.error || `请求失败（${response.status}）`);
  return data;
}
function release(reason='已释放键盘控制',keepalive=false){
  const wasArmed=armed;
  armed=false;generation++;keys.clear();held.clear();transitions.length=0;render();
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
  session=data.session || null;online=true;lastStateAt=performance.now();
  if(previous!==session?.id){
    lastFrame=null;
    delete get('live-viewer').dataset.displayedFrame;
    release('仿真实例已变化，请重新取得控制');
  }
  const state=session?.state || {};
  if(session && savedSession!==session.id){
    savedSession=session.id;
    saved.clear();
    get('live-saved').replaceChildren();
    get('live-saved-empty').hidden=false;
  }
  for(const capture of session?.captures ?? data.captures ?? []) addSaved(capture);
  if(armed && (state.controller!==owner || !active())) release('控制已释放，请手动重新取得控制');
  if(session?.error){release('仿真报告错误，控制已释放');error(session.error);}
  mountViewer(active() ? session.viewer_uri : null);
  render();
}
function addSaved(capture){
  const {id,label,seconds,frames,key_events:keys}=capture;
  if(saved.has(id)) return;
  const item=document.createElement('li');item.dataset.recordId=id;
  const count=value=>Number.isFinite(value) ? value : '未记录';
  const duration=Number.isFinite(seconds) ? seconds.toFixed(1)+' 秒' : '时长未记录';
  item.textContent=`${label} · ${duration} · ${count(frames)} 帧 · ${count(keys)} 次按键`;
  if(keys===0) item.append(' · 请检查是否有有效操作');
  const status=document.createElement('span');
  status.textContent=' · 待审核';
  item.append(status);
  const buttons = {};
  for(const [mode,title] of [['keep','保留'],['exclude','排除'],['replay','回看']]){
    const button=document.createElement('button');
    button.type='button';button.className='secondary';button.textContent=title;
    button.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('srtp-review-request',{
      detail:{recordId:id,mode}
    })));
    item.append(button);
    buttons[mode]=button;
  }
  saved.set(id,{status,buttons});
  get('live-saved').prepend(item);get('live-saved-empty').hidden=true;
  window.dispatchEvent(new CustomEvent('srtp-live-saved',{detail:{record_id:id,navigate:false}}));
}
window.addEventListener('srtp-review-state',event=>{
  const {states,connected,marking}=event.detail;
  for(const [id,{status,buttons}] of saved){
    const state=states.get(id) || 'pending';
    status.textContent=' · '+({keep:'已保留',exclude:'已排除',pending:'待审核'}[state]);
    for(const mode of ['keep','exclude']){
      buttons[mode].disabled=!connected || marking.has(id) || state===mode;
    }
  }
});
window.addEventListener('srtp-review-result',event=>{
  const {recordId,failure}=event.detail;
  if(!saved.has(recordId)) return;
  error(failure || '');
});
async function acquireControl(expectedFocusLosses){
  if(!fresh() || !active() || !document.hasFocus() || document.hidden ||
      focusLosses!==expectedFocusLosses) return false;
  owner=crypto.randomUUID();
  try{sessionStorage.setItem(storageKey,owner);}catch{}
  accept(await api('acquire'));
  if(session?.state?.controller!==owner) throw new Error('尚未取得控制，请检查是否被其他页面占用。');
  if(!fresh() || !document.hasFocus() || document.hidden || focusLosses!==expectedFocusLosses){
    await api('release');
    return false;
  }
  generation++;armed=true;zone.focus();heartbeat();
  return true;
}
async function action(name,extra={}){
  if(changing) return;
  changing=true;error('');render();
  const initialFocusLosses=focusLosses;
  const startsRecording=['start_and_control','record_next'].includes(name);
  try{
    generation++;
    if(startsRecording || ['close','reset','stop_recording'].includes(name)) release('控制已释放');
    if(name==='stop_recording') message('正在保存本段，请稍候。');
    if(name==='acquire' || startsRecording){
      if(!fresh() || !active()) throw new Error('等待画面恢复更新后再取得控制。');
    }
    if(name!=='acquire') accept(await api(name,extra));
    if(startsRecording){
      const acquired=await acquireControl(initialFocusLosses);
      message(acquired ? '本段正在录制，键盘控制已就绪。' : '本段正在录制。回到页面后请取得控制，或停止并保存。');
    }else if(name==='acquire'){
      if(await acquireControl(initialFocusLosses)) message('控制区已就绪，按住按键移动；松开或失焦即停轮。');
    }else if(name==='stop_recording'){
      message('本段已保存，可复位录下一段。');
    }else if(name==='close'){
      message('仿真已关闭，已保存的回合可继续审核。');
    }else if(name==='open') message('仿真已打开。可以先试操作，也可以开始本段录制。');
    else if(name==='reset') message('场景已复位，可继续录制下一段。');
  }catch(cause){
    release('请求未完成，控制已释放');
    if(name==='stop_recording') message('本段保存未确认，请检查下方状态后重试。');
    const recording=session?.state?.phase==='recording';
    error((startsRecording && recording ? '本段已开始录制。请重新取得控制，或停止并保存。' : '')+cause.message);
  }
  finally{changing=false;render();}
}
async function input(){
  if(!armed || sending || !transitions.length || !controlReady()) return;
  const change=transitions.shift();
  if(Date.now()>=change.expires_at_ms){
    release('按键已过期，控制已释放，请手动重新取得控制');
    return;
  }
  sending=true;const current=generation;
  try{
    await api('input',change);
  }catch(cause){
    if(current===generation){release('按键未及时生效，控制已释放，请手动重新取得控制');error(cause.message);}
  }finally{
    sending=false;
    input();
  }
}
function controlReady(){
  if(document.activeElement===zone && document.hasFocus() && !document.hidden && fresh()) return true;
  release('焦点或画面更新已丢失，请手动重新取得控制');
  return false;
}
async function heartbeat(){
  if(!armed || renewing || !controlReady()) return;
  renewing=true;
  const current=generation;
  try{
    await api('heartbeat');
  }catch(cause){
    if(current===generation){release('控制连接中断，请手动重新取得控制');error(cause.message);}
  }finally{renewing=false;}
}
function pushKeys(){
  transitions.push({seq:++sequence,keys:[...keys],expires_at_ms:Date.now()+inputLifetime});
  render();
  input();
}
zone.addEventListener('keydown',event=>{
  if(event.target!==zone || event.isComposing || event.keyCode===229) return;
  if(event.key==='Escape' || event.code==='Space'){event.preventDefault();release('已停轮并释放控制');return;}
  const key=event.key.toLowerCase();
  if(!armed || !allowedKeys.has(key) || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  event.preventDefault();
  if(keys.has(key)) return;
  held.set(event.code || key,key);
  keys.add(key);
  pushKeys();
});
zone.addEventListener('keyup',event=>{
  const code=event.code || event.key.toLowerCase();
  const key=held.get(code);
  if(!key) return;
  event.preventDefault();
  held.delete(code);
  keys.delete(key);
  pushKeys();
});
zone.addEventListener('compositionstart',()=>release('输入法正在组字，键盘控制已释放'));
zone.addEventListener('blur',()=>release('控制区已失焦，键盘控制已释放'));
window.addEventListener('blur',()=>{focusLosses++;release('窗口已失焦，键盘控制已释放',true);});
document.addEventListener('visibilitychange',()=>{if(document.hidden){focusLosses++;release('页面已隐藏，键盘控制已释放',true);}});
window.addEventListener('pagehide',()=>release('页面已离开，键盘控制已释放',true));
for(const name of ['open','close','acquire','reset','stop_recording']) get('live-'+name.replaceAll('_','-')).addEventListener('click',()=>action(name));
get('live-start-recording').addEventListener('click',()=>action('start_and_control'));
get('live-record-next').addEventListener('click',()=>action('record_next',{previous_record:session?.record_id}));
get('live-exclude-retry').addEventListener('click',()=>action('record_next',{previous_record:session?.record_id,exclude:true}));
get('live-stop').addEventListener('click',()=>{
  release('已停轮并释放控制');
  // Send explicitly even if local ownership was already lost.
  api('release',{seq:++sequence}).then(accept).catch(cause=>error(cause.message));
});
get('live-shortcuts').textContent='W/S 前后 · A/D 横移 · Z/X 转向。G/T 肩水平 · Y/H 肩升降 · U/J 肘 · I/K 腕屈伸 · O/L 腕旋转 · P/; 夹爪。每组两键反向。松键停止，空格或 Esc 停轮并释放控制。';
async function poll(){
  const current=generation;
  try{
    const response=await fetch('/api/live',{cache:'no-store',signal:AbortSignal.timeout(2000)});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || `状态读取失败（${response.status}）`);
    if(current===generation && !changing) accept(data);
  }catch(cause){if(current===generation){online=false;release('连接中断，请恢复后手动重新取得控制');error(cause.message);render();}}
  setTimeout(poll,500);
}
setInterval(()=>{
  if(armed && !fresh()) release('画面停止更新，键盘控制已释放；恢复后请手动取得控制');
  render();
  heartbeat();
},100);
render();poll();
