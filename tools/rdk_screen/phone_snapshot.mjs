export function decodeSnapshot(view) {
  const text = new TextDecoder('utf-8', { fatal: true }).decode(view);
  if (view.byteLength > 20 || !/^S,\d{1,5},[01],\d{1,2},\d{1,2},\d{1,2},[01]$/.test(text)) throw new Error('帧格式错误');
  const [seq, mode, target, current, assist, online] = text.split(',').slice(1).map(Number);
  if (seq > 65535 || target > 50 || current > target || assist !== target - current || (!mode && assist)) throw new Error('数值超出范围或不一致');
  return { seq, mode, target, current, assist, online: Boolean(online) };
}

export async function startSnapshotStream(characteristic, active, render, report) {
  let received = false;
  const listener = event => {
    if (!active()) return;
    try { render(event.target.value); received = true; } catch (error) { report(error); }
  };
  characteristic.addEventListener('characteristicvaluechanged', listener);
  try {
    await characteristic.startNotifications();
    if (!received && active()) {
      try {
        const value = await characteristic.readValue();
        if (active() && !received) render(value);
      } catch (error) {
        if (!received && active()) throw error;
      }
    }
  } catch (error) {
    characteristic.removeEventListener('characteristicvaluechanged', listener);
    throw error;
  }
  return () => characteristic.removeEventListener('characteristicvaluechanged', listener);
}
