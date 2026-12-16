const $ = id => document.getElementById(id);
const colors = ['#167ac6','#c8463a','#15845a','#8234b3','#b86d11','#16868f','#bf4189','#6b6fb4','#5a651d'];
const map = $('map'), plot = $('plot');
const record = new URL(location.href).searchParams.get('record') || '';
const status = $('status');
const groupBar = $('groups'), legend = $('legend'), seek = $('seek');
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const format = (value, digits = 3) => Number(value).toFixed(digits);
let data, frame = 0, group = 0, n = 0, times, frameClock, groupButtons = [], cards = [];
let enabled = new Map(), shapes = [], paintId = 0, playId = 0;
let xmin, xmax, ymin, ymax, zoom = 1, dx = 0, dy = 0, drag;
let playbackStart = 0, clockStart = 0, plotStart = 0, plotEnd = 1, plotDrag;

function bounds(rows, column) {
  let low=Infinity, high=-Infinity;
  for(const row of rows){low=Math.min(low,row[column]);high=Math.max(high,row[column]);}
  return [low,high];
}
function points(rows, column) {
  const stride=Math.max(1,Math.ceil(rows.length/700));
  const samples=[];
  for(let start=0;start<rows.length;start+=stride){
    let lo=start,hi=start;
    for(let i=start+1;i<Math.min(rows.length,start+stride);i++){
      if(rows[i][column]<rows[lo][column])lo=i;
      if(rows[i][column]>rows[hi][column])hi=i;
    }
    samples.push(Math.min(lo,hi));
    if(lo!==hi)samples.push(Math.max(lo,hi));
  }
  if(samples.at(-1)!==rows.length-1)samples.push(rows.length-1);
  return samples;
}
function canvasContext(canvas) {
  const box=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  const width=Math.max(1,box.width), height=Math.max(1,box.height);
  if(canvas.width!==Math.round(width*dpr))canvas.width=Math.round(width*dpr);
  if(canvas.height!==Math.round(height*dpr))canvas.height=Math.round(height*dpr);
  const ctx=canvas.getContext('2d');
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,width,height);
  ctx.font='12px system-ui, "Microsoft YaHei", "Noto Sans CJK SC", sans-serif';
  return [ctx,width,height];
}
function path(ctx,color,indexes,coords){
  ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=1.5;
  indexes.forEach((i,j)=>{const [x,y]=coords(i);j?ctx.lineTo(x,y):ctx.moveTo(x,y);});
  ctx.stroke();
}
function renderMap(){
  const [ctx,w,h]=canvasContext(map);
  const scale=zoom*Math.min((w-52)/Math.max(xmax-xmin,.04),(h-40)/Math.max(ymax-ymin,.04));
  const at=(x,y)=>[w/2+dx+(x-(xmax+xmin)/2)*scale,h/2+dy-(y-(ymax+ymin)/2)*scale];
  ctx.fillStyle='#5b6e83';ctx.fillText('世界 X →',8,h-6);ctx.fillText('世界 Y ↑',8,14);
  const bands=[[6,7,colors[0],shapes[0]],[9,10,colors[1],shapes[1]]];
  for(const [xcol,ycol,color,indexes] of bands){
    path(ctx,color+'88',indexes,i=>at(data.states[i][xcol],data.states[i][ycol]));
    const row=data.states[frame], [x,y]=at(row[xcol],row[ycol]);
    ctx.beginPath();ctx.fillStyle=color;ctx.arc(x,y,5,0,Math.PI*2);ctx.fill();
    if(xcol===6){
      const angle=-row[8],tx=x+20*Math.cos(angle),ty=y+20*Math.sin(angle);
      path(ctx,color,[0,1],i=>i?[tx,ty]:[x,y]);
      ctx.beginPath();ctx.moveTo(tx,ty);
      ctx.lineTo(tx-6*Math.cos(angle-.5),ty-6*Math.sin(angle-.5));
      ctx.lineTo(tx-6*Math.cos(angle+.5),ty-6*Math.sin(angle+.5));ctx.closePath();ctx.fill();
    }
  }
}
function findFrame(clock,value){
  let a=0,b=n;
  while(a<b){const mid=(a+b)>>1;if(clock[mid]<=value)a=mid+1;else b=mid;}
  return clamp(a-1,0,n-1);
}
function plotDomain(){
  const byFrame=$('axis').value==='frame';
  return [byFrame ? Math.max(1,n-1) : (times[n-1]||1),byFrame];
}
function positionX(i, width){
  const [domain,byFrame]=plotDomain();
  return 33 + (((byFrame ? i : times[i])/domain-plotStart)/(plotEnd-plotStart))*Math.max(1,width-46);
}
function renderPlot(){
  const [ctx,w,h]=canvasContext(plot);
  const [domain,byFrame]=plotDomain();
  const entries=cards, bands=entries.map((card,i)=>enabled.get(data.groups[group].id).has(i)?card:null).filter(Boolean);
  ctx.strokeStyle='#dbe5ed';ctx.fillStyle='#4b6177';ctx.lineWidth=1;
  const chartH=Math.max(1,h-36), oy=9, chartW=Math.max(1,w-46);
  for(let x=0;x<=5;x++){
    const offset=33+x*chartW/5;
    ctx.beginPath();ctx.moveTo(offset,oy);ctx.lineTo(offset,oy+chartH);ctx.stroke();
    const v=domain*(plotStart+x*(plotEnd-plotStart)/5);
    ctx.textAlign=x===0?'left':x===5?'right':'center';
    ctx.fillText(byFrame?String(Math.min(n,Math.round(v)+1)):format(v,2),offset,h-12);
  }
  const strokeLeft=33, strokeRight=w-13;
  ctx.save();ctx.beginPath();ctx.rect(strokeLeft,oy,chartW,chartH);ctx.clip();
  if(bands.length){
    const lane=chartH/bands.length;
    bands.forEach((card,i)=>{
      const mid=oy+lane*(i+.5), range=card.high-card.low;
      ctx.strokeStyle='#e1e9f0';ctx.beginPath();ctx.moveTo(strokeLeft,oy+lane*(i+1));ctx.lineTo(strokeRight,oy+lane*(i+1));ctx.stroke();
      path(ctx,card.color,card.indices,k=>[positionX(k,w),range?mid+lane*.35-(card.rows[k][card.column]-card.low)/range*lane*.7:mid]);
    });
  }else{
    ctx.textAlign='center';ctx.fillText('请勾选要显示的信号',w/2,h/2);
  }
  const cursor=positionX(frame,w);
  ctx.beginPath();ctx.strokeStyle='#25374b';ctx.moveTo(cursor,oy);ctx.lineTo(cursor,oy+chartH);ctx.stroke();
  ctx.restore();
  bands.forEach((card,i)=>{ctx.textAlign='right';ctx.fillStyle=card.color;
    ctx.fillText(String(card.index+1),29,oy+chartH/bands.length*(i+.5)+4);});
  ctx.textAlign='center';ctx.fillStyle='#4b6177';
  ctx.fillText(byFrame?'帧序号':'录制时间（s）',w/2,h-1);
}
function draw(){
  paintId=0;
  if(!data)return;
  renderMap();renderPlot();
  $('position').textContent=`第 ${frame+1}／${n} 帧 · ${format(times[frame])}／${format(times[n-1])} 秒`;
  for(const card of cards)card.value.textContent=` ${format(card.rows[frame][card.column])} ${card.unit}`;
  $('prev').disabled=frame===0;$('next').disabled=frame===n-1;
}
function schedule(){if(!paintId)paintId=requestAnimationFrame(draw);}
function setFrame(i){frame=clamp(i,0,n-1);seek.value=frame;schedule();}
function chooseGroup(i){
  group=i;
  const view=data.groups[i], rows=data[view.source];
  if(!enabled.has(view.id))enabled.set(view.id,new Set(view.series.map((_,index)=>index)));
  const choices=enabled.get(view.id);
  groupButtons.forEach((button,j)=>button.setAttribute('aria-pressed',String(i===j)));
  legend.replaceChildren();
  cards=view.series.map(({label,unit,column,key},index)=>{
    const color=colors[index], wrapper=document.createElement('label');
    wrapper.style.color=color;
    const check=document.createElement('input');check.type='checkbox';check.checked=choices.has(index);
    check.setAttribute('aria-label',label);check.title=key;
    check.addEventListener('change',()=>{if(check.checked)choices.add(index);else choices.delete(index);schedule();});
    const value=document.createElement('span');value.className='value';
    wrapper.append(check,`${index+1}. ${label}`,value);legend.append(wrapper);
    const [low,high]=bounds(rows,column);
    return {column,rows,color,low,high,indices:points(rows,column),value,unit,index};
  });
  schedule();
}
function stop(){
  if(playId)cancelAnimationFrame(playId);
  playId=0;$('play').textContent='播放';
}
function playTick(now){
  const newTime=playbackStart+(now-clockStart)/1000*Number($('rate').value);
  const clock=$('axis').value==='frame'?frameClock:times;
  const last=clock[n-1];
  if(newTime>=last){
    if(!$('loop').checked){setFrame(n-1);stop();return;}
    const tail=Math.max(.02,clock[n-1]-clock[n-2]);
    if(frame!==n-1){setFrame(n-1);playbackStart=last;clockStart=now;}
    else if(newTime>=last+tail){setFrame(0);playbackStart=0;clockStart=now;}
  }else{setFrame(findFrame(clock,newTime));}
  playId=requestAnimationFrame(playTick);
}
function toggle(){
  if(playId){stop();return;}
  if(n<2)return;
  if(frame===n-1)setFrame(0);
  const clock=$('axis').value==='frame'?frameClock:times;
  if(!clock[n-1])$('axis').value='frame';
  playbackStart=($('axis').value==='frame'?frameClock:times)[frame];
  clockStart=performance.now();$('play').textContent='暂停';
  playId=requestAnimationFrame(playTick);
}
function setup(){
  times=data.elapsed_s;n=times.length;
  const meanStep=times[n-1]/Math.max(n-1,1)||1/30;
  frameClock=times.map((_,i)=>i*meanStep);
  const [bx0,bx1]=bounds(data.states,6),[ox0,ox1]=bounds(data.states,9);
  const [by0,by1]=bounds(data.states,7),[oy0,oy1]=bounds(data.states,10);
  xmin=Math.min(bx0,ox0)-.025;xmax=Math.max(bx1,ox1)+.025;ymin=Math.min(by0,oy0)-.025;ymax=Math.max(by1,oy1)+.025;
  const union=(a,b)=>Array.from(new Set([...a,...b])).sort((i,j)=>i-j);
  shapes=[union(points(data.states,6),points(data.states,7)),union(points(data.states,9),points(data.states,10))];
  $('tool').textContent=data.tool?.name==='plate'?'· 推板':'· 夹爪';
  groupButtons=data.groups.map((item,i)=>{
    const button=document.createElement('button');button.type='button';button.textContent=item.label;
    button.addEventListener('click',()=>chooseGroup(i));groupBar.append(button);return button;
  });
  const fallback=$('rerun');fallback.href=`/live/preview?record=${record}&viewer=rerun`;fallback.hidden=false;
  $('player').hidden=false;seek.max=n-1;$('play').disabled=n<2;seek.disabled=n<2;
  status.textContent='';status.hidden=true;
  seek.oninput=()=>{stop();setFrame(Number(seek.value));};
  $('prev').onclick=()=>{stop();setFrame(frame-1);};
  $('next').onclick=()=>{stop();setFrame(frame+1);};
  $('start').onclick=()=>{stop();setFrame(0);};
  $('axis').onchange=()=>{stop();plotStart=0;plotEnd=1;schedule();};
  $('rate').onchange=()=>{if(playId){stop();toggle();}};
  $('play').onclick=toggle;
  $('reset-map').onclick=()=>{zoom=1;dx=0;dy=0;schedule();};
  $('reset-plot').onclick=()=>{plotStart=0;plotEnd=1;schedule();};
  map.addEventListener('wheel',event=>{event.preventDefault();zoom=clamp(zoom*(event.deltaY<0?1.15:1/1.15),.35,16);schedule();},{passive:false});
  map.addEventListener('pointerdown',event=>{map.setPointerCapture(event.pointerId);drag=[event.clientX,event.clientY,dx,dy];});
  map.addEventListener('pointermove',event=>{if(!drag)return;dx=drag[2]+event.clientX-drag[0];dy=drag[3]+event.clientY-drag[1];schedule();});
  for(const type of ['pointerup','pointercancel','lostpointercapture'])map.addEventListener(type,()=>{drag=null;});
  function plotRatio(event){
    const box=plot.getBoundingClientRect();
    return clamp((event.clientX-box.left-33)/Math.max(1,box.width-46),0,1);
  }
  plot.addEventListener('wheel',event=>{
    event.preventDefault();
    const width=plotEnd-plotStart, ratio=plotRatio(event), cursor=plotStart+width*ratio;
    const next=clamp(width*(event.deltaY<0?.82:1/.82),.015,1);
    plotStart=clamp(cursor-next*ratio,0,1-next);plotEnd=plotStart+next;schedule();
  },{passive:false});
  plot.addEventListener('pointerdown',event=>{
    if(!event.shiftKey)return;
    plot.setPointerCapture(event.pointerId);
    plotDrag=[plotRatio(event),plotStart,plotEnd-plotStart];
  });
  plot.addEventListener('pointermove',event=>{
    if(!plotDrag)return;
    const [origin,from,width]=plotDrag;
    plotStart=clamp(from+(origin-plotRatio(event))*width,0,1-width);
    plotEnd=plotStart+width;schedule();
  });
  for(const type of ['pointerup','pointercancel','lostpointercapture'])plot.addEventListener(type,()=>{plotDrag=null;});
  plot.addEventListener('click',event=>{
    if(event.shiftKey)return;
    const ratio=plotStart+plotRatio(event)*(plotEnd-plotStart);
    const [domain,byFrame]=plotDomain();
    stop();setFrame(byFrame?Math.round(ratio*(n-1)):findFrame(times,ratio*domain));
  });
  const observe=new ResizeObserver(schedule);observe.observe(plot);observe.observe(map);
  chooseGroup(0);setFrame(0);
  document.body.dataset.replayReady='true';
}
try{
  if(!/^\d{8}-\d{6}-[a-f0-9]{8}$/.test(record))throw new Error('回看记录无效。');
  const response=await fetch(`/live/replay-data/${record}.json`,{cache:'no-store'});
  if(!response.ok)throw new Error('找不到回看文件。请关闭回看后重试生成。');
  data=await response.json();
  if(data.version!==1 || !data.elapsed_s?.length || data.groups?.length!==4 ||
     data.states?.length!==data.elapsed_s.length || data.actions?.length!==data.elapsed_s.length)
    throw new Error('回看数据格式不支持。请重新生成回看。');
  setup();
}catch(error){
  $('player').hidden=true;status.hidden=false;
  status.textContent=error instanceof TypeError?'读取回看文件失败。请确认实验台未退出，然后重试。':error.message;
}
