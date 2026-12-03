const exercise=r=>r.exercise??0
const nameOf=r=>trainingCards[exercise(r)][0]
let scanTimer,spanCount=8,filterId=-1,profile=JSON.parse(localStorage.clipUser||'{"name":"训练者","avatar":-1}'),draft
// Preserve earlier sessions. Backfill demo history once, without inventing sessions on idle days.
if(!localStorage.clipHistory2){
 const anchor=records.at(-1)?.t||Date.now()
 ;[1,2,3,4,5,6,1,2,3,4,5,6,0,1,2,3,4,5,6].forEach((id,k)=>{
 const r=sample(anchor-(k*2+1+(k>7?9:0))*day,540+k%5*90,Math.max(10,19-Math.floor(k/3)-k%3))
 r.exercise=id;r.base=[20,25,10,12.5,15,7.5,5][id];records.push(r)
 })
 localStorage.clipSessionsV1=JSON.stringify(records);localStorage.clipHistory2='1'
}
function hero(){let [name,en]=trainingCards[deckIndex];return `<div class="hero mini">${photo(deckIndex)}<span class="glass"><span><span class="eyebrow">${en}</span><strong>${name}</strong></span></span></div>`}
function pair(start=false){
 if(paired){modal('已匹配设备',`<div class="row found"><span class="device-mark">${symbol}</span><b class="grow">${deviceName}</b><small>模拟连接</small></div><div class="row line"><span>${mode}</span><b class="orange">+${extra.toFixed(1)} kg</b></div><p class="sub">训练记录保存在本机</p>`,'解除匹配','connect(false,false)','完成');return}
 modal('匹配设备','<div id="search"><p><i class="pulse"></i> 正在搜索附近的蓝牙设备…</p></div><small>原型模拟搜索，不连接真实硬件。</small>','重新搜索','pair('+start+')')
 scanTimer=setTimeout(()=>{let el=$('#search');if(el)el.innerHTML=`<button class="row found" onclick="closeModal();connect(true,${start})"><span class="device-mark">${symbol}</span><b class="grow">${deviceName}</b><b class="orange">确认匹配</b></button>`},850)
}
function connect(on,start){paired=on;localStorage.clipPairV1=on?'1':'0';if(start&&on)begin();else if(page==='prep')prep();else home(page)}
function avatar(i){return `<span class="avatar ${i===-1?'default-avatar':''}">${i===-1?symbol:photo(i)}</span>`}
function edit(){
 draft=profile.avatar
 modal('编辑资料',`<div class="avatars"><button aria-label="PINX 标志头像" onclick="chooseAvatar(-1)">${avatar(-1)}</button>${trainingCards.map((_,i)=>`<button aria-label="头像 ${i+1}" onclick="chooseAvatar(${i})">${avatar(i)}</button>`).join('')}</div><label>用户名<input id="nickname" maxlength="16" placeholder="输入用户名"></label>`,'保存','', '取消')
 $('#nickname').value=profile.name;chooseAvatar(draft)
 $('.sheet .primary').onclick=()=>{let name=$('#nickname').value.trim();if(!name){$('#nickname').focus();return}profile={name,avatar:draft};localStorage.clipUser=JSON.stringify(profile);closeModal();home('me')}
}
function chooseAvatar(i){draft=i;document.querySelectorAll('.avatars button').forEach((b,k)=>b.classList.toggle('picked',k-1===i))}
function record(r,i){return `<button class="row record" onclick="report(${i})"><span class="thumb">${photo(exercise(r))}</span><span class="grow"><b>${nameOf(r)}</b><small>${date(r.t)} · ${r.sets.length} 组 · ${done(r).length} 次</small></span><span class="muted">${clock(r.d)}</span>${icon('next',16)}</button>`}
function overview(){
 let w=records.filter(r=>r.t>=monday),n=w.reduce((a,r)=>a+done(r).length,0),free=w.reduce((a,r)=>a+ind(r),0)
 const bars=Array.from({length:7},(_,i)=>w.filter(r=>Math.floor((r.t-monday)/day)===i).reduce((s,r)=>s+r.d,0))
 return `<div class="panel overview"><div class="ring" style="--rate:${n?free/n*100:0}%"><div><b>${n?Math.round(free/n*100)+'%':'—'}</b><small>独立完成</small></div></div><div class="grow"><div class="row"><b>本周 · ${w.length} 场</b><small>${Math.round(bars.reduce((a,b)=>a+b,0)/60)} 分钟</small></div><div class="bars">${bars.map((v,i)=>`<span><i style="height:${v?Math.max(5,v/Math.max(...bars)*42):3}px;background:${v?orange:'#484849'}"></i>${'一二三四五六日'[i]}</span>`).join('')}</div></div></div>`
}
function home(id='home'){
 page=origin=id
 let mine=id==='me'
 screen(mine?`<button class="person row" onclick="edit()" aria-label="编辑资料">${avatar(profile.avatar)}<span class="grow"><strong id="username"></strong><small>${paired?`已匹配 · ${deviceName}（模拟）`:'未匹配 · 记录仅保存在本机'}</small></span>${icon('next',18)}</button>`+overview()+'<div id="trend"></div>'+section('训练记录',periodMenu())+'<div id="history"></div>':`<div class="row headline"><h1>运动</h1></div>`+deckMarkup()+presetPanel()+weekly()+section('最近训练',`<button class="link" onclick="home('me')">全部记录 ${icon('next',15)}</button>`)+record(records[0],0))
 if(!mine){previewStep=savedStep;mountDeck();return}
 $('#username').textContent=profile.name;trend()
}
let historyPeriod='month'
const periods=[['week','最近 7 天'],['month','最近一个月'],['quarter','最近三个月'],['half','最近半年'],['year','最近一年'],['all','全部时间']]
const projects=[['-1','全部项目'],...trainingCards.map(([name],i)=>[String(i),name])]
function filterButton(kind){
 const time=kind==='period',options=time?periods:projects
 const current=options.find(([key])=>key===(time?historyPeriod:String(filterId)))
 return `<button class="filterButton" data-filter="${kind}" aria-label="${time?'训练记录时间':'筛选训练项目'}" aria-haspopup="listbox" aria-expanded="false" onclick="openFilter(this)">${current[1]}${icon('next',14)}</button>`
}
function periodMenu(){return filterButton('period')}
let activeFilter
function closeFilter(restore=false){
 if(!activeFilter)return false
 const {trigger,menu}=activeFilter
 activeFilter=null;menu.remove()
 trigger.setAttribute('aria-expanded','false')
 trigger.removeAttribute('aria-controls')
 if(restore)trigger.focus({preventScroll:true})
 return true
}
function openFilter(trigger){
 if(activeFilter?.trigger===trigger){closeFilter(true);return}
 closeFilter()
 const kind=trigger.dataset.filter,time=kind==='period',options=time?periods:projects
 const current=time?historyPeriod:String(filterId)
 const menu=document.createElement('div')
 menu.className='filterMenu';menu.id='filterList';menu.setAttribute('role','listbox')
 menu.setAttribute('aria-label',trigger.getAttribute('aria-label'))
 menu.innerHTML=options.map(([key,label])=>`<button role="option" aria-selected="${key===current}" data-value="${key}">${label}</button>`).join('')
 app.append(menu);activeFilter={trigger,menu,scroll:$('main').scrollTop,width:app.clientWidth,height:app.clientHeight}
 trigger.setAttribute('aria-expanded','true');trigger.setAttribute('aria-controls',menu.id)
 const anchor=trigger.getBoundingClientRect(),box=app.getBoundingClientRect()
 const bottom=$('nav').getBoundingClientRect().top-anchor.bottom-6,top=anchor.top-box.top-7
 const above=bottom<menu.scrollHeight&&top>bottom
 menu.style.right=(box.right-anchor.right)+'px'
 menu.style[above?'bottom':'top']=(above?box.bottom-anchor.top:anchor.bottom-box.top)+4+'px'
 menu.style.maxHeight=Math.max(44,above?top:bottom)+'px'
 const selected=menu.querySelector('[aria-selected=true]')
 menu.scrollTop=Math.max(0,selected.offsetTop-menu.clientHeight/2)
 selected.focus({preventScroll:true})
 menu.onclick=e=>{
  const option=e.target.closest('[role=option]')
  if(!option)return
  const key=option.dataset.value
  closeFilter()
  if(time){historyPeriod=key;trigger.outerHTML=periodMenu();renderHistory()}
  else {filterId=Number(key);trend()}
  document.querySelector('[data-filter="'+kind+'"]').focus({preventScroll:true})
 }
 menu.onkeydown=e=>{
  if(e.key==='Escape'){e.preventDefault();closeFilter(true);return}
  if(e.key==='Tab'){closeFilter(true);return}
  const dir={ArrowUp:-1,ArrowDown:1}[e.key]
  if(dir){e.preventDefault();const items=[...menu.children];items[(items.indexOf(e.target)+dir+items.length)%items.length].focus()}
 }
}
document.addEventListener('pointerdown',e=>{
 if(activeFilter&&!activeFilter.menu.contains(e.target)&&!activeFilter.trigger.contains(e.target))closeFilter()
},true)
document.addEventListener('scroll',e=>{if(activeFilter&&e.target===$('main')&&Math.abs(e.target.scrollTop-activeFilter.scroll)>2)closeFilter()},true)
window.addEventListener('resize',()=>{if(activeFilter&&(activeFilter.width!==app.clientWidth||activeFilter.height!==app.clientHeight))closeFilter()})
function historyStart(period,today=new Date()){
 if(period==='all')return -Infinity
 const y=today.getFullYear(),m=today.getMonth(),d=today.getDate()
 if(period==='week')return new Date(y,m,d-6).getTime()
 const from=m-({month:1,quarter:3,half:6,year:12}[period])
 const lastDay=new Date(y,from+1,0).getDate()
 return new Date(y,from,Math.min(d,lastDay)).getTime()
}
function projectRecords(){
 return records.map((r,i)=>({r,i})).filter(({r})=>filterId<0||exercise(r)===filterId)
}
function renderHistory(){
 const start=historyStart(historyPeriod)
 const rows=projectRecords().filter(({r})=>r.t>=start)
 $('#history').innerHTML=rows.map(({r,i})=>record(r,i)).join('')||'<p class="sub center">这段时间没有训练记录</p>'
}
function trend(){
 const list=projectRecords()
 const latest=new Map(),points=[]
 for(const {r} of [...list].reverse()){
  let key=exercise(r)+'/'+(r.base+r.extra)
  let pct=100*ind(r)/r.sets.flat().length
  latest.set(key,pct)
  points.push({r,value:[...latest.values()].reduce((a,b)=>a+b,0)/latest.size})
 }
 const p=points.slice(-spanCount)
 $('#trend').innerHTML=section('训练趋势',filterButton('project'))+`<div class="panel trend"><div class="row"><button class="link" onclick="explain()">综合独立率 ⓘ</button><div class="ranges">${[8,16,Infinity].map(n=>`<button class="${n===spanCount?'sel':''}" onclick="spanCount=${n};trend()">${isFinite(n)?n+' 场':'全部'}</button>`).join('')}</div></div><div id="linePlot"></div></div>`
 renderHistory()
 if(!p.length){$('#linePlot').innerHTML='<p class="sub">完成训练后显示趋势</p>';return}
 const lo=Math.max(0,Math.floor(Math.min(...p.map(o=>o.value))/10)*10-5),hi=Math.min(100,Math.ceil(Math.max(...p.map(o=>o.value))/10)*10+5)
 const x=i=>12+i*283/Math.max(1,p.length-1),y=v=>100-90*(v-lo)/(hi-lo)
 const path=p.map(({value},i)=>(i?'L':'M')+x(i)+' '+y(value)).join(' ')
 $('#linePlot').innerHTML=`<div id="score"></div><svg id="spark" viewBox="0 0 310 110" role="img" aria-label="按训练场次的综合独立率"><defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="#FD5800" stop-opacity=".38"/><stop offset="1" stop-color="#FD5800" stop-opacity="0"/></linearGradient></defs>${[15,55,95].map(v=>'<path d="M0 '+v+'h310" stroke="#ffffff1a" stroke-dasharray="3 4"/>').join('')}<path d="${path}V108H12Z" fill="url(#shade)"/><path d="${path}" stroke="${orange}" stroke-width="2.5" fill="none"/>${p.map((o,i)=>`<circle cx="${x(i)}" cy="${y(o.value)}" r="3" fill="#FD5800"/>`).join('')}<circle cx="${x(p.length-1)}" cy="${y(p.at(-1).value)}" r="5" stroke="white" stroke-width="2" fill="${orange}"/></svg><div class="row"><small>${date(p[0].r.t)}</small><small>${p.length} 场</small><small>${date(p.at(-1).r.t)}</small></div>`
 const value=p.at(-1).value,diff=points.at(-2),delta=diff?+(value-diff.value).toFixed(1):0
 $('#score').innerHTML=`<b class="num">${value.toFixed(1)}%</b> <small class="orange">${diff?'较上场 '+(delta>0?'+':'')+delta+' 个百分点':'首次记录'}</small>`
}
function explain(){modal('综合独立率','<p>每个项目按起始负荷分开统计，取各档最近一场的独立完成次数占全部尝试的比例，再取平均。新增项目也会改变均值。</p><p>只记录实际训练场次，休息不计零分。点击下方训练记录查看报告。</p>','知道了','');$('.sheet .secondary').remove()}
home()
