const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('playwright');

const url = 'http://127.0.0.1:48766';
const state = async () => (await (await fetch(url + '/api/live')).json()).session?.state;
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const [label, output] = process.argv.slice(2);
  assert.ok(label && output, 'Provide a run label and a new JSON output path');
  assert.equal(await state(), undefined, 'Close the existing simulation first');
  const browser = await chromium.launch({
    channel:'msedge', headless: process.env.SRTP_DESK_HEADED !== '1', args:['--enable-unsafe-webgpu'],
  });
  const page = await browser.newPage({viewport:{width:1440,height:1100}});
  page.on('pageerror', error => console.error('Browser:', error.message));
  page.on('requestfailed', request => console.error('Request:', request.url(), request.failure()?.errorText));
  let opened = false;
  try {
    await page.addInitScript(() => {
      if (self !== top) return;
      const events = window.latency = {keys:[], sent:[], applied:[], viewed:[]};
      const now = () => performance.now();
      const fetchLocal = fetch.bind(window);
      const traced = new Set();
      function trace(state) {
        const input = state?.applied_input;
        if (input && !traced.has(input.seq)) {
          traced.add(input.seq);
          events.applied.push({...input, observed:now()});
        }
      }
      window.fetch = async (path, options) => {
        const request = path === '/api/live' && options?.body && JSON.parse(options.body);
        const entry = request?.action === 'input' && {...request, sent:now()};
        if (entry) events.sent.push(entry);
        const response = await fetchLocal(path, options);
        if (entry) {
          const data = await response.clone().json();
          entry.ack = now();
          entry.ok = response.ok;
          trace(data.session?.state);
        }
        if (request?.action === 'heartbeat' && events.delayHeartbeat) {
          events.delayHeartbeat = false;
          const body = await response.text();
          events.heartbeatWaiting = true;
          await new Promise(resolve => setTimeout(resolve, 115));
          events.heartbeatWaiting = false;
          return new Response(body, {status:response.status});
        }
        return response;
      };
      for (const type of ['keydown','keyup']) {
        document.addEventListener(type, event => {
          if (event.target.id === 'live-control-zone') {
            events.keys.push({type,key:event.key,at:event.timeStamp});
          }
        }, true);
      }
      window.addEventListener('message', event => {
        if (event.data?.srtpPreview && Number.isFinite(event.data.frame)) {
          events.viewed.push({frame:event.data.frame, at:now()});
        }
      });
      window.pollPhysics = async function pollPhysics() {
        try {
          const data = await (await fetchLocal('/api/live')).json();
          trace(data.session?.state);
        } finally {
          setTimeout(pollPhysics, 12);
        }
      };
    });
    await page.goto(url);
    await page.locator('#live-open').click();
    opened = true;
    await page.frameLocator('#live-viewer iframe').locator('canvas').waitFor({timeout:45000});
    await page.locator('#live-acquire').click({timeout:45000});
    await page.waitForFunction(() => document.querySelector('#live-control-zone').dataset.controlled === 'true');
    await page.evaluate(() => { void window.pollPhysics(); });
    await pause(800);
    if (label === 'pixels') {
      await capturePixels(page, output);
      return;
    }
    const begin = await state(), start = performance.now();
    for (let i = 0; i < 30; i++) {
      for (const key of [i % 2 ? 's' : 'w', i % 2 ? 't' : 'g']) {
        await page.keyboard.down(key);
        await pause(80);
        await page.keyboard.up(key);
        await pause(260);
      }
    }
    const end = await state(), duration = (performance.now() - start) / 1000;
    const events = await page.evaluate(() => window.latency);
    assert.equal(events.keys.length, 120);
    const samples = events.keys.map((event, index) => {
      const next = events.keys[index + 1]?.at ?? Infinity;
      const down = event.type === 'keydown';
      const request = events.sent.find(({sent,keys}) =>
        sent >= event.at && sent < (down ? events.keys[index + 2]?.at ?? Infinity : next) &&
        (down ? keys.includes(event.key) : !keys.length));
      const match = request && events.applied.find(({seq}) => seq === request.seq);
      const view = match && events.viewed.find(({frame}) => frame >= match.frame);
      return {key:event.key, down, ...match, hold_ms:down ? next - event.at : undefined,
        key_to_send_ms:request && request.sent - event.at,
        key_to_ack_ms:request && request.ack - event.at,
        key_to_step_observed_ms:match && match.observed - event.at,
        key_to_view_timeline_ms:view && view.at - event.at};
    });
    const frameGaps = events.viewed.slice(1).map((frame,i) => frame.at - events.viewed[i].at);
    const evidence = {label, browser:browser.version(),
      headless:process.env.SRTP_DESK_HEADED !== '1', session:(await (await fetch(url + '/api/live')).json()).session.id,
      control_hz:(end.frame - begin.frame) / duration,
      published_hz:(end.preview_publications - begin.preview_publications) / duration,
      timeline_max_gap_ms:Math.max(...frameGaps), timeline_gaps_over_150_ms:frameGaps.filter(ms => ms > 150).length,
      samples};
    if (label === 'fixed-10ms') evidence.regressions = await verifyInput(page);
    fs.writeFileSync(output, JSON.stringify(evidence, null, 2) + '\n', {flag:'wx'});
  } catch (error) {
    console.error(await page.evaluate(() => ({
      error:document.querySelector('#live-error')?.textContent,
      telemetry:document.querySelector('#live-telemetry')?.textContent,
      frame:document.querySelector('#live-viewer')?.dataset.displayedFrame,
      messages:window.latency?.viewed.length,
    })).catch(() => ({})));
    throw error;
  } finally {
    await browser.close();
    const headers = {'Content-Type':'application/json','X-SRTP-Desk':'1'};
    if (opened && await state()) {
      const response = await fetch(url + '/api/live', {method:'POST',headers,body:'{"action":"close"}'});
      assert.ok(response.ok, await response.text());
    }
    await fetch(url + '/api/shutdown', {method:'POST',headers,body:'{}'});
  }
}

