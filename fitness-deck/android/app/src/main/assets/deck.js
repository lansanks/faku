'use strict';
const track = document.querySelector('#track'), frame = track.parentElement;
const cards = Array.from(track.children), total = cards.length;
const images = cards.map(card => card.querySelector('img'));
const reduce = matchMedia('(prefers-reduced-motion: reduce)');
const wrap = n => ((n % total) + total) % total;
const clamp = (n, lo, hi) => Math.max(lo, Math.min(n, hi));
// target 是已经提交的页；position 是手指或弹簧所在的位置，可跨首尾连续变化。
let target = 0, position = 0, drag = null, raf = 0, width = 1;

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
    images[i].style.transform = reduce.matches ? 'none' : `translateX(${-d * 3}%) scale(1.095)`;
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
  cards.forEach((c, i) => c.setAttribute('aria-hidden', String(i !== index)));
  document.querySelector('#count').textContent = `0${index + 1} / 0${total}`;
}
function commit(delta, speed = 0) {
  drag = null;
  const previous = wrap(target);
  target += delta;
  label(); settle(speed);
  if (window.Deck) Deck.turn(delta, previous, wrap(target));
}
function cancel() { if (drag) { drag = null; settle(); } }
frame.addEventListener('touchstart', e => {
  if (e.touches.length !== 1) { cancel(); return; }
  const p = e.touches[0];
  stop();
  drag = { x:p.clientX, y:p.clientY, origin:position, last:p.clientX, time:performance.now(), v:0, horizontal:false };
}, {passive:true});
frame.addEventListener('touchmove', e => {
  if (!drag) return;
  const p = e.touches[0], dx = p.clientX - drag.x, dy = p.clientY - drag.y;
  if (!drag.horizontal) {
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 6) return;
    if (Math.abs(dy) > Math.abs(dx)) { cancel(); return; }
    drag.horizontal = true;
  }
  e.preventDefault();
  const now = performance.now();
  drag.v = (p.clientX - drag.last) / Math.max(8, now - drag.time);
  drag.last = p.clientX; drag.time = now;
  position = drag.origin - clamp(dx / (width * .91), -.98, .98);
  if (!raf) raf = requestAnimationFrame(() => { raf = 0; paint(); });
}, {passive:false});
frame.addEventListener('touchend', e => {
  if (!drag) return;
  const dx = e.changedTouches[0].clientX - drag.x;
  const velocity = performance.now() - drag.time < 100 ? drag.v : 0;
  const flick = Math.abs(dx) >= 20 && Math.abs(velocity) > .45 && velocity * dx > 0;
  if (drag.horizontal && (Math.abs(dx) > width * .22 || flick)) {
    commit(dx < 0 ? 1 : -1, -velocity * 1000 / width);
  } else cancel();
});
frame.addEventListener('touchcancel', cancel);
window.addEventListener('resize', measure);
reduce.addListener(() => { drag = null; stop(); position = target; paint(); });
document.querySelector('#prev').onclick = () => commit(-1);
document.querySelector('#next').onclick = () => commit(1);
document.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); commit(e.key === 'ArrowLeft' ? -1 : 1); }
});
document.querySelector('#connect').onclick = () => window.Deck && Deck.connection();
window.setLink = (state, detail, action) => {
  document.querySelector('#state').textContent = state;
  document.querySelector('#detail').textContent = detail;
  document.querySelector('#connect').textContent = action;
};
measure(); label();
