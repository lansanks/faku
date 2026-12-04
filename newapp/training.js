(function (root) {
  "use strict";

  const makeStages = (seconds, effort) =>
    seconds.map((duration, index) => ({
      duration,
      label: index === 0 ? "Warm up"
        : index === seconds.length - 1 ? "Cool down"
        : index % 2 === 0 ? "Recover" : effort,
    }));

  const climbs = makeStages([180, 60, 90, 360, 60, 70, 55, 100, 60, 75, 60, 95, 60, 75, 55, 90, 60, 70, 55, 90, 60, 75, 60, 85], "Climb");
  climbs[1].label = "Easy spin";
  climbs[2].label = "Build";

  const courses = [
    { id: "climbs", title: "Climbs", level: "Advanced", image: "climbs.webp", stages: climbs },
    { id: "steady", title: "Steady Ride", level: "Beginner", image: "steady.webp", stages: makeStages([300, 180, 90, 240, 90, 240, 90, 240, 90, 240, 90, 240, 90, 180, 90, 210], "Steady") },
    { id: "tempo", title: "Tempo Rush", level: "Intermediate", image: "tempo.webp", stages: makeStages([150, 100, 60, 100, 60, 100, 60, 100, 60, 100, 60, 250], "Tempo") },
  ].map(course => ({
    ...course,
    duration: course.stages.reduce((sum, stage) => sum + stage.duration, 0),
  }));

  function formatTime(seconds) {
    const whole = Math.max(0, Math.ceil(seconds));
    return `${String(Math.floor(whole / 60)).padStart(2, "0")}:${String(whole % 60).padStart(2, "0")}`;
  }

  function createSession(course, preview = false) {
    const index = preview ? 3 : 0;
    return {
      course,
      preview,
      index,
      remaining: (preview ? 278 : course.stages[index].duration) * 1000,
      elapsed: 0,
      checkpoint: null,
      finished: false,
    };
  }

  // 不依赖 setInterval 的执行次数。页面进入后台后，也能按真实时间追上段落。
  function tick(session, now) {
    if (session.checkpoint === null || now <= session.checkpoint || session.finished) return session;
    let delta = now - session.checkpoint;
    let { index, remaining, elapsed } = session;
    while (delta >= remaining) {
      delta -= remaining;
      elapsed += remaining;
      if (index === session.course.stages.length - 1) {
        return { ...session, index, remaining: 0, elapsed, checkpoint: null, finished: true };
      }
      index += 1;
      remaining = session.course.stages[index].duration * 1000;
    }
    return { ...session, index, remaining: remaining - delta, elapsed: elapsed + delta, checkpoint: now };
  }

  function change(session, action, now) {
    const current = tick(session, now);
    if (current.finished) return current;
    const { stages } = current.course;
    const running = current.checkpoint !== null;
    switch (action) {
      case "play": return { ...current, checkpoint: running ? null : now };
      case "pause": return running ? { ...current, checkpoint: null } : current;
      case "stage-reset": return { ...current, remaining: stages[current.index].duration * 1000, checkpoint: running ? now : null };
      case "stage-prev":
      case "stage-next": {
        const index = current.index + (action === "stage-next" ? 1 : -1);
        if (index < 0) return current;
        if (index >= stages.length) return { ...current, remaining: 0, checkpoint: null, finished: true };
        return { ...current, index, remaining: stages[index].duration * 1000, checkpoint: running ? now : null };
      }
      default: return current;
    }
  }

  const api = { courses, formatTime, createSession, tick, change };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.CadenceTraining = api;
})(globalThis);
