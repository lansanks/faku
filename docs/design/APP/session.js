function firstAid(r){
 for(let [i,s] of r.sets.entries()){let j=s.findIndex(a=>a.aid);if(j>=0)return (r.sets.length>1?(i+1)+'组 ':'')+'第'+(j+1)+'次'}
 return '无'
}
function graph(data,progress=1){
 const labels=['行程 (cm)','速度 (m/s)','加速度 (m/s²)'],cap=[70,.9,5][metric],min=metric?-cap:0
 const n=data.length,w=298/n,y=v=>154-(v-min)/(cap-min)*130
 let svg='',line=''
 for(let j=0;j<=4;j++){
 let v=min+(cap-min)*j/4
 svg+=`<path d="M35 ${y(v)}h298" stroke="#303034" stroke-dasharray="3 4"/><text x="29" y="${y(v)+4}" text-anchor="end" class="axis">${+v.toFixed(2)}</text>`
 }
 data.forEach((a,i)=>{
 let end=i===n-1?progress:1
 if(a.aid&&end>.32)svg+=`<rect x="${35+w*(i+.32)}" y="24" width="${w*(end-.32)}" height="130" fill="#ff502125"/><path d="M${35+w*(i+.32)} 24v130" stroke="#ff5021" stroke-dasharray="3 4"/>`
 const depth=t=>{if(t<=0||t>=1)return 0;let u=Math.pow(t,1+(a.depth%5)*.035);let f=a.aid&&u<.5?u+.038*Math.sin(4*Math.PI*u)*Math.sin(2*Math.PI*u):u;return a.depth*Math.sin(Math.PI*f)**2}
 for(let j=0;j<=Math.floor(100*end);j++){
 let t=j/100,v=[depth(t),(depth(t+.01)-depth(t-.01))/6,(depth(t+.01)+depth(t-.01)-2*depth(t))/.09][metric]
 line+=(line?'L':'M')+(35+w*(i+t)).toFixed(2)+' '+y(Math.max(min,Math.min(cap,v))).toFixed(2)
 }
 })
 for(let j=0;j<=4;j++)svg+=`<text x="${35+298*j/4}" y="174" text-anchor="middle" class="axis">${+(3*n*j/4).toFixed(2)}s</text>`
 return `<svg class="plot" viewBox="0 0 350 182" aria-label="${labels[metric]}随时间变化"><text x="3" y="13" class="axis">${labels[metric]}</text>${svg}<path d="${line}" fill="none" stroke="#ff5a2b" stroke-width="2.5" stroke-linejoin="round"/></svg>`
}
function tabs(){return '<div class="tabs">'+(page==='report'?['行程','速度','加速度','负荷']:['行程','速度','加速度']).map((x,i)=>`<button class="${metric===i?'sel':''}" onclick="changeMetric(${i})">${x}</button>`).join('')+'</div>'}
function changeMetric(i){metric=i;$('#types').innerHTML=tabs();if(page==='live')paint();else drawSet()}
function begin(){
 page='live';metric=0;sets=[[]];started=Date.now();rest=false;launch()
}
let setStart
function launch(){
 setStart=Date.now()
 screen(`<div class="row"><span class="tag">模拟训练</span><span id="clock"></span></div><div id="live" class="live center"></div>`+section('实时曲线','<small>最近 4 次 · 橙色区域为助力</small>')+'<div id="types">'+tabs()+'</div><div id="chart"></div><div id="note" class="sub"></div><button id="skip" class="link" style="margin:14px auto;padding:8px" onclick="skip()">模拟至第 18 次</button>',`<div class="actions"><button class="secondary" id="nextSet" onclick="nextSet()">结束本组</button><button class="primary" onclick="finish()">结束运动</button></div>`,trainingCards[deckIndex][0],'finish()')
 paint();timer=setInterval(paint,100)
}
function current(){let s=sets.at(-1);return movement(s.length+1,18,extra)}
function paint(){
 let s=sets.at(-1),time=(Date.now()-setStart)/3000
 while(!rest&&s.length<Math.floor(time)){s.push(current());if(s.length===20)rest=true}
 let t=rest?1:time%1,a=rest?s.at(-1):current(),aid=rest?0:a.aid*Math.min(1,Math.max(0,(t-.32)/.16))
 $('#clock').textContent=clock(elapsed())
 $('#live').innerHTML=`<small>第 ${sets.length} 组 · ${rest?'组间休息':mode}</small><div class="huge">${pad(s.length)}<span class="unit">次</span></div>`+metrics([['基础配重',base,'kg'],['附加阻力',(extra-aid).toFixed(1),'kg'],['已提供助力',aid.toFixed(1),'kg']])
 $('#chart').innerHTML=graph(rest?s.slice(-4):[...s.slice(-3),a],t)
 $('#note').textContent=rest?'本组完成 '+s.length+' 次，其中辅助完成 '+s.filter(a=>a.aid).length+' 次。':aid?'第 '+(s.length+1)+' 次 · 检测到受阻，正在提供助力':s.length<3?'正在采集前 3 次动作，建立个人基准。':'第 '+(s.length+1)+' 次 · '+(t<.5?'发力中':'回程中')
 $('#skip').hidden=rest||s.length>=17;$('#skip').style.display=$('#skip').hidden?'none':'flex'
 $('#nextSet').textContent=rest?'开始下一组':'结束本组';$('#nextSet').disabled=!s.length
}
function skip(){const jump=52000-(Date.now()-setStart);started-=jump;setStart-=jump;paint()}
function nextSet(){if(rest){sets.push([]);rest=false;launch()}else{rest=true;paint()}}
function finish(){
 let s=sets.at(-1),attempt=!rest&&current().aid&&(Date.now()-setStart)%3000>1200
 if(attempt){let a=current();a.failed=true;a.depth=32;s.push(a)}
 clearInterval(timer)
 if(!sets.flat().length){home();return}
 records.unshift({exercise:deckIndex,t:Date.now(),d:elapsed(),base,mode,extra,sets:sets.filter(s=>s.length)})
 localStorage.clipSessionsV1=JSON.stringify(records);origin='home';report(0)
}
