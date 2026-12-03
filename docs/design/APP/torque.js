// 首页只预设；调试页面可以订阅交互。恢复预设本身不发送命令。
let unmountTorque = () => {};
function mountTorque(nav, onAdjust) {
  const key = 'pinx.torque.nm.v1', max = .65;
  let stored = Number(localStorage.getItem(key));
  if (!Number.isFinite(stored) || stored < 0 || stored > max) stored = 0;
  nav.insertAdjacentHTML('beforebegin', `<section class="torque" aria-label="力矩设置">
    <div class="torque-head"><label for="torque-input">目标力矩</label><small id="torque-hint">仅本机预设</small>
      <span class="torque-reading" aria-hidden="true"><b></b> N·m</span></div>
    <div class="torque-track"><canvas aria-hidden="true"></canvas>
      <input id="torque-input" type="range" min="0" max="0.65" step="0.01" aria-describedby="torque-hint"></div>
    <div class="torque-ends" aria-hidden="true"><span>0.00</span><span>0.65</span></div></section>`);
  const root = nav.previousElementSibling, input = root.querySelector('input');
  const canvas = root.querySelector('canvas'), ctx = canvas.getContext('2d');
  const number = root.querySelector('.torque-reading b');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  input.value = stored.toFixed(2);
  let target = input.valueAsNumber / max, center = target, raf = 0, last = 0, w = 0, h = 0;
  function read() {
    const text = input.valueAsNumber.toFixed(2);
    number.textContent = text;
    input.setAttribute('aria-valuetext', text + ' 牛米');
    target = input.valueAsNumber / max;
  }
  function draw() {
    if (!ctx || w < 1 || h < 1) return;
    ctx.clearRect(0, 0, w, h);
    const count = 66, inset = 2, pitch = (w - inset * 2) / (count - 1);
    ctx.lineWidth = Math.min(3, pitch * .6); ctx.lineCap = 'round';
    for (let i = 0; i < count; i++) {
      const d = i - center * (count - 1);
      const weight = Math.exp(-.5 * (d / 4.2) ** 2);
      const height = 2 + (h - 8) * weight;
      const x = inset + i * pitch, bottom = h - 3;
      ctx.strokeStyle = `rgb(${Math.round(90 + 165 * weight)},${Math.round(88 + 15 * weight)},${Math.round(89 - 80 * weight)})`;
      ctx.beginPath(); ctx.moveTo(x, bottom); ctx.lineTo(x, bottom - height); ctx.stroke();
    }
  }
  function animate(now) {
    const dt = last ? Math.min(60, now - last) : 16;
    last = now;
    center += (target - center) * (1 - Math.exp(-dt / 32));
    if (reduce.matches || Math.abs(target - center) < .0005) center = target;
    draw();
    raf = center !== target ? requestAnimationFrame(animate) : 0;
    if (!raf) last = 0;
  }
  input.oninput = () => {
    read();
    if (onAdjust) onAdjust(Math.round(input.valueAsNumber * 100));
    if (!raf) raf = requestAnimationFrame(animate);
  };
  input.onchange = () => localStorage.setItem(key, input.valueAsNumber.toFixed(2));
  function resize() {
    w = canvas.clientWidth; h = canvas.clientHeight;
    const scale = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
    if (ctx) ctx.setTransform(scale, 0, 0, scale, 0, 0);
    draw();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas); read(); resize();
  unmountTorque = () => { observer.disconnect(); cancelAnimationFrame(raf); unmountTorque = () => {}; };
}
