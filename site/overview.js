const english = document.documentElement.lang === "en";
const textForPage = (zh, en) => english ? en : zh;
function mountNavigation() {
  const mast = document.querySelector(".mast");
  const menu = document.querySelector("#menu");
  const nav = document.querySelector("#navigation");
  const compact = matchMedia("(max-width: 940px)");
  const links = [...nav.querySelectorAll('a[href^="#"]')];
  const sections = links.map(link => document.getElementById(link.hash.slice(1)));

  function setOpen(open) {
    mast.classList.toggle("open", open);
    menu.setAttribute("aria-expanded", String(open));
  }
  menu.hidden = false;
  mast.classList.add("has-menu");
  menu.addEventListener("click", () => {
    const open = !mast.classList.contains("open");
    setOpen(open);
    if (open) links[0].focus({preventScroll: true});
  });
  compact.addEventListener("change", () => setOpen(false));
  document.addEventListener("click", event => {
    if (!menu.contains(event.target)) setOpen(false);
  });
  document.addEventListener("focusin", event => {
    if (!mast.contains(event.target)) setOpen(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && mast.classList.contains("open")) {
      setOpen(false);
      menu.focus();
    }
  });

  // Old links to a report or a comparison still land on the visible record.
  function reveal(hash) {
    const target = document.getElementById(hash.slice(1));
    const disclosure = target?.closest("details");
    if (disclosure && !disclosure.open) {
      disclosure.open = true;
      target.scrollIntoView({block: "start", behavior: "instant"});
    }
  }
  document.addEventListener("click", event => {
    const anchor = event.target.closest('a[href^="#"]');
    if (anchor && !event.ctrlKey && !event.metaKey) reveal(anchor.hash);
  });
  window.addEventListener("hashchange", () => reveal(location.hash));
  reveal(location.hash);

  let active = -1;
  function highlight() {
    const above = mast.offsetHeight + innerHeight * .2;
    const current = sections.findIndex(section => {
      const rect = section.getBoundingClientRect();
      return rect.top <= above && rect.bottom > above;
    });
    if (current === active) return;
    active = current;
    links.forEach((link, i) => {
      if (i === current) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  window.addEventListener("scroll", highlight, {passive: true});
  window.addEventListener("resize", highlight);
  highlight();
}

mountNavigation();

const controls = document.querySelector(".filters");
const buttons = controls.querySelectorAll("button");
const groups = document.querySelectorAll("#progress [data-group]");
const feedback = document.querySelector("#filter-status");

controls.hidden = false;
for (const button of buttons) {
  button.addEventListener("click", () => {
    const selected = button.dataset.filter;
    for (const group of groups) {
      group.hidden = selected !== "all" && group.dataset.group !== selected;
    }
    for (const option of buttons) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    feedback.textContent = selected === "all" ? textForPage("已显示全部研究进展。","Showing all results.") : textForPage("正在显示","Showing: ") + button.textContent;
  });
}

const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");

function mountBench() {
  const bench = document.querySelector(".bench");
  const controls = bench.querySelector(".play-controls");
  const toggle = controls.querySelector(".play-toggle");
  const replay = controls.querySelector(".replay");
  const status = bench.querySelector(".stage-text");
  const clock = bench.querySelector(".clock");
  const steps = [...bench.querySelectorAll(".steps li")];
  const offMs = Number(bench.dataset.offNs) / 1e6;
  // Write and power-on holds set the presentation pace. Only the off interval is timed in the bench record.
  const holds = [1450, offMs, 1250];
  const messages = english ? ["Writing EXO1 data", "Simulated power cut", "Power restored · reading", "Readback complete · power-off time"] : ["把记录写进去", "模拟断电中", "重新通电，再读一次", "重新读完 · 模拟断电时长"];
  let stage = 3;
  let elapsed = 0;
  let paused = false;
  let since = null;
  let frame = 0;
  let visible = false;

  function updateClock() {
    if (stage !== 1) return;
    clock.textContent = (elapsed / 1000).toFixed(2) + " s";
    bench.style.setProperty("--off-progress", (100 * elapsed / offMs) + "%");
  }

  function renderStage() {
    bench.dataset.stage = String(stage);
    steps.forEach((step, index) => {
      step.classList.toggle("complete", index < stage);
      if (index === stage) step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
    status.textContent = messages[stage] + (paused ? textForPage("（已暂停）"," (paused)") : "");
    clock.textContent = stage >= 2 ? (offMs / 1000).toFixed(6) + " s" : "";
    updateClock();
    controls.hidden = motionPreference.matches;
    toggle.disabled = stage === 3;
    toggle.textContent = stage === 3 ? textForPage("已完成","Complete") : paused ? textForPage("继续","Resume") : textForPage("暂停","Pause");
  }

  function stopClock() {
    cancelAnimationFrame(frame);
    if (since !== null) elapsed += performance.now() - since;
    since = null;
  }

  function tick(now) {
    if (since !== null) elapsed += Math.max(0, now - since);
    since = now;
    if (elapsed >= holds[stage]) {
      stage++;
      elapsed = 0;
      renderStage();
    } else updateClock();
    if (stage < 3) frame = requestAnimationFrame(tick);
    else since = null;
  }

  function startClock() {
    if (visible && since === null && !paused && stage < 3 && !document.hidden) {
      since = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }

  function reset() {
    stopClock();
    stage = motionPreference.matches ? 3 : 0;
    elapsed = 0;
    paused = false;
    renderStage();
    startClock();
  }

  toggle.addEventListener("click", () => {
    stopClock();
    paused = !paused;
    renderStage();
    startClock();
  });
  replay.addEventListener("click", reset);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopClock();
    else startClock();
  });
  // Start when the replay enters view, not while the visitor is in the fly lab.
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) startClock();
    else stopClock();
  }).observe(bench.querySelector(".bench-screen"));
  motionPreference.addEventListener("change", reset);
  reset();
}

function mountFlow() {
  const track = document.querySelector(".flow-track");
  const dot = track.querySelector(".pulse");
  const button = document.querySelector(".flow-toggle");
  const nodes = [...track.querySelectorAll(".node")];
  let animation;
  let paused = false;

  function layout() {
    const position = animation?.currentTime ?? 0;
    animation?.cancel();
    dot.hidden = button.hidden = motionPreference.matches;
    if (motionPreference.matches) return;
    const rect = track.getBoundingClientRect();
    const positions = nodes.map(node => {
      const box = node.getBoundingClientRect();
      return `translate(${box.left + box.width/2 - rect.left}px, ${box.top + box.height/2 - rect.top}px)`;
    });
    // Hold at cold read (node 4), then deliver to the downstream reader.
    const frames = [[0,0,0], [0,.04,1], [1,.17,1], [2,.30,1], [3,.43,1],
                    [4,.56,1], [4,.64,1,true], [4,.78,1], [5,.91,1], [5,1,0]];
    animation = dot.animate(frames.map(([node,offset,opacity,highlight]) => ({
      transform: positions[node], offset, opacity,
      boxShadow: highlight ? "var(--cold-glow)" : "var(--moving-glow)"
    })), {duration: 7200, iterations: Infinity});
    animation.currentTime = position;
    if (paused) animation.pause();
  }

  button.addEventListener("click", () => {
    paused = !paused;
    if (paused) animation.pause();
    else animation.play();
    button.textContent = paused ? textForPage("继续光点","Resume the dot") : textForPage("暂停光点","Pause the dot");
  });
  motionPreference.addEventListener("change", layout);
  new ResizeObserver(layout).observe(track);
  layout();
}

mountBench();
mountFlow();

function mountFlyTrace() {
  const clock = document.querySelector(".fly-clock");
  if (!clock) return;
  const slider = clock.querySelector("input");
  const output = clock.querySelector("output");
  const tracks = Array.from(document.querySelectorAll(".fly-runs"), strip =>
    Array.from(strip.children).flatMap(block => Array(Number(block.dataset.frames)).fill(
      block.classList.contains("side-2") ? textForPage("高奖励侧","higher-food side") : block.classList.contains("side-0") ? textForPage("低奖励侧","lower-food side") : textForPage("等距","equidistant")
    ))
  );
  function showFrame() {
    const frame = Number(slider.value);
    const time = (frame / 15).toFixed(2) + textForPage(" 秒"," s");
    output.value = time + textForPage(" · 原规则 "," · Original: ") + tracks[0][frame] + textForPage(" · 候选 "," · Alternative: ") + tracks[1][frame];
    slider.setAttribute("aria-valuetext", output.value);
  }
  slider.addEventListener("input", showFrame);
  showFrame();
  clock.hidden = false;
}

mountFlyTrace();
