let debugPhase='idle', debugBeat=0, debugValue=0, debugNote='未启动。此处设置电机目标力矩，与首页训练阻力独立。';
function debugControls(){
  if(page!=='debug'||!$('#debug-start')) return;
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
function openDebug(){
  page='debug';
  screen(`<div class="row section"><h1>电机台架</h1>${device()}</div><p class="sub">仅限固定、防护、无绳空载的单电机台架。备好独立电源断电开关。</p><p id="debug-state" role="status"></p>`,
    '<div class="actions"><button id="debug-start" class="primary" onclick="askDebug()">开始调试</button><button id="debug-stop" class="secondary" onclick="stopDebug()">停止并置零</button></div>',
    '调试模式','home()');
  mountTorque(app.querySelector('footer'), v=>{debugValue=v;});
  debugValue=Math.round($('#torque-input').valueAsNumber*100);debugControls();
}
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
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopDebug()});
window.addEventListener('pagehide',stopDebug);
