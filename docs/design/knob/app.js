const $=id=>document.getElementById(id), app=$('app'),dial=$('dial'),fmt=n=>(n/10).toFixed(1),pad=n=>String(n).padStart(2,'0'),time=s=>pad(Math.floor(s/60))+':'+pad(s%60),modeName=m=>m?'预加载助力':'恒定阻力';
const icon=(p,s=20)=>'<svg width="'+s+'" height="'+s+'" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round" fill="none"><path d="'+p+'"/></svg>';
const arrow=icon('M4 12h16m-7-7 7 7-7 7'),back=icon('M15 5l-7 7 7 7'),bt=icon('M5 6l13 12-6 4V2l6 4L5 18',16),pulse=icon('M2 12h5l3-8 4 16 3-8h5'),user=icon('M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a8 5 0 0 1 16 0v2');
$('toggle').innerHTML=icon('M5 4l4 4 4-4M5 10l4 4 4-4M3 20h18v-5h-4')+'双击切换模式';
$('rotate').outerHTML='<span class="row muted">'+icon('M4 10a8 8 0 1 1 2 8M4 4v6h6',17)+'拖动旋钮调阻力</span>';
let val=5,mode=false,aid=0,page='home',paired=localStorage.pinPaired==='1',base=20,work=null,record=null,metric=0,selected=0,group=0,busy=false,step=0,phase='等待下拉',timer,drag,last=0,active=null;
let historyList=JSON.parse(localStorage.pinHistory||'[]');
const rep=(a=0,ok=true,v=50,m=true)=>({a,ok,v,m});
const sample={date:Date.now(),sec:96,base:20,groups:[Array.from({length:20},(_,i)=>rep(i<17?0:5))],sample:true};
const records=()=>historyList.length?historyList:[sample],all=w=>w.groups.flat(),done=t=>t.filter(r=>r.ok).length,sets=()=>work.groups.at(-1);
let marks='';for(let i=0;i<=50;i++){let a=(i*5.4-135)*Math.PI/180,x=r=>250+r*Math.sin(a),y=r=>250-r*Math.cos(a);marks+='<g><path d="M'+x(209)+' '+y(209)+'L'+x(i%10?216:224)+' '+y(i%10?216:224)+'" stroke-width="'+(i%10?1.5:3)+'" />'+(i%10?'':'<text x="'+x(240)+'" y="'+(y(240)+6)+'" font-family="Arial" font-weight="bold" font-size="17" text-anchor="middle" stroke="none">'+i/10+'</text>')+'</g>'}
$('scale').innerHTML=marks;
const modeIcons=[
 '<rect x="1" y="7" width="3" height="10" rx="1"/><rect x="5" y="4" width="4" height="16" rx="1.2"/><path d="M9 10.5h10v3H9z"/><rect x="19" y="4" width="4" height="16" rx="1.2"/><rect x="24" y="7" width="3" height="10" rx="1"/>',
 '<path d="M3 10 14 2l11 8v5L14 7 3 15zm0 9 11-8 11 8v5l-11-8-11 8z"/>'
];
function display(){
 dial.style.setProperty('--a',(val*5.4-135)+'deg');dial.setAttribute('aria-valuenow',fmt(val-aid));$('value').textContent=fmt(val-aid);
 dial.setAttribute('aria-valuetext',modeName(mode)+'，'+fmt(val-aid)+' kg');
 if($('mode').dataset.mode!==String(mode)){
   $('mode').dataset.mode=String(mode);
   $('mode').innerHTML='<svg width="12cqw" height="10cqw" viewBox="0 0 28 24" fill="currentColor" aria-hidden="true">'+modeIcons[Number(mode)]+'</svg>';
 }
 Array.from($('scale').children).forEach((e,i)=>{e.style.stroke=i<=val?'#ff5b23':'#59595e';e.style.fill=i<=val?'#ff713f':'#aaaab2'});
 $('minus').disabled=busy||!val;$('plus').disabled=busy||val===50;$('toggle').disabled=busy;
 $('feedback').textContent=phase;for(let k of ['pull','stall','demo'])$(k).disabled=busy;
 if($('setting'))$('setting').textContent=modeName(mode)+' · '+fmt(val)+' kg';
 $('demo').textContent=work?'受阻未完成':'演示智能助力';if(page==='live')liveUpdate()
}
function tune(n){if(busy)return;val=Math.min(50,Math.max(0,val+n));phase=mode&&!val?'预加载为零，无可用助力':'等待下拉';display()}
function toggle(){if(busy)return;mode=!mode;tune(0)}
$('minus').onclick=()=>tune(-1);$('plus').onclick=()=>tune(1);$('toggle').onclick=toggle;
function angle(e){const b=dial.getBoundingClientRect();return Math.atan2(e.clientY-b.top-b.height/2,e.clientX-b.left-b.width/2)*180/Math.PI}
dial.onpointerdown=e=>{dial.setPointerCapture(e.pointerId);drag={a:angle(e),x:e.clientX,y:e.clientY,move:false,d:0}};
dial.onpointermove=e=>{if(!drag)return;let a=angle(e);drag.d+=(a-drag.a+540)%360-180;drag.a=a;if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>5)drag.move=true;if(!drag.move)return;let n=Math.trunc(drag.d/5.4);if(n){drag.d-=n*5.4;tune(n)}};
dial.onpointerup=()=>{if(drag&&!drag.move){let t=Date.now();if(t-last<390){toggle();last=0}else last=t}drag=null};dial.onpointercancel=()=>drag=null;
dial.onwheel=e=>{e.preventDefault();tune(-Math.sign(e.deltaY))};dial.onkeydown=e=>{if(e.key.startsWith('Arrow')){e.preventDefault();tune(['ArrowUp','ArrowRight'].includes(e.key)?1:-1)}};
const btn=(action,html,c='')=>'<button data-do="'+action+'" class="'+c+'">'+html+'</button>',row=(a,b)=>'<div class="row">'+a+b+'</div>',stats=items=>'<div class="stats">'+items.map(([l,v,u=''])=>'<div><small>'+l+'</small><b class="num">'+v+'</b><em>'+u+'</em></div>').join('')+'</div>',date=w=>new Date(w.date).toLocaleDateString('zh-CN',{month:'long',day:'numeric'}),title=(name,act='home')=>btn(act,back+name,'back');
function recent(w,i){let t=all(w);return btn('record'+i,row('<strong>高位下拉</strong>','<small>'+(w.sample?'示例记录':date(w))+'　›</small>')+stats([['基础配重',w.base,'kg'],['独立完成',done(t.filter(r=>!r.a)),'次'],['辅助完成',done(t.filter(r=>r.a)),'次']]),'card')}
const link=()=>'<span class="bt">'+bt+(paired?'设备已连接':'待配对')+'</span>';
function show(p){
 page=p;app.className='app '+p;app.scrollTop=0;$('nav').style.display=['home','mine'].includes(p)?'flex':'none';$('nav').innerHTML=btn('home',pulse+'运动',p==='home'?'on':'')+btn('mine',user+'我的',p==='mine'?'on':'');
 if(p==='home')app.innerHTML=row('<h1>运动</h1>',link())+btn('prepare','<div><small>背部训练</small><br><b>高位下拉</b></div><span class="go">'+arrow+'</span>','photo')+'<h2>最近训练</h2>'+recent(records()[0],0);
 if(p==='prepare')app.innerHTML=row(title('运动准备'),link())+'<div class="photo short"><b>高位下拉</b></div>'+(paired?'<div class="card">'+row('<label for="base">基础配重</label>','<span><input id="base" type="number" min="0" max="999" step="0.1" value="'+base+'"> kg</span>')+'<div class="line"></div><br>'+row('<small>旋钮设定</small>','<b id="setting"></b>')+'</div><div class="notice">填写器械插销所在档位，附加阻力由旋钮设置。</div>'+btn('start','开始运动','primary'):'<h2>发现附近设备</h2><div class="card">'+row('智能配重片 01',bt)+'</div>'+btn('pair','确认连接','primary'));
 if(p==='live')app.innerHTML=row('<h1>高位下拉</h1>','<b id="elapsed"></b>')+'<div class="card"><small id="setTitle"></small>'+row('<div><b class="num liveCount" id="count"></b> 次</div>','<span class="orange" id="state"></span>')+stats([['当前附加阻力','<span id="current"></span>','kg'],['已提供助力','<span class="orange" id="aid"></span>','kg']])+'</div>'+graphBox()+'<div id="prompt" class="notice"></div>'+row(btn('next','下一组','soft'),btn('finish','结束运动','primary'));
 if(p==='mine'){let d=new Date();d.setHours(0,0,0,0);d.setDate(d.getDate()-(d.getDay()+6)%7);let wk=historyList.filter(w=>w.date>=+d);app.innerHTML='<h1>我的</h1><h2>本周训练</h2><div class="card">'+stats([['训练',wk.length,'次'],['累计时长',time(wk.reduce((s,w)=>s+w.sec,0))],['项目',wk.length?1:0,'项']])+(wk.length?'<div class="line">高位下拉</div>':'')+'</div><h2>训练记录</h2>'+records().map(recent).join('')}
 if(p==='report')report();
 display()
}
function graphBox(){return '<div class="card">'+row('<b>运动曲线</b>','<small><i class="dot"></i>助力区间</small>')+'<div id="tabs" class="tabs"></div><div id="plot"></div></div>'}
function graph(reps,part=null){
 $('tabs').innerHTML=['下拉深度','速度','加速度'].map((x,i)=>btn('m'+i,x,i===metric?'chosen':'')).join('');
 let data=[],high=[],n=40,items=part?[...reps,part]:reps,offset=Math.max(0,items.length-5);
 items.slice(offset).forEach((r,k)=>{let start=k*n,end=r===part?step:n;
 for(let j=0;j<=end;j++){let t=j/n,h=r.ok?60:32;if(r.stall||r.a){t=t<.25?t:t<.45?.25:(t-.45)/.55*.75+.25}
 data[start+j]=h*(1-Math.cos(2*Math.PI*t))/2}
 if(r.a)high.push([start+16,start+end])});
 let dx=260/Math.max(40,(items.length-offset)*n),unit=['cm','m/s','m/s²'][metric],max=[60,1,4][metric],ym=v=>metric?62-Math.max(-max,Math.min(v,max))*41/max:104-v*85/max;
 for(let m=0;m<metric;m++)data=data.map((v,i)=>i?(v-data[i-1])*(m?10:.1):0);
 let svg='<svg class="chart" viewBox="0 0 280 128"><g fill="#98989f" font-size="10"><text y="10">'+unit+'</text>';
 for(let i=0;i<3;i++){let y=19+42*i;svg+='<path d="M12 '+y+'H272" stroke="#323236" stroke-dasharray="3 4"/>'}
 high.forEach(([a,b])=>svg+='<rect x="'+(12+a*dx)+'" y="16" width="'+Math.max(0,(b-a)*dx)+'" height="89" fill="#ff5525" opacity=".17"/>');
 for(let i=0;i<data.length-1;i++)svg+='<path d="M'+(12+i*dx)+' '+ym(data[i])+'L'+(12+(i+1)*dx)+' '+ym(data[i+1])+'" stroke="'+(high.some(([a,b])=>i>=a&&i<b)?'#ff5826':'#ededee')+'" stroke-width="2.2" stroke-linecap="round"/>';
 $('plot').innerHTML=svg+'<text x="8" y="124">'+offset*4+' s</text><text x="272" y="124" text-anchor="end">'+Math.max(1,items.length)*4+' s</text></g></svg>'
}
function report(){
 let w=record,t=all(w),g=w.groups[group],r=g[selected],fi=w.groups.findIndex(s=>s.some(x=>x.a)),first=fi<0?'无':'第 '+(fi+1)+' 组 · 第 '+(w.groups[fi].findIndex(x=>x.a)+1)+' 次';
 app.innerHTML=row(title('训练报告',originPage),'<small>'+(w.sample?'示例 · ':'')+date(w)+'</small>')+'<h2>高位下拉</h2>'+row('<small>基础配重 '+w.base+' kg</small>','<small>'+time(w.sec)+' · '+w.groups.length+' 组</small>')+stats([['独立完成',done(t.filter(r=>!r.a)),'次'],['辅助完成',done(t.filter(r=>r.a)),'次'],['未完成',t.length-done(t),'次']])+'<div class="line">'+row('首次助力','<b class="orange">'+first+'</b>')+'</div><div class="wrap">'+w.groups.map((s,i)=>btn('g'+i,'第 '+(i+1)+' 组 · '+done(s)+' 次','chip '+(group===i?'chosen':''))).join('')+'</div><div class="wrap">'+g.map((x,i)=>btn('r'+i,(i+1)+(x.ok?'':' ×'),'chip '+(x.a?'orange ':'')+(selected===i?'chosen':''))).join('')+'</div><div class="notice">第 '+(selected+1)+' 次 · '+modeName(r.m)+' '+fmt(r.v)+' kg · 助力 '+fmt(r.a)+' kg'+(r.ok?'':' · 未完成')+'</div>'+graphBox();
 graph([r])
}
let originPage='home',solo=[];
function openReport(w,from){record=w;originPage=from;group=Math.max(0,w.groups.findIndex(s=>s.some(r=>r.a)));selected=Math.max(0,w.groups[group].findIndex(r=>r.a));metric=0;show('report')}
function start(){work={date:Date.now(),base,sec:0,groups:[[]]};metric=0;phase='等待下拉';show('live')}
function liveUpdate(){
 $('elapsed').textContent=time(work.sec);$('count').textContent=done(sets());$('setTitle').textContent='第 '+work.groups.length+' 组 · '+modeName(mode);$('state').textContent=phase;$('current').textContent=fmt(val-aid);$('aid').textContent=fmt(aid);$('prompt').textContent=busy?'模拟拉索运动中':mode&&baseline()<3?'建立动作基准 · '+baseline()+' / 3 次独立下拉':'使用拉索模拟区继续训练';
 app.querySelector('[data-do=next]').disabled=busy||!sets().length;app.querySelector('[data-do=finish]').disabled=busy||!all(work).length;graph(sets(),active)
}
function baseline(){return (work?sets():solo).filter(x=>x.ok&&!x.a).length}
function pull(stall=false,fail=false){
 if(busy)return;busy=true;step=0;let allow=stall&&mode&&baseline()>=3&&val>0;active={...rep(0,!fail,val,mode),stall};phase='下拉中';display();
 timer=setInterval(()=>{
 step++;
 if(stall&&step===10)phase='观察停滞';
 if(stall&&step===16)phase=allow?'逐步减阻':!mode?'维持恒阻':!val?'无可用助力':baseline()<3?'基准不足':'保持负荷';
 if(allow&&step>=16&&step<=(fail?25:20)){aid=Math.min(val,step-15);active.a=aid}
 if(step===22)phase=fail?'继续减阻':'恢复移动';if(step===26&&fail)phase='未完成';
 if(step===28)phase='回程中';
 if(step===40){(work?sets():solo).push(active);active=null;phase='配重落稳'}
 if(step>=41){aid=Math.max(0,aid-1);if(!aid){clearInterval(timer);busy=false;phase=fail?'未完成':allow?'已恢复预加载':'动作完成'}}
 display()
 },100)
}
$('pull').onclick=()=>pull();$('stall').onclick=()=>pull(true);
$('demo').onclick=()=>{
 if(work){if(!mode||!val||baseline()<3){phase=!mode?'请双击切换至助力':!val?'请先调高预加载':'请先完成 3 次下拉';display();return}pull(true,true);return}
 base=20;val=50;mode=true;start();work.sample=true;work.groups[0]=Array.from({length:17},()=>rep());work.date-=68000;work.sec=68;pull(true)
};
function reset(){clearInterval(timer);busy=false;val=5;mode=false;aid=0;work=active=null;solo=[];phase='等待下拉';base=20;show('home')}
$('reset').onclick=reset;
document.addEventListener('click',e=>{
 let b=e.target.closest('[data-do]');if(!b)return;let k=b.dataset.do;
 if(k==='pair'){paired=true;localStorage.pinPaired='1';show('prepare')}
 if(['home','mine','prepare'].includes(k))show(k);
 if(k==='start'){let f=$('base');f.required=true;if(!f.reportValidity()||busy)return;base=+f.value;start()}
 if(k==='next'){work.groups.push([]);phase='等待下拉';display()}
 if(k==='finish'){work.groups=work.groups.filter(s=>s.length);if(!work.sample){historyList.unshift(work);localStorage.pinHistory=JSON.stringify(historyList)}let w=work;work=null;solo=[];phase=w.sample?'演示结束':'训练已保存';openReport(w,'home')}
 if(k.startsWith('record'))openReport(records()[+k.slice(6)],page);
 if(/^m\d/.test(k)){metric=+k.slice(1);$('demo').textContent=work?'受阻未完成':'演示智能助力';if(page==='live')liveUpdate();else graph([record.groups[group][selected]])}
 if(/^[gr]\d/.test(k)){if(k[0]==='g'){group=+k.slice(1);selected=0}else selected=+k.slice(1);report()}
});
function tick(){$('clock').textContent=new Date().toTimeString().slice(0,5);if(work){work.sec=Math.floor((Date.now()-work.date)/1000);$('elapsed').textContent=time(work.sec)}}
tick();setInterval(tick,1000);show('home')

