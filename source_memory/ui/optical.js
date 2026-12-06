// Operate on the memory task's actual stimulus grid and corner marker.
(() => {
  if (new URLSearchParams(location.search).get("bench") !== "optical") return;
  const widths = [600, 800, 1000, 1200];
  const repetitions = 4;
  let record, attempt = 0, state = "setup", timeout, raf, geometry;

  function reset() {
    record = {protocol:"exo-optical/1", session:token(8), render_origin:"browser",
              pulses:[]};
    state = "setup";
    $("benchId").textContent = "校准场次 " + record.session;
    screen("syncSetup");
  }

  function restoreStage() {
    clearTimeout(timeout);
    cancelAnimationFrame(raf);
    attempt++;
    $("stage").classList.remove("pulse", "locate");
    delete $("stage").dataset.probe;
    $("optical").classList.remove("on", "locate");
    $("startPulses")?.remove();
  }

  function abort(message) {
    restoreStage();
    state = "aborted";
    screen("syncSetup");
    $("benchId").textContent = message;
    record = null;
  }

  function frameAfter(ms, draw) {
    const generation = attempt;
    timeout = setTimeout(() => {
      if (generation !== attempt) return;
      raf = requestAnimationFrame(t => {
        if (generation === attempt) draw(t);
      });
    }, ms);
  }

  function positions() {
    const bounds = $(record.site).getBoundingClientRect();
    const corner = $("optical").getBoundingClientRect();
    return {viewport:[innerWidth, innerHeight], dpr:devicePixelRatio,
            probe_xy:[bounds.x+bounds.width/2, bounds.y+bounds.height/2],
            corner_xy:[corner.x+corner.width/2, corner.y+corner.height/2]};
  }

  function prepare() {
    if (!$("rig").value.trim()) { $("rig").focus(); return; }
    if (!record) reset();
    record.site = $("probeSite").value;
    record.rig = $("rig").value.trim();
    screen("stage");
    stimulus("将两个探头对准方框", "", "回想");
    $("stage").dataset.probe = record.site;
    $("stage").classList.add("locate");
    $("optical").classList.add("locate");
    const b = button("采集已就绪，开始 16 次呈现", begin);
    b.id = "startPulses"; b.className = "sync-controls primary";
    document.body.append(b);
    state = "locate";
  }

  function begin() {
    $("startPulses").remove();
    $("stage").classList.remove("locate");
    $("optical").classList.remove("locate");
    const order = shuffle(Array.from({length:repetitions}, () => widths).flat());
    geometry = JSON.stringify(positions());
    record.geometry = JSON.parse(geometry);
    state = "running";

    function transition(lit) {
      if (JSON.stringify(positions()) !== geometry) {
        abort("呈现位置发生变化，本轮作废。重新定位后再开始。");
        return false;
      }
      $("stage").classList.toggle("pulse", lit);
      $("optical").classList.toggle("on", lit);
      return true;
    }

    function pulse(i) {
      $("progress").textContent = "同步校准 " + (i+1) + " / " + order.length;
      frameAfter(700, rise => {
        if (!transition(true)) return;
        frameAfter(order[i], fall => {
          if (!transition(false)) return;
          record.pulses.push({requested_ms:order[i], rise_frame_ms:rise, fall_frame_ms:fall});
          if (i+1 < order.length) return pulse(i+1);
          frameAfter(500, () => {
            restoreStage(); state = "done"; screen("syncDone");
            $("syncSummary").textContent = "场次 " + record.session +
              " 已呈现 16 个脉冲。请将日志与同一场的两路传感器文件配对分析。";
          });
        });
      });
    }
    pulse(0);
  }

  $("prepareSync").onclick = prepare;
  $("syncAgain").onclick = reset;
  $("syncDownload").onclick = () => {
    if (state !== "done") return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], {type:"application/json"}));
    const a = document.createElement("a");
    a.href = url; a.download = record.session+"-optical-render.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  function interrupted() { return state === "running" || state === "locate"; }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && interrupted()) abort("页面被隐藏，本轮作废。");
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && interrupted()) abort("已退出本轮。");
  });
  window.addEventListener("resize", () => {
    if (interrupted()) abort("窗口大小改变，本轮作废。");
  });
  reset();
})();
