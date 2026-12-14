/* Alignment section (templates/alignment.html). The media are one video
   whose frames are a grid of every layer; the view crops two layers out of
   it, either side of the wipe line. Before the video is loaded, a still of
   one frame of the grid, at full size, stands in for it. */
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

    // Layer `id` of the current frame, columns x0 to x1 of the view. The
    // view is at the poster's scale; the video's grid is `M.scale` smaller.
    const blit = (id, x0, x1) => {
      const f = src === vid ? 1 / M.scale : 1;
      const i = M.layers.indexOf(id);
      const sx = (i % M.cols) * M.tile[0] * M.scale;
      const sy = Math.floor(i / M.cols) * M.pitch * M.scale;
      cx.drawImage(src, (sx + x0) * f, sy * f, (x1 - x0) * f, cv.height * f,
        x0, 0, x1 - x0, cv.height);
    };

    // The slider runs from sensor i to i + 1; the line follows it, with
    // the sensor it moves toward on the left.
    const draw = () => {
      if (!src) return;
      const W = cv.width;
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
        cx.fillRect(x - 1, 0, 2, cv.height);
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
      $(".ts-align__icon-play").hidden = on;
      $(".ts-align__icon-pause").hidden = !on;
      play.title = on ? "Pause" : "Play";
      play.setAttribute("aria-label", play.title);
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
          cv.width = M.tile[0] * M.scale;
          cv.height = M.tile[1] * M.scale;
          scrub.max = M.frames - 1;
          scrub.value = M.poster;
          const im = new Image();
          im.onload = () => { if (!src) src = im; draw(); };
          im.src = base + "poster.webp";
        });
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
