// 只在 APK 中启用。普通浏览器继续使用同伴的模拟匹配流程。
if (window.Deck) {
  let state = '未连接板子', detail = '可离线体验模拟训练', action = '连接板子';
  paired = false;
  window.pinxSync = () => {
    if (!paired) { acknowledged = null; inFlight = null; }
    syncStatus();
    syncBenchWatch();
    syncMotionWatch();
    const label = paired ? 'RDK X5 · 已连接' : action === '连接板子' ? '连接设备' : state;
    document.querySelectorAll('.pair').forEach(button => {
      button.innerHTML = `<span class="orange">${icon('bt',18)}</span>`;
      button.append(document.createTextNode(label));
    });
    const profileHint = document.querySelector('.person small');
    if (profileHint) profileHint.textContent = `${label} · 记录仅保存在本机`;
    if (page === 'home') {
      const heading = document.querySelector('main > .section h2');
      if (heading) heading.textContent = '本周模拟训练';
    }
    if (page === 'prep') {
      const button = document.querySelector('#start');
      button.textContent = '开始模拟训练'; button.onclick = begin;
      const rows = document.querySelectorAll('main > .line');
      if (rows.length === 2) {
        rows[0].lastChild.textContent = mode + '（模拟）';
        rows[1].lastChild.textContent = extra.toFixed(1) + ' kg（模拟）';
      }
      document.querySelector('main > p.sub').textContent = sharedBench
        ? '此页配重和训练为本机模拟。首页台架刻度不计入模拟配重。'
        : '训练和曲线均为本机模拟；蓝牙可发送阻力预设，板端仅记录，不驱动电机。';
    }
  };
  window.setLink = (s, d, a, shared=false, motion=false) => {
    state = s; detail = d; action = a; paired = a === '断开';
    motionSupported = paired && shared && motion;
    debugLink(shared);
    window.pinxSync();
    if (action === '连接板子' && !['可离线浏览训练卡','已取消搜索','已断开连接'].includes(detail)) {
      const msg = document.createElement('p'); msg.textContent = detail;
      modal('设备未连接', msg.outerHTML, '重新连接', 'Deck.connection()', '关闭');
    }
  };
  pair = () => {
    if (!paired) { Deck.connection(); return; }
    const msg = document.createElement('p'); msg.textContent = detail;
    const retry = sharedBench ? '' : `<button class="secondary" id="presetStatus" onclick="commitStep(savedStep)">${statusText()}</button>`;
    modal('已连接 RDK X5', msg.outerHTML + retry, '断开连接', 'Deck.connection()', '完成');
    syncStatus();
  };
  window.pinxBack = () => {
    if (closeFilter(true)) return true;
    if ($('.overlay')) { closeModal(); return true; }
    if (page === 'home') return false;
    if (page === 'live') modal('结束模拟训练？','<p>结束后可查看本次训练报告。</p>','结束','finish()','继续训练');
    else if (page === 'report') home(origin);
    else home();
    return true;
  };
  window.pinxSync();
}
