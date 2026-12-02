const assert = require('node:assert/strict');
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const { chromium } = require('playwright');

const url = 'http://127.0.0.1:48766';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const get = async path => (await fetch(url + path)).json();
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

async function main() {
  await waitFor('Updated Windows launcher unavailable', async () =>
    (await get('/api/identity')).version >= 6, 40000);
  const browser = await chromium.launch({
    channel: 'msedge', headless: true, args: ['--enable-unsafe-webgpu'],
  });
  const errors = [];
  let ownedSession = null;
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1100}});
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => {
      const schedule = requestAnimationFrame.bind(window);
      window.requestAnimationFrame = callback => schedule(function deliver(time) {
        if (window.srtpTestFreeze) schedule(deliver);
        else callback(time);
      });
    });
    await page.goto(url);
    assert.equal(await session(), null, 'Close the existing session before testing');
    await page.locator('#live-open').click();
    const started = await waitFor('WSL session did not open', session, 45000);
    ownedSession = started.id;
    await page.frameLocator('#live-viewer iframe').locator('canvas').waitFor({timeout:45000});
    await waitFor('Rerun never enabled the controls', () => page.locator('#live-acquire').isEnabled(), 45000);
    if (process.env.SRTP_DESK_SCREENSHOT) {
      await page.screenshot({path:process.env.SRTP_DESK_SCREENSHOT});
    }
    const begin = Date.now(), firstFrame = (await session()).state;
    const firstViewedFrame = Number(await page.locator('#live-viewer').getAttribute('data-displayed-frame'));
    await delay(2000);
    const lastFrame = (await session()).state;
    const seconds = (Date.now() - begin) / 1000;
    const rate = (lastFrame.render_frame - firstFrame.render_frame) / 2 / seconds;
    const controlRate = (lastFrame.frame - firstFrame.frame) / seconds;
    const lastViewedFrame = Number(await page.locator('#live-viewer').getAttribute('data-displayed-frame'));
    assert.ok(lastViewedFrame - firstViewedFrame >= 30, 'Browser timeline did not advance');
    assert.ok(rate >= 13, `Rerun publication rate only ${rate}`);
    assert.ok(controlRate >= 26, `Physics control rate only ${controlRate}`);

    const records = [];
    let linkLost = false, rejectSave = false, rejectAcquire = false;
    await page.route('**/api/live', route => {
      const request = route.request();
      if (request.method() === 'POST') {
        const {action} = request.postDataJSON();
        if ((rejectSave && action === 'stop_recording') || (rejectAcquire && action === 'acquire')) {
          return route.fulfill({status:400,json:{error:'验收注入失败'}});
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
      if(i>0) assert.ok((await session()).state.frame>=previous);
      if(i===2){
        await page.getByText('本段已开始录制。请重新取得控制，或停止并保存。验收注入失败').waitFor();
        assert.equal((await session()).state.controller,null);
        rejectAcquire=false;
        await page.reload();
        await page.getByText('正在录制',{exact:true}).waitFor();
        assert.equal(await page.locator('#live-control-zone').getAttribute('data-controlled'),'false');
        await page.locator('#live-acquire').click();
      }
      await waitForControl();
      await page.keyboard.down('w');
      await waitFor('W key did not move the real simulator', async () => {
        const state = (await session()).state;
        return state.base_command[0] > 0 && state.base_velocity[0] > .003;
      });
      if (i === 0) {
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
        await page.evaluate(() => {
          document.querySelector('#live-viewer iframe').contentWindow.srtpTestFreeze = true;
        });
        try {
          await waitFor('Frozen Rerun view did not release motion', async () => {
            const state = (await session()).state;
            return !state.controller && state.last_stop === 'focus' &&
              state.base_command.every(value => value === 0);
          });
        } finally {
          await page.evaluate(() => {
            document.querySelector('#live-viewer iframe').contentWindow.srtpTestFreeze = false;
          });
        }
        await page.keyboard.up('w');
      }
      if(i===0){
        rejectSave=true;
        await page.locator('#live-stop-recording').click();
        await page.locator('#live-error').getByText('验收注入失败').waitFor();
        assert.equal((await session()).state.phase,'recording');
        assert.equal((await session()).record_id,null);
        assert.ok(await page.locator('#live-record-next').isDisabled());
        rejectSave=false;
      }
      await page.locator('#live-stop-recording').click();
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
      assert.ok(record.trajectory_metadata.metadata.key_event_count > 0);
      assert.match(record.trajectory, /\/trial-\d{8}-\d{4}-\d+\/trajectory\.npz$/);
      originalHashes.push(await trajectoryHash(record));
      records.push(record);
      assert.match(await receipt(savedId).innerText(), /秒.*帧.*次按键/);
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
    await receipt(excluded.id).getByText('· 已排除').waitFor();
    await receipt(excluded.id).getByRole('button',{name:'回看',exact:true}).click();
    await page.locator('#review-error').getByText(/已定位本回合/).waitFor();
    assert.equal(await reviewRow(excluded.id).locator('select').inputValue(),'exclude');
    assert.equal(await trajectoryHash(excluded),originalHashes[1]);
    await page.locator('#live-saved li').nth(2).waitFor();
    assert.equal(await page.locator('#live-saved li').count(), 3);
    await page.locator('#live-close').click();
    await waitFor('WSL session did not close', async () => (await session()) === null);
    await receipt(excluded.id).getByRole('button',{name:'回看',exact:true}).click();
    await page.frameLocator('#review-replay').locator('body[data-replay-ready=true]').waitFor({timeout:60000});
    await page.locator('#review-select-kept').click();
    await page.locator('#review-export').click();
    const exported=await waitFor('Reviewed export did not finish', async()=>{
      const bundle=await get('/api/state');
      return bundle.records.find(record=>record.review_export?.session_id===started.id && record.status==='completed');
    },90000);
    assert.deepEqual(exported.review_export.records.map(record=>record.id), [records[0].id,records[2].id]);
    assert.equal(exported.results.dataset.episodes,2);
    assert.deepEqual(exported.review_export.records.map(record=>record.sha256),[originalHashes[0],originalHashes[2]]);
    assert.deepEqual(errors, []);
    await page.locator('#shutdown').click();
    await page.waitForFunction(() => document.getElementById('connection').textContent.includes('已退出'));
    const evidence = {
      session:started.id, viewer:started.viewer_uri,
      preview_published_hz:Number(rate.toFixed(2)), control_hz:Number(controlRate.toFixed(2)),
      viewer_frames:[firstViewedFrame,lastViewedFrame],
      lease_stop_ms:lastState.lease_stop_ms, key_up_and_blur_zero_command:true,
      lease_expiry_and_no_resume:true, frozen_view_releases_control:true,
      base_settled_after_stop:true, inputs:'automated browser keys against real WSL simulation',
      records:records.map(({id,label,trajectory,trajectory_metadata}) =>
        ({id,label,trajectory,metadata:trajectory_metadata.metadata,frames:trajectory_metadata.frames})),
      same_reset_initial_state:true, save_failure_kept_recording:true, reopened_recording_without_control:true,
      excluded_episode_replayed:true, export_id:exported.id,
      excluded_trajectory_sha256:originalHashes[1], dataset:exported.results.dataset,
      ordered_export:exported.review_export.records.map(({id,sha256})=>({id,sha256})), shutdown:true,
    };
    if (process.env.SRTP_DESK_EVIDENCE) {
      fs.writeFileSync(process.env.SRTP_DESK_EVIDENCE, JSON.stringify(evidence, null, 2) + '\n', {flag:'wx'});
    }
    console.log(JSON.stringify(evidence));
  } finally {
    await browser.close();
    // A failed browser check must not leave an owned capture running.
    try {
      if (ownedSession && (await session())?.id === ownedSession) {
        const headers = {'Content-Type':'application/json','X-SRTP-Desk':'1'};
        const close = await fetch(url + '/api/live', {
          method:'POST', headers, body:JSON.stringify({action:'close'}),
        });
        console.error('Acceptance cleanup:', await close.text());
        if (close.ok) await fetch(url + '/api/shutdown', {method:'POST',headers,body:'{}'});
      }
    } catch {}
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
