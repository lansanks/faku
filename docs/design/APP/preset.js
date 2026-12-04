// 共享台架和本机模拟预设使用相同的刻度外观，但不互相写入。
const clampStep=v=>Math.max(0,Math.min(BENCH_MAX_STEP,Math.round(v)))
let savedStep=clampStep(Number(localStorage.pinxStep??25)),previewStep=savedStep
if(!Number.isFinite(savedStep))savedStep=previewStep=25
extra=savedStep/10
let acknowledged=null,inFlight=null,presetFailed=false,rulerDrag=null
const scaleText=v=>(v/10).toFixed(1)
const presetValue=()=>sharedBench?(paired&&benchInfo?.ready?benchInfo.step:null):savedStep
const canAdjustPreset=()=>paired&&(!sharedBench||Boolean(benchInfo?.ready&&benchEnabled&&benchPhase==='idle'))

function statusText(){
 if(!window.Deck)return '本机预设 · 模拟'
 if(!paired)return '本机预设 · 未连接'
 if(inFlight!==null)return '正在发送…'
 if(presetFailed)return '仅本机保存 · 点击重试'
 if(acknowledged===savedStep)return '板端已接收'
 return '发送至设备'
}
function syncStatus(){
 const panel=$('#preset'),bar=$('#ruler')
 if(panel&&bar){
  const enabled=canAdjustPreset(),value=presetValue(),available=value!==null
  const hint=$('#preset-hint'),enable=$('#preset-enable')
  panel.dataset.source=sharedBench?'bench':'local'
  panel.dataset.available=String(sharedBench?available:paired)
  hint.hidden=enable.hidden=true
  if(sharedBench){
   hint.hidden=false
   const target=available?(value*BENCH_NM_PER_STEP).toFixed(3)+' N·m':''
   updateText('#preset-target',available?`目标 ${target}`:paired?'等待板端档位':'旋钮未连接')
   updateText('#preset-state',benchNote||(available?
     (!benchInfo.real?'预演同步':benchEnabled?'旋钮同步':'只读同步'):''))
   enable.hidden=!available||benchEnabled||benchPhase!=='idle'
   if(rulerDrag&&(rulerDrag.revision!==benchInfo?.revision||!enabled)){
    cancelRulerDrag()
    if(enabled)updateText('#preset-state','旋钮已改档，请重试。')
   }
  }else if(window.Deck&&!paired){
   hint.hidden=false
   updateText('#preset-target','本机模拟预设')
   updateText('#preset-state','未连接设备')
  }
  if(!enabled)cancelRulerDrag()
  updateText('#preset-unit',available?(sharedBench?'刻度':'kg'):'')
  bar.setAttribute('aria-label',sharedBench?'旋钮设定刻度':'附加阻力 kg')
  bar.setAttribute('aria-disabled',String(!enabled))
  bar.tabIndex=enabled||sharedBench&&available?0:-1
  if(!rulerDrag)drawValue(value)
 }
 const b=$('#presetStatus')
 if(b){b.textContent=statusText();b.disabled=!(window.Deck&&paired&&!sharedBench&&inFlight===null&&acknowledged!==savedStep)}
}
function commitStep(v,revision=benchInfo?.revision){
 if(!canAdjustPreset())return
 if(sharedBench){
  adjustBench(clampStep(v),revision)
  return
 }
 savedStep=previewStep=clampStep(v);extra=savedStep/10;localStorage.pinxStep=savedStep
 if(window.Deck&&paired&&typeof Deck.preset==='function'){
  presetFailed=false;inFlight=savedStep;Deck.preset(savedStep)
 }
 syncStatus()
}
window.presetAck=(v)=>{
 if(v===inFlight){acknowledged=v;inFlight=null}
 syncStatus()
}
window.presetRejected=()=>{inFlight=null;acknowledged=null;presetFailed=true;syncStatus()}
function drawValue(v,feedback=false){
 const next=v===null?null:clampStep(v)
 if(feedback&&canAdjustPreset()&&next!==previewStep)interactionSound('detent')
 previewStep=next
 updateText('#draft',next===null?'—':scaleText(next))
 const enabled=canAdjustPreset()
 const lower=$('#preset-down'),upper=$('#preset-up')
 if(lower&&upper){
  lower.disabled=!enabled||next===0
  upper.disabled=!enabled||next===BENCH_MAX_STEP
  lower.setAttribute('aria-label',sharedBench?'降低一格':'减 0.1 kg')
  upper.setAttribute('aria-label',sharedBench?'升高一格':'加 0.1 kg')
 }
 const ruler=$('#ruler')
 if(ruler){
  ruler.firstElementChild.style.transform='translateX('+(-(next??0)*15)+'px)'
  ruler.setAttribute('aria-valuenow',scaleText(next??0))
  ruler.setAttribute('aria-valuetext',next===null?'未取得旋钮档位':
    sharedBench?`${scaleText(next)} 刻度，目标 ${(next*BENCH_NM_PER_STEP).toFixed(3)} 牛米${rulerDrag?'，待应用':''}`:
      `${scaleText(next)} 千克`)
 }
}
function setPresetStep(value){
 const next=clampStep(value)
 if(!canAdjustPreset()||rulerDrag||next===presetValue())return
 if(sharedBench)interactionSound('detent')
 else drawValue(next,true)
 commitStep(next)
}
function adjustStep(d){setPresetStep(presetValue()+d)}
function rulerKey(e){
 if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)||!canAdjustPreset())return
 e.preventDefault()
 if(e.key==='Home'||e.key==='End')setPresetStep(e.key==='Home'?0:BENCH_MAX_STEP)
 else adjustStep(e.key==='ArrowLeft'?-1:1)
}
function cancelRulerDrag(){
 if(!rulerDrag)return
 const {bar,id}=rulerDrag
 rulerDrag=null
 if(bar.hasPointerCapture(id))bar.releasePointerCapture(id)
 drawValue(presetValue())
}
function dragRuler(e){
 if(!canAdjustPreset()||rulerDrag||e.button!==0||!e.isPrimary)return
 const bar=e.currentTarget
 rulerDrag={bar,id:e.pointerId,x:e.clientX,initial:presetValue(),revision:benchInfo?.revision}
 bar.setPointerCapture(e.pointerId)
}
function moveRuler(e){
 if(rulerDrag?.id!==e.pointerId||!canAdjustPreset())return
 drawValue(rulerDrag.initial+(rulerDrag.x-e.clientX)/15,true)
}
function finishRuler(e,apply){
 if(rulerDrag?.id!==e.pointerId)return
 const next=previewStep,{revision,initial}=rulerDrag
 cancelRulerDrag()
 if(apply&&next!==initial)commitStep(next,revision)
}
function rulerMarkup(){
 const ticks=Array.from({length:BENCH_MAX_STEP+1},(_,i)=>`<g transform="translate(${i*15} 0)"><path d="${i%5?'M0 7V18':'M0 0V21'}" stroke="${i%5?'#69696f':'#bbb'}" stroke-width="1.5"/>${i%5?'':'<text y="40" text-anchor="middle" fill="#bbb" font-size="13">'+scaleText(i)+'</text>'}</g>`).join('')
 return `<div class="row precision"><button id="preset-down" aria-label="减 0.1 kg" onclick="adjustStep(-1)">−</button>
 <div class="resistance"><b id="draft">${scaleText(savedStep)}</b> <em id="preset-unit">kg</em></div>
 <button id="preset-up" aria-label="加 0.1 kg" onclick="adjustStep(1)">+</button></div>
 <div id="ruler" role="slider" aria-label="附加阻力 kg" aria-valuemin="0" aria-valuemax="5" aria-valuenow="${scaleText(savedStep)}"
   onpointerdown="dragRuler(event)" onpointermove="moveRuler(event)" onpointerup="finishRuler(event,true)"
   onpointercancel="finishRuler(event,false)" onlostpointercapture="finishRuler(event,false)" onkeydown="rulerKey(event)">
   <svg aria-hidden="true" width="${BENCH_MAX_STEP*15}" height="45" style="transform:translateX(-${savedStep*15}px)">${ticks}</svg></div>
 <div id="preset-hint" hidden><p id="preset-target"></p><p id="preset-state" role="status"></p></div>
 <button id="preset-enable" hidden onclick="askBench()">启用手机调节</button>`
}
function presetPanel(){
 return `<div class="panel preset" id="preset">${rulerMarkup()}</div>`
}
