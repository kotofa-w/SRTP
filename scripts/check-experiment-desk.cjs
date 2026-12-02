const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

const url = 'http://127.0.0.1:48766';
const evidencePath = process.env.SRTP_DESK_EVIDENCE;
const screenshotPath = process.env.SRTP_DESK_SCREENSHOT;
const reopenId = process.env.SRTP_DESK_REOPEN;
const usageCheck = process.env.SRTP_DESK_USAGE === '1';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function waitForDesk() {
  for (let attempt = 0; attempt < 80; attempt++) {
    try {
      if ((await fetch(url + '/api/identity', {signal: AbortSignal.timeout(1000)})).ok) return;
    } catch {}
    await delay(500);
  }
  throw new Error('The launcher did not bring up the desk');
}

async function evaluate(page) {
  const selected = await page.locator('#record-select').inputValue();
  const state = await (await page.request.get(url + '/api/state')).json();
  return state.records.find(record => record.id === selected);
}

async function waitForResult(page, action, timeout = 120000) {
  const accepted = page.waitForResponse(response =>
    response.url().endsWith('/api/run') && response.request().method() === 'POST');
  await page.locator(action).click();
  const result = await (await accepted).json();
  assert.ok(result.id, result.error);
  await page.waitForFunction(({id, needsEvaluation}) => {
    const selected = document.getElementById('record-select').value;
    const status = document.getElementById('record-status').textContent;
    const metrics = document.getElementById('result-metrics').textContent;
    return selected === id && (/失败/.test(status) ||
        (/评价已完成|轨迹已保存|模型可下载/.test(status) &&
          (!needsEvaluation || metrics.includes('评价帧数'))));
  }, {id: result.id, needsEvaluation: action === '#run-evaluate'}, {timeout});
  const record = await evaluate(page);
  assert.equal(record.status, 'completed', record.error);
  return record;
}

function writeEvidence(evidence) {
  if (!evidencePath) return;
  fs.mkdirSync(require('node:path').dirname(evidencePath), {recursive:true});
  fs.writeFileSync(evidencePath, JSON.stringify(evidence, null, 2) + '\n', {flag:'wx'});
}

