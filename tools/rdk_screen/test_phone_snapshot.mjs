import { test } from 'node:test';
import assert from 'node:assert/strict';
import { decodeSnapshot, startSnapshotStream } from './phone_snapshot.mjs';

const enc = s => new TextEncoder().encode(s);
const valid = enc('S,3,1,50,45,5,1');
class Mock extends EventTarget {
  constructor(first) { super(); this.first = first; this.reads = 0; }
  notify(value) { this.value = value; this.dispatchEvent(new Event('characteristicvaluechanged')); }
  async startNotifications() { if (this.first) this.notify(this.first); }
  async readValue() { this.reads++; return enc('S,0,0,0,0,0,1'); }
}

test('decode simulation and reject inconsistent values', () => {
  assert.deepEqual(decodeSnapshot(valid), {seq:3,mode:1,target:50,current:45,assist:5,online:true});
  assert.throws(() => decodeSnapshot(enc('S,3,1,50,45,4,1')));
});

test('valid initial notification takes precedence over the initial read', async () => {
  const mock = new Mock(valid), seen = [];
  const dispose = await startSnapshotStream(mock, () => true, v => seen.push(decodeSnapshot(v)), assert.fail);
  assert.equal(mock.reads, 0);
  assert.equal(seen[0].seq, 3);
  dispose(); mock.notify(valid);
  assert.equal(seen.length, 1);
});

test('invalid notification does not suppress the initial read', async () => {
  const mock = new Mock(enc('bad')), seen = [], errors = [];
  const dispose = await startSnapshotStream(mock, () => true, v => seen.push(decodeSnapshot(v)), e => errors.push(e));
  assert.equal(mock.reads, 1);
  assert.equal(errors.length, 1);
  assert.equal(seen[0].seq, 0);
  dispose();
});
