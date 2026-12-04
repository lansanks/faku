(() => {
  "use strict";

  const { courses, formatTime, createSession, tick, change } = window.CadenceTraining;
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
  const scene = $("#app");
  const library = $("#library");
  const mobile = window.matchMedia("(max-width: 800px)");
  const isNative = new URLSearchParams(window.location.search).has("native");
  const historyKey = "cadence.activity.v1";
  const guideSteps = [
    {
      parts: ["Set Your", "Saddle", "Height"],
      title: "Set your saddle height",
      body: "Start with the saddle around hip height. Try an easy turn of the pedals and adjust until your knee still bends slightly at the bottom of the stroke.",
      button: "How to adjust the saddle",
    },
    {
      parts: ["Customize", "Handlebar", "Height"],
      title: "Adjust the handlebars",
      body: "With the bike stopped, set the bars where your shoulders can relax and your elbows can bend. Tighten the adjustment lever before riding.",
      button: "How to adjust the handlebars",
    },
    {
      parts: ["Secure", "Your", "Footing"],
      title: "Check the pedals",
      body: "If your bike has pedal straps, fasten them snugly and check that you can release each foot easily before you start.",
      button: "How to check the pedal straps",
    },
  ];
  const routes = { guide: "#guide", challenges: "#challenges", ride: "#ride", activity: "#activity" };
  const routeHeadings = { guide: "#guide-title", challenges: "#catalog-title", ride: "[data-action='ride-close']", activity: "#activity-title" };
  let filter = "all";
  let layout = "list";
  let guideIndex = 1;
  let session = createSession(courses[0], true);
  let timerHandle = 0;
  let paintedPhase = "";
  let stored = readActivity();

  if (isNative) {
    document.documentElement.dataset.native = "";
    scene.dataset.mode = "single";
  }

  function readActivity() {
    try {
      const result = JSON.parse(localStorage.getItem(historyKey) || "[]");
      return Array.isArray(result) ? result.filter(record => record && courses.some(course => course.id === record.id) &&
        Number.isFinite(record.at) && Math.abs(record.at) <= 8.64e15 && Number.isFinite(record.seconds) && record.seconds > 0).slice(0, 30) : [];
    } catch {
      return [];
    }
  }

  function saveActivity() {
    if (session.preview || session.elapsed < 1000) return;
    stored = [{ id: session.course.id, at: Date.now(), seconds: Math.floor(session.elapsed / 1000) }, ...stored].slice(0, 30);
    try { localStorage.setItem(historyKey, JSON.stringify(stored)); } catch { /* 当前会话仍可查看记录。 */ }
  }

  function renderActivity() {
    const content = $("#activity-content");
    if (!stored.length) {
      content.innerHTML = `<div class="activity-empty">${icon("chart")}<h2>No rides yet</h2><p>Finish a challenge and it’ll show up here.</p><button class="accent-button" type="button" data-screen="challenges">Browse challenges ${icon("arrow")}</button></div>`;
      return;
    }
    const total = stored.reduce((sum, record) => sum + record.seconds, 0);
    const dateFormat = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" });
    content.innerHTML = `<div class="activity-summary"><strong>${stored.length} ${stored.length === 1 ? "ride" : "rides"}</strong><span>${formatTime(total)} total</span></div>
      <ul class="activity-list">${stored.map(record => {
        const course = courses.find(item => item.id === record.id);
        const date = new Date(record.at);
        return `<li><div><strong>${course.title}</strong><time datetime="${date.toISOString()}">${dateFormat.format(date)}</time></div><span>${formatTime(record.seconds)}</span></li>`;
      }).join("")}</ul>`;
  }

  function renderCourses() {
    const visible = courses.filter(course =>
      filter === "all" ||
      (filter === "beginner" && course.level === "Beginner") ||
      (filter === "duration" && course.duration >= 1800 && course.duration <= 2700));
    const list = $("#course-list");
    list.dataset.layout = layout;
    list.innerHTML = visible.length ? visible.map(course => `
      <button type="button" class="course-card" data-course="${course.id}" style="--course-image:url('assets/${course.image}')" aria-label="Start ${course.title}, ${course.duration / 60} minutes, ${course.level}, ${course.stages.length} intervals">
        <img class="course-image" src="assets/${course.image}" alt="" draggable="false" ${course.id !== "climbs" ? 'loading="lazy"' : ""}>
        <span class="course-badges"><span class="level">${course.level}</span><span class="duration">${icon("clock")} ${formatTime(course.duration)} min</span></span>
        <span class="course-caption">
          <span class="course-text"><span>${course.stages.length} intervals</span><strong>${course.title}</strong></span>
          <span class="course-go">${icon("arrow")}</span>
        </span>
      </button>`).join("") : '<p class="course-empty">No challenges match this filter. Try All to see every ride.</p>';
    $$("[data-filter]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.filter === filter)));
    $$("[data-layout].circle-button").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.layout === layout)));
    $("#course-status").textContent = `${visible.length} ${visible.length === 1 ? "challenge" : "challenges"} shown`;
  }

  function renderGuide() {
    const step = guideSteps[guideIndex];
    $("#guide-art").dataset.step = guideIndex;
    $("#guide-pointer").dataset.step = guideIndex;
    $("#guide-pointer-text").innerHTML = step.parts.join("<br>");
    const hotspot = $(".guide-hotspot");
    hotspot.setAttribute("aria-label", step.button);
    $("#guide-tip-title").textContent = step.title;
    $("#guide-tip-body").textContent = step.body;
    $$(".guide-dots button").forEach((button, index) => {
      if (index === guideIndex) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
    const next = $("[data-action='guide-next']");
    const last = guideIndex === guideSteps.length - 1;
    next.setAttribute("aria-label", last ? "Done, browse challenges" : "Next setup step");
    $("#guide-next-icon").setAttribute("href", last ? "#i-check" : "#i-right");
    const previous = $("[data-action='guide-prev']");
    previous.setAttribute("aria-disabled", guideIndex === 0 ? "true" : "false");
  }

  function closeGuideTip(restoreFocus = false) {
    $("#guide-tip").hidden = true;
    const hotspot = $(".guide-hotspot");
    hotspot.setAttribute("aria-expanded", "false");
    if (restoreFocus) hotspot.focus({ preventScroll: true });
  }

  function showGuideStep(index) {
    if (!guideSteps[index]) return;
    closeGuideTip();
    guideIndex = index;
    renderGuide();
  }

  function renderRide() {
    const { course, index, remaining, preview, checkpoint, finished } = session;
    const stage = course.stages[index];
    const next = course.stages[index + 1];
    $("#ride-hud").hidden = finished;
    $("#ride-finished").hidden = !finished;
    if (finished) {
      $("#finish-title").textContent = preview ? "Preview complete" : "Ride complete";
      $("#finish-text").textContent = preview
        ? "Choose a challenge to start from the first interval."
        : `${course.title} · ${formatTime(session.elapsed / 1000)} on the clock`;
      return;
    }

    const running = checkpoint !== null;
    const phaseKey = `${course.id}:${index}:${preview}`;
    if (phaseKey !== paintedPhase) {
      const strip = $("#phase-strip");
      strip.innerHTML = course.stages.map((_, n) => `<span class="${n < index ? "done" : n === index ? "current" : "upcoming"}" aria-hidden="true"></span>`).join("");
      strip.setAttribute("aria-valuemax", String(course.stages.length));
      strip.setAttribute("aria-valuenow", String(index + 1));
      strip.setAttribute("aria-valuetext", `${stage.label}, interval ${index + 1} of ${course.stages.length}${preview ? ", preview" : ""}`);
      $("#ride").setAttribute("aria-label", `${course.title}, training timer`);
      $("#ride-announcement").textContent = preview ? `${course.title} preview` : `Interval ${index + 1} of ${course.stages.length}: ${stage.label}`;
      $("#next-chip").textContent = next ? "Next" : "Last";
      $("#next-label").textContent = next?.label || "Finish ride";
      $("#next-time").textContent = next ? formatTime(next.duration) : "";
      $("[data-action='stage-prev']").disabled = index === 0;
      $("[data-action='stage-next']").setAttribute("aria-label", next ? "Next interval" : "Finish ride");
      paintedPhase = phaseKey;
    }
    const phase = `${stage.label} · ${index + 1}/${course.stages.length}`;
    const phaseText = preview
      ? `${!running && session.elapsed > 0 ? "Preview paused" : "Preview"} · ${phase}`
      : `${phase}${running ? "" : session.elapsed > 0 ? " · Paused" : " · Ready"}`;
    if ($("#phase-label").textContent !== phaseText) $("#phase-label").textContent = phaseText;
    const time = formatTime(remaining / 1000);
    if ($("#timer-output").value !== time) $("#timer-output").value = time;
    const progress = $("#timer-progress");
    const offset = (100 - remaining / (stage.duration * 1000) * 100).toFixed(2);
    // 切段时读数可能一样，环仍应按新阶段的时长绘制。
    if (offset !== progress.getAttribute("stroke-dashoffset")) progress.setAttribute("stroke-dashoffset", offset);
    const playLabel = running ? "Pause timer" : session.elapsed > 0 ? "Resume timer" : "Start timer";
    const playButton = $("[data-action='play']");
    if (playButton.getAttribute("aria-label") !== playLabel) {
      playButton.setAttribute("aria-label", playLabel);
      $("#play-icon").setAttribute("href", running ? "#i-pause" : "#i-play");
    }
  }

  function updateRide(next) {
    if (next === session) return;
    const justFinished = !session.finished && next.finished;
    session = next;
    if (justFinished) {
      saveActivity();
      renderActivity();
    }
    renderRide();
    if (justFinished && scene.dataset.screen === "ride") $("#finish-title").focus({ preventScroll: true });
    if (session.checkpoint !== null && !timerHandle) timerHandle = window.setInterval(() => updateRide(tick(session, Date.now())), 150);
    if (session.checkpoint === null && timerHandle) {
      window.clearInterval(timerHandle);
      timerHandle = 0;
    }
  }

  function currentRoute() {
    return Object.keys(routes).find(name => routes[name] === window.location.hash) || "challenges";
  }

  function setScreen(name, { focus = false } = {}) {
    if (scene.dataset.screen === "ride" && name !== "ride") updateRide(change(session, "pause", Date.now()));
    if (name !== "guide" && scene.dataset.screen === "guide") closeGuideTip();
    scene.dataset.screen = name;
    $("#catalog").hidden = name === "activity";
    $("#activity").hidden = name !== "activity";
    library.querySelectorAll(".app-dock [data-screen]").forEach(button => {
      if (button.dataset.screen === name) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    if (focus) $(routeHeadings[name])?.focus({ preventScroll: true });
  }

  function navigate(name, focus = true) {
    if (!routes[name]) return;
    if (currentRoute() !== name) window.location.hash = routes[name];
    setScreen(name, { focus });
  }

  function startCourse(course) {
    updateRide(createSession(course));
    navigate("ride", scene.dataset.mode === "single" || mobile.matches);
  }

  function toggleStudio() {
    const single = scene.dataset.mode !== "single";
    scene.dataset.mode = single ? "single" : "auto";
    const button = $("[data-action='studio-view']");
    button.setAttribute("aria-pressed", String(single));
    $("#studio-view-label").textContent = single ? "Three screens" : "Single view";
  }

  document.addEventListener("click", event => {
    const control = event.target.closest("button");
    if (!control || control.disabled || control.getAttribute("aria-disabled") === "true") return;
    const { action, screen, course, stepIndex } = control.dataset;
    if (screen) return navigate(screen);
    if (course) {
      const selected = courses.find(item => item.id === course);
      if (selected) startCourse(selected);
      return;
    }
    if (control.hasAttribute("data-filter")) {
      filter = control.dataset.filter;
      $("#catalog").scrollTop = 0;
      return renderCourses();
    }
    if (control.hasAttribute("data-layout")) {
      layout = control.dataset.layout;
      return renderCourses();
    }
    if (stepIndex !== undefined) return showGuideStep(Number(stepIndex));

    switch (action) {
      case "studio-view": return toggleStudio();
      case "guide-prev": return showGuideStep(guideIndex - 1);
      case "guide-next": return guideIndex === guideSteps.length - 1 ? navigate("challenges") : showGuideStep(guideIndex + 1);
      case "guide-tip": {
        const tip = $("#guide-tip");
        if (!tip.hidden) return closeGuideTip(true);
        tip.hidden = false;
        $(".guide-hotspot").setAttribute("aria-expanded", "true");
        $(".guide-tip-close").focus({ preventScroll: true });
        return;
      }
      case "ride-close":
        updateRide(change(session, "pause", Date.now()));
        return navigate("challenges");
      case "stage-prev":
      case "stage-next":
      case "stage-reset":
      case "play":
        if (scene.dataset.screen !== "ride") navigate("ride", false);
        return updateRide(change(session, action, Date.now()));
      case "view-activity": return navigate("activity");
      case "replay": return startCourse(session.course);
    }
  });

  window.addEventListener("hashchange", () => {
    const route = currentRoute();
    if (scene.dataset.screen !== route) setScreen(route, { focus: true });
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) updateRide(tick(session, Date.now()));
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !$("#guide-tip").hidden) closeGuideTip(true);
  });

  let swipe = null;
  const guide = $("#guide");
  guide.addEventListener("touchstart", event => {
    if (event.touches.length !== 1 || event.target.closest("button, aside")) return;
    const touch = event.touches[0];
    swipe = { x: touch.clientX, y: touch.clientY };
  }, { passive: true });
  guide.addEventListener("touchend", event => {
    if (!swipe) return;
    const touch = event.changedTouches[0];
    const dx = touch.clientX - swipe.x;
    const dy = touch.clientY - swipe.y;
    swipe = null;
    if (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) * 1.35) showGuideStep(guideIndex + (dx < 0 ? 1 : -1));
  }, { passive: true });
  guide.addEventListener("touchcancel", () => { swipe = null; }, { passive: true });

  renderCourses();
  renderGuide();
  renderActivity();
  renderRide();
  setScreen(currentRoute());
})();
