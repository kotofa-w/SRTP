const get = id => document.getElementById(id);
const zone = get('live-control-zone');
const viewport = get('live-viewer');
let drag = null, localCamera = false;
const phaseNames = {ready:'可采集',recording:'正在录制',paused:'录制已暂停',saving:'正在保存',closed:'已关闭'};
const sceneNames = {grasp:'夹持 30 mm',push:'推物 80 mm'};
const otherScene = {grasp:'push',push:'grasp'};
let sceneMode = 'grasp';
const storageKey = 'srtp.live.owner';
let owner;
try{owner = sessionStorage.getItem(storageKey) || crypto.randomUUID();sessionStorage.setItem(storageKey,owner);}catch{owner=crypto.randomUUID();}
let session = null, viewer = null, viewerURI = null, previewFailure = '';
let armed = false, generation = 0, sequence = 0, sending = false, renewing = false, changing = null;
let skippedHeartbeatTicks = 0;
let focusLosses = 0;
let online = false, lastFrame = null, lastFrameAt = 0, lastStateAt = 0, savedSession = null;
const keys = new Set();
const held = new Map();
const transitions = [];
const inputLifetime = 150;
const controlAckTimeout = 225;
const maxPreviewLagFrames = 30; // One second of 30 Hz simulation steps.
const reconnectStallMs = 8000;
const previewOrigin = `http://localhost:${location.port}`;
const timeoutMessages = {
  input:'按键指令确认超时。',
  heartbeat:'控制续租确认超时。',
  stop_recording:'保存确认超时，请查看回执。',
  open:'仿真启动确认超时。',
};
// Matched to the local keyboard controller; only these keys are forwarded.
const allowedKeys = new Set('w a s d z x g t y h u j i k o l p ; shift'.split(' '));
// Positive model angles lower these three joints in the pushing pose.
const keyAliases = {
  Semicolon:';',KeyQ:'z',KeyE:'x',ArrowLeft:'g',ArrowRight:'t',
  ArrowUp:'h',ArrowDown:'y',KeyY:'h',KeyH:'y',KeyU:'j',KeyJ:'u',KeyI:'k',KeyK:'i',
};
const pageScrollKeys = new Set(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','PageUp','PageDown','Home','End',' ']);
let padKey = null, padSupported = null, padReady = false, padMode = null, padCentered = false, padCommand = null;
let cameraReady = false, cameraAxes = [0,0];
let saved = null, savedCount = 0, liveSignature = '', saveFailed = false;
let review = {states:new Map(), replayActions:new Map(), connected:false, marking:new Set()};

function message(text){get('live-message').textContent=text;}
function error(text){get('live-error').textContent=text || '';get('live-error').hidden=!text;}
function active(){return session && session.state?.phase !== 'closed';}
export function liveContext(){
  return {sessionId:active() ? session.id : null, phase:session?.state?.phase,
    pending:Boolean(session?.capture_pending), changing};
}
function previewHealth(){
  const now=performance.now(), publishedFrame=session?.state?.render_frame;
  if(!online || previewFailure || lastFrame===null || !Number.isFinite(publishedFrame) ||
      now-lastStateAt>=1500 || now-lastFrameAt>=1200) return 'waiting';
  return publishedFrame-lastFrame>maxPreviewLagFrames ? 'lagging' : 'fresh';
}
function fresh(){return previewHealth()==='fresh';}
function canReconnectViewer(){
  const phase=session?.state?.phase, now=performance.now();
  return online && now-lastStateAt<1500 && active() && viewer && viewerURI===session.viewer_uri &&
    !changing && phase!=='saving' && phase!=='paused' && !(phase==='ready' && session.capture_pending) &&
    (Boolean(previewFailure) || now-lastFrameAt>=reconnectStallMs);
}
function render(){
  const state=session?.state || {}, phase=state.phase;
  const paused=phase==='paused', hasRecording=paused || phase==='recording';
  const preview=previewHealth(), previewReady=preview==='fresh';
  const previewLabel=preview==='lagging' ? '画面正在追赶' : '正在等待画面';
  const waitingForSave=phase==='ready' && session?.capture_pending;
  const canRecord=!changing && active() && previewReady && phase==='ready' && !waitingForSave &&
    (!state.controller || state.controller===owner);
  const hasPrevious=active() && Boolean(session?.record_id);
  const progress={open:'正在启动仿真…',set_scene:'正在切换场景…',stop_recording:'正在保存…',close:'正在关闭仿真…',
    pause_recording:'正在暂停…',resume_recording:'正在继续录制…',
    start_and_control:'正在开录…',record_next:'正在开录…'}[changing] || (phase==='saving' ? '正在保存…' : '');
  const status=progress || (active() ? (waitingForSave ? '等待保存确认' :
    phase==='ready' && !previewReady ? previewLabel : phaseNames[phase] || '连接中') :
    savedSession ? '仿真已关闭' : '尚未启动');
  if(get('live-status').textContent!==status) get('live-status').textContent=status;
  zone.dataset.controlled=String(armed);
  get('live-viewer').toggleAttribute('data-control-capture',armed);
  const focusText=armed ? `${padMode ? '手柄' : '键盘'}控制中 · ${padMode ? 'LB 使能' :
    held.size ? [...held.values()].map(({label})=>label).join(' + ') : '等待输入'} · 失焦即停轮` : '控制已释放';
  if(zone.textContent!==focusText) zone.textContent=focusText;
  const main=progress ? 'live-progress' : !active() ? 'live-open' :
    hasRecording || waitingForSave ? 'live-stop-recording' :
    hasPrevious ? 'live-record-next' : 'live-start-recording';
  if(progress && get('live-progress').textContent!==progress) get('live-progress').textContent=progress;
  for(const control of get('live-primary').children) control.hidden=control.id!==main;
  get('live-open').disabled=changing || Boolean(active());
  get('live-tools').hidden=!active() || hasRecording || Boolean(waitingForSave);
  get('live-close').disabled=changing || !active() || hasRecording || waitingForSave || phase==='saving';
  get('live-continue').hidden=!hasPrevious || hasRecording || Boolean(waitingForSave) || Boolean(progress);
  get('live-acquire').disabled=changing || !active() || !previewReady || armed || paused || phase==='saving' || Boolean(state.controller && state.controller!==owner);
  get('live-preview-reconnect').hidden=!canReconnectViewer();
  const sceneButton=get('live-scene');
  const sceneName=get('live-scene-name');
  if(sceneName.textContent!==sceneNames[sceneMode]) sceneName.textContent=sceneNames[sceneMode];
  const sceneLabel='切换到'+sceneNames[otherScene[sceneMode]];
  if(sceneButton.textContent!==sceneLabel) sceneButton.textContent=sceneLabel;
  sceneButton.disabled=Boolean(!online || changing || session?.capture_pending ||
    (active() && phase!=='ready') || (state.controller && state.controller!==owner));
  get('live-stop').disabled=!active();
  get('live-start-recording').disabled=!canRecord;
  get('live-record-next').disabled=!hasPrevious || !canRecord;
  get('live-continue').disabled=!hasPrevious || !canRecord;
  if(saved){
    saved.buttons.retry.hidden=!hasPrevious;
    saved.buttons.retry.disabled=!canRecord;
  }
  const pauseButton=get('live-pause-recording');
  pauseButton.hidden=!hasRecording;
  pauseButton.disabled=Boolean(changing || (state.controller && state.controller!==owner));
  pauseButton.textContent=paused ? '继续录制' : '暂停录制';
  get('live-stop-recording').disabled=changing || !active() || (!hasRecording && !waitingForSave);
  get('live-stop-recording').textContent=waitingForSave ? '重试保存确认' : saveFailed ? '重试保存本段' : '结束并保存';
  get('live-reset').disabled=!canRecord;
  if(active()){
    const [vx,vy,yaw] = state.base_velocity ?? [0,0,0];
    get('live-telemetry').textContent =
      `仿真 ${Number(state.sim_time || 0).toFixed(2)} s · 本段 ${Number(state.recording_seconds || 0).toFixed(1)} s · ` +
      `${armed ? '本页控制' : state.controller ? '控制已被占用' : '无控制输入'} · ` +
      `${paused ? '暂停前底盘' : '实测底盘'} ${Math.hypot(vx,vy).toFixed(3)} m/s、${yaw.toFixed(1)} °/s` +
      (paused ? ' · 仿真已暂停' : !previewReady ? ` · ${previewLabel}` : '');
  }else{
    get('live-telemetry').textContent='等待仿真状态';
  }
  const signature=JSON.stringify(liveContext());
  if(signature!==liveSignature){
    liveSignature=signature;
    window.dispatchEvent(new Event('srtp-live-state'));
  }
}
async function api(action,extra={},keepalive=false){
  // The server still rejects keys past expires_at_ms. A valid command may
  // already have taken effect while its HTTP acknowledgement is on the way.
  const timeout = action === 'input' || action === 'heartbeat' ? controlAckTimeout :
    action === 'open' || action === 'set_scene' ? 60000 : 24000;
  try{
    const response=await fetch('/api/live',{method:'POST',headers:{'Content-Type':'application/json','X-SRTP-Desk':'1'},body:JSON.stringify({action,owner,session_id:session?.id,...extra}),keepalive,signal:keepalive ? undefined : AbortSignal.timeout(timeout)});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || `请求失败（${response.status}）`);
    return data;
  }catch(cause){
    if(cause.name==='TimeoutError') throw new Error(timeoutMessages[action] || '仿真操作确认超时。',{cause});
    throw cause;
  }
}
function release(reason='已释放控制',keepalive=false){
  const wasArmed=armed;
  armed=false;generation++;keys.clear();held.clear();transitions.length=0;
  endDrag();
  clearPad();
  render();
  if(wasArmed){
    message(reason);
    // Ownership is also checked by the server: late input cannot reacquire control.
    api('release',{seq:++sequence},keepalive).catch(cause=>error(`停轮请求未确认：${cause.message}。保持释放状态，请恢复连接后手动取得控制。`));
  }
}
function releaseForPreview(preview){
  const reason=preview==='lagging' ? '画面落后' : '画面停止更新';
  release(`${reason}，控制已释放；恢复后请手动取得控制`);
}
function clearPreviewFailure(){
  if(previewFailure && get('live-error').textContent===previewFailure) error('');
  previewFailure='';
}
function mountViewer(uri,force=false){
  if(!force && uri===viewerURI) return;
  viewerURI=uri;
  localCamera=false;
  viewer=null;
  const container=get('live-viewer');
  container.replaceChildren();
  delete container.dataset.displayedFrame;
  lastFrame=null;lastFrameAt=performance.now();
  clearPreviewFailure();
  if(!uri) return;
  const port=/^rerun\+http:\/\/127\.0\.0\.1:([1-9]\d{0,4})\/proxy$/.exec(uri)?.[1];
  if(!port || Number(port)>65535){
    error('预览地址无效。');
    return;
  }
  // Removing this frame also discards the pinned viewer's WASM callbacks.
  viewer=document.createElement('iframe');
  viewer.title='LeKiwi 实时画面';
  viewer.src=`${previewOrigin}/live/preview?port=${port}`;
  container.append(viewer);
}
get('live-preview-reconnect').addEventListener('click',()=>{
  if(!canReconnectViewer()) return;
  release('重连画面，控制已释放');
  mountViewer(viewerURI,true);
  message('正在重连画面。画面恢复后请手动取得控制。');
  render();
});

