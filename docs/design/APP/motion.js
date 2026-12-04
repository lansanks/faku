// 板端实测遥测独立于目标力矩；不把预演、重复读数或失联补成曲线。
const MOTION_WINDOW=8000, MOTION_STALE=850;
const [MOTION_WAITING,MOTION_PREVIEW,MOTION_LIVE,MOTION_LOST,MOTION_RETRY]=[0,1,2,3,4];
let motionSupported=false, motionWatching=false, motionStatus=MOTION_WAITING;
let motionPoints=[], motionOrigin=0, motionTimer=0;

function motionPlot(key,title,unit,timeLabels=false){
  const ticks=[0,1,2,3,4].map(i=>57+i*69);
  const grid=`M57 10h276 M57 46h276 M57 82h276 `+ticks.map(x=>`M${x} 10v72`).join(' ');
  return `<div class="motion-plot" id="motion-${key}">
    <div class="row"><h3>${title}</h3><span class="motion-reading"><b>—</b> ${unit}</span></div>
    <svg class="plot" role="img" aria-label="${title}随时间变化" viewBox="0 0 350 ${timeLabels?108:89}">
      <path class="motion-grid" d="${grid}"/>
      ${[10,46,82].map(y=>`<text x="50" y="${y+4}" text-anchor="end" class="axis motion-tick"></text>`).join('')}
      ${timeLabels?ticks.map((x,i)=>`<text x="${x}" y="102" text-anchor="middle" class="axis">${['−8 s','−6 s','−4 s','−2 s','现在'][i]}</text>`).join(''):''}
      <path class="motion-trace"/><circle class="motion-dot" r="2.6"/>
    </svg></div>`;
}
function motionMarkup(){
  return `<section class="motion" aria-labelledby="motion-title">
    <div class="row section"><h2 id="motion-title">实时运动曲线</h2><small>最近 8 秒</small></div>
    <p id="motion-status" class="sub" role="status"></p>
    ${motionPlot('position','轴位置','°')}${motionPlot('rpm','转速','rpm',true)}
  </section>`;
}
function motionText(){
  if(!paired)return '连接板子后可查看实测反馈。';
  if(!motionSupported)return '板端未提供曲线，更新双端同步程序后重连。';
  return ['等待电机反馈…','预演不连接电机，无实测曲线。','实测反馈 · 位置以每段首帧为零',
    '电机反馈中断，曲线已暂停。','曲线读取失败，正在重试。'][motionStatus];
}
function motionCap(v){
  const power=10**Math.floor(Math.log10(v));
  return power*([1,2,5,10].find(n=>n*power>=v)??10);
}
const motionNumber=v=>String(v).replace('-','−');
function motionTick(v){
  const magnitude=Math.abs(v);
  return magnitude>=1e6?motionNumber(+(v/1e6).toPrecision(3))+'M':
    magnitude>=1e4?motionNumber(+(v/1e3).toPrecision(3))+'k':motionNumber(v);
}
function paintMotion(){
  const status=$('#motion-status');
  if(!status)return;
  updateText('#motion-status',motionText());
  const latest=motionPoints.at(-1);
  for(const key of ['position','rpm']){
    const plot=$('#motion-'+key), reading=plot.querySelector('b'), dot=plot.querySelector('.motion-dot');
    const live=latest&&motionStatus===MOTION_LIVE;
    plot.dataset.live=String(Boolean(live));
    const value=latest?.[key]??0;
    const shown=key==='position'?(Math.abs(value)<.05?0:value).toFixed(1):String(value);
    if(reading.textContent!==(live?motionNumber(shown):'—'))reading.textContent=live?motionNumber(shown):'—';
    const values=motionPoints.map(p=>p[key]);
    const low=Math.min(...values),high=Math.max(...values);
    const mid=key==='rpm'||!latest?0:Math.round((low+high)/2);
    const span=latest?motionCap(Math.max(key==='rpm'?10:5,high-mid,mid-low)):1;
    plot.querySelectorAll('.motion-tick').forEach((el,i)=>{
      const label=latest?motionTick(mid+(1-i)*span):'';
      if(el.textContent!==label)el.textContent=label;
    });
    const y=v=>(46-36*(v-mid)/span).toFixed(2);
    let d='';
    for(const p of motionPoints){
      const x=(333-(latest.t-p.t)*276/MOTION_WINDOW).toFixed(2);
      d+=`${!d||p.gap?'M':'L'}${x} ${y(p[key])}`;
    }
    plot.querySelector('.motion-trace').setAttribute('d',d);
    dot.setAttribute('cx',333);
    dot.setAttribute('cy',y(value));
  }
}
function resetMotion(){
  clearTimeout(motionTimer);
  motionPoints=[];motionOrigin=0;motionStatus=MOTION_WAITING;
}
function syncMotionWatch(visible=true){
  const watch=visible&&Boolean(window.Deck&&paired&&motionSupported&&page==='debug'&&!document.hidden);
  if(watch!==motionWatching){
    motionWatching=watch;
    resetMotion();
    Deck.motionWatch?.(watch);
  }
  if(page==='debug'&&(!motionPoints.length||!watch))paintMotion();
}
window.motionSample=(status,segment,at,position,rpm)=>{
  if(!motionWatching||page!=='debug'||document.hidden)return;
  if(status!==MOTION_LIVE){
    if(motionStatus===status)return;
    clearTimeout(motionTimer);
    if(status===MOTION_WAITING||status===MOTION_PREVIEW)resetMotion();
    motionStatus=status;paintMotion();return;
  }
  const last=motionPoints.at(-1);
  const dt=last?(at-last.at)>>>0:0;
  if(last&&(!dt||dt>=0x80000000))return;
  const continued=last?.segment===segment;
  if(!continued)motionOrigin=position;
  const t=(last?.t??0)+dt;
  motionPoints.push({t,at,segment,position:(position-motionOrigin)*360/32768,rpm,
    gap:!continued||motionStatus!==MOTION_LIVE||dt>600});
  // 时间轴来自板端采样时刻；低频回读不会把重复帧算成新点。
  motionPoints=motionPoints.filter(p=>t-p.t<=MOTION_WINDOW).slice(-100);
  motionStatus=MOTION_LIVE;
  clearTimeout(motionTimer);
  motionTimer=setTimeout(()=>{motionStatus=MOTION_LOST;paintMotion();},MOTION_STALE);
  paintMotion();
};
document.addEventListener('visibilitychange',()=>syncMotionWatch());
window.addEventListener('pagehide',()=>syncMotionWatch(false));
window.addEventListener('pageshow',()=>syncMotionWatch());
