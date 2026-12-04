let debugPhase='idle', debugBeat=0, debugValue=0, debugNote='未启动。此处设置电机目标力矩，与首页训练阻力独立。';
let sharedBench=false, benchInfo=null, benchEnabled=false, benchPhase='idle', benchNote='', syncTorque=null;
let benchWatchSent=false;
const BENCH_MAX_STEP=50, BENCH_NM_PER_STEP=.008;
const benchVisible=()=>page==='home'||page==='debug';
function updateText(id, text){
  const node=$(id);
  if(node&&node.textContent!==text)node.textContent=text;
}
function benchControls(){
  const ready=paired&&benchInfo?.ready, pending=benchPhase!=='idle';
  const start=$('#debug-start'), zero=$('#debug-stop');
  start.disabled=!ready||benchEnabled||pending;
  zero.disabled=!ready||!benchEnabled||benchPhase==='zero';
  updateText('#debug-start',benchEnabled?'已启用调节':'启用手机调节');
  updateText('#debug-mode',ready?(benchInfo.mode?'速度曲线助力':'恒定阻力'):'—');
  updateText('#debug-given',ready?(benchInfo.given/1000).toFixed(3)+' N·m':'—');
  updateText('#debug-state',benchNote||(!paired?'请连接运行双端同步的板子。':
    !ready?'等待旋钮对零与板端就绪。':`${benchInfo.real?'空载台架':'预演 · 不驱动电机'} · ${benchInfo.phone?'手机设定保持中':'旋钮可调'}`));
  updateText('#torque-hint',!ready?'未就绪':pending?'等待板端':benchEnabled?'松手应用':'板端同步');
  syncTorque?.(benchInfo,ready&&benchEnabled&&!pending);
}
function debugControls(){
  if(page!=='debug'||!$('#debug-start')) return;
  if(sharedBench){benchControls();return;}
  $('#debug-start').disabled=debugPhase!=='idle'||!window.Deck||!paired;
  $('#debug-stop').disabled=!['starting','active'].includes(debugPhase);
  $('#debug-state').textContent=debugNote;
  $('#torque-hint').textContent=debugPhase==='active'?'实时给定':'启动前仅预设';
}
function stopDebug(){
  clearInterval(debugBeat);
  if(['active','starting'].includes(debugPhase)){
    debugPhase='stopping';debugNote='正在请求置零，等待板端应答';Deck.motor(3,0);debugControls();
  }
}
function clearBench(){
  benchInfo=null;benchEnabled=false;benchPhase='idle';benchNote='';
}
function benchControlsChanged(){
  if(page==='home')syncStatus();
  else debugControls();
}
function syncBenchWatch(){
  if(!window.Deck||!sharedBench||!paired){benchWatchSent=false;return;}
  const watch=benchVisible()&&!document.hidden;
  if(watch===benchWatchSent)return;
  benchWatchSent=watch;
  if(!watch){
    clearBench();benchControlsChanged();
  }
  Deck.benchWatch(watch);
}
function debugLink(shared){
  if(!paired){
    clearBench();
    if(!sharedBench)stopDebug();
  }
  if(paired&&sharedBench!==shared){
    sharedBench=shared;clearBench();
    if(page==='debug')openDebug();
  }
}
function openDebug(){
  page='debug';
  syncTorque=null;
  screen(`<div class="row section"><h1>电机台架</h1>${device()}</div>${sharedBench?`
    <div class="debug-stats">
      <div class="line row"><span>运行模式</span><strong id="debug-mode">—</strong></div>
      <div class="line row"><span>助力后给定</span><strong id="debug-given">—</strong></div>
    </div>`:''}
    <p class="sub debug-safety">仅限固定防护的无绳空载台架，备好独立硬断电。</p>
    <p class="sub" id="debug-state" role="status"></p>
    ${motionMarkup()}
    ${sharedBench?'<p class="sub">目标与给定均不是实测力矩。点「调回零」后，台架仍可继续调档。</p>':''}`,
    sharedBench?'<div class="actions"><button id="debug-start" class="primary" onclick="askBench()">启用手机调节</button><button id="debug-stop" class="secondary" onclick="zeroBench()">调回零</button></div>':
      '<div class="actions"><button id="debug-start" class="primary" onclick="askDebug()">开始调试</button><button id="debug-stop" class="secondary" onclick="stopDebug()">停止并置零</button></div>',
    '调试模式','home()');
  if(sharedBench){
    syncTorque=mountTorque(app.querySelector('footer'), adjustBench, true);
  }else{
    mountTorque(app.querySelector('footer'), v=>{debugValue=v;});
    debugValue=Math.round($('#torque-input').valueAsNumber*100);
  }
  debugControls();
  paintMotion();
}
function askBench(){
  if(!benchVisible()||!paired||!benchInfo?.ready||benchEnabled||benchPhase!=='idle')return;
  if(!benchInfo.real){authorizeBench();return;}
  modal('启用手机调节？','<p>之后调档会改变实际出力。请确认台架已固定、防护罩就位，无绳、无人接触，并可立即切断电源。</p>',
    '确认启用','authorizeBench()');
}
function authorizeBench(){
  if(!benchVisible()||!paired||!benchInfo?.ready||benchEnabled||benchPhase!=='idle'||document.hidden)return;
  benchPhase='pairing';benchNote='正在验证绑定手机…';benchControlsChanged();Deck.benchAuthorize();
}
function adjustBench(step,revision){
  if(!benchVisible()||!paired||!benchInfo?.ready||!benchEnabled||benchPhase!=='idle'||document.hidden)return;
  if(revision!==benchInfo.revision){
    benchNote='旋钮已改档，请重试。';benchControlsChanged();return;
  }
  benchPhase='setting';benchNote='正在同步档位…';benchControlsChanged();Deck.benchAdjust(step,revision);
}
function zeroBench(){
  if(!paired||!benchInfo?.ready||!benchEnabled||benchPhase==='zero')return;
  benchPhase='zero';benchNote='正在请求归零…';debugControls();Deck.benchZero();
}
window.benchSnapshot=(flags,mode,step,given,revision)=>{
  if(!benchVisible()||!paired||!sharedBench||document.hidden)return;
  benchInfo={ready:Boolean(flags&1),real:Boolean(flags&2),phone:Boolean(flags&4),mode,step,given,revision};
  benchControlsChanged();
};
window.benchReply=(enabled,phase,note)=>{
  if(!benchVisible()||!sharedBench||!paired||document.hidden)return;
  benchEnabled=enabled;benchPhase=phase;benchNote=note;benchControlsChanged();
};
function askDebug(){
  if(!paired||!window.Deck||debugPhase!=='idle')return;
  modal('启动真实电机？',`<p>目标 ${ (debugValue/100).toFixed(2) } N·m。确认防护罩已就位、无人触碰转子，且可立即切断电源。</p>`,
    '确认开始','startDebug()');
}
function startDebug(){
  if(page!=='debug'||!paired||!window.Deck||debugPhase!=='idle'||document.hidden)return;
  debugPhase='starting';debugNote='等待板端接受启动请求';debugControls();
  Deck.motor(1,debugValue);
  // 只从可见的调试页续租；每帧发送当前最新值，不排队重放旧目标。
  debugBeat=setInterval(()=>{
    if(document.hidden||page!=='debug'||!paired){stopDebug();return;}
    if(debugPhase==='active')Deck.motor(2,debugValue);
  },100);
}
window.motorReply=(phase,msg)=>{
  if(phase==='active' && !['starting','active'].includes(debugPhase))return;
  debugPhase=phase;debugNote=msg;
  if(phase==='idle')clearInterval(debugBeat);
  debugControls();
};
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&page==='debug')stopDebug();
  syncBenchWatch();
});
window.addEventListener('pagehide',()=>{
  if(page==='debug')stopDebug();
  if(benchWatchSent){
    benchWatchSent=false;clearBench();Deck.benchWatch(false);
  }
});
window.addEventListener('pageshow',syncBenchWatch);
