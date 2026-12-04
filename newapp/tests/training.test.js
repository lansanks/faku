const { test } = require("node:test");
const assert = require("node:assert/strict");
const { courses, formatTime, createSession, tick, change } = require("../training");

test("示例、课程时长和显示值与阶段数据一致", () => {
  assert.deepEqual(courses.map(course => course.duration), [2100, 2700, 1200]);
  assert.deepEqual(courses.map(course => course.stages.length), [24, 16, 12]);
  const preview = createSession(courses[0], true);
  assert.equal(preview.index, 3);
  assert.equal(formatTime(preview.remaining / 1000), "04:38");
  assert.equal(courses[0].stages[preview.index + 1].label, "Recover");
  assert.equal(formatTime(59.1), "01:00");
});

test("暂停停止倒数，继续用真实经过时间结算", () => {
  let session = createSession(courses[0]);
  session = change(session, "play", 1000);
  session = change(session, "pause", 3520);
  assert.equal(session.elapsed, 2520);
  assert.equal(session.remaining, 177480);
  assert.deepEqual(tick(session, 9000), session);
  session = change(session, "play", 9100);
  session = tick(session, 10600);
  assert.equal(session.remaining, 175980);
  assert.equal(session.elapsed, 4020);
});

test("挂起后能跨过多个段落，过终点后不继续累计", () => {
  let session = change(createSession(courses[0]), "play", 1000);
  session = tick(session, 242000);
  assert.equal(session.index, 2);
  assert.equal(session.remaining, 89000);
  session = tick(session, 3000000);
  assert.equal(session.finished, true);
  assert.equal(session.index, 23);
  assert.equal(session.elapsed, 2100000);
  assert.equal(session.remaining, 0);
  assert.equal(session.checkpoint, null);
});

test("手动跳段不增加训练时间，重置仅重置当前阶段", () => {
  let session = createSession(courses[2]);
  assert.equal(change(session, "stage-prev", 1000).index, 0);
  session = change(session, "play", 1000);
  session = change(session, "stage-next", 4000);
  assert.equal(session.index, 1);
  assert.equal(session.elapsed, 3000);
  assert.equal(session.remaining, 100000);
  session = change(session, "stage-reset", 6500);
  assert.equal(session.index, 1);
  assert.equal(session.elapsed, 5500);
  assert.equal(session.remaining, 100000);
  assert.equal(session.checkpoint, 6500);
  for (let n = 0; n < 11; n += 1) session = change(session, "stage-next", 6500);
  assert.equal(session.elapsed, 5500);
  assert.equal(session.finished, true);
});
