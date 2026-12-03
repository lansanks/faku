let zoom=1,focusRep=-1
function report(i){
 page='report';selected=records[i];metric=group=0
 let r=selected,all=done(r),failed=r.sets.flat().length-all.length
 screen(`<div class="report"><div class="row"><h1>${nameOf(r)}</h1><small>${date(r.t)} · ${clock(r.d)}</small></div>${metrics([['完成动作',all.length,'次'],['独立完成',ind(r),'次'],['辅助完成',all.length-ind(r),'次']])}</div><div class="panel loads"><div class="row"><small>起始负荷</small><b>${r.base} + <span class="orange">${r.extra.toFixed(1)}</span> = ${(r.base+r.extra).toFixed(1)} kg</b></div><div class="row line"><span>首次助力</span><b class="orange">${firstAid(r)}</b></div>${failed?'<p>辅助未完成 '+failed+' 次</p>':''}</div><div id="sets"></div><div id="types">${tabs()}</div><div class="panel analysis"><div class="row"><small id="unit"></small><small><i></i>参考示意　<b class="orange">━</b> 模拟记录</small></div><div class="chartrow"><div id="scale"></div><div id="graphWindow"><div id="strip"></div></div></div><div id="reading"></div></div>`,`<button class="primary" onclick="home('${origin}')">完成</button>`,'训练报告',`home('${origin}')`)
 selectSet(0)
}
function selectSet(i){
 group=i;zoom=1;focusRep=-1
 $('#sets').innerHTML='<div class="tabs scroll">'+selected.sets.map((a,j)=>`<button class="${j===i?'sel':''}" onclick="selectSet(${j})">第 ${j+1} 组 · ${a.filter(m=>!m.failed).length} 次</button>`).join('')+'</div>'
 drawSet()
}
function readRep(i){
 let s=selected.sets[group],a=s[i];focusRep=i
 $('#marker').style.display=a?'block':'none'
 if(a)$('#marker').style.left=(i+.5)/s.length*100+'%'
 $('#reading').innerHTML=a?`<b>第 ${i+1} 次 · ${a.failed?'未完成':a.aid?'辅助完成':'独立完成'}</b><small>行程 ${a.depth} cm　${a.aid?'0.96 s 起助力 '+a.aid.toFixed(1)+' kg':'无助力'}　${(selected.extra-a.aid).toFixed(1)} kg</small>`:`<b>平均行程 ${Math.round(s.reduce((v,m)=>v+m.depth,0)/s.length)} cm</b><small>独立 ${s.filter(m=>!m.aid&&!m.failed).length} 次　辅助完成 ${s.filter(m=>m.aid&&!m.failed).length} 次　最大助力 ${Math.max(...s.map(m=>m.aid)).toFixed(1)} kg</small>`
}
function drawSet(){
 const s=selected.sets[group],n=s.length,w=$('#graphWindow'),strip=$('#strip')
 $('#unit').textContent=['行程 cm','速度 m/s','加速度 m/s²','附加阻力 kg'][metric]
 $('#scale').innerHTML=[['60','30','0'],['0.9','0','−0.9'],['5','0','−5'],['5','2.5','0']][metric].map(v=>'<span>'+v+'</span>').join('')
 function trace(ref){
 let path=''
 s.forEach((a,i)=>{
 const d=t=>{if(t<=0||t>=1)return 0;let u=ref?t:Math.pow(t,1+(a.depth%5)*.035)
 if(!ref&&a.aid&&u<.5)u+=.038*Math.sin(4*Math.PI*u)*Math.sin(2*Math.PI*u)
 return (ref?60:a.depth)*Math.sin(Math.PI*u)**2}
 for(let k=0;k<=60;k++){
 let t=k/60,v=[d(t),(d(t+.01)-d(t-.01))/6,(d(t+.01)+d(t-.01)-2*d(t))/.09][metric]
 let y=metric?74-60*v/[1,.9,5][metric]:137-v*1.95
 if(metric===3)y=137-23*(selected.extra-(ref?0:a.aid*Math.min(1,Math.max(0,(t-.32)/.16))))
 path+=(path?'L':'M')+((i+t)*100).toFixed(2)+' '+Math.min(138,Math.max(6,y)).toFixed(2)
 }
 })
 return path
 }
 strip.style.width=zoom*100+'%'
 strip.innerHTML=`<svg width="100%" height="148" viewBox="0 0 ${100*n} 148" preserveAspectRatio="none">${s.map((a,i)=>a.aid?`<rect x="${i*100+32}" y="6" width="68" height="132" fill="#ff50212b"/>`:'').join('')}${[12,74,137].map(y=>`<path d="M0 ${y}h${n*100}" stroke="#ffffff22"/>`).join('')}<path d="${trace(true)}" stroke="#c1c2ca" vector-effect="non-scaling-stroke" stroke-width="1.65" fill="none"/><path d="${trace(false)}" vector-effect="non-scaling-stroke" stroke="${orange}" stroke-width="1.7" fill="none"/></svg><div class="row ticks"></div><i id="marker"></i>`
 readRep(focusRep)
 bindPlot(w,strip,n)
}
function bindPlot(w,strip,n){
 const pointers=new Map(),main=w.closest('main'),ticks=strip.querySelector('.ticks')
 let gesture,previousTicks=0
 const local=x=>x-w.getBoundingClientRect().left
 const fraction=x=>Math.max(0,Math.min(1,(w.scrollLeft+x)/w.scrollWidth))
 function labelTime(){
  const count=Math.max(2,Math.round(zoom*4))
  if(count===previousTicks)return
  previousTicks=count
  ticks.innerHTML=Array.from({length:count+1},(_,i)=>'<small>'+Number((n*3*i/count).toFixed(2))+'s</small>').join('')
 }
 function inspect(x){
  const i=zoom===1?-1:Math.min(n-1,Math.floor(fraction(x)*n))
  if(i!==focusRep)readRep(i)
 }
 function scaleTo(value,anchor,x){
  zoom=Math.max(1,Math.min(Math.max(4,n),value))
  strip.style.width=zoom*100+'%'
  w.scrollLeft=anchor*w.scrollWidth-x
  labelTime();inspect(x)
 }
 function pinch(){
  const [a,b]=pointers.values()
  return {x:local((a.x+b.x)/2),distance:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))}
 }
 function start(){
  if(pointers.size===2){
   const p=pinch()
   gesture={anchor:fraction(p.x),distance:p.distance,scale:zoom}
  }else if(pointers.size===1){
   const [p]=pointers.values()
   gesture={...p,left:w.scrollLeft,top:main.scrollTop,axis:null}
  }else gesture=null
 }
 w.onpointerdown=e=>{
  if(e.button!==0||pointers.size>=2)return
  w.setPointerCapture(e.pointerId)
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});start()
 }
 w.onpointermove=e=>{
  if(!pointers.has(e.pointerId))return
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY})
  if(pointers.size===2){
   const p=pinch()
   scaleTo(gesture.scale*p.distance/gesture.distance,gesture.anchor,p.x)
   return
  }
  const dx=e.clientX-gesture.x,dy=e.clientY-gesture.y
  if(!gesture.axis){
   if(Math.max(Math.abs(dx),Math.abs(dy))<4)return
   gesture.axis=Math.abs(dx)>Math.abs(dy)?'x':'y'
  }
  if(gesture.axis==='y'){main.scrollTop=gesture.top-dy;return}
  w.scrollLeft=gesture.left-dx
  inspect(w.clientWidth/2)
 }
 w.onpointerup=w.onpointercancel=w.onlostpointercapture=e=>{
  if(pointers.delete(e.pointerId))start()
 }
 // Desktop trackpad pinch, mouse wheel with Ctrl, and double click.
 w.onwheel=e=>{
  if(e.ctrlKey||e.metaKey){
   e.preventDefault()
   const x=local(e.clientX)
   scaleTo(zoom*Math.exp(-e.deltaY*.01),fraction(x),x)
  }else if(Math.abs(e.deltaX)>Math.abs(e.deltaY)&&zoom>1){
   e.preventDefault();w.scrollLeft+=e.deltaX;inspect(w.clientWidth/2)
  }
 }
 w.ondblclick=e=>{
  const x=local(e.clientX)
  scaleTo(zoom>1?1:Math.max(2,n/3),fraction(x),x)
 }
 labelTime()
}
