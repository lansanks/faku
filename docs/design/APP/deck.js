let lastSound=-Infinity
function interactionSound(kind){
 const now=performance.now()
 if(now-lastSound<(kind==='detent'?55:90))return
 lastSound=now
 if(window.Deck){Deck.feedback?.(kind==='detent');return}
 const audio=new Audio(kind+'.wav')
 audio.volume=kind==='detent'?.11:.09
 audio.play().catch(()=>{})
}
// Motion model from fitness-deck. Bind a fresh controller each time the home view mounts.
const trainingCards=[
 ['高位下拉','LAT PULLDOWN'],['坐姿划船','SEATED ROW'],['绳索面拉','FACE PULL'],
 ['龙门架夹胸','CABLE FLY'],['绳索下压','ROPE PUSHDOWN'],['拉索弯举','CABLE CURL'],['单臂侧平举','CABLE LATERAL RAISE']
]
// The two-column atlas follows trainingCards order. The eighth illustration is an alternate.
function photo(i){
 return `<span class="art tile${i}" style="--x:${i%2*100}%;--y:${Math.floor(i/2)*100/3}%"></span>`
}
let deckIndex=0,unmountDeck=()=>{}
function deckMarkup(){
 return `<section class="deck" aria-label="训练卡"><div class="window"><div id="track">${trainingCards.map(([name,en],i)=>`<button class="photo" aria-label="${name}">${photo(i)}<span class="glass"><span><span class="eyebrow">${en}</span><strong>${name}</strong></span><span class="go">${icon("next",22)}</span></span></button>`).join('')}</div></div><div class="pager"><button aria-label="上一张" id="prev">${icon('back',17)}</button><output aria-live="polite" id="count"></output><button aria-label="下一张" id="next">${icon('next',17)}</button></div></section>`
}
function mountDeck(){
const track = document.querySelector('#track'), frame = track.parentElement;
const cards = Array.from(track.children), total = cards.length;
const images = cards.map(card => card.querySelector('.art'));
const reduce = matchMedia('(prefers-reduced-motion: reduce)');
const wrap = n => ((n % total) + total) % total;
const clamp = (n, lo, hi) => Math.max(lo, Math.min(n, hi));
// target 是已经提交的页；position 是手指或弹簧所在的位置，可跨首尾连续变化。
let target = deckIndex, position = deckIndex, drag = null, raf = 0, width = 1;

function paint() {
  cards.forEach((card, i) => {
    const d = wrap(i - position + total / 2) - total / 2;
    const depth = Math.min(1, Math.abs(d));
    // 最远的一张在环绕换边前已经隐去；两端与普通页共享同一条运动轨迹。
    const opacity = reduce.matches ? Number(i === wrap(target)) : clamp((1.42 - Math.abs(d)) * 2.6, 0, 1);
    card.style.opacity = opacity;
    card.style.zIndex = String(100 - Math.round(Math.abs(d) * 50));
    card.style.transform = reduce.matches ? 'none' :
      `translate3d(${d * width * .91}px,${depth * 10}px,0) rotateY(${-d * 19}deg) rotateZ(${d * 2}deg) scale(${1 - depth * .14})`;
    images[i].style.transform = reduce.matches ? 'none' : `translateX(${-d * 1.5}%) scale(1.035)`;
    card.style.setProperty('--sheen', String(Math.sin(depth * Math.PI) * .74));
    card.style.setProperty('--light-x', `${-d * 55}%`);
  });
}
function measure() { width = track.clientWidth || 1; paint(); }
function stop() { cancelAnimationFrame(raf); raf = 0; }
function settle(speed = 0) {
  stop();
  if (reduce.matches) { position = target; paint(); return; }
  const start = performance.now(), offset = position - target;
  const velocity = clamp(speed, -4, 4), k = 18;
  function tick(now) {
    const t = (now - start) / 1000;
    const diff = (offset + (velocity + k * offset) * t) * Math.exp(-k * t);
    if (t > .6 || (t > .12 && Math.abs(diff) < .0015)) {
      position = target; raf = 0;
    } else { position = target + diff; raf = requestAnimationFrame(tick); }
    paint();
  }
  raf = requestAnimationFrame(tick);
}
function label() {
  const index = wrap(target);
  cards.forEach((c,i)=>{c.tabIndex=i===index?0:-1;c.setAttribute('aria-hidden',String(i!==index))});
  document.querySelector('#count').innerHTML = `<b>${pad(index+1)}</b><span class="steps" aria-hidden="true">${cards.map((_,k)=>`<i class="${k===index?'current':''}"></i>`).join('')}</span><span class="total">${pad(total)}</span>`;
}
function commit(delta, speed = 0) {
  drag = null;
  const from = wrap(target);
  target += delta;
  label(); settle(speed);
  deckIndex = wrap(target);
  interactionSound('swipe')
  if (window.Deck) Deck.turn(delta, from, deckIndex);
}
function cancel() { if (drag) { drag = null; settle(); } }

let moved=false
frame.onpointerdown=e=>{
 if(!e.isPrimary||e.button!==0)return
 stop();moved=false
 drag={x:e.clientX,y:e.clientY,origin:position,last:e.clientX,time:performance.now(),v:0,horizontal:false,id:e.pointerId}
}
frame.onpointermove=e=>{
 if(!drag||e.pointerId!==drag.id)return
 const dx=e.clientX-drag.x,dy=e.clientY-drag.y
 if(!drag.horizontal){
  if(Math.max(Math.abs(dx),Math.abs(dy))<6)return
  moved=true
  if(Math.abs(dy)>Math.abs(dx)){cancel();return}
  drag.horizontal=true;frame.setPointerCapture(e.pointerId)
 }
 const now=performance.now()
 drag.v=(e.clientX-drag.last)/Math.max(8,now-drag.time)
 drag.last=e.clientX;drag.time=now
 position=drag.origin-clamp(dx/(width*.91),-.98,.98)
 if(!raf)raf=requestAnimationFrame(()=>{raf=0;paint()})
}
frame.onpointerup=e=>{
 if(!drag||e.pointerId!==drag.id)return
 const dx=e.clientX-drag.x,velocity=performance.now()-drag.time<100?drag.v:0
 const flick=Math.abs(dx)>=20&&Math.abs(velocity)>.45&&velocity*dx>0
 if(drag.horizontal&&(Math.abs(dx)>width*.22||flick))commit(dx<0?1:-1,-velocity*1000/width)
 else cancel()
}
frame.onpointercancel=cancel
frame.onpointerleave=()=>{if(drag&&!drag.horizontal)cancel()}
cards.forEach((card,i)=>card.onclick=e=>{
 if(e.detail&&moved)return
 if(i!==wrap(target)){commit(i===wrap(target+1)?1:-1);return}
 prep()
})
const keys=e=>{
 if(e.defaultPrevented||$('.overlay')||e.target.closest?.('input,select,textarea,[role=slider]'))return
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();commit(e.key==='ArrowLeft'?-1:1)}
}
$('#prev').onclick=()=>commit(-1)
$('#next').onclick=()=>commit(1)
const observer=new ResizeObserver(measure)
observer.observe(track)
document.addEventListener('keydown',keys)
unmountDeck=()=>{stop();observer.disconnect();document.removeEventListener('keydown',keys);unmountDeck=()=>{}}
measure();label()
}