window.addEventListener('message',event=>{
  if(event.origin!==previewOrigin || event.source!==viewer?.contentWindow ||
      !event.data?.srtpPreview) return;
  if(event.data.localCamera){localCamera=true;return;}
  const {frame,error:previewError}=event.data;
  if(previewError){
    previewFailure=`画面无法打开：${previewError}`;
    release('画面连接失败，控制已释放');
    error(previewFailure);
    return;
  }
  if(Number.isFinite(frame) && (lastFrame===null || frame>lastFrame)){
    clearPreviewFailure();
    lastFrame=frame;
    lastFrameAt=performance.now();
    get('live-viewer').dataset.displayedFrame=String(frame);
  }
});
function accept(data){
  const previous=session?.id;
  session=data.session || null;online=true;lastStateAt=performance.now();
  if(data.scene_mode==='grasp' || data.scene_mode==='push') sceneMode=data.scene_mode;
  padSupported=data.gamepad_supported===true && data.camera_supported===true;
  const sessionChanged=previous!==session?.id;
  if(sessionChanged){
    saveFailed=false;
    release('仿真实例已变化，请重新取得控制');
  }
  const state=session?.state || {};
  const captureSession=session?.id || data.capture_session_id;
  if(captureSession && savedSession!==captureSession){
    savedSession=captureSession;
    saved=null;savedCount=0;
    get('live-saved').replaceChildren();
    get('live-receipt').hidden=true;
  }
  const captures=session?.captures ?? data.captures ?? [];
  const latest=captures.at(-1);
  if(latest && latest.id!==saved?.id){
    savedCount=captures.length;
    addSaved(latest,captureSession);
    if(saveFailed) message('本段已保存。可复位录下一段，或从当前位置续录。');
    saveFailed=false;
  }
  if(armed && (state.controller!==owner || !active())) release('控制已释放，请手动重新取得控制');
  if(session?.error){release('仿真报告错误，控制已释放');error(session.error);}
  mountViewer(active() ? session.viewer_uri : null,sessionChanged);
  render();
}
function addSaved(capture,sessionId){
  const {id,label,seconds,frames,key_events:keys,gamepad_events:padEvents}=capture;
  const item=document.createElement('li');item.dataset.recordId=id;
  const count=value=>Number.isFinite(value) ? value : '未记录';
  const duration=Number.isFinite(seconds) ? seconds.toFixed(1)+' 秒' : '时长未记录';
  item.textContent=`${label} · ${duration} · ${count(frames)} 帧 · ${count(keys)} 次按键`;
  if(padEvents>0) item.append(` · ${padEvents} 次手柄输入更新`);
  if(keys===0 && !padEvents) item.append(' · 请检查是否有有效操作');
  const status=document.createElement('span');
  status.textContent=' · 待审核';
  item.append(status);
  const actions=document.createElement('div');actions.className='buttons';item.append(actions);
  const buttons = {};
  for(const [mode,title] of [['keep','保留'],['exclude','排除'],['retry','排除并重录'],['replay','回看']]){
    const button=document.createElement('button');
    button.type='button';button.className='secondary';button.textContent=title;
    if(mode==='retry'){
      button.id='live-exclude-retry';
      button.addEventListener('click',()=>action('record_next',{previous_record:id,exclude:true}));
    }else{
      button.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('srtp-review-request',{
        detail:{sessionId,recordId:id,mode}
      })));
    }
    actions.append(button);
    buttons[mode]=button;
  }
  const note=document.createElement('p');note.className='muted';note.hidden=true;
  item.append(note);
  saved={id,status,buttons,note};
  get('live-saved').replaceChildren(item);get('live-receipt').hidden=false;
  get('live-review-session').textContent=`查看本次已保存回合（${savedCount}）`;
  renderReceipt();
  window.dispatchEvent(new CustomEvent('srtp-live-saved',{detail:{record_id:id,navigate:false}}));
}
function renderReceipt(){
  if(!saved) return;
  const {id,status,buttons,note}=saved;
  const state=review.states.get(id) || 'pending';
  status.textContent=' · '+({keep:'已保留',exclude:'已排除',pending:'待审核'}[state]);
  for(const mode of ['keep','exclude']){
    buttons[mode].disabled=!review.connected || review.marking.has(id) || state===mode;
  }
  const replay=review.replayActions.get(id);
  buttons.replay.disabled=!replay || replay.disabled;
  buttons.replay.textContent=replay?.title || '回看';
  const guidance=replay?.note || (!replay ? '正在读取回合审核状态…' : '');
  note.textContent=guidance;note.hidden=!guidance;
}
get('live-review-session').addEventListener('click',()=>window.dispatchEvent(new CustomEvent('srtp-review-request',{
  detail:{sessionId:savedSession,mode:'session'}
})));
window.addEventListener('srtp-review-state',event=>{
  review=event.detail;
  renderReceipt();
});
window.addEventListener('srtp-review-result',event=>{
  const {failure}=event.detail;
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
async function restoreNativeView(){
  // Remount only after direct interaction with Rerun. Do not record startup frames.
  const id=session.id, current=generation, until=performance.now()+24000;
  message('正在恢复初始视角…');
  mountViewer(session.viewer_uri,true);
  while(performance.now()<until && current===generation && !previewFailure){
    await new Promise(resolve=>setTimeout(resolve,150));
    if(lastFrame===null) continue;
    const response=await fetch('/api/live',{cache:'no-store',signal:AbortSignal.timeout(2000)});
    const data=await response.json();
    if(!response.ok || data.session?.id!==id || current!==generation) throw new Error('复位已中断，请检查当前仿真。');
    accept(data);
    if(fresh()) return;
  }
  throw new Error('初始视角未就绪，请等待画面恢复后重试。');
}
async function action(name,extra={}){
  if(changing) return false;
  const primary=get('live-primary');
  const focused=document.activeElement;
  const restoreControl=focused===get('live-pause-recording') || focused===get('live-scene');
  const restoreFocus=primary.contains(document.activeElement);
  changing=name;error('');render();
  const initialFocusLosses=focusLosses;
  const startsRecording=['start_and_control','record_next'].includes(name);
  try{
    generation++;
    if(startsRecording || ['close','reset','pause_recording','stop_recording','set_scene'].includes(name)) release('控制已释放');
    if(name==='stop_recording') message('正在保存本段，请稍候。');
    if(name==='acquire' || startsRecording){
      if(!fresh() || !active()) throw new Error('等待画面恢复更新后再取得控制。');
    }
    if(name==='record_next' && localCamera){
      await restoreNativeView();
      if(!fresh() || focusLosses!==initialFocusLosses) throw new Error('画面或焦点已变化，请重新开始录制。');
    }
    if(name!=='acquire') accept(await api(name,extra));
    if(name==='reset' && localCamera) mountViewer(session.viewer_uri,true);
    if(startsRecording){
      saveFailed=false;
      const acquired=await acquireControl(initialFocusLosses);
      message(acquired ? '本段正在录制，遥操作已就绪。' : '本段正在录制。回到页面后请取得控制，或结束并保存。');
    }else if(name==='acquire'){
      if(await acquireControl(initialFocusLosses)) message('控制区已就绪，按住按键移动；松开或失焦即停轮。');
    }else if(name==='pause_recording'){
      message('本段已暂停。可以继续录制，也可以结束并保存。');
    }else if(name==='resume_recording'){
      message('已继续录制同一回合。画面恢复更新后可手动取得控制。');
    }else if(name==='stop_recording'){
      if(session?.capture_pending || !session?.record_id) throw new Error('尚未收到保存回执。');
      saveFailed=false;
      message('本段已保存。可复位录下一段，或从当前位置续录。');
    }else if(name==='close'){
      message('仿真已关闭，已保存的回合可继续审核。');
    }else if(name==='set_scene'){
      message(active() ? `已投放${sceneNames[sceneMode]}方块，画面更新后可取控。` :
        `下一次打开仿真时投放${sceneNames[sceneMode]}方块。`);
    }else if(name==='open') message('仿真已打开。可以先试操作，也可以开始本段录制。');
    else if(name==='reset') message('场景与视角已复位，画面更新后可继续录制。');
    return true;
  }catch(cause){
    release('请求未完成，控制已释放');
    if(name==='stop_recording'){
      saveFailed=true;
      message('保存未确认。可重试保存本段。');
    }
    const recording=session?.state?.phase==='recording';
    error((startsRecording && recording ? '本段已开始录制。请重新取得控制，或结束并保存。' : '')+cause.message);
    return false;
  }
  finally{
    generation++;changing=null;render();
    if(restoreControl && document.activeElement===document.body && document.hasFocus() &&
        !focused.hidden && !focused.disabled) focused.focus({preventScroll:true});
    if(restoreFocus && document.activeElement===document.body && document.hasFocus()){
      primary.querySelector('button:not([hidden]):not(:disabled)')?.focus({preventScroll:true});
    }
  }
}
export async function closeForReplay(sessionId){
  if(!active()) return 'closed';
  if(changing || session.id!==sessionId) return 'cancelled';
  if(session.capture_pending || ['recording','paused'].includes(session.state?.phase)){
    if(!window.confirm('当前回合仍待保存。结束并保存当前回合后，关闭仿真并回看原先选中的回合？')) return 'cancelled';
    if(!await action('stop_recording',{session_id:sessionId})) return 'save-failed';
  }
  return await action('close',{session_id:sessionId,require_saved:true}) ? 'closed' : 'close-failed';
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
  if(document.activeElement!==zone || !document.hasFocus() || document.hidden){
    release('焦点已丢失，请手动重新取得控制');
    return false;
  }
  const preview=previewHealth();
  if(preview==='fresh') return true;
  releaseForPreview(preview);
  return false;
}
async function heartbeat(tick=false){
  if(!armed) return;
  if(renewing){
    if(tick) skippedHeartbeatTicks++;
    return;
  }
  if(!controlReady()) return;
  renewing=true;skippedHeartbeatTicks=0;
  const currentOwner=owner, currentSession=session?.id;
  const sameControl=()=>armed && owner===currentOwner && session?.id===currentSession;
  try{
    await api('heartbeat');
  }catch(cause){
    if(sameControl()){release('控制连接中断，请手动重新取得控制');error(cause.message);}
    return;
  }finally{renewing=false;}
  // Two occupied ticks put the next regular renewal beyond the lease window.
  if(skippedHeartbeatTicks>=2 && sameControl()) heartbeat();
}
function pushKeys(){
  transitions.push({seq:++sequence,keys:[...keys],camera:cameraAxes,expires_at_ms:Date.now()+inputLifetime});
  render();
  input();
}
function clearPad(){
  padReady=false;padMode=null;padCentered=false;padCommand=null;
  cameraReady=false;cameraAxes=[0,0];
}
function pushPad(gamepad){
  const signature=JSON.stringify([gamepad,cameraAxes]);
  if(padCommand===signature) return;
  padCommand=signature;
  // Analog samples replace an unsent sample; keyboard edges keep their order.
  if(Object.hasOwn(transitions.at(-1) ?? {},'gamepad')) transitions.pop();
  transitions.push({seq:++sequence,keys:gamepad ? [] : [...keys],gamepad,
    camera:cameraAxes,expires_at_ms:Date.now()+inputLifetime});
  input();
}
function deadzone(x,y,threshold){
  const radius=Math.hypot(x,y);
  if(radius<=threshold) return [0,0];
  const scale=(Math.min(radius,1)-threshold)/((1-threshold)*radius);
  return [x*scale,y*scale];
}
function updatePad(){
  if(document.hidden) return;
  const indicator=get('live-gamepad');
  const report=text=>{if(indicator.textContent!==text) indicator.textContent=text;};
  let pads;
  try{pads=Array.from(navigator.getGamepads?.() || []).filter(pad=>pad?.connected);}
  catch{
    if(padMode || cameraAxes.some(Boolean)) release('手柄读取异常，控制已释放');
    report('当前浏览器未开放手柄输入。');
    return;
  }
  const standard=pads.filter(pad=>pad.mapping==='standard' && pad.axes.length>=4 && pad.buttons.length>=16);
  const identifier=pad=>`${pad.index}:${pad.id}`;
  const pad=standard.find(pad=>identifier(pad)===padKey) || standard[0];
  const nextKey=pad ? identifier(pad) : null;
  if(nextKey!==padKey){
    if(padMode || cameraAxes.some(Boolean)) release('手柄已断开，控制已释放');
    clearPad();padKey=nextKey;
  }
  if(!pad){
    report(pads.length ? '已检测到手柄，但浏览器未提供标准映射。' : 'Xbox 手柄未检测到。连接后按任意按钮。');
    return;
  }
  const name=pad.id || '标准手柄';
  if(padSupported===false){report(`${name} · 请退出并重新启动实验台以加载新版手柄控制`);return;}
  if(!armed){report(`${name} · 取得控制后可用`);return;}
  if(pad.buttons[1].pressed){
    release('手柄 B 已停轮并释放控制');
    report(`${name} · 控制已释放`);
    return;
  }
  // Xbox XInput reference deadzones for the left/right stick and triggers.
  const [lx,ly]=deadzone(pad.axes[0],pad.axes[1],.24);
  const [rx,ry]=deadzone(pad.axes[2],pad.axes[3],.265);
  if(!rx && !ry) cameraReady=true;
  const previousCamera=cameraAxes;
  // The standard Gamepad API reports stick-up as a negative Y value.
  cameraAxes=cameraReady ? [Number(rx.toFixed(2)),Number((-ry).toFixed(2))] : [0,0];
  const cameraChanged=cameraAxes.some((axis,index)=>axis!==previousCamera[index]);
  const trigger=index=>Math.max(0,(pad.buttons[index].value-.118)/.882);
  const lt=trigger(6), rt=trigger(7);
  const pitch=Number(pad.buttons[13].pressed)-Number(pad.buttons[12].pressed);
  const turn=Number(pad.buttons[14].pressed)-Number(pad.buttons[15].pressed);
  const elbow=Number(pad.buttons[0].pressed)-Number(pad.buttons[3].pressed);
  const centered=!([lx,ly,lt,rt,pitch,turn,elbow].some(Boolean));
  if(!pad.buttons[4].pressed){
    if(padMode || cameraChanged) pushPad(null);
    padReady=centered;padMode=null;padCentered=false;
    report(`${name} · ${padReady ? '右杆看视角 · LB 使能 · X 微调' : '请将运动键归中再按住 LB'}`);
    return;
  }
  if(!padReady){
    if(cameraChanged) pushPad(null);
    report(`${name} · 请先松开 LB 并将运动键归中`);
    return;
  }
  const mode=pad.buttons[5].pressed ? 'arm' : 'base';
  if(padMode!==mode){
    endDrag();
    padCentered=padMode===null || centered;
    keys.clear();held.clear();transitions.length=0;
    padMode=mode;padCommand=null;
    // Switching modes while a stick is displaced must clear the old motion first.
    if(!padCentered) pushPad(Array(9).fill(0));
  }
  if(!padCentered && !centered){
    if(cameraChanged) pushPad(Array(9).fill(0));
    report(`${name} · 请先将运动键归中`);
    return;
  }
  padCentered=true;
  const command=mode==='arm' ? [-lx,ly,elbow,pitch,-turn,rt-lt,0,0,0] : [0,0,0,0,0,0,-ly,-lx,turn];
  const fine=pad.buttons[2].pressed;
  pushPad(command.map(value=>Number((value*(fine ? .33 : 1)).toFixed(2))));
  report(`${name} · ${mode==='arm' ? '机械臂' : '底盘'} · ${fine ? '微调' : 'LB 使能中'}`);
}
window.addEventListener('keydown',event=>{
  if(armed && pageScrollKeys.has(event.key) && !event.altKey && !event.ctrlKey && !event.metaKey){
    event.preventDefault();
  }
},true);
window.addEventListener('wheel',event=>{
  if(armed && !event.ctrlKey && !event.metaKey) event.preventDefault();
},{capture:true,passive:false});
function endDrag(){
  if(!drag) return;
  const {id}=drag;
  drag=null;
  delete viewport.dataset.orbiting;
  if(viewport.hasPointerCapture(id)) viewport.releasePointerCapture(id);
}
viewport.addEventListener('pointerdown',event=>{
  if(!armed || padMode || event.button!==1 || event.pointerType!=='mouse' || !controlReady()) return;
  event.preventDefault();
  viewport.setPointerCapture(event.pointerId);
  drag={id:event.pointerId,x:event.clientX,y:event.clientY};
  viewport.dataset.orbiting='true';
});
viewport.addEventListener('pointermove',event=>{
  if(!drag || drag.id!==event.pointerId) return;
  if(!(event.buttons&4) || !armed || padMode) return endDrag();
  const dx=event.clientX-drag.x, dy=event.clientY-drag.y;
  drag.x=event.clientX;drag.y=event.clientY;
  if(!dx && !dy) return;
  // Coalesce unsent mouse movement without dropping or reordering keyboard edges.
  let change=transitions.at(-1);
  if(!change?.drag){
    change={seq:++sequence,keys:[...keys],camera:cameraAxes,drag:[0,0],expires_at_ms:Date.now()+inputLifetime};
    transitions.push(change);
  }
  const width=Math.max(1,viewport.clientWidth);
  change.drag=[dx,dy].map((delta,i)=>Math.max(-1,Math.min(1,change.drag[i]+delta/width)));
  input();
});
for(const type of ['pointerup','pointercancel','lostpointercapture']){
  viewport.addEventListener(type,event=>{if(drag?.id===event.pointerId) endDrag();});
}
for(const type of ['pointerdown','mousedown','auxclick']){
  window.addEventListener(type,event=>{
    if(armed && event.button===1) event.preventDefault();
  },true);
}
zone.addEventListener('keydown',event=>{
  if(event.target!==zone || event.isComposing || event.keyCode===229) return;
  if(event.key==='Escape' || event.code==='Space'){event.preventDefault();release('已停轮并释放控制');return;}
  const key=keyAliases[event.code] || event.key.toLowerCase();
  if(!armed || !allowedKeys.has(key) || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  // LB may have been released since the last gamepad poll.
  if(padMode) updatePad();
  if(!armed || padMode) return;
  event.preventDefault();
  held.set(event.code || key,{key,label:key==='shift' ? '微调' : event.code==='Semicolon' ? ';' : event.key.toUpperCase()});
  if(keys.has(key)) return;
  keys.add(key);
  pushKeys();
});
zone.addEventListener('keyup',event=>{
  const code=event.code || event.key.toLowerCase();
  const entry=held.get(code);
  if(!entry) return;
  event.preventDefault();
  held.delete(code);
  if(![...held.values()].some(other=>other.key===entry.key)){
    keys.delete(entry.key);
    pushKeys();
  }
});
zone.addEventListener('compositionstart',()=>release('输入法正在组字，键盘控制已释放'));
zone.addEventListener('blur',()=>release('控制区已失焦，控制已释放'));
window.addEventListener('blur',()=>{focusLosses++;release('窗口已失焦，控制已释放',true);});
document.addEventListener('visibilitychange',()=>{if(document.hidden){focusLosses++;release('页面已隐藏，控制已释放',true);}});
window.addEventListener('pagehide',()=>release('页面已离开，控制已释放',true));
for(const name of ['open','close','acquire','reset','stop_recording']) get('live-'+name.replaceAll('_','-')).addEventListener('click',()=>action(name));
get('live-pause-recording').addEventListener('click',()=>
  action(session?.state?.phase==='paused' ? 'resume_recording' : 'pause_recording'));
get('live-scene').addEventListener('click',()=>action('set_scene',{mode:otherScene[sceneMode]}));
get('live-start-recording').addEventListener('click',()=>action('start_and_control'));
get('live-continue').addEventListener('click',()=>action('start_and_control'));
get('live-record-next').addEventListener('click',()=>action('record_next',{previous_record:session?.record_id}));
get('live-stop').addEventListener('click',()=>{
  release('已停轮并释放控制');
  message('已停轮并释放控制');
  // Send explicitly even if local ownership was already lost.
  api('release',{seq:++sequence}).catch(cause=>error(cause.message));
});
const keymap=get('live-keymap');
get('live-keymap-open').addEventListener('click',()=>keymap.showModal());
const compactKeymap=matchMedia('(max-width:840px)');
function sizeControllerDiagram(){
  get('keymap-controller-diagram').setAttribute('viewBox',
    compactKeymap.matches ? '275 50 430 295' : '0 0 980 360');
}
compactKeymap.addEventListener('change',sizeControllerDiagram);
sizeControllerDiagram();
const keymapTabs=keymap.querySelectorAll('[data-keymap]');
for(const tab of keymapTabs) tab.addEventListener('click',()=>{
  for(const choice of keymapTabs){
    choice.setAttribute('aria-pressed',String(choice===tab));
    get(choice.getAttribute('aria-controls')).hidden=choice!==tab;
  }
});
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
  const preview=previewHealth();
  if(armed && preview!=='fresh') releaseForPreview(preview);
  render();
  heartbeat(true);
},100);
render();poll();
setInterval(updatePad,16);
