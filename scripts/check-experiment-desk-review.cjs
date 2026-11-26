const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

const origin = 'http://127.0.0.1:48766';
const headers = {'Content-Type':'application/json', 'X-SRTP-Desk':'1'};
const {session, records} = JSON.parse(fs.readFileSync(
  'evidence/lekiwi/experiment-desk-live-20261126/acceptance.json', 'utf8'
));
const wanted = [records[0].id, records[2].id];
const excluded = records[1].id;
const trainBatch = process.env.SRTP_DESK_TRAIN_BATCH;
const get = async path => (await fetch(origin + path)).json();
const post = (path, data) => fetch(origin + path, {
  method:'POST', headers, body:JSON.stringify(data),
});

async function until(message, check, timeout = 90000) {
  const end = Date.now() + timeout;
  while(Date.now() < end){
    try{
      const value = await check();
      if(value) return value;
    }catch{}
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error(message);
}

const readSession = async () => (await get('/api/review')).sessions.find(item => item.id === session);

async function verifyTraining(browser, page, errors) {
  const getRecord = async () => (await get('/api/state')).records.find(item => item.id === trainBatch);
  const original = await getRecord();
  assert.equal(original.results.dataset.episodes,2);
  const originalExport = JSON.parse(fs.readFileSync(
    'evidence/lekiwi/experiment-desk-review-20261126/acceptance.json', 'utf8'
  )).dataset;
  assert.equal(original.results.dataset.root,originalExport.root);
  if(original.status !== 'running' && !original.results.training){
    const accepted = page.waitForResponse(res =>
      res.url().endsWith('/api/run') && res.request().postDataJSON()?.record_id === trainBatch);
    await page.locator(`[data-train-record="${trainBatch}"]`).click();
    const started = await accepted;
    assert.equal(started.status(),202);
    assert.equal((await started.json()).id,trainBatch);
  }
  await page.close();
  const reopened = await browser.newPage();
  reopened.on('pageerror', error => errors.push(error.message));
  await reopened.goto(origin);
  const record = await until('Reviewed batch training did not finish', async () => {
    const current = await getRecord();
    return (current.status === 'failed' ||
      (current.status === 'completed' && current.results.training)) && current;
  },120000);
  assert.equal(record.status,'completed',record.error);
  const {evaluation,training,dataset} = record.results;
  assert.equal(evaluation.episode_count,2);
  assert.equal(evaluation.frames,75);
  assert.equal(training.device,'cuda');
  assert.equal(training.gpu_verified,true);
  assert.equal(training.steps,200);
  assert.equal(training.reload_verified,true);
  assert.equal(training.dataset,original.results.dataset.roundtrip_npz);
  assert.equal(dataset.root,original.results.dataset.root);
  assert.equal(record.files.dataset,original.files.dataset);
  assert.equal(record.files.batch_report,original.files.batch_report);
  const row = reopened.locator(`#review-exports li[data-export-id="${trainBatch}"]`);
  const model = row.getByRole('link',{name:'BC 模型',exact:true});
  await model.waitFor();
  const weights = await fetch(await model.getAttribute('href'));
  assert.equal(weights.status,200);
  assert.ok((await weights.arrayBuffer()).byteLength > 0);
  await row.getByRole('link',{name:'训练报告',exact:true}).waitFor();
  assert.match(await row.innerText(),/模型可下载/);
  await until('Reviewed training slot still active', async () => !(await get('/api/review')).busy);
  assert.deepEqual(errors,[]);
  assert.ok((await post('/api/shutdown',{})).ok);
  const evidence = {batch_id:trainBatch, episodes:2, frames:75, evaluation, training,
    dataset_reused:true, browser_reopened:true, model_link_verified:true, shutdown:true};
  if(process.env.SRTP_DESK_REVIEW_EVIDENCE){
    fs.writeFileSync(process.env.SRTP_DESK_REVIEW_EVIDENCE,JSON.stringify(evidence,null,2)+'\n',{flag:'wx'});
  }
  console.log(JSON.stringify(evidence));
}

async function run() {
  await until('Updated desk did not start', async () =>
    (await get('/api/identity')).version >= (trainBatch ? 4 : 3), 45000);
  const browser = await chromium.launch({channel:'msedge',headless:true,args:['--enable-unsafe-webgpu']});
  const page = await browser.newPage({viewport:{width:1440,height:1050}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.goto(origin);
    if(trainBatch){
      await verifyTraining(browser,page,errors);
      return;
    }
    await page.locator('#review-session').selectOption(session);
    const row = id => page.locator(`#review-rows tr[data-record-id="${id}"]`);
    for(const [id, status] of [[wanted[0],'keep'],[excluded,'exclude'],[wanted[1],'keep']]){
      await row(id).locator('select').selectOption(status);
      await until('Review decision was not saved', async () =>
        (await readSession()).records.find(item => item.id === id)?.review === status);
    }
    assert.equal(await row(excluded).locator('input[type=checkbox]').isDisabled(), true);
    await row(wanted[0]).getByRole('button', {name:/回看/}).click();
    const replayBody = page.frameLocator('#review-replay').locator('body');
    await replayBody.locator('canvas').waitFor({timeout:60000});
    await page.locator('#review-replay').scrollIntoViewIfNeeded();
    await page.frameLocator('#review-replay').locator('body[data-replay-ready="true"]')
      .waitFor({timeout:60000});
    if(process.env.SRTP_DESK_REVIEW_SCREENSHOT){
      await page.locator('#review-replay').screenshot({path:process.env.SRTP_DESK_REVIEW_SCREENSHOT});
    }
    if(process.env.SRTP_DESK_REVIEW_REPLAY_ONLY){
      assert.deepEqual(errors,[]);
      assert.ok((await post('/api/shutdown',{})).ok);
      console.log('Updated replay displayed and the desk shut down.');
      return;
    }
    await page.reload();
    await page.locator('#review-session').selectOption(session);
    assert.equal(await row(excluded).locator('select').inputValue(), 'exclude');
    const denied = await post('/api/review',{action:'export',session_id:session,record_ids:[wanted[0],excluded]});
    assert.equal(denied.status,400);
    for(const id of wanted) await row(id).locator('input[type=checkbox]').check();
    const response = page.waitForResponse(res =>
      res.url().endsWith('/api/review') && res.request().postDataJSON()?.action === 'export');
    await page.locator('#review-export').click();
    const {id} = await (await response).json();
    assert.ok(id);
    const finished = await until('Batch export did not finish', async()=>{
      const item = (await get('/api/review')).exports.find(job => job.id === id);
      return item && item.status !== 'running' && item;
    });
    assert.equal(finished.status, 'completed', finished.error);
    const report = async label => get(finished.artifacts.find(artifact => artifact.label === label).url);
    const batch = await report('回合选集与来源');
    const dataset = await report('数据集导出报告');
    assert.equal(batch.episodes, 2);
    assert.deepEqual(batch.records.map(record => record.id), wanted);
    assert.deepEqual(batch.records.map(record => [record.frame_start,record.frame_stop]), [[0,26],[26,75]]);
    assert.equal(dataset.frames,75);
    assert.equal(dataset.episodes,2);
    assert.equal(dataset.readback_matches,true);
    assert.equal(dataset.uploaded,false);
    assert.equal((await readSession()).records.length,3);
    assert.deepEqual(errors,[]);
    const evidence = {
      source_session:session, replay_record:wanted[0], replay_rendered:true,
      excluded_id:excluded, rejected_excluded_input:true, original_records_retained:true,
      batch_id:id, selected_order:wanted,
      frames:batch.frames, episodes:batch.episodes, readback:batch.readback_features,
      original_sources:batch.records.map(({id,source,sha256,frame_start,frame_stop}) =>
        ({id,source,sha256,frame_start,frame_stop})),
      dataset,
    };
    if(process.env.SRTP_DESK_REVIEW_EVIDENCE){
      fs.writeFileSync(process.env.SRTP_DESK_REVIEW_EVIDENCE,JSON.stringify(evidence,null,2)+'\n',{flag:'wx'});
    }
    console.log(JSON.stringify(evidence));
  } finally {
    await browser.close();
  }
}

run().catch(error=>{console.error(error);process.exitCode=1;});
