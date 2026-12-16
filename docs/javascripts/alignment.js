/* Alignment section (templates/alignment.html): one video per sensor, and
   one of the outlines. Only those on screen are fetched, and the view only
   ever draws the same frame of all of them. Before the videos are loaded,
   stills of one frame stand in for them. */
(() => {
  const KEEP = 4; // recent frames kept per video, to pair up the others'

  const setup = (root) => {
    const $ = (s) => root.querySelector(s);
    const base = root.dataset.src.replace(/\/?$/, "/");
    const cv = $(".ts-align__canvas");
    const cx = cv.getContext("2d");
    const wipe = $(".ts-align__wipe");
    const scrub = $(".ts-align__scrub");
    const button = $(".ts-align__play");
    const label = $(".ts-align__label");
    const clock = $(".ts-align__clock");
    const sides = [...root.querySelectorAll(".ts-align__side")];
    const pressed = (g) =>
      g.querySelector("[aria-pressed=true]").dataset.value;
    const press = (g, value) => {
      for (const b of g.querySelectorAll("button"))
        b.setAttribute("aria-pressed", String(b.dataset.value === value));
    };

    let M = null;
    let view = null; // what is drawn: the layers' ids and the frame
    let state = "load"; // of the button: load, loading, play or pause
    let videos = false; // whether the visitor has asked for the videos
    let playing = false;
    let run = 0; // counts plays and stops, to drop stale callbacks
    let job = 0; // likewise for selections

    const layers = {};
    const layer = (id) => layers[id] ??= { id, frames: new Map(), k: -1 };
    // The layers selected: left, right and, if on, the outlines.
    const selected = () => {
      const ids = sides.map(pressed);
      if (pressed($(".ts-align__outlines")) === "on") ids.push("seg");
      return ids;
    };
    const active = () => selected().map(layer);

    const draw = () => {
      if (!view) return;
      const [a, b, seg] = view.ids.map((id) => layer(id).frames.get(view.k));
      const x = Math.round(wipe.value * cv.width);
      const h = cv.height;
      if (x > 0) cx.drawImage(a, 0, 0, x, h, 0, 0, x, h);
      if (x < cv.width)
        cx.drawImage(b, x, 0, cv.width - x, h, x, 0, cv.width - x, h);
      if (seg) {
        cx.globalCompositeOperation = "lighter";
        cx.drawImage(seg, 0, 0);
        cx.globalCompositeOperation = "source-over";
      }
      if (x > 0 && x < cv.width) {
        cx.fillStyle = "#fff";
        cx.fillRect(x - 1, 0, 2, h);
      }
    };

    // Draw the newest frame that every selected layer has; if there is
    // none, keep the last view.
    const show = () => {
      const ls = active();
      const k = Math.max(...[...ls[0].frames.keys()].filter((f) =>
        ls.every((l) => l.frames.has(f) && f <= l.k)));
      if (k < 0) return;
      view = { ids: ls.map((l) => l.id), k };
      if (playing) scrub.value = k;
      clock.textContent = `${(k / M.fps).toFixed(1)} s`;
      draw();
    };

    const still = async (l) => {
      if (l.k >= 0) return;
      const im = new Image();
      im.src = `${base}${l.id}.webp`;
      await im.decode();
      if (l.k >= 0) return;
      l.frames.set(M.poster, im);
      l.k = M.poster;
    };

    // Fetched whole, then played from memory, so seeking makes no requests.
    const fetchVideo = async (l) => {
      const r = await fetch(`${base}${l.id}.mp4`);
      if (!r.ok) throw new Error(r.status);
      const src = URL.createObjectURL(await r.blob());
      const vid = document.createElement("video");
      vid.muted = true;
      vid.playsInline = true;
      await new Promise((resolve, reject) => {
        vid.addEventListener("loadeddata", resolve, { once: true });
        vid.addEventListener("error", reject, { once: true });
        vid.src = src;
      });
      vid.addEventListener("ended", () => {
        if (playing && vid.ended) { keep(l, M.frames - 1); advance(); }
      });
      l.vid = vid;
    };
    const video = (l) => l.loading ??= fetchVideo(l).catch((e) => {
      l.loading = null;
      throw e;
    });

    // Keep the video's current picture as frame `k`.
    const keep = (l, k) => {
      if (k < l.k) l.frames.clear();
      let c = l.frames.get(k);
      if (!(c instanceof HTMLCanvasElement)) {
        if (l.frames.size >= KEEP) {
          const oldest = Math.min(...l.frames.keys());
          c = l.frames.get(oldest);
          l.frames.delete(oldest);
        }
        if (!(c instanceof HTMLCanvasElement)) {
          c = document.createElement("canvas");
          c.width = cv.width;
          c.height = cv.height;
        }
      }
      c.getContext("2d").drawImage(l.vid, 0, 0, c.width, c.height);
      l.frames.set(k, c);
      l.k = k;
    };

    const seek = (l, k) => new Promise((resolve) => {
      l.vid.addEventListener("seeked", () => {
        l.frames.clear();
        l.k = -1;
        keep(l, k);
        resolve();
      }, { once: true });
      l.vid.currentTime = (k + 0.5) / M.fps;
    });

    // Take every selected video to frame `k`. Calls made while one is under
    // way only change where it ends up.
    let target = null;
    let moving = null;
    const go = (k) => {
      target = { k };
      moving ??= (async () => {
        let t;
        do {
          t = target;
          await Promise.all(active().map(async (l) => {
            if (l.vid) await seek(l, t.k);
          }));
          show();
        } while (t !== target);
        moving = null;
      })();
      return moving;
    };

    // While playing: hold back any video that is ahead of the slowest.
    const advance = () => {
      const ls = active();
      const slowest = Math.min(...ls.map((l) => l.k));
      show();
      if (slowest >= M.frames - 1) { start(0); return; }
      for (const l of ls) {
        if (l.k > slowest + 1) l.vid.pause();
        else if (l.vid.paused && l.k < M.frames - 1) l.vid.play();
      }
    };
    const halt = () => {
      run++;
      for (const l of Object.values(layers)) if (l.vid) l.vid.pause();
    };
    const start = async (k) => {
      halt();
      const mine = run;
      await go(k >= M.frames - 1 ? 0 : k);
      if (run !== mine) return;
      for (const l of active()) {
        const next = () => l.vid.requestVideoFrameCallback((_, meta) => {
          if (run !== mine) return;
          if (!root.isConnected) { halt(); return; }
          next();
          keep(l, Math.round(meta.mediaTime * M.fps));
          advance();
        });
        next();
        l.vid.play();
      }
    };

    const setState = (s, text = "") => {
      state = s;
      const icon = s === "loading" ? "load" : s;
      for (const i of button.querySelectorAll("[data-icon]"))
        i.hidden = i.dataset.icon !== icon;
      label.textContent = text;
      button.disabled = s === "loading";
      scrub.disabled = s === "load" || s === "loading";
      const name = { play: "Play", pause: "Pause" }[s];
      if (name) button.setAttribute("aria-label", name);
      else button.removeAttribute("aria-label");
    };
    const offer = () => {
      const bytes = selected().reduce((n, id) =>
        n + (layer(id).vid ? 0 : M.bytes[id]), 0);
      setState("load", `Load ${Math.round(bytes / 1e6)} MB`);
    };

    // Bring the view in line with what is selected.
    const update = async () => {
      if (!M) return;
      const mine = ++job;
      const ls = active();
      if (!videos) {
        offer();
        await Promise.all(ls.map(still)).catch(() => {});
        if (mine === job && !videos) show();
        return;
      }
      halt();
      if (ls.some((l) => !l.vid)) setState("loading", "Loading…");
      try {
        await Promise.all(ls.map(video));
      } catch {
        if (mine === job) setState("load", "Could not load; retry");
        return;
      }
      if (mine !== job) return;
      setState(playing ? "pause" : "play");
      if (playing) start(+scrub.value);
      else go(+scrub.value);
    };

    button.addEventListener("click", () => {
      if (state === "load") {
        videos = true;
        update();
        return;
      }
      playing = state === "play";
      setState(playing ? "pause" : "play");
      if (playing) start(+scrub.value);
      else halt();
    });
    scrub.addEventListener("input", () => {
      if (playing) {
        playing = false;
        halt();
        setState("play");
      }
      go(+scrub.value);
    });
    wipe.addEventListener("input", draw);
    sides.forEach((g, i) => g.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      // Picking the other side's sensor swaps the two.
      const other = sides[1 - i];
      if (pressed(other) === b.dataset.value) press(other, pressed(g));
      press(g, b.dataset.value);
      update();
    }));
    $(".ts-align__outlines").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      press(e.currentTarget, b.dataset.value);
      update();
    });

    // Fetch nothing until the section nears the viewport.
    const io = new IntersectionObserver(async ([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      M = await (await fetch(`${base}manifest.json`)).json();
      scrub.max = M.frames - 1;
      scrub.value = M.poster;
      update();
    }, { rootMargin: "400px" });
    io.observe(cv);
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