async function checkUsage(page) {
  await page.locator('#experiment-advanced > summary').click();
  assert.equal(await page.locator('#episodes tr').count(), 3);
  assert.match(await page.locator('#episodes tr').first().innerText(), /6\.55\s+0\.16\s+达到/);
  assert.equal(await page.locator('#artifact-details').getAttribute('open'), null);
  const savedMinute = new Date().getSeconds();
  if (savedMinute > 40) await delay((61 - savedMinute) * 1000);
  const trials = [];
  for (let i = 0; i < 2; i++) {
    await page.locator('#record-select').selectOption('');
    assert.equal(await page.locator('#seed').inputValue(), '0');
    await page.locator('#seed').fill('15');
    await page.locator('#trial-seconds').fill('2');
    const capture = await waitForResult(page, '#run-trial');
    assert.match(capture.label, /键盘采集 \d{4}-\d{2}-\d{2} \d{2}:\d{2}/);
    const savedLabel = capture.saved_at.slice(0,16).replace('T',' ');
    assert.ok(capture.label.includes(savedLabel));
    assert.match(capture.trajectory, new RegExp(`trial-${capture.capture_stamp}-\\d+/trajectory\\.npz$`));
    assert.equal(capture.trajectory_metadata.metadata.key_event_count, 0);
    assert.match(await page.locator('#next-step').innerText(), /下一步可评价/);
    trials.push(capture);
  }
  const [first, second] = trials;
  assert.equal(first.capture_stamp, second.capture_stamp);
  assert.equal(second.capture_sequence, first.capture_sequence + 1);
  assert.notEqual(first.trajectory, second.trajectory);
  await page.reload();
  await page.waitForFunction(id => document.getElementById('record-select').value === id, second.id);
  await page.locator('#experiment-advanced > summary').click();
  assert.match(await page.locator('#record-status').innerText(), /轨迹已保存/);
  assert.equal(await page.locator('#seed').inputValue(), '15');
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('#artifacts').getByRole('link', {name:'采集轨迹', exact:true}).click(),
  ]);
  assert.equal(download.suggestedFilename(),
    `trajectory-${second.capture_stamp}-${String(second.capture_sequence).padStart(2, '0')}.npz`);
  assert.equal(await download.failure(), null);
  const reported = await waitForResult(page, '#run-evaluate');
  assert.equal(reported.id, second.id);
  assert.match(await page.locator('#record-status').innerText(), /评价已完成/);
  assert.match(await page.locator('#episodes tr').innerText(), /未达到/);
  assert.match(await page.locator('#next-step').innerText(), /导出数据集并训练/);
  const folder = page.waitForResponse(response => response.url().endsWith('/api/open-folder'));
  await page.locator('#open-folder').click();
  assert.deepEqual(await (await folder).json(), {opened:true});
  await page.locator('#copy-parameters').click();
  assert.equal(await page.locator('#record-select').inputValue(), '');
  assert.equal(await page.locator('#trajectory-select').inputValue(), second.trajectory);
  assert.equal(await page.locator('#seed').inputValue(), '15');
  await page.locator('#record-select').selectOption(first.id);
  await page.locator('#record-select').selectOption('');
  assert.equal(await page.locator('#seed').inputValue(), '0');
  assert.equal(await page.locator('#trial-seconds').inputValue(), '30');
  return {
    capture_minute:first.capture_stamp,
    captures:trials.map(({id,label,saved_at,trajectory,capture_sequence}) =>
      ({id,label,saved_at,trajectory,capture_sequence})),
    distinct_physical_paths:true,
    restored_selection:true,
    downloaded_filename:download.suggestedFilename(),
    same_record_evaluation:reported.id,
    folder_open_request:true,
    new_parameters_reset:true,
    explicit_copy_parameters_and_trajectory:true,
    per_episode_results:true,
  };
}

