// The board stores tenths of a kilogram.
const clampStep=v=>Math.max(0,Math.min(50,Math.round(v)))
let savedStep=clampStep(Number(localStorage.pinxStep??25)),previewStep=savedStep
if(!Number.isFinite(savedStep))savedStep=previewStep=25
extra=savedStep/10
let acknowledged=null,inFlight=null,presetFailed=false
const kg=v=>(v/10).toFixed(1)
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
  panel.setAttribute('aria-disabled',String(!paired))
  panel.querySelectorAll('button').forEach(b=>b.disabled=!paired)
  bar.setAttribute('aria-disabled',String(!paired))
  bar.tabIndex=paired?0:-1
  if(!paired){
   bar.onpointermove=bar.onpointerup=bar.onpointercancel=null
   drawValue(savedStep)
  }
 }
 const b=$('#presetStatus')
 if(b){b.textContent=statusText();b.disabled=!(window.Deck&&paired&&inFlight===null&&acknowledged!==savedStep)}
}
function commitStep(v){
 if(!paired)return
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
 const next=clampStep(v)
 if(feedback&&paired&&next!==previewStep)interactionSound('detent')
 previewStep=next
 const el=$('#draft')
 if(el)el.textContent=kg(previewStep)
 const ruler=$('#ruler')
 if(ruler){
  ruler.firstElementChild.style.transform='translateX('+(-previewStep*15)+'px)'
  ruler.setAttribute('aria-valuenow',kg(previewStep))
 }
}
function adjustStep(d){
 if(!paired||clampStep(previewStep+d)===previewStep)return
 drawValue(previewStep+d,true);commitStep(previewStep)
}
function dragRuler(e){
 if(!paired||e.button!==0||!e.isPrimary)return
 const bar=e.currentTarget,x=e.clientX,initial=savedStep
 bar.setPointerCapture(e.pointerId)
 bar.onpointermove=m=>{if(paired&&m.pointerId===e.pointerId)drawValue(initial+(x-m.clientX)/15,true)}
 bar.onpointerup=m=>{if(m.pointerId===e.pointerId){bar.onpointermove=null;if(previewStep!==savedStep)commitStep(previewStep)}}
 bar.onpointercancel=()=>{bar.onpointermove=null;drawValue(savedStep)}
}
function readout(){return `<div class="resistance"><b id="draft">${kg(savedStep)}</b><em> kg</em></div>`}
function rulerMarkup(){
 const ticks=Array.from({length:51},(_,i)=>`<g transform="translate(${i*15} 0)"><path d="${i%5?'M0 7V18':'M0 0V21'}" stroke="${i%5?'#69696f':'#bbb'}" stroke-width="1.5"/>${i%5?'':'<text y="40" text-anchor="middle" fill="#bbb" font-size="13">'+kg(i)+'</text>'}</g>`).join('')
 return `<div class="row precision"><button aria-label="减 0.1 kg" onclick="adjustStep(-1)">−</button>${readout()}<button aria-label="加 0.1 kg" onclick="adjustStep(1)">+</button></div>
 <div id="ruler" role="slider" tabindex="0" aria-label="附加阻力 kg" aria-valuemin="0" aria-valuemax="5" aria-valuenow="${kg(savedStep)}" onpointerdown="dragRuler(event)" onkeydown="if(['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();adjustStep(event.key==='ArrowLeft'?-1:1)}"><svg aria-hidden="true" width="750" height="45" style="transform:translateX(-${savedStep*15}px)">${ticks}</svg></div>`
}
function presetPanel(){
 return `<div class="panel preset" id="preset">${rulerMarkup()}</div>`
}
