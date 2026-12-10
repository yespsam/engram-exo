// Installed only in this isolated synthetic bench before the real page script runs.
({epoch, seed}) => {
  let elapsed = 0, frameDelay = null, state = seed;
  const advanceTo = ms => {
    if (ms < elapsed) throw Error("synthetic time moved backwards");
    elapsed = ms;
  };
  const fill = bytes => {
    for (let i = 0; i < bytes.length; i++) {
      state = (Math.imul(1664525, state) + 1013904223) >>> 0;
      bytes[i] = state >>> 24;
    }
    return bytes;
  };
  Object.defineProperty(crypto, "getRandomValues", {value: fill});
  Object.defineProperty(crypto, "randomUUID", {value: () => {
    const b = fill(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    const h = Array.from(b, x => x.toString(16).padStart(2, "0")).join("");
    return [h.slice(0,8), h.slice(8,12), h.slice(12,16), h.slice(16,20), h.slice(20)].join("-");
  }});
  Date.now = () => epoch + elapsed;
  Object.defineProperty(performance, "now", {value: () => elapsed});
  const nativeTimer = window.setTimeout.bind(window), nativeFrame = window.requestAnimationFrame.bind(window);
  window.setTimeout = (fn, ms, ...args) => {
    if (ms !== 250 && ms !== 600) return nativeTimer(fn, ms, ...args);
    // Model the display callback latencies used by the 250 Hz fixture.
    queueMicrotask(() => { elapsed += ms; frameDelay = ms === 250 ? 2 : 8; fn(...args); });
  };
  window.requestAnimationFrame = fn => {
    if (frameDelay === null) return nativeFrame(fn);
    const dt = frameDelay; frameDelay = null;
    queueMicrotask(() => { elapsed += dt; fn(elapsed); });
  };
  const edges = [];
  function watchMarkers() {
    const lamps = [...document.querySelectorAll("#markers i")];
    let previous = "00";
    new MutationObserver(() => {
      const code = lamps.map(n => n.classList.contains("lit") ? "1" : "0").join("");
      if (code === previous) return;
      previous = code;
      if (code === "10" || code === "01") {
        const symbols = ["sym-left","sym-right"].map(id => document.getElementById(id).textContent);
        if (symbols.join("") !== (code === "10" ? "+×" : "×+")) throw Error("symbol/lamp mismatch");
      }
      edges.push([elapsed, code]);
    }).observe(document.getElementById("markers"), {attributes:true, subtree:true});
  }
  window.bench = {advanceTo, edges, watchMarkers};
}
