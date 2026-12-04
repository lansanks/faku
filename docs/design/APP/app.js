const $=s=>document.querySelector(s),app=$('#app'),orange='#FD5800'
const paths={bt:'M6 7l12 10-6 5V2l6 5L6 17',back:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',sport:'M3 9v6m3-9v12m12-12v12m3-9v6M6 12h12M1 12h2m18 0h2',me:'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21v-2a8 6 0 0 1 16 0v2',close:'M5 5l14 14M5 19L19 5'}
const icon=(name,n=22)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="${paths[name]}"/></svg>`
const logo='<img class="logo" src="brand/PINX-primary-white-ink.svg" alt="PINX">'
const symbol='<img class="pinx-symbol" src="brand/PINX-symbol.svg" alt="">'
const deviceName='PINX 01'
let page='home',paired=!window.Deck&&localStorage.clipPairV1==='1',base=20,selected,origin='home',group=0,rep=0,metric=0,timer,started,sets,rest=false,mode='预加载助力',extra=5
const now=new Date(),day=86400000,monday=new Date(now.getFullYear(),now.getMonth(),now.getDate()-(now.getDay()+6)%7).getTime()
const pad=n=>String(n).padStart(2,'0'),date=t=>{let d=new Date(t);return (d.getMonth()+1)+'月'+d.getDate()+'日'},clock=t=>pad(Math.floor(t/60))+':'+pad(t%60)
const elapsed=()=>Math.floor((Date.now()-started)/1000)
function movement(i,first,load,failed=false){
 const aid=i>=first?Math.min(load,(i-first+1)*.5):0
 return {aid,failed,depth:failed?32:56+i%4,seconds:3}
}
function sample(t,d,first,count=1){
 return {t,d,base:20,extra:5,mode:'预加载助力',sets:Array.from({length:count},(_,k)=>Array.from({length:20},(_,j)=>movement(j+1,first-k,5)))}
}
let records=JSON.parse(localStorage.clipSessionsV1||'null')
if(!records){
 const t=now.getTime()-3600000
 records=[sample(t,720,20),sample(t-2*day,1080,18,3),sample(t-7*day,795,18),sample(t-10*day,900,17,2)]
 records[3].sets[1].push(movement(21,17,5,true))
 localStorage.clipSessionsV1=JSON.stringify(records)
}
const done=r=>r.sets.flat().filter(a=>!a.failed),ind=r=>done(r).filter(a=>!a.aid).length
const metrics=items=>'<div class="metrics">'+items.map(([l,v,u])=>`<div><small>${l}</small><b class="num">${v}</b><span class="unit">${u}</span></div>`).join('')+'</div>'
const section=(s,right='')=>`<div class="row section"><h2>${s}</h2>${right}</div>`
const device=()=>`<button class="pair" onclick="pair()"><span class="orange">${icon('bt',18)}</span>${paired?deviceName+' · 模拟':'匹配设备'}</button>`
function screen(body,foot='',title='',back=''){
 const previousPage=app.dataset.page;
 if(app.dataset.page==='debug' && page!=='debug')stopDebug();
 if(app.dataset.page==='home')cancelRulerDrag();
 unmountTorque();unmountDeck();clearInterval(timer)
 document.title='PINX · '+(title||(page==='me'?'我的':'运动'))
 app.dataset.page=page;app.innerHTML=`<header>${title?`<button aria-label="返回" onclick="${back}">${icon('back')}</button><strong>${title}</strong>${symbol}`:logo+device()}</header><main>${body}</main>${foot?'<footer>'+foot+'</footer>':`<nav>${[['home','sport','运动'],['me','me','我的']].map(([id,i,label])=>`<button class="${page===id?'active':''}" onclick="home('${id}')">${icon(i,24)}${label}</button>`).join('')}</nav>`}`
 if(page==='home'){
   app.querySelector('#preset').insertAdjacentHTML('afterend',
     `<button class="record row debug-entry" onclick="openDebug()"><strong>调试模式</strong><small>电机台架 ${icon('next',16)}</small></button>`);
 }
 if(window.pinxSync)window.pinxSync()
 else if(page==='home')syncStatus()
 if(previousPage==='debug'&&page!=='debug')syncTorque=null;
}
function modal(title,body,ok,action,cancel='取消'){
 closeModal()
 app.insertAdjacentHTML('beforeend',`<div class="overlay" onclick="if(event.target===this)closeModal()"><section class="sheet" role="dialog" aria-label="${title}"><h2>${title}</h2>${body}<div class="actions"><button class="secondary" onclick="closeModal()">${cancel}</button><button class="primary" onclick="closeModal();${action}">${ok}</button></div></section></div>`)
}
function closeModal(){clearTimeout(scanTimer);$('.overlay')?.remove()}
function weekly(){
 let week=records.filter(r=>r.t>=monday)
 return section('本周训练',`<small>${date(monday)} – ${date(monday+6*day)}</small>`)+`<div class="panel">${metrics([['训练次数',week.length,'次'],['累计时长',Math.round(week.reduce((s,r)=>s+r.d,0)/60),'分钟'],['完成动作',week.reduce((s,r)=>s+done(r).length,0),'次']])}<div class="week">${[...'一二三四五六日'].map((x,i)=>`<span class="${week.some(r=>Math.floor((r.t-monday)/day)===i)?'done':''} ${i===(now.getDay()+6)%7?'today':''}">${x}</span>`).join('')}</div></div>`
}
function prep(){
 page='prep'
 screen(hero()+section('基础配重','<small>器械插销档位</small>')+`<div class="panel center"><div class="weight row"><button aria-label="减少配重" onclick="adjust(-2.5)">−</button><input type="number" aria-label="基础配重" inputmode="decimal" min="0" step="any" value="${base}" oninput="updateBase()"><b>kg</b><button aria-label="增加配重" onclick="adjust(2.5)">+</button></div><div id="sum" class="sub"></div></div>`+section('智能配重片',device())+`<div class="line row"><span>当前模式</span>${paired?mode:'未连接'}</div><div class="line row"><span>当前附加阻力</span>${paired?extra.toFixed(1)+' kg':'—'}</div><p class="sub">附加阻力使用首页预设，模式由设备旋钮设置。</p>`,`<button id="start" class="primary" onclick="paired?begin():pair(true)">开始运动</button>`,'运动准备','home()')
 updateBase()
}
function adjust(n){$('input').value=Math.max(0,Number($('input').value)+n).toFixed(1);updateBase()}
function updateBase(){let v=$('input').valueAsNumber,valid=Number.isFinite(v)&&v>0;if(valid)base=v;$('#start').disabled=!valid;$('#sum').textContent=!valid?'请输入大于 0 的基础配重':window.Deck?'模拟起始负荷 '+(v+extra).toFixed(1)+' kg':paired?'已标定 1∶1 · 起始负荷 '+(v+extra).toFixed(1)+' kg':'开始前请确认蓝牙连接'}
