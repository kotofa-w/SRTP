const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('playwright');

const url = 'http://127.0.0.1:48766';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const get = async path => (await fetch(url + path)).json();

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
    (await get('/api/identity')).version >= 2, 40000);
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
    let linkLost = false;
    await page.route('**/api/live', route => {
      const request = route.request();
      if (linkLost && request.method() === 'POST' &&
          ['input','release'].includes(request.postDataJSON().action)) return route.abort();
      return route.continue();
    });
    async function acquire() {
      await page.locator('#live-acquire').click();
      await waitFor('No controller lease', async () => (await session()).state.controller);
      await page.waitForFunction(() =>
        document.getElementById('live-control-zone').dataset.controlled === 'true');
    }
    for (let i = 0; i < 3; i++) {
      if (i > 0) {
        const previous = (await session()).state.frame;
        await page.locator('#live-reset').click();
        await waitFor('Reset did not retain the session frame sequence', async () => {
          const state = (await session()).state;
          return state.frame > previous && state.last_stop === 'reset';
        });
      }
      await page.locator('#live-start-recording').click();
      await waitFor('Recording did not start', async () => (await session()).state.phase === 'recording');
      await acquire();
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
      assert.equal((await fetch(url + record.artifacts.find(item => item.label === '采集轨迹').url)).status, 200);
      records.push(record);
    }
    const lastState = (await session()).state;
    await waitFor('The base did not settle', async () => {
      const [vx,vy,yaw] = (await session()).state.base_velocity;
      return Math.hypot(vx,vy) < .002 && Math.abs(yaw) < .5;
    });
    assert.equal(new Set(records.map(record => record.trajectory)).size, 3);
    await page.locator('#live-saved li').nth(2).waitFor();
    assert.equal(await page.locator('#live-saved li').count(), 3);
    await page.locator('#live-close').click();
    await waitFor('WSL session did not close', async () => (await session()) === null);
    await page.locator('#record-select').selectOption(records.at(-1).id);
    await page.locator('#run-evaluate').click();
    await page.locator('#episodes tr').waitFor();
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
      opened_same_record_evaluation:true, shutdown:true,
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
