<<<<<<< HEAD
/* Alignment section (templates/alignment.html). The media are one video
   whose frames are a grid of every layer; the view crops two layers out of
   it, either side of the wipe line. Before the video is loaded, a still of
   one frame of the grid stands in for it. */
(() => {
  const setup = (root) => {
    const $ = (s) => root.querySelector(s);
    const base = root.dataset.src.replace(/\/?$/, "/");
    const cv = $(".ts-align__canvas");
    const cx = cv.getContext("2d");
    const wipe = $(".ts-align__wipe");
    const scrub = $(".ts-align__scrub");
    const play = $(".ts-align__play");
    const load = $(".ts-align__load");
    const loadText = $(".ts-align__load span");
    const clock = $(".ts-align__clock");
    const ticks = [...root.querySelectorAll(".ts-align__ticks button")];
    const ids = ticks.map((b) => b.dataset.id);
    const vid = document.createElement("video");
    vid.muted = true;
    vid.loop = true;
    vid.playsInline = true;
    let M = null;
    let src = null; // the poster, then the video
    let outlines = true;

    // Layer `id` of the current frame, columns x0 to x1 of the view.
    const blit = (id, x0, x1) => {
      const i = M.layers.indexOf(id);
      const sx = (i % M.cols) * M.tile[0];
      const sy = Math.floor(i / M.cols) * M.pitch;
      cx.drawImage(src, sx + x0, sy, x1 - x0, M.tile[1], x0, 0, x1 - x0,
        M.tile[1]);
    };

    // The slider runs from sensor i to i + 1; the line follows it, with
    // the sensor it moves toward on the left.
    const draw = () => {
      if (!src) return;
      const W = M.tile[0];
      const s = +wipe.value;
      const i = Math.min(ids.length - 2, Math.floor(s));
      const x = Math.round((s - i) * W);
      if (x > 0) blit(ids[i + 1], 0, x);
      if (x < W) blit(ids[i], x, W);
      if (outlines) {
        cx.globalCompositeOperation = "lighter";
        blit("seg", 0, W);
        cx.globalCompositeOperation = "source-over";
      }
      if (x > 0 && x < W) {
        cx.fillStyle = "#fff";
        cx.fillRect(x - 0.5, 0, 1, M.tile[1]);
      }
      ticks.forEach((b, j) =>
        b.setAttribute("aria-current", String(j === Math.round(s))));
    };

    const frame = () => Math.min(M.frames - 1,
      Math.floor(vid.currentTime * M.fps));
    const tick = () => {
      if (!root.isConnected) { vid.pause(); return; }
      scrub.value = frame();
      clock.textContent = `${(scrub.value / M.fps).toFixed(1)} s`;
      draw();
      if (!vid.paused) requestAnimationFrame(tick);
    };

    const setPlaying = (on) => {
      if (on) vid.play(); else vid.pause();
=======
/* Alignment section (templates/alignment.html, which documents it): two
   sensors of a frame either side of a wipe line, from one tiled video or,
   where there is one, a full-size still. */
(() => {
  const BG = "#101720"; // as .ts-align__view
  const EDGE_RGB = [46, 230, 232]; // RGB's own edges, under the others'
  const LOUPE = 4; // magnification
  const KEEP_STILLS = 4; // decoded stills kept (each 960 x 3600)

  const hexRgb = (hex) => {
    const h = hex.trim().replace("#", "");
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  };

  const setup = (root) => {
    const $ = (s) => root.querySelector(s);
    const base = root.dataset.src.replace(/\/?$/, "/");
    const view = $(".ts-align__view");
    const cv = $(".ts-align__canvas");
    const cx = cv.getContext("2d");
    const lp = $(".ts-align__loupe");
    const lx = lp.getContext("2d");
    const load = $(".ts-align__load");
    const status = $(".ts-align__status");
    const wipe = $(".ts-align__wipe");
    const scrub = $(".ts-align__scrub");
    const play = $(".ts-align__play");
    const clock = $(".ts-align__clock");
    const offsets = $(".ts-align__offsets");
    const ticks = [...root.querySelectorAll(".ts-align__ticks > span")];
    const sensors = ticks.map((li) => ({
      id: li.dataset.id,
      name: li.textContent.trim(),
      hex: getComputedStyle(li).getPropertyValue("--ts-tick").trim() || "#888",
    }));
    const last = sensors.length - 1;

    let M = null;
    let overlay = "outlines";
    let loupe = true;
    let ptr = null;
    let timer = null;
    const say = (t) => { status.textContent = t || ""; };

    // Full-size stills: every `M.stills.every`th frame, the layers stacked.
    const stills = new Map();
    const pending = new Set();
    const still = (k) => stills.get(k) || null;
    const fetchStill = (k, done) => {
      if (k % M.stills.every || stills.has(k) || pending.has(k)) return;
      pending.add(k);
      const im = new Image();
      im.onload = () => {
        pending.delete(k);
        stills.set(k, im);
        while (stills.size > KEEP_STILLS)
          stills.delete(stills.keys().next().value);
        if (done) done();
        draw();
      };
      im.onerror = () => { pending.delete(k); say("Could not load frame"); };
      im.src = `${base}${M.stills.dir}/${String(k).padStart(4, "0")}.webp`;
    };

    // The video: one decoded frame holds every layer, so a seek shows all.
    const vid = document.createElement("video");
    vid.muted = true;
    vid.playsInline = true;
    let ready = false;
    let shown = -1; // frame the video is on
    let seeking = false;
    let want = null;
    const seek = (k) => {
      if (!ready) return;
      if (seeking) { want = k; return; }
      if (shown === k) return;
      seeking = true;
      want = null;
      vid.dataset.k = k;
      vid.currentTime = (k + 0.5) / M.fps;
    };
    vid.addEventListener("seeked", () => {
      seeking = false;
      shown = +vid.dataset.k;
      draw();
      if (want !== null && want !== shown) seek(want);
    });

    // Where layer `m` of frame `k` is: a still, else the video if on it.
    const source = (m, k) => {
      const s = still(k);
      if (s) {
        const i = M.stills.layers.indexOf(m);
        return { img: s, sx: 0, sy: i * M.h, sw: M.w, sh: M.h, full: true };
      }
      if (ready && shown === k) {
        const V = M.video;
        const i = V.layers.indexOf(m);
        return {
          img: vid, sx: (i % V.cols) * V.tile[0],
          sy: Math.floor(i / V.cols) * V.pitch,
          sw: V.tile[0], sh: V.tile[1], full: false,
        };
      }
      return null;
    };
    const blit = (m, k, x0, x1) => {
      const s = source(m, k);
      if (!s || x1 <= x0) return;
      const r = s.sw / M.w;
      // The video's outlines are white on black: add them.
      const add = m === "seg" && !s.full;
      if (add) { cx.save(); cx.globalCompositeOperation = "lighter"; }
      cx.drawImage(s.img, s.sx + x0 * r, s.sy, (x1 - x0) * r, s.sh,
        x0, 0, x1 - x0, M.h);
      if (add) cx.restore();
    };

    // Edges of a layer as shown: color Sobel thinned to its ridges (non-
    // maximum suppression), the strongest 9% where the sensor has data;
    // events, which are already edges, as their brightest ridges.
    const edges = new Map();
    const off = document.createElement("canvas");
    off.width = 960;
    off.height = 600;
    const ox = off.getContext("2d", { willReadFrequently: true });
    const bg = hexRgb(BG);
    const edgeLayer = (m, k) => {
      const s = source(m, k);
      if (!s) return null;
      const key = `${m}|${k}|${s.full}`;
      if (edges.has(key)) return edges.get(key);
      const W = M.w, H = M.h, n = W * H;
      ox.clearRect(0, 0, W, H);
      ox.drawImage(s.img, s.sx, s.sy, s.sw, s.sh, 0, 0, W, H);
      const d = ox.getImageData(0, 0, W, H).data;
      const ok = new Uint8Array(n);
      const mask = new Uint8Array(n);
      for (let p = 0; p < n; p++) {
        const q = p * 4;
        const isBg = Math.abs(d[q] - bg[0]) < 7 &&
          Math.abs(d[q + 1] - bg[1]) < 7 && Math.abs(d[q + 2] - bg[2]) < 7;
        ok[p] = d[q + 3] > 200 && !isBg ? 1 : 0;
      }
      if (m === "events") {
        const br = new Float32Array(n);
        const vals = [];
        for (let p = 0; p < n; p++) {
          const q = p * 4;
          br[p] = ok[p] ? d[q] + d[q + 1] + d[q + 2] : 0;
          if (ok[p]) vals.push(br[p]);
        }
        vals.sort((a, b) => a - b);
        const thr = Math.max(vals[Math.floor(vals.length * 0.8)] || 0, 150);
        for (let p = W + 1; p < n - W - 1; p++) {
          const v = br[p];
          if (v < thr) continue;
          const ridgeX = v >= br[p - 1] && v >= br[p + 1];
          const ridgeY = v >= br[p - W] && v >= br[p + W];
          if (ridgeX || ridgeY) mask[p] = 1;
        }
      } else {
        const mag = new Float32Array(n);
        const dir = new Uint8Array(n);
        const at = (p, c) => d[p * 4 + c];
        for (let y = 1; y < H - 1; y++) {
          for (let x = 1; x < W - 1; x++) {
            const p = y * W + x;
            if (!(ok[p - W - 1] && ok[p - W] && ok[p - W + 1] && ok[p - 1] &&
              ok[p + 1] && ok[p + W - 1] && ok[p + W] && ok[p + W + 1]))
              continue;
            let gx2 = 0, gy2 = 0, gxy = 0;
            for (let c = 0; c < 3; c++) {
              const gx = at(p - W + 1, c) + 2 * at(p + 1, c) +
                at(p + W + 1, c) - at(p - W - 1, c) - 2 * at(p - 1, c) -
                at(p + W - 1, c);
              const gy = at(p + W - 1, c) + 2 * at(p + W, c) +
                at(p + W + 1, c) - at(p - W - 1, c) - 2 * at(p - W, c) -
                at(p - W + 1, c);
              gx2 += gx * gx; gy2 += gy * gy; gxy += gx * gy;
            }
            mag[p] = gx2 + gy2;
            const angle = Math.atan2(2 * gxy, gx2 - gy2) / 2;
            dir[p] = (((angle + Math.PI) * 4) / Math.PI + 0.5 | 0) % 4;
          }
        }
        const step = [1, W + 1, W, W - 1];
        const keep = [];
        for (let p = W + 1; p < n - W - 1; p++) {
          const g = mag[p];
          if (!g) continue;
          const o = step[dir[p]];
          if (g >= mag[p + o] && g >= mag[p - o]) keep.push(p);
        }
        if (keep.length) {
          const vals = Float32Array.from(keep, (p) => mag[p]).sort();
          const thr = Math.max(vals[Math.floor(vals.length * 0.91)], 2500);
          for (const p of keep) if (mag[p] >= thr) mask[p] = 1;
        }
      }
      const color = m === "rgb"
        ? EDGE_RGB : hexRgb(sensors.find((x) => x.id === m).hex);
      const out = ox.createImageData(W, H);
      for (let p = 0; p < n; p++) {
        if (!mask[p]) continue;
        out.data.set([color[0], color[1], color[2], 255], p * 4);
      }
      const c = document.createElement("canvas");
      c.width = W;
      c.height = H;
      c.getContext("2d").putImageData(out, 0, 0);
      edges.set(key, c);
      if (edges.size > 16) edges.delete(edges.keys().next().value);
      return c;
    };

    const chip = (s, x, right) => {
      cx.font = "500 15px Roboto, sans-serif";
      const w = cx.measureText(s.name).width + 22;
      const x0 = right ? x - w : x;
      cx.fillStyle = "rgba(0, 0, 0, 0.6)";
      cx.fillRect(x0, 10, w, 28);
      cx.fillStyle = s.hex;
      cx.fillRect(x0, 10, 5, 28);
      cx.fillStyle = "#fff";
      cx.textBaseline = "middle";
      cx.fillText(s.name, x0 + 13, 24.5);
    };

    const draw = () => {
      if (!M) return;
      const k = +scrub.value, s = +wipe.value, W = M.w, H = M.h;
      const i = Math.min(last - 1, Math.floor(s));
      const x = Math.round((s - i) * W);
      const a = sensors[i], b = sensors[i + 1];
      // Keep the last frame up while the next decodes.
      if (!source(a.id, k)) return;
      cx.fillStyle = BG;
      cx.fillRect(0, 0, W, H);
      blit(a.id, k, 0, x);
      blit(b.id, k, x, W);
      if (overlay === "edges") {
        cx.fillStyle = "rgba(0, 0, 0, 0.45)";
        cx.fillRect(0, 0, W, H);
        for (const [m, x0, x1] of [[a.id, 0, x], [b.id, x, W]]) {
          if (m === "rgb" || x1 <= x0) continue;
          const L = edgeLayer(m, k);
          if (L) cx.drawImage(L, x0, 0, x1 - x0, H, x0, 0, x1 - x0, H);
        }
        const R = edgeLayer("rgb", k);
        if (R) cx.drawImage(R, 0, 0);
      } else if (overlay === "outlines") {
        blit("seg", k, 0, W);
      }
      if (x > 0 && x < W) {
        cx.fillStyle = "#fff";
        cx.fillRect(x - 1, 0, 2, H);
        chip(a, x - 8, true);
        chip(b, x + 8, false);
      } else {
        chip(x >= W ? b : a, 12, false);
      }
      if (loupe && ptr) drawLoupe();
    };

    const drawLoupe = () => {
      const r = cv.getBoundingClientRect();
      const size = lp.offsetWidth || 200;
      const sx = ((ptr.x - r.left) * M.w) / r.width;
      const sy = ((ptr.y - r.top) * M.h) / r.height;
      const S = 200 / LOUPE;
      lx.imageSmoothingEnabled = false;
      lx.fillStyle = BG;
      lx.fillRect(0, 0, 200, 200);
      lx.drawImage(cv, sx - S / 2, sy - S / 2, S, S, 0, 0, 200, 200);
      lx.strokeStyle = "rgba(255, 255, 255, 0.7)";
      lx.beginPath();
      lx.moveTo(100, 92); lx.lineTo(100, 108);
      lx.moveTo(92, 100); lx.lineTo(108, 100);
      lx.stroke();
      let L = ptr.x - r.left + 16, T = ptr.y - r.top - size - 16;
      if (L + size > r.width) L = ptr.x - r.left - size - 16;
      if (T < 0) T = ptr.y - r.top + 16;
      lp.style.left = `${L}px`;
      lp.style.top = `${T}px`;
      lp.hidden = false;
    };

    // Paused with the loupe over a frame that has a still: fetch it.
    let stillTimer = null;
    const wantStill = () => {
      clearTimeout(stillTimer);
      const k = +scrub.value;
      if (!ready || timer || !loupe || !ptr || still(k) ||
        k % M.stills.every) return;
      stillTimer = setTimeout(() => {
        if (timer || !ptr || +scrub.value !== k) return;
        say("Full-size frame…");
        fetchStill(k, () => say(""));
      }, 250);
    };

    const readout = () => {
      const k = +scrub.value, s = +wipe.value;
      const [t, th, ld] = M.frames[k];
      const ms = (v) => (Math.abs(v) < 0.005 ? 0 : v).toFixed(2);
      clock.textContent = `${t.toFixed(1)} s`;
      offsets.textContent = `From the RGB capture time: thermal ` +
        `${ms(th)} ms, lidar ${ms(ld)} ms, events the ` +
        `${M.event_ms} ms before it.`;
      ticks.forEach((li, j) =>
        li.setAttribute("aria-current", String(j === Math.round(s))));
    };

    const update = () => {
      if (!M) return;
      const k = +scrub.value;
      if (!still(k)) seek(k);
      readout();
      draw();
      wantStill();
    };

    const setPlaying = (on) => {
      clearInterval(timer);
      timer = null;
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde
      $(".ts-align__icon-play").hidden = on;
      $(".ts-align__icon-pause").hidden = !on;
      play.title = on ? "Pause" : "Play";
      play.setAttribute("aria-label", play.title);
<<<<<<< HEAD
    };
    vid.addEventListener("play", () => requestAnimationFrame(tick));
    vid.addEventListener("seeked", tick);

    // Fetched whole, then played from memory, so seeking makes no requests.
    load.addEventListener("click", () => {
      load.disabled = true;
      loadText.textContent = "Loading…";
      fetch(base + "video.mp4")
        .then((r) => {
          if (!r.ok) throw new Error(r.status);
          return r.blob();
        })
        .then((blob) => {
          vid.addEventListener("loadeddata", () => {
            src = vid;
            load.hidden = true;
            play.disabled = false;
            scrub.disabled = false;
            vid.currentTime = (M.poster + 0.5) / M.fps;
          }, { once: true });
          vid.src = URL.createObjectURL(blob);
        })
        .catch(() => {
          load.disabled = false;
          loadText.textContent = "Could not load; retry";
        });
    });

    play.addEventListener("click", () => setPlaying(vid.paused));
    scrub.addEventListener("input", () => {
      setPlaying(false);
      vid.currentTime = (+scrub.value + 0.5) / M.fps;
    });
    wipe.addEventListener("input", draw);
    ticks.forEach((b, j) => b.addEventListener("click", () => {
      wipe.value = j;
      draw();
    }));
    for (const b of root.querySelectorAll(".ts-align__outlines button")) {
      b.addEventListener("click", () => {
        outlines = b.dataset.value === "on";
        for (const o of b.parentNode.children)
          o.setAttribute("aria-pressed", String(o === b));
        draw();
      });
    }

    // Fetch nothing until the section nears the viewport.
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      fetch(base + "manifest.json")
        .then((r) => r.json())
        .then((m) => {
          M = m;
          cv.width = M.tile[0];
          cv.height = M.tile[1];
          scrub.max = M.frames - 1;
          scrub.value = M.poster;
          const im = new Image();
          im.onload = () => { if (!src) src = im; draw(); };
          im.src = base + "poster.webp";
        });
    }, { rootMargin: "400px" });
    io.observe(cv);
=======
      if (on) {
        timer = setInterval(() => {
          if (!root.isConnected) { setPlaying(false); return; }
          if (seeking) return;
          scrub.value = (+scrub.value + 1) % M.n;
          update();
        }, 1000 / M.fps);
      } else {
        wantStill();
      }
    };

    // The whole video in one request (no reliance on range requests), then
    // played from memory, so seeks are local.
    const loadVideo = () => {
      load.disabled = true;
      const fail = () => {
        load.disabled = false;
        say("Could not load the video");
      };
      fetch(base + M.video.src)
        .then((r) => {
          if (!r.ok) throw new Error(r.status);
          const total = +r.headers.get("content-length") || M.video.bytes;
          if (!r.body || !r.body.getReader) return r.blob();
          const reader = r.body.getReader();
          const parts = [];
          let got = 0;
          const pump = () => reader.read().then(({ done, value }) => {
            if (done) return new Blob(parts, { type: "video/mp4" });
            parts.push(value);
            got += value.length;
            say(`Loading ${Math.min(99, Math.round((got / total) * 100))}%`);
            return pump();
          });
          return pump();
        })
        .then((blob) => {
          say("Decoding…");
          vid.addEventListener("loadeddata", () => {
            ready = true;
            shown = -1;
            say("");
            load.hidden = true;
            play.disabled = false;
            scrub.disabled = false;
            update();
          }, { once: true });
          vid.addEventListener("error", fail, { once: true });
          vid.src = URL.createObjectURL(blob);
          vid.load();
        })
        .catch(fail);
    };

    const switches = (group, apply) => {
      const buttons = [...group.querySelectorAll("button")];
      for (const b of buttons) {
        b.addEventListener("click", () => {
          for (const o of buttons)
            o.setAttribute("aria-pressed", String(o === b));
          apply(b.dataset.value);
          update();
        });
      }
    };
    switches($(".ts-align__overlay"), (v) => { overlay = v; });
    switches($(".ts-align__magnify"), (v) => {
      loupe = v === "on";
      if (!loupe) lp.hidden = true;
    });
    wipe.addEventListener("input", update);
    scrub.addEventListener("input", () => { setPlaying(false); update(); });
    play.addEventListener("click", () => setPlaying(!timer));
    load.addEventListener("click", loadVideo);
    for (const b of root.querySelectorAll(".ts-align__ticks button")) {
      b.addEventListener("click", () => {
        wipe.value = b.dataset.index;
        update();
      });
    }
    view.addEventListener("pointermove", (e) => {
      if (e.pointerType === "touch") return;
      ptr = { x: e.clientX, y: e.clientY };
      if (loupe && M) { drawLoupe(); wantStill(); }
    });
    view.addEventListener("pointerleave", () => {
      ptr = null;
      lp.hidden = true;
      clearTimeout(stillTimer);
    });

    // Fetch nothing until the section nears the viewport.
    const start = () => {
      say("Loading…");
      fetch(`${base}manifest.json`)
        .then((r) => {
          if (!r.ok) throw new Error(r.status);
          return r.json();
        })
        .then((m) => {
          M = m;
          scrub.max = M.n - 1;
          scrub.value = M.poster;
          fetchStill(M.poster, () => { say(""); load.hidden = false; });
          readout();
        })
        .catch(() => say("Could not load this section"));
    };
    const io = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      io.disconnect();
      start();
    }, { rootMargin: "400px" });
    io.observe(view);
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde
  };

  const init = () => {
    for (const root of document.querySelectorAll("[data-ts-align]")) {
      if (root.dataset.tsAlign) continue;
      root.dataset.tsAlign = "ready";
      setup(root);
    }
  };
  // Instant navigation swaps pages in.
  if (window.document$) window.document$.subscribe(init);
  else if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", init);
  else init();
})();
