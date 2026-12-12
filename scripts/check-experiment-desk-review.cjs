const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {chromium} = require('playwright');

const origin = 'http://127.0.0.1:48766';
const headers = {'Content-Type':'application/json', 'X-SRTP-Desk':'1'};
const sourceEvidence=process.env.SRTP_DESK_REVIEW_SOURCE || 'evidence/lekiwi/experiment-desk-ui-20261202/acceptance.json';
const {session, records} = JSON.parse(fs.readFileSync(sourceEvidence, 'utf8'));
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
  await row.locator('.export-toggle').click();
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
    (await get('/api/identity')).version >= (trainBatch ? 4 : 8), 45000);
  const browser = await chromium.launch({channel:'msedge',headless:process.env.SRTP_DESK_HEADED!=='1',args:['--enable-unsafe-webgpu']});
  const page = await browser.newPage({viewport:{width:1440,height:900}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.goto(origin);
    if(trainBatch){
      await verifyTraining(browser,page,errors);
      return;
    }
    await until('Capture session missing from review',async()=>Boolean(await readSession()));
    await page.waitForFunction(()=>document.querySelector('#review-session').value);
    const initialReview=await get('/api/review');
    const newest=initialReview.sessions.find(item=>item.id===initialReview.closed_session_id) ||
      initialReview.sessions.find(item=>item.id!==initialReview.active_session_id);
    assert.equal(await page.locator('#review-session').inputValue(),newest?.id || session);
    await page.locator('#review-session').selectOption(session);
    const row = id => page.locator(`#review-rows tr[data-record-id="${id}"]`);
    async function screenshot(name){
      const directory=process.env.SRTP_DESK_REVIEW_SCREENSHOT_DIR;
      if(directory){
        fs.mkdirSync(directory,{recursive:true});
        await page.locator(name==='review-export-result' ? '#experiment-panel' : '#review-panel').evaluate(element=>element.scrollIntoView({block:'start'}));
        await page.screenshot({path:path.join(directory,name+'.png')});
      }
    }
    const hashes={};
    const originals=(await get('/api/state')).records;
    for(const {id} of records){
      const record=originals.find(record=>record.id===id);
      assert.ok(record,`Missing original record ${id}`);
      const response=await fetch(origin+record.artifacts.find(artifact=>artifact.label==='采集轨迹').url);
      assert.equal(response.status,200);
      hashes[id]=createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex');
    }
    for(const [id, status] of [[wanted[0],'keep'],[excluded,'pending'],[wanted[1],'keep']]){
      await row(id).locator('select').selectOption(status);
      await until('Review decision was not saved', async () =>
        (await readSession()).records.find(item => item.id === id)?.review === status);
    }
    await page.locator('#review-counts').getByText('待审核 1 · 保留 2 · 排除 0',{exact:true}).waitFor();
    await row(excluded).locator('select').selectOption('exclude');
    await page.locator('#review-counts').getByText('待审核 0 · 保留 2 · 排除 1',{exact:true}).waitFor();
    assert.equal(await row(excluded).locator('input[type=checkbox]').isDisabled(), true);
    // Reuse the replay produced in Phase 1, without generating another file.
    assert.equal((await readSession()).records.find(record=>record.id===excluded).replay_state,'ready');
    await row(excluded).getByRole('button', {name:'回看',exact:true}).click();
    await page.frameLocator('#review-replay').locator('body[data-replay-ready="true"]').waitFor({timeout:60000});
    if(process.env.SRTP_DESK_REVIEW_SCREENSHOT){
      await page.locator('#review-replay').screenshot({path:process.env.SRTP_DESK_REVIEW_SCREENSHOT});
    }
    if(process.env.SRTP_DESK_REVIEW_REPLAY_ONLY){
      assert.deepEqual(errors,[]);
      assert.ok((await post('/api/shutdown',{})).ok);
      console.log('Updated replay displayed and the desk shut down.');
      return;
    }
    await page.locator('#review-close-replay').click();
    const navigation=[];
    for(const target of ['live-panel','review-panel','experiment-panel']){
      const link=page.locator(`a[href="#${target}"]`);
      await link.focus();await page.keyboard.press('Enter');
      await page.waitForFunction(id=>location.hash==='#'+id,target);
      assert.ok(await page.locator('#'+target).evaluate(element=>element===document.activeElement || element.contains(document.activeElement)),`Keyboard navigation did not focus ${target}`);
      navigation.push(target);
    }
    await page.goBack();
    assert.equal(await page.evaluate(()=>location.hash),'#review-panel');
    await page.waitForFunction(()=>document.querySelector('#review-panel').contains(document.activeElement));
    assert.ok(await page.locator('#review-panel').evaluate(element=>element===document.activeElement || element.contains(document.activeElement)),'Back navigation did not restore review focus');
    const alternative=(await get('/api/review')).sessions.find(item=>item.id!==session && item.records.length);
    assert.ok(alternative,'Need an existing older session to verify manual session persistence');
    await page.locator('#review-session').selectOption(alternative.id);
    await page.waitForTimeout(1800);
    assert.equal(await page.locator('#review-session').inputValue(),alternative.id,'Polling replaced a manually selected session');
    await page.locator('a[href="#experiment-panel"]').click();
    await page.locator('a[href="#review-panel"]').click();
    assert.equal(await page.locator('#review-session').inputValue(),alternative.id,'Anchor navigation replaced a manually selected session');
    await page.locator('#review-session').selectOption(session);
    const denied = await post('/api/review',{action:'export',session_id:session,record_ids:[wanted[0],excluded]});
    assert.equal(denied.status,400);
    let expandedCount=null;
    const exportPayloads=[];
    const trainingRequests=[];
    page.on('request',request=>{
      if(request.url().endsWith('/api/run') && request.method()==='POST' && request.postDataJSON()?.action==='pipeline') trainingRequests.push(request.postDataJSON());
    });
    let injectExport=true;
    await page.route('**/api/review',async route=>{
      const request=route.request();
      if(request.method()==='POST' && request.postDataJSON().action==='export'){
        exportPayloads.push(request.postDataJSON());
        if(injectExport) return route.fulfill({status:400,json:{error:'验收注入导出失败'}});
      }
      if(request.method()==='GET' && expandedCount!==null){
        const response=await route.fetch();const data=await response.json();
        const current=data.sessions.find(item=>item.id===session),sample=current.records[0];
        current.records=Array.from({length:expandedCount},(_,index)=>({...sample,id:`limit-check-${index}`,label:`上限检查 ${index+1}`,review:'keep'}));
        return route.fulfill({response,json:data});
      }
      return route.continue();
    });
    await page.locator('#review-export-all').click();
    await page.locator('#review-error').getByText('验收注入导出失败').waitFor();
    assert.deepEqual(exportPayloads[0],{action:'export',session_id:session,record_ids:wanted});
    assert.equal((await get('/api/review')).exports.some(job=>job.status==='running'),false,'Failed export must not create a running job');
    await page.locator('#review-custom').click();
    assert.equal(await page.locator('#review-custom').getAttribute('aria-expanded'),'true');
    if(await page.locator('#review-clear-selection').isEnabled()) await page.locator('#review-clear-selection').click();
    assert.ok(await page.locator('#review-export').isDisabled(),'Zero selections must not export');
    expandedCount=101;
    await until('Limit test rows did not render',async()=>await page.locator('#review-rows tr').count()===101);
    assert.ok(await page.locator('#review-export-all').isDisabled(),'All-kept export must enforce 100 episodes');
    await page.locator('#review-export-note').getByText(/100/).waitFor();
    assert.ok(await page.locator('#review-select-kept').isDisabled());
    const limitChecks=page.locator('#review-rows input[type=checkbox]');
    await limitChecks.evaluateAll(boxes=>boxes.forEach(box=>box.click()));
    assert.ok(await limitChecks.last().isDisabled(),'Custom export must block selection 101');
    assert.equal(await page.locator('#review-rows input:checked').count(),100);
    assert.ok(await page.locator('#review-export').isEnabled(),'Exactly 100 episodes must be allowed');
    await screenshot('review-limit-101');
    expandedCount=null;
    await until('Original review rows did not return',async()=>await row(excluded).count()===1 && await page.locator('#review-rows tr').count()===3);
    if(await page.locator('#review-clear-selection').isEnabled()) await page.locator('#review-clear-selection').click();
    // Check in reverse order; payload and dataset must retain capture order.
    for(const id of [...wanted].reverse()) await row(id).locator('input[type=checkbox]').check();
    await screenshot('review-custom-selection');
    injectExport=false;
    const response = page.waitForResponse(res =>
      res.url().endsWith('/api/review') && res.request().method()==='POST' && res.request().postDataJSON()?.action === 'export');
    await page.locator('#review-export').click();
    const accepted=await response;
    assert.equal(accepted.status(),200);
    const {id} = await accepted.json();
    assert.ok(id);
    assert.deepEqual(exportPayloads[1],{action:'export',session_id:session,record_ids:wanted});
    const finished = await until('Batch export did not finish', async()=>{
      const item = (await get('/api/review')).exports.find(job => job.id === id);
      return item && item.status !== 'running' && item;
    });
    assert.equal(finished.status, 'completed', finished.error);
    const report = async label => get(finished.artifacts.find(artifact => artifact.label === label).url);
    const batch = await report('回合选集与来源');
    const dataset = await report('数据集导出报告');
    const firstFrames=records[0].frames,expectedFrames=firstFrames+records[2].frames;
    assert.equal(batch.episodes, 2);
    assert.deepEqual(batch.records.map(record => record.id), wanted);
    assert.deepEqual(batch.records.map(record => [record.frame_start,record.frame_stop]), [[0,firstFrames],[firstFrames,expectedFrames]]);
    assert.deepEqual(batch.records.map(record=>record.sha256),wanted.map(id=>hashes[id]));
    assert.equal(dataset.frames,expectedFrames);
    assert.equal(dataset.episodes,2);
    assert.equal(dataset.readback_matches,true);
    assert.equal(dataset.uploaded,false);
    assert.equal((await readSession()).records.length,3);
    for(const {id} of records){
      const original=originals.find(record=>record.id===id);
      const response=await fetch(origin+original.artifacts.find(artifact=>artifact.label==='采集轨迹').url);
      assert.equal(response.status,200);
      assert.equal(createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex'),hashes[id],`Export changed original NPZ ${id}`);
    }
    const exportRow=page.locator(`#review-exports li[data-export-id="${id}"]`);
    await exportRow.locator(`[data-train-record="${finished.record_id || id}"]`).waitFor();
    const noTraining=(await get('/api/state')).records.find(record=>record.id===(finished.record_id || id));
    assert.equal(Boolean(noTraining.results.training),false,'UI acceptance must not retrain');
    const files=exportRow.locator('.export-toggle');
    assert.equal(await files.getAttribute('aria-expanded'),'false');
    assert.equal(await exportRow.getByRole('link').count(),0);
    await files.click();
    await exportRow.getByRole('link',{name:'合并轨迹',exact:true}).waitFor();
    await files.click();
    assert.equal(await exportRow.getByRole('link').count(),0);
    await exportRow.getByRole('button',{name:'查看实验记录',exact:true}).click();
    await page.waitForFunction(()=>location.hash==='#experiment-panel');
    assert.equal(await page.locator('#record-select').inputValue(),finished.record_id || id);
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('srtp-live-saved')));
    await page.waitForTimeout(2100);
    assert.equal(await page.locator('#record-select').inputValue(),finished.record_id || id);
    assert.equal(await page.locator('#experiment-advanced').getAttribute('open'),null);
    await screenshot('review-export-result');
    await page.setViewportSize({width:540,height:800});
    await page.locator('a[href="#review-panel"]').click();
    await screenshot('review-narrow');
    assert.deepEqual(trainingRequests,[],'Opening training/results entries must not start GPU training');
    assert.deepEqual(errors,[]);
    const evidence = {
      source_evidence:sourceEvidence,source_session:session,replay_record:excluded,replay_rendered:true,
      excluded_id:excluded,rejected_excluded_input:true,original_records_retained:true,
      review_counts:{pending:0,keep:2,exclude:1},navigation,back_navigation:true,manual_session_preserved:alternative.id,
      export_entry_payloads:exportPayloads,export_failure_recoverable:true,selection_limits:[0,100,101],
      training_entry_reachable:true,results_entry_reachable:true,retrained:false,
      batch_id:id,selected_order:wanted,
      frames:batch.frames,episodes:batch.episodes,readback:batch.readback_features,
      original_sources:batch.records.map(({id,source,sha256,frame_start,frame_stop}) =>
        ({id,source,sha256,frame_start,frame_stop})),dataset,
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
