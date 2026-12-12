const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const { chromium } = require('playwright');

const url = (process.env.SRTP_DESK_URL || 'http://127.0.0.1:48766').replace(/\/$/, '');
const gamepadMode = process.env.SRTP_DESK_GAMEPAD === '1';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const get = async path => (await fetch(url + path,{signal:AbortSignal.timeout(5000)})).json();
async function trajectoryHash(record) {
  const response=await fetch(url + record.artifacts.find(item=>item.label==='采集轨迹').url);
  assert.equal(response.status,200);
  return createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex');
}

async function waitFor(message, condition, timeout = 12000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    try {
      const value = await condition();
      if (value) return value;
    } catch {}
    await delay(25);
  }
  throw new Error(message);
}

async function session() {
  return (await get('/api/live')).session;
}

// Optional real-WSL check; the browser supplies a standard Xbox-shaped device.
async function checkGamepad(page, started, errors) {
  const state = async () => (await session()).state;
  const zero = value => value.base_command.every(axis => axis === 0);
  const pad = async (axes = [0,0,0,0], buttons = [], connected = true) => {
    await page.evaluate(({axes,buttons,connected}) => {
      const device = window.srtpTestGamepad;
      device.axes = axes;
      device.buttons = device.buttons.map((_,index) => {
        const value = buttons.includes(index) ? 1 : 0;
        return {pressed:!!value,touched:!!value,value};
      });
      device.connected = connected;
      device.timestamp = performance.now();
    }, {axes,buttons,connected});
  };
  async function remainsStopped(label, released = false) {
    // Check over multiple physics and browser polls, rather than accepting a
    // transient zero before an unsafe command arrives.
    const end = Date.now() + 400;
    while (Date.now() < end) {
      const current = await state();
      assert.ok(zero(current), `${label}: base command is not zero`);
      if (released) assert.equal(current.controller, null, `${label}: control resumed automatically`);
      await delay(40);
    }
  }
  async function controlled() {
    await waitFor('Gamepad test did not obtain control', async () => (await state()).controller);
    await page.waitForFunction(() => document.getElementById('live-control-zone').dataset.controlled === 'true');
  }
  async function acquire() {
    await page.locator('#live-acquire').click();
    await controlled();
    await delay(80);
  }
  async function stopped(label) {
    await waitFor(label, async () => {const current=await state();return !current.controller && zero(current);});
  }
  async function neutral() {
    await pad();
    await delay(200);
  }
  const records = [];
  async function save(source, input) {
    await page.locator('#live-stop-recording').click();
    const id = await waitFor('No saved gamepad record', async () => {
      const current=await session();
      return current.state.phase==='ready' && current.record_id &&
        !records.some(record=>record.id===current.record_id) && current.record_id;
    });
    const record=(await get('/api/state')).records.find(item=>item.id===id);
    assert.equal(record.live_session_id,started.id);
    assert.equal(record.source,source);
    assert.equal(record.trajectory_metadata.metadata.input,input);
    assert.ok(record.trajectory_metadata.metadata.gamepad_event_count>0,'Gamepad events were not saved');
    if(source==='keyboard-gamepad') assert.ok(record.trajectory_metadata.metadata.key_event_count>0);
    records.push(record);
  }

  await page.locator('#live-gamepad').getByText(/SRTP Test Xbox/).waitFor();
  await page.locator('#live-start-recording').click();
  await waitFor('Gamepad recording did not start',async()=> (await state()).phase==='recording');
  await controlled();
  await remainsStopped('Held LB at initial connection must not enable movement');
  await pad([.8,-.8,0,0]);
  await remainsStopped('Releasing LB without centering must not enable movement');
  await pad([.8,-.8,0,0],[4]);
  await remainsStopped('LB must stay blocked until released and centered together');
  await neutral();
  await pad([0,-.8,0,0]);
  await remainsStopped('Centered device without LB must not move');
  await neutral();
  const cameraStart=await state();
  assert.equal(cameraStart.camera.pivot.length,3,'Camera pivot must contain three coordinates');
  const cameraDirectory=process.env.SRTP_DESK_CAMERA_SCREENSHOTS;
  if(cameraDirectory){
    fs.mkdirSync(cameraDirectory,{recursive:true});
    const preview=page.locator('#live-viewer');
    await preview.screenshot({path:path.join(cameraDirectory,'srtp-camera-neutral.png')});
    await pad([0,0,0,-.85]);
    await waitFor('The camera did not look up',async()=> (await state()).camera.pitch_deg>=10);
    await neutral();
    await preview.screenshot({path:path.join(cameraDirectory,'srtp-camera-up.png')});
    await pad([0,0,0,.85]);
    await waitFor('The camera did not look down',async()=> (await state()).camera.pitch_deg<=-12);
    await neutral();
    await preview.screenshot({path:path.join(cameraDirectory,'srtp-camera-down.png')});
  }
  const cameraSamples=[];
  async function checkCamera(label,axes,buttons,directions) {
    const before=await state();
    await pad(axes,buttons);
    const moved=await waitFor(label,async()=>{
      const current=await state();
      return directions.every(([field,sign])=>sign*(current.camera[field]-before.camera[field])>.5) && current;
    });
    assert.ok(zero(moved),`${label}: camera stick moved the base`);
    assert.ok(moved.arm_degrees.every((angle,index)=>Math.abs(angle-before.arm_degrees[index])<.5),`${label}: camera stick moved the arm`);
    assert.deepEqual(moved.camera.pivot,cameraStart.camera.pivot,`${label}: camera pivot changed`);
    await remainsStopped(label);
    const settled=await state();
    assert.ok(settled.arm_degrees.every((angle,index)=>Math.abs(angle-before.arm_degrees[index])<.5),`${label}: camera stick moved the arm after a delay`);
    assert.deepEqual(settled.camera.pivot,cameraStart.camera.pivot);
    cameraSamples.push({label,before:before.camera,after:settled.camera});
  }
  await checkCamera('Right stick without LB must move camera right and up',[0,0,.7,-.7],[],[['yaw_deg',1],['pitch_deg',1]]);
  await checkCamera('Stick down must lower camera pitch',[0,0,0,.7],[],[['pitch_deg',-1]]);
  await pad([0,0,0,0],[4]);
  await delay(200);
  await checkCamera('Camera must move in base mode without robot motion',[0,0,-.7,-.7],[4],[['yaw_deg',-1],['pitch_deg',1]]);
  await checkCamera('Changing to arm mode must preserve camera-only motion',[0,0,.7,.7],[4,5],[['yaw_deg',1],['pitch_deg',-1]]);
  await checkCamera('Changing back to base must preserve camera-only motion',[0,0,-.7,-.7],[4],[['yaw_deg',-1],['pitch_deg',1]]);
  await neutral();
  await pad([0,-.8,0,0],[4]);
  await waitFor('Gamepad left stick did not move the real WSL simulator forward',async()=>{
    const current=await state();return current.base_command[0]>0 && current.base_velocity[0]>.003;
  });
  await pad([.8,0,0,0],[4]);
  await waitFor('Gamepad left stick did not move the real WSL simulator sideways',async()=>{
    const current=await state();return current.base_command[1]<0 && current.base_velocity[1]<-.003;
  });
  await pad([0,0,0,0],[4,14]);
  await waitFor('D-pad left did not turn the real WSL simulator left',async()=>{
    const current=await state();return current.base_command[2]>0 && current.base_velocity[2]>.5;
  });
  await pad([0,0,0,0],[4,15]);
  await waitFor('D-pad right did not turn the real WSL simulator right',async()=>{
    const current=await state();return current.base_command[2]<0 && current.base_velocity[2]<-.5;
  });
  await pad();
  await waitFor('Releasing LB did not stop the base',async()=> zero(await state()));
  await remainsStopped('LB release');

  await neutral();
  await pad([0,-1,0,0],[4,2]);
  await waitFor('X should reduce full-stick speed',async()=>Math.abs((await state()).base_command[0]-.0198)<.0001);
  await pad([0,-1,0,0],[4]);
  await waitFor('Release X to restore full speed',async()=>Math.abs((await state()).base_command[0]-.06)<.0001);
  await pad([.8,0,0,0],[4]);
  await waitFor('No base motion before switching modes',async()=> (await state()).base_command[1]<0);
  const armBefore=(await state()).arm_degrees;
  await pad([.8,0,0,0],[4,5]);
  await waitFor('Arm mode did not zero the previous base command',async()=> zero(await state()));
  await remainsStopped('Switching to arm mode must stop the base');
  await delay(250);
  const armBlocked=(await state()).arm_degrees;
  assert.ok(armBlocked.every((angle,index)=>Math.abs(angle-armBefore[index])<.5),'Mode switch bypassed the arm neutral guard');
  await pad([0,0,0,0],[4,5]);
  await delay(200);
  const armStart=(await state()).arm_degrees;
  await pad([.8,0,0,0],[4,5]);
  await waitFor('Arm-mode stick did not move the real WSL arm',async()=> Math.abs((await state()).arm_degrees[0]-armStart[0])>.5);
  assert.ok(zero(await state()),'Arm mode moved the base');
  await pad([0,0,0,0],[4,5]);
  await delay(200);
  const shoulderBefore=(await state()).arm_degrees[1];
  await pad([0,-.8,0,0],[4,5]);
  await waitFor('Left stick up did not raise the shoulder',async()=> (await state()).arm_degrees[1]<shoulderBefore-.5);
  await pad([0,0,0,0],[4,5]);
  await delay(200);
  const shoulderRaised=(await state()).arm_degrees[1];
  await pad([0,.8,0,0],[4,5]);
  await waitFor('Left stick down did not lower the shoulder',async()=> (await state()).arm_degrees[1]>shoulderRaised+.5);
  await pad([0,0,0,0],[4,5]);
  await delay(200);
  for(const [button,joint,label] of [[14,4,'D-pad left wrist rotation'],[15,4,'D-pad right wrist rotation'],
    [3,2,'Y elbow raise'],[0,2,'A elbow lower'],[12,3,'D-pad up wrist flexion'],[13,3,'D-pad down wrist flexion']]){
    const before=(await state()).arm_degrees[joint];
    await pad([0,0,0,0],[4,5,button]);
    await waitFor(`${label} did not move the real WSL arm`,async()=> Math.abs((await state()).arm_degrees[joint]-before)>.5);
    assert.ok(zero(await state()),`${label} moved the base`);
    await pad([0,0,0,0],[4,5]);
    await delay(100);
  }
  const armBeforeBase=(await state()).arm_degrees[0];
  await pad([.8,0,0,0],[4,5]);
  await waitFor('No arm motion before switching back to base',async()=> Math.abs((await state()).arm_degrees[0]-armBeforeBase)>.5);
  await pad([.8,0,0,0],[4]);
  await remainsStopped('Switching back to base mode requires centering');
  await pad([0,0,0,0],[4]);
  await delay(200);
  await pad([0,-.8,0,0],[4]);
  await waitFor('Base did not resume after explicit centered mode transition',async()=> (await state()).base_command[0]>0);

  await pad([0,-.8,0,0],[4,1]);
  await stopped('B did not stop and release control');
  await pad([0,-.8,0,0],[4]);
  await remainsStopped('B release',true);
  await neutral();
  await acquire();
  await pad([0,-.8,0,0],[4]);
  await waitFor('No motion before gamepad disconnect',async()=> (await state()).base_command[0]>0);
  await pad([0,-.8,0,0],[4],false);
  await stopped('Disconnect did not stop and release control');
  await neutral();
  await remainsStopped('Reconnection must not reacquire control',true);
  await acquire();
  await pad([0,-.8,0,0],[4]);
  await waitFor('No motion before focus protection check',async()=> (await state()).base_command[0]>0);
  const openLegend=page.locator('#live-keymap-open');
  const legend=page.locator('#live-keymap');
  await openLegend.click();
  await legend.waitFor();
  await stopped('Opening the keymap did not release gamepad control');
  assert.ok(await legend.locator('#keymap-keyboard').isVisible());
  const legendDirectory=process.env.SRTP_DESK_KEYMAP_SCREENSHOTS;
  if(legendDirectory){
    fs.mkdirSync(legendDirectory,{recursive:true});
    await legend.screenshot({path:path.join(legendDirectory,'srtp-keymap-keyboard.png')});
  }
  await legend.getByRole('button',{name:'Xbox One'}).focus();
  await page.keyboard.press('Enter');
  assert.ok(await legend.locator('#keymap-xbox').isVisible());
  assert.ok(await legend.locator('#keymap-keyboard').isHidden());
  if(legendDirectory) await legend.screenshot({path:path.join(legendDirectory,'srtp-keymap-xbox.png')});
  const originalViewport=page.viewportSize();
  await page.setViewportSize({width:390,height:844});
  assert.ok(await legend.evaluate(element=>element.scrollWidth<=element.clientWidth+1));
  await page.keyboard.press('Escape');
  await legend.waitFor({state:'hidden'});
  assert.ok(await openLegend.evaluate(element=>document.activeElement===element));
  await page.setViewportSize(originalViewport);
  await neutral();
  await remainsStopped('Focus restoration must not reacquire control',true);
  await save('gamepad','web-gamepad');

  const previewBox=await page.locator('#live-viewer').boundingBox();
  await page.mouse.move(previewBox.x+previewBox.width/2,previewBox.y+previewBox.height/2);
  const oldViewer=await page.locator('#live-viewer iframe').elementHandle();
  await page.mouse.wheel(0,-180);
  await delay(250);
  // A separate segment proves source attribution when both paths are used.
  await page.locator('#live-record-next').click();
  await waitFor('Mixed input recording did not start',async()=> (await state()).phase==='recording',30000);
  assert.equal(await oldViewer.evaluate(frame=>frame.isConnected),false,'Native zoom must reset before recording');
  assert.deepEqual((await state()).camera,cameraStart.camera);
  await controlled();
  await neutral();
  await page.keyboard.down('w');
  await waitFor('Keyboard path failed in mixed input segment',async()=> (await state()).base_command[0]>0);
  await page.keyboard.down('Shift');
  await waitFor('Shift should reduce keyboard speed',async()=>Math.abs((await state()).base_command[0]-.0198)<.0001);
  await page.keyboard.up('Shift');
  await waitFor('Release Shift to restore full speed',async()=>Math.abs((await state()).base_command[0]-.06)<.0001);
  await page.keyboard.up('w');
  await waitFor('Mixed segment key release did not stop',async()=> zero(await state()));
  await page.keyboard.down('q');
  await waitFor('Q did not turn through the legacy Z action',async()=> (await state()).base_command[2]>0);
  await page.keyboard.down('z');
  await page.keyboard.up('q');
  await delay(90);
  assert.ok((await state()).base_command[2]>0,'Releasing an alias must preserve the other held key');
  await page.keyboard.up('z');
  await waitFor('Releasing both yaw aliases did not stop',async()=> zero(await state()));
  const verticalKeys = [
    ['ArrowUp','ArrowDown',1],['y','h',1],['u','j',2],['i','k',3],
  ];
  await page.evaluate(()=>window.scrollTo(0,80));
  const scrollY=await page.evaluate(()=>window.scrollY);
  for(const [up,down,joint] of verticalKeys){
    const initial=(await state()).arm_degrees[joint];
    await page.keyboard.down(up);
    await waitFor(`${up} did not raise the joint`,async()=> (await state()).arm_degrees[joint]<initial-.5);
    await page.keyboard.up(up);
    await delay(150);
    const raised=(await state()).arm_degrees[joint];
    await page.keyboard.down(down);
    await waitFor(`${down} did not lower the joint`,async()=> (await state()).arm_degrees[joint]>raised+.5);
    await page.keyboard.up(down);
    await delay(150);
  }
  const iframe=page.locator('#live-viewer iframe');
  assert.equal(await iframe.evaluate(element=>getComputedStyle(element).pointerEvents),'none');
  const picture=await iframe.boundingBox();
  const mouseX=picture.x+picture.width/2;
  const mouseY=picture.y+picture.height/2;
  await page.mouse.move(mouseX,mouseY);
  await page.mouse.wheel(0,480);
  await page.mouse.down({button:'middle'});
  await page.mouse.move(mouseX+105,mouseY+55,{steps:8});
  await page.mouse.up({button:'middle'});
  const dragged=await waitFor('Middle drag did not orbit about the plate',async()=>{
    const current=await state();
    return current.camera.yaw_deg>10 && current.camera.pitch_deg<-5 && current;
  });
  assert.ok(zero(dragged));
  assert.ok(Math.abs(dragged.camera.pivot[0])<.05 && Math.abs(dragged.camera.pivot[1])<.05);
  await page.keyboard.press('PageDown');
  await delay(200);
  assert.equal(await page.evaluate(()=>window.scrollY),scrollY,'Scroll controls moved the page while driving');
  assert.ok(await page.locator('#live-control-zone[data-controlled=true]').count(),'Middle click released control');
  const settledCamera=(await state()).camera;
  await page.mouse.move(mouseX,mouseY);
  await delay(150);
  assert.deepEqual((await state()).camera,settledCamera,'Mouse release must end orbit');
  await pad([0,-.8,0,0],[4]);
  await waitFor('Gamepad path failed in mixed input segment',async()=> (await state()).base_command[0]>0);
  await page.locator('#live-control-zone').evaluate(zone=>{
    const press=(key,code,repeat=false)=>zone.dispatchEvent(new KeyboardEvent('keydown',
      {key,code,repeat,bubbles:true,cancelable:true}));
    if(!press('q','KeyQ')) throw new Error('Held LB did not block a fresh key');
    const device=window.srtpTestGamepad;
    // The release and new keydown happen before the next gamepad interval can run.
    device.buttons[4]={pressed:false,touched:false,value:0};
    device.axes=[0,0,0,0];
    device.timestamp=performance.now();
    if(!press('q','KeyQ',true)) throw new Error('Previously blocked key was replayed');
    if(press('d','KeyD')) throw new Error('New key did not take over immediately after LB release');
  });
  await waitFor('Immediate LB-to-keyboard handoff did not move only sideways',async()=>{
    const [forward,sideways,yaw]=(await state()).base_command;
    return forward===0 && sideways<0 && yaw===0;
  });
  await page.locator('#live-control-zone').dispatchEvent('keyup',{key:'d',code:'KeyD'});
  await waitFor('Handoff key release did not stop the base',async()=> zero(await state()));
  await page.keyboard.press('Escape');
  await stopped('Escape failed to release control');
  assert.notEqual(await iframe.evaluate(element=>getComputedStyle(element).pointerEvents),'none');
  await page.mouse.move(8,450);
  await page.mouse.wheel(0,480);
  await waitFor('Scrolling did not return after Escape',async()=> await page.evaluate(start=>window.scrollY>start,scrollY));
  await save('keyboard-gamepad','web-keyboard-gamepad');
  assert.deepEqual(errors,[]);
  assert.ok(await page.locator('#live-continue').isVisible());
  assert.ok(await page.locator('#live-close').isVisible());
  assert.deepEqual((await state()).camera,settledCamera,'Saving should preserve the view');
  await page.locator('#live-reset').click();
  await waitFor('Reset did not restore the default orbit',async()=> (await state()).camera.yaw_deg===0);
  assert.deepEqual((await state()).camera,cameraStart.camera);
  await remainsStopped('Reset',true);
  await page.locator('#live-close').click();
  await waitFor('Gamepad session did not close',async()=> await session()===null);
  await page.locator('#shutdown').click();
  await page.waitForFunction(()=>document.getElementById('connection').textContent.includes('已退出'));
  const evidence={session:started.id,inputs:'simulated standard Xbox gamepad against real WSL simulation',
    keyboard_and_pad_speed_m_s:[.06,.0198],initial_neutral_guard:true,lb_required:true,base_forward_sideways_yaw:true,
    immediate_lb_to_keyboard_handoff:true,lb_blocks_keyboard_without_replay:true,
    keyboard_yaw_aliases:true,keyboard_shoulder_arrow:true,dpad_base_yaw:true,keyboard_vertical_directions:true,
    control_blocks_keyboard_scroll:true,control_blocks_mouse_scroll:true,scroll_restored_after_escape:true,
    middle_drag:settledCamera, reset_camera:cameraStart.camera, native_zoom_reset:true,
    camera_without_lb:true,camera_pitch_stick_up_positive:true,camera_fixed_pivot:true,left_stick_shoulder_y:true,
    camera_mode_switch_no_robot_motion:true,camera_samples:cameraSamples,
    dpad_wrist_rotation:true,ya_elbow:true,dpad_wrist_flexion:true,
    mode_switch_neutral_guard:true,real_arm_motion:true,b_releases_control:true,
    disconnect_releases_control:true,no_automatic_reacquire:true,focus_releases_control:true,
    keymap_keyboard_and_xbox:true,keymap_focus_releases_control:true,keymap_narrow_view:true,
    records:records.map(({id,source,trajectory,trajectory_metadata})=>({id,source,trajectory,metadata:trajectory_metadata.metadata,frames:trajectory_metadata.frames})),
    shutdown:true};
  if(process.env.SRTP_DESK_EVIDENCE) fs.writeFileSync(process.env.SRTP_DESK_EVIDENCE,JSON.stringify(evidence,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify(evidence));
}

async function main() {
  await waitFor('Updated Windows launcher unavailable', async () =>
    (await get('/api/identity')).version >= (gamepadMode ? 10 : 7), 40000);
  const browser = await chromium.launch({
    channel: 'msedge', headless: process.env.SRTP_DESK_HEADED !== '1', args: ['--enable-unsafe-webgpu'],
  });
  const errors = [];
  let ownedSession = null;
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}});
    const layouts = [];
    async function checkLayout(phase) {
      const original = page.viewportSize();
      for (const [width,height] of [[1440,900],[1280,720],[540,800]]) {
        await page.setViewportSize({width,height});
        await page.evaluate(()=>window.scrollTo(0,0));
        const boxes = await page.evaluate(() => {
          const selectors=['#live-primary','#live-stop','#live-status','#live-viewer','#live-control-zone','#live-shortcuts','#live-scene','#live-acquire'];
          return selectors.map(selector=>{
            const element=document.querySelector(selector), box=element.getBoundingClientRect();
            return {selector,x:box.x,y:box.y,width:box.width,height:box.height,
              visible:box.width>0 && box.height>0 && box.x>=0 && box.y>=0 &&
                box.right<=innerWidth+1 && box.bottom<=innerHeight+1};
          });
        });
        const setup=boxes.find(box=>box.selector==='#live-scene');
        const acquireButton=boxes.find(box=>box.selector==='#live-acquire');
        const stop=boxes.find(box=>box.selector==='#live-stop');
        assert.ok(setup.y+setup.height<=boxes[0].y,'Scene selection must precede capture');
        assert.ok(acquireButton.x+acquireButton.width<=stop.x && Math.abs(acquireButton.y-stop.y)<1,
          'Acquire and stop must stay side by side');
        for(const box of boxes) assert.ok(box.visible,`${phase} ${width}x${height}: ${box.selector} outside viewport: ${JSON.stringify(box)}`);
        assert.equal(await page.locator('#live-primary > button:visible').count(),1,'Primary position must display exactly one action');
        assert.equal(await page.locator('#live-stop').evaluate(element=>Boolean(element.closest('#live-primary'))),false,'Emergency stop must stay independent');
        if(process.env.SRTP_DESK_SCREENSHOT_DIR){
          fs.mkdirSync(process.env.SRTP_DESK_SCREENSHOT_DIR,{recursive:true});
          await page.screenshot({path:path.join(process.env.SRTP_DESK_SCREENSHOT_DIR,`${phase}-${width}x${height}.png`)});
        }
        layouts.push({phase,width,height,boxes});
      }
      await page.setViewportSize(original);
      await page.locator('#live-panel').evaluate(element=>element.scrollIntoView({block:'start'}));
    }
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => {
      const schedule = requestAnimationFrame.bind(window);
      window.requestAnimationFrame = callback => schedule(function deliver(time) {
        if (window.srtpTestFreeze) schedule(deliver);
        else callback(time);
      });
    });
    if(gamepadMode) await page.addInitScript(() => {
      if(self!==top) return;
      const device=window.srtpTestGamepad={id:'SRTP Test Xbox (Standard Gamepad)',index:0,
        connected:true,mapping:'standard',timestamp:performance.now(),axes:[.8,-.8,0,0],
        buttons:Array.from({length:17},(_,index)=>({pressed:index===4,touched:index===4,value:index===4 ? 1 : 0}))};
      Object.defineProperty(navigator,'getGamepads',{configurable:true,value:()=>device.connected ? [device,null,null,null] : [null,null,null,null]});
    });
    await page.goto(url);
    assert.equal(await session(), null, 'Close the existing session before testing');
    await checkLayout('before-open');
    const sceneButton=page.locator('#live-scene');
    if(!gamepadMode){
      await sceneButton.click();
      await waitFor('Scene selection did not change before opening', async () =>
        (await get('/api/live')).scene_mode==='push');
    }
    await page.locator('#live-open').click();
    let started = await waitFor('WSL session did not open', session, 45000);
    ownedSession = started.id;
    if(!gamepadMode){
      assert.equal(started.state.cube_side_m,.08);
      assert.equal(started.state.scene_mode,'push');
      assert.ok(Math.abs(started.state.arm_degrees[5])<1,'Push scene must start with closed jaws');
      await sceneButton.click();
      const pushId=started.id;
      started=await waitFor('Switching to grasp did not replace the live scene',async()=>{
        const current=await session();
        return current && current.id!==pushId && current;
      },60000);
      ownedSession=started.id;
      assert.equal(started.state.scene_mode,'grasp');
      assert.equal(started.state.controller,null);
      assert.ok(started.state.arm_degrees[5]>30,'Grasp scene must start with open jaws');
    }
    assert.equal(started.state.cube_side_m,.03,'The live scene must use the grasp-sized cube');
    await page.frameLocator('#live-viewer iframe').locator('canvas').waitFor({timeout:45000});
    await waitFor('Rerun never enabled the controls', () => page.locator('#live-acquire').isEnabled(), 45000);
    await checkLayout('ready');
    if (process.env.SRTP_DESK_SCREENSHOT) {
      await page.screenshot({path:process.env.SRTP_DESK_SCREENSHOT});
    }
    if(gamepadMode){
      await checkGamepad(page,started,errors);
      ownedSession=null;
      return;
    }
    const begin = Date.now(), firstFrame = (await session()).state;
    const firstViewedFrame = Number(await page.locator('#live-viewer').getAttribute('data-displayed-frame'));
    await delay(2000);
    const lastFrame = (await session()).state;
    const seconds = (Date.now() - begin) / 1000;
    const rate = (lastFrame.preview_publications - firstFrame.preview_publications) / seconds;
    const controlRate = (lastFrame.frame - firstFrame.frame) / seconds;
    const lastViewedFrame = Number(await page.locator('#live-viewer').getAttribute('data-displayed-frame'));
    assert.ok(lastViewedFrame - firstViewedFrame >= 30, 'Browser timeline did not advance');
    assert.ok(rate >= 26, `Rerun publication rate only ${rate}`);
    assert.ok(controlRate >= 26, `Physics control rate only ${controlRate}`);

    const records = [];
    let linkLost = false, rejectSave = false, rejectAcquire = false, rejectClose = false;
    let heldSave = null, releaseSave = null;
    const replayRequests = [];
    await page.route('**/api/review',route=>{
      const request=route.request();
      if(request.method()==='POST' && request.postDataJSON().action==='replay') replayRequests.push(request.postDataJSON().record_id);
      return route.continue();
    });
    await page.route('**/api/live', route => {
      const request = route.request();
      if (request.method() === 'POST') {
        const {action} = request.postDataJSON();
        if ((rejectSave && action === 'stop_recording') || (rejectAcquire && action === 'acquire') || (rejectClose && action === 'close')) {
          return route.fulfill({status:400,json:{error:'验收注入失败'}});
        }
        if(action==='stop_recording' && heldSave){
          const ready=heldSave;heldSave=null;
          ready();
          return new Promise(resolve=>{releaseSave=()=>route.continue().then(resolve);});
        }
      }
      if (linkLost && request.method() === 'POST' &&
          ['input','heartbeat','release'].includes(request.postDataJSON().action)) return route.abort();
      return route.continue();
    });
    async function waitForControl() {
      await waitFor('No controller lease', async () => (await session()).state.controller);
      await page.waitForFunction(() =>
        document.getElementById('live-control-zone').dataset.controlled === 'true');
    }
    const receipt = id => page.locator(`#live-saved li[data-record-id="${id}"]`);
    const reviewRow = id => page.locator(`#review-rows tr[data-record-id="${id}"]`);
    const originalHashes = [];
    // Offline experiment inputs must never prevent ordinary recording.
    await page.locator('#trial-seconds').evaluate(input=>{input.value='0';});
    for (let i = 0; i < 3; i++) {
      const previous = (await session()).state.frame;
      if(i===2) rejectAcquire=true;
      await page.locator(['#live-start-recording','#live-record-next','#live-exclude-retry'][i]).click();
      await waitFor('Recording did not start', async () => (await session()).state.phase === 'recording');
      assert.ok(await sceneButton.isDisabled(),'Scene switching must be unavailable during recording');
      if(i===0){
        const blocked=await page.request.post(url+'/api/live',{headers:{'X-SRTP-Desk':'1'},
          data:{action:'set_scene',mode:'push',session_id:started.id}});
        assert.equal(blocked.status(),409);
        assert.equal((await session()).id,started.id);
      }
      if(i>0){
        assert.ok((await session()).state.frame>=previous);
        assert.deepEqual((await session()).state.camera,started.state.camera,'Reset recording must restore the view');
      }
      if(i===2){
        await page.getByText('本段已开始录制。请重新取得控制，或结束并保存。验收注入失败').waitFor();
        assert.equal((await session()).state.controller,null);
        rejectAcquire=false;
        await page.reload();
        await page.getByText('正在录制',{exact:true}).waitFor();
        assert.equal(await page.locator('#live-control-zone').getAttribute('data-controlled'),'false');
        await page.locator('#live-acquire').click();
      }
      await waitForControl();
      if(i===0){
        await checkLayout('recording');
        // Resizing and inspecting layout must not replace explicit control acquisition.
        if(!(await session()).state.controller) await page.locator('#live-acquire').click();
        await waitForControl();
      }
      await page.keyboard.down('w');
      await waitFor('W key did not move the real simulator', async () => {
        const state = (await session()).state;
        return state.base_command[0] > 0 && state.base_velocity[0] > .003;
      });
      if (i === 0) {
        const box=await page.locator('#live-viewer').boundingBox();
        const x=box.x+box.width/2,y=box.y+box.height/2;
        await page.mouse.move(x,y);
        await page.mouse.down({button:'middle'});
        await page.mouse.move(x+120,y+60,{steps:12});
        await page.mouse.up({button:'middle'});
        await waitFor('W must stay held through the full orbit',async()=>{
          const current=(await session()).state;
          return current.base_command[0]>0 && current.camera.yaw_deg>115*180/box.width;
        });
        if(process.env.SRTP_DESK_SCREENSHOT_DIR){
          await delay(180);
          await page.locator('#live-viewer').screenshot({path:path.join(process.env.SRTP_DESK_SCREENSHOT_DIR,'orbit.png')});
        }
        const pause=page.locator('#live-pause-recording');
        await pause.click();
        const paused=await waitFor('Pause did not freeze the current capture', async () => {
          const current=await session();
          return current.state.phase==='paused' && current.capture_pending && current.state;
        });
        assert.equal(paused.controller,null);
        assert.deepEqual(paused.base_command,[0,0,0]);
        assert.ok(await page.locator('#live-acquire').isDisabled());
        await delay(1400);
        const still=(await session()).state;
        assert.equal(still.frame,paused.frame);
        assert.equal(still.recording_seconds,paused.recording_seconds);
        assert.equal(still.sim_time,paused.sim_time);
        await page.keyboard.up('w');
        await pause.click();
        const resumed=await waitFor('The paused recording did not resume', async () => {
          const current=await session();
          return current.capture_pending && current.state.phase==='recording' && current.state.frame>paused.frame && current.state;
        });
        assert.deepEqual(resumed.camera,paused.camera,'Pause and resume must preserve the orbit');
        assert.equal(resumed.controller,null);
        assert.deepEqual(resumed.base_command,[0,0,0]);
        await page.locator('#live-acquire').click();
        await waitForControl();
        await page.keyboard.up('w');
        await waitFor('Key release did not zero the input', async () =>
          (await session()).state.base_command.every(value => value === 0));
        await page.keyboard.down('w');
        await waitFor('Second key press did not move', async () => (await session()).state.base_command[0] > 0);
        await page.locator('#live-stop').focus();
        await waitFor('Focus loss did not release the control', async () => {
          const state = (await session()).state;
          return !state.controller && state.last_stop === 'focus' && state.base_command.every(value => value === 0);
        });
        await page.keyboard.up('w');
        await checkLayout('focus-released');
        await page.locator('#live-acquire').click();
        await waitForControl();
        await page.keyboard.down('w');
        await waitFor('No motion before emergency stop',async()=> (await session()).state.base_command[0]>0);
        await page.locator('#live-stop').click();
        await page.keyboard.up('w');
        await waitFor('Independent emergency stop did not release motion',async()=>{
          const state=(await session()).state;
          return !state.controller && state.phase==='recording' && state.base_command.every(value=>value===0);
        });
      } else if (i === 1) {
        linkLost = true;
        const expired = await waitFor('Lost connection did not stop the base', async () => {
          const state = (await session()).state;
          return state.last_stop === 'lease' && state.base_command.every(value => value === 0) && state;
        });
        assert.ok(expired.lease_stop_ms <= 300, `Lease expired after ${expired.lease_stop_ms} ms`);
        linkLost = false;
        await page.keyboard.up('w');
        await delay(350);
        assert.equal((await session()).state.controller, null);
      } else {
        const arm = (await session()).state.arm_degrees[0];
        await page.keyboard.down('g');
        await waitFor('Arm key did not move the real simulator', async () =>
          Math.abs((await session()).state.arm_degrees[0] - arm) > .5);
        await page.keyboard.up('g');
        const preview = page.frameLocator('#live-viewer iframe').locator('body');
        const ownerBeforeStall = (await session()).state.controller;
        assert.ok(ownerBeforeStall, 'Control must be armed before the preview stall');
        await preview.evaluate(() => {
          const end = performance.now() + 420;
          while (performance.now() < end) {}
        });
        assert.equal((await session()).state.controller,ownerBeforeStall,
          'The preview renderer stalled the control lease');
        await preview.evaluate(() => {window.srtpTestFreeze = true;});
        try {
          await waitFor('Frozen Rerun view did not release motion', async () => {
            const state = (await session()).state;
            return !state.controller && state.last_stop === 'focus' &&
              state.base_command.every(value => value === 0);
          });
        } finally {
          await preview.evaluate(() => {window.srtpTestFreeze = false;});
        }
        await page.keyboard.up('w');
      }
      if(i===0){
        await page.locator('#live-pause-recording').click();
        await waitFor('The segment must be paused before the save retry', async () =>
          (await session()).state.phase==='paused');
        rejectSave=true;
        await page.locator('#live-stop-recording').click();
        await page.locator('#live-error').getByText('验收注入失败').waitFor();
        assert.equal((await session()).state.phase,'paused');
        assert.equal(await page.locator('#live-stop-recording').innerText(),'重试保存本段');
        assert.equal((await session()).record_id,null);
        assert.ok(await page.locator('#live-record-next').isHidden());
        rejectSave=false;
      }
      if(i===2){
        const excluded=records[1];
        const replay=receipt(excluded.id).getByRole('button',{name:'结束采集并回看',exact:true});
        await replay.waitFor();
        page.once('dialog',dialog=>dialog.dismiss());
        await replay.click();
        assert.equal((await session()).state.phase,'recording','Cancelled replay must not end the segment');
        assert.equal(replayRequests.length,0);
        rejectSave=true;
        page.once('dialog',dialog=>dialog.accept());
        await replay.click();
        await page.locator('#live-error').getByText(/验收注入失败/).waitFor();
        assert.equal((await session()).state.phase,'recording','Replay save failure must retain the active segment');
        assert.equal((await session()).captures.length,2,'Failed replay save must not create a receipt');
        assert.equal(replayRequests.length,0,'Replay must not start before saving succeeds');
        await page.locator('#live-review-session').click();
        await waitFor('Session receipt did not select its review session',async()=> await page.locator('#review-session').inputValue()===started.id);
        rejectSave=false;rejectClose=true;
        page.once('dialog',dialog=>dialog.accept());
        await reviewRow(excluded.id).getByRole('button',{name:'结束采集并回看',exact:true}).click();
        await waitFor('Replay did not save the active third segment',async()=> (await session()).state.phase==='ready');
        await page.locator('#review-error').getByText(/关闭仿真未确认/).waitFor();
        assert.equal((await session()).id,started.id,'Failed close must retain the same capture session');
        assert.equal(replayRequests.length,0,'Failed close must not start replay');
        rejectClose=false;
      }else if(i===1){
        const savePending=new Promise(resolve=>{heldSave=resolve;});
        await page.locator('#live-stop-recording').click();
        await savePending;
        try{await checkLayout('saving');}finally{await releaseSave();}
      }else await page.locator('#live-stop-recording').click();
      const savedId = await waitFor('No saved record', async () => {
        const current = await session();
        return current.state.phase === 'ready' && current.record_id &&
          !records.some(record => record.id === current.record_id) && current.record_id;
      });
      const bundle = await get('/api/state');
      const record = bundle.records.find(item => item.id === savedId);
      assert.equal(record.live_session_id, started.id);
      assert.equal(record.source, 'keyboard');
      assert.equal(record.trajectory_metadata.metadata.input, 'web-keyboard');
      assert.equal(record.trajectory_metadata.metadata.cube_side_m,.03);
      assert.equal(record.trajectory_metadata.metadata.scene,'grasp');
      assert.ok(record.trajectory_metadata.metadata.key_event_count > 0);
      assert.match(record.trajectory, /\/trial-\d{8}-\d{4}-\d+\/trajectory\.npz$/);
      originalHashes.push(await trajectoryHash(record));
      records.push(record);
      assert.match(await receipt(savedId).innerText(), /秒.*帧.*次按键/);
      assert.equal(await page.locator('#live-saved li').count(),1,'Only the latest receipt should be prominent');
      assert.match(await page.locator('#live-review-session').innerText(),new RegExp(String(i+1)));
      if(i===0){
        await page.locator('#live-continue').waitFor();
        await checkLayout('saved');
      }
      if(i!==1){
        await receipt(savedId).getByRole('button',{name:'保留',exact:true}).click();
        await receipt(savedId).getByText('· 已保留').waitFor();
      }
    }
    const lastState = (await session()).state;
    await waitFor('The base did not settle', async () => {
      const [vx,vy,yaw] = (await session()).state.base_velocity;
      return Math.hypot(vx,vy) < .002 && Math.abs(yaw) < .5;
    });
    assert.equal(new Set(records.map(record => record.trajectory)).size, 3);
    assert.deepEqual(records[1].trajectory_metadata.metadata.initial_state,
      records[2].trajectory_metadata.metadata.initial_state);
    const excluded = records[1];
    assert.equal(await reviewRow(excluded.id).locator('select').inputValue(),'exclude');
    assert.equal(await trajectoryHash(excluded),originalHashes[1]);
    await reviewRow(excluded.id).getByRole('button',{name:'结束采集并回看',exact:true}).click();
    await waitFor('WSL session did not close', async () => (await session()) === null);
    await page.frameLocator('#review-replay').locator('body[data-replay-ready=true]').waitFor({timeout:60000});
    assert.match(await page.locator('#review-preview-title').innerText(),new RegExp(excluded.label.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')));
    assert.deepEqual(replayRequests,[excluded.id],'Closing and saving the latest segment must preserve the original replay target');
    assert.equal(await page.locator('#review-session').inputValue(),started.id);
    assert.equal(await receipt(records[2].id).count(),1,'Latest receipt must remain the third segment');
    await page.locator('#review-close-replay').click();
    await reviewRow(excluded.id).getByRole('button',{name:'回看',exact:true}).click();
    await page.frameLocator('#review-replay').locator('body[data-replay-ready=true]').waitFor({timeout:60000});
    assert.equal(replayRequests.length,1,'Opening a ready replay must reuse its existing file');
    assert.ok(await page.evaluate(()=>['review-preview-title','review-title'].includes(document.activeElement.id)),'Review handoff must place keyboard focus on the review target');
    let exported = null;
    if(process.env.SRTP_DESK_EXPORT !== '0'){
      await page.locator('#review-export-all').click();
      exported=await waitFor('Reviewed export did not finish', async()=>{
        const bundle=await get('/api/state');
        return bundle.records.find(record=>record.review_export?.session_id===started.id && record.status==='completed');
      },90000);
      assert.deepEqual(exported.review_export.records.map(record=>record.id), [records[0].id,records[2].id]);
      assert.equal(exported.results.dataset.episodes,2);
      assert.deepEqual(exported.review_export.records.map(record=>record.sha256),[originalHashes[0],originalHashes[2]]);
    }
    assert.deepEqual(errors, []);
    await page.locator('#shutdown').click();
    await page.waitForFunction(() => document.getElementById('connection').textContent.includes('已退出'));
    ownedSession=null;
    const evidence = {
      session:started.id, viewer:started.viewer_uri,
      preview_published_hz:Number(rate.toFixed(2)), control_hz:Number(controlRate.toFixed(2)),
      viewer_frames:[firstViewedFrame,lastViewedFrame],
      lease_stop_ms:lastState.lease_stop_ms, key_up_and_blur_zero_command:true,
      independent_stop_preserved_recording:true, pause_freezes_simulation_and_recording:true,
      push_to_grasp_switch_preserved_capture_guard:true,
      resume_requires_explicit_control:true, paused_save_retried:true,
      lease_expiry_and_no_resume:true, preview_renderer_stall_preserved_control:true,
      frozen_view_releases_control:true,
      base_settled_after_stop:true, inputs:'automated browser keys against real WSL simulation',
      records:records.map(({id,label,trajectory,trajectory_metadata}) =>
        ({id,label,trajectory,metadata:trajectory_metadata.metadata,frames:trajectory_metadata.frames})),
      keyboard_drag_while_moving:true, pause_preserved_camera:true, reset_restored_camera:true,
      same_reset_initial_state:true, save_failure_kept_recording:true, reopened_recording_without_control:true,
      excluded_episode_replayed:true, export_id:exported?.id || null,
      excluded_trajectory_sha256:originalHashes[1], dataset:exported?.results.dataset || null,
      ordered_export:exported?.review_export.records.map(({id,sha256})=>({id,sha256})) || null,
      layouts, latest_receipt_only:true, continuous_recording_actions:['stop_recording','record_next'],
      replay_cancel_preserved_recording:true,replay_save_failure_recoverable:true,
      replay_close_failure_recoverable:true,replay_target_preserved:excluded.id,ready_replay_reused:true,shutdown:true,
    };
    if (process.env.SRTP_DESK_EVIDENCE) {
      fs.writeFileSync(process.env.SRTP_DESK_EVIDENCE, JSON.stringify(evidence, null, 2) + '\n', {flag:'wx'});
    }
    console.log(JSON.stringify(evidence));
  } finally {
    await browser.close();
    // A failed browser check must not leave an owned capture running.
    try {
      const current=ownedSession ? await session() : null;
      if (ownedSession && (!current || current.id === ownedSession)) {
        const headers = {'Content-Type':'application/json','X-SRTP-Desk':'1'};
        let closed=!current;
        if(current){
          const close = await fetch(url + '/api/live', {
            method:'POST', headers, body:JSON.stringify({action:'close',session_id:ownedSession}),
          });
          console.error('Acceptance cleanup:', await close.text());
          closed=close.ok;
        }
        if (closed && !(await session())) await fetch(url + '/api/shutdown', {method:'POST',headers,body:'{}'});
      }
    } catch {}
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