async function capturePixels(page, directory) {
  fs.mkdirSync(directory);
  const origin = await page.evaluate(() => {
    const marker = document.createElement('span');
    marker.style.cssText = 'position:absolute;top:8px;left:8px;background:#ffe160;color:#111;padding:5px;pointer-events:none';
    const viewer = document.querySelector('#live-viewer');
    viewer.append(marker);
    marker.textContent = 'READY';
    for (const type of ['keydown','keyup']) {
      document.querySelector('#live-control-zone').addEventListener(type, event => {
        marker.textContent = `${event.key.toUpperCase()} ${type} ${event.timeStamp.toFixed(1)} ms`;
      }, true);
    }
    return performance.timeOrigin;
  });
  const protocol = await page.context().newCDPSession(page);
  const frames = [];
  protocol.on('Page.screencastFrame', ({data,metadata,sessionId}) => {
    void protocol.send('Page.screencastFrameAck', {sessionId}).catch(() => {});
    const name = String(frames.length).padStart(4, '0') + '.jpg';
    frames.push({name, at_ms:metadata.timestamp * 1000 - origin});
    fs.writeFileSync(directory + '/' + name, Buffer.from(data, 'base64'));
  });
  await protocol.send('Page.startScreencast', {format:'jpeg',quality:82,maxWidth:1440,maxHeight:1100});
  await pause(350);
  for (const key of ['w','g','s','t']) {
    await page.keyboard.down(key);
    await pause(85);
    await page.keyboard.up(key);
    await pause(450);
  }
  await protocol.send('Page.stopScreencast');
  const events = await page.evaluate(() => window.latency);
  fs.writeFileSync(directory + '/frames.json', JSON.stringify({frames, events}));
}

async function verifyInput(page) {
  await page.evaluate(() => { window.latency.delayHeartbeat = true; });
  await page.waitForFunction(() => window.latency.heartbeatWaiting, null, {timeout:2500});
  const from = await page.evaluate(() => window.latency.applied.length);
  await page.keyboard.down('w');
  await pause(80);
  await page.keyboard.up('w');
  const releaseDuringHeartbeat = await page.evaluate(() => window.latency.heartbeatWaiting);
  await page.keyboard.down('d');
  await pause(80);
  await page.keyboard.up('d');
  await page.waitForFunction(from => window.latency.applied.length >= from + 4, from, {timeout:5000});
  const changes = await page.evaluate(from => window.latency.applied.slice(from), from);
  assert.deepEqual(changes.map(event => event.keys), [['w'],[],['d'],[]]);
  assert.ok(changes[0].base_command[0] > 0);
  assert.ok(changes[2].base_command[1] !== 0);
  assert.ok(changes.at(-1).base_command.every(value => value === 0));
  const owner = (await state()).controller;
  const response = await fetch(url + '/api/live', {
    method:'POST', headers:{'Content-Type':'application/json','X-SRTP-Desk':'1'},
    body:JSON.stringify({action:'input',owner,seq:1e6,keys:['w'],expires_at_ms:Date.now()-10}),
  });
  assert.equal(response.status, 400);
  await page.locator('#live-control-zone').dispatchEvent('keydown', {key:'w',code:'KeyW',isComposing:true});
  await page.locator('#live-control-zone').dispatchEvent('compositionstart');
  await page.waitForFunction(() => document.querySelector('#live-control-zone').dataset.controlled === 'false');
  assert.equal(await page.evaluate(() => window.latency.applied.length), from + 4);
  assert.ok(releaseDuringHeartbeat, 'Short press did not overlap the delayed heartbeat');
  return {heartbeat_response_delayed_ms:115, ordered_turn:changes, expired_input_status:400,
    composing_ignored_and_released:true};
}

main().catch(error => { console.error(error); process.exitCode = 1; });