async function main() {
  await waitForDesk();
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  const errors = [];
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1030}, acceptDownloads: true});
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(url);
    await page.waitForFunction(() => document.getElementById('connection').textContent.includes('本地服务已连接'));
    if (reopenId) {
      await page.locator('#record-select').selectOption(reopenId);
      assert.match(await page.locator('#result-metrics').innerText(), /0\.155199/);
      const firstLinks = await page.locator('#artifacts a').allTextContents();
      assert.deepEqual(firstLinks.slice(0, 3), ['评价报告', 'BC 模型', '训练报告']);
      const [reportTab] = await Promise.all([
        page.waitForEvent('popup'),
        page.locator('#artifacts').getByRole('link', {name:'评价报告', exact:true}).click(),
      ]);
      await reportTab.waitForLoadState();
      assert.match(await reportTab.locator('body').innerText(), /planar_target_count/);
      await reportTab.close();
      const badOrigin = await page.request.post(url + '/api/shutdown', {
        data:{}, headers:{Origin:'http://other.invalid','X-SRTP-Desk':'1'}
      });
      assert.equal(badOrigin.status(), 403);
      let usage;
      if (usageCheck) usage = await checkUsage(page);
      if (screenshotPath) await page.screenshot({path:screenshotPath, fullPage:true});
      await page.locator('#shutdown').click();
      await page.waitForFunction(() => document.getElementById('connection').textContent.includes('已退出'));
      assert.deepEqual(errors, []);
      if (usage) writeEvidence({existing_record:reopenId, ...usage, shutdown_via_page:true, browser_errors:errors});
      console.log('Reopen acceptance passed:', reopenId);
      return;
    }
    await page.locator('#record-select').selectOption('');
    await page.locator('#trajectory-select').selectOption('scripted-collection/demonstrations.npz');
    assert.match(await page.locator('#trajectory-info').innerText(), /脚本轨迹/);
    const job = await waitForResult(page, '#run-pipeline');
    const results = job.results;
    assert.equal(job.source, 'scripted');
    assert.equal(job.scene, 'push');
    assert.equal(results.evaluation.planar_target_count, 3);
    assert.equal(results.evaluation.physical_contact_verified, null);
    assert.equal(results.dataset.frames, 702);
    assert.equal(results.dataset.source, 'scripted');
    assert.equal(results.dataset.readback_matches, true);
    assert.equal(results.dataset.uploaded, false);
    assert.equal(results.training.dataset, results.dataset.roundtrip_npz);
    assert.equal(results.training.device, 'cuda');
    assert.equal(results.training.gpu_verified, true);
    assert.equal(results.training.steps, 200);
    assert.equal(results.training.reload_verified, true);
    const report = await page.locator('#artifacts').getByRole('link', {name:'评价报告', exact:true}).getAttribute('href');
    const reportResponse = await page.request.get(report);
    assert.match(reportResponse.headers()['content-type'], /^application\/json/);
    const reportValue = await reportResponse.json();
    assert.equal(reportValue.dataset_sha256, '2f459899b96f24ad7e5fdf95d58d6c5be29b4eccb7bd6330ba3dde28ec4de546');
    const [model] = await Promise.all([
      page.waitForEvent('download'),
      page.locator('#artifacts').getByRole('link', {name:'BC 模型',exact:true}).click(),
    ]);
    assert.equal(model.suggestedFilename(), 'bc_model.pt');
    assert.equal(await model.failure(), null);
    await page.reload();
    await page.locator('#record-select').selectOption(job.id);
    assert.match(await page.locator('#record-summary').innerText(), /脚本轨迹/);
    if (screenshotPath) await page.screenshot({path:screenshotPath, fullPage:true});
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    const resume = await page.request.post(url + '/api/run', {
      data:{action:'pipeline',record_id:job.id}, headers:{'X-SRTP-Desk':'1'}
    });
    assert.equal((await resume.json()).id, job.id);
    await page.waitForFunction(async () => !(await (await fetch('/api/state')).json()).busy);
    assert.deepEqual((await evaluate(page)).files, job.files);
    await page.locator('#record-select').selectOption('');
    await page.locator('#experiment-advanced > summary').click();
    await page.locator('#trial-seconds').fill('4');
    const trial = await waitForResult(page, '#run-trial');
    assert.equal(trial.source, 'keyboard');
    assert.equal(trial.trajectory_metadata.metadata.operator_verified, false);
    assert.equal(trial.trajectory_metadata.metadata.termination, 'time_limit');
    assert.equal(trial.trajectory_metadata.metadata.key_event_count, 0);
    const assessedTrial = await waitForResult(page, '#run-evaluate');
    assert.equal(assessedTrial.id, trial.id);
    assert.equal(assessedTrial.results.evaluation.source, 'keyboard');
    assert.equal(assessedTrial.results.evaluation.planar_target_count, 0);
    assert.deepEqual(errors, []);
    await page.locator('#shutdown').click();
    await page.waitForFunction(() => document.getElementById('connection').textContent.includes('已退出'));
    const evidence = {
      launch: 'Windows .cmd via native file association',
      browser: 'Microsoft Edge / Playwright',
      record: job.id,
      trajectory: {path:job.trajectory, scene:job.scene, source:job.source, sha256:reportValue.dataset_sha256},
      evaluation: {episodes:results.evaluation.episode_count, planar_target_met:3, physical_contact_verified:null},
      export: results.dataset,
      training: results.training,
      attachments: {report_opened:true, model_downloaded:true, files:job.files},
      reopen_record: true,
      resume_reused_completed_steps: true,
      mobile_no_horizontal_overflow: true,
      bounded_trial: {id:trial.id, ...trial.trajectory_metadata.metadata, same_record_evaluate:true},
      shutdown_via_page: true,
      browser_errors: errors,
    };
    writeEvidence(evidence);
    console.log('Browser acceptance passed:', job.id, trial.id);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
