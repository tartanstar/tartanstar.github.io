/* 3D view of a recording's point map and trajectory, in the trajectories
   section (templates/trajectory.html).

   Each `[data-ts-map]` holds two stacked canvases: the points, drawn with
   WebGL, and over them the path, projected and stroked in 2D so that it has
   a width and is never hidden. The points look as in the odometry viewer
   (`serve-odom-viewer` of ttstar-odom): opaque squares as wide as the map's
   voxels, so surfaces close up as the camera nears, depth-tested, and
   colored by height (turbo) on that viewer's ground. Two sliders scale
   the squares (`.ts-map__size`, a factor) and set their opacity
   (`.ts-map__alpha`); as there, points that are not opaque are blended in
   any order, without hiding each other.

   Its `[data-src]` buttons name the scenes: files from
   assets/scripts/trajectory_examples.py (see there for the format). A scene
   is fetched once the section nears the viewport, and drawn as it arrives:
   its points are shuffled, so the map is whole from the start and fills
   in.

   Beside a scene's file, a directory of its name holds frames along the
   path (assets/scripts/trajectory_frames.py): `frames.json` lists where
   each was taken and the sensors it has images of. The `.ts-map__frame`
   buttons over the view show them; each is marked on the map, the one
   pointed at is tied to its mark by a line, and the one picked is shown in
   every sensor in `.ts-map__sensors`, over the view.

   The camera orbits a target: drag rotates, shift- or right-drag pans, and
   the wheel zooms once the view has been clicked (so that scrolling the
   page past it does not). On touch screens, a horizontal drag rotates and
   two fingers zoom and pan. It turns slowly until first touched, and again
   once reset. */
(() => {
  const FOV = (40 * Math.PI) / 180;
  const ELEVATION = [0.08, 1.55];
  const TURBO = [
    "30123b", "4145ab", "4675ed", "39a2fc", "1bcfd4", "24eca6", "61fc6c",
    "a4fc3c", "d1e834", "f3c63a", "fe9b2d", "f36315", "d93806", "ae1801",
    "7a0403"];
  const GROUND = "101720"; // as `.ts-map__view`
  const PATH_COLOR = "#ffffff";
  const MARK_COLOR = "#fdb515";
  const SPIN = 0.1; // rad/s
  const HEADER = 36; // bytes
  const MAX_SIZE = 64; // of a point, in CSS px

  const VERTEX = `
    attribute vec3 q;
    uniform mat4 mvp;
    uniform vec2 height;  // color parameter = height.x * q.z + height.y
    uniform vec2 size;    // point size (px) at w = 1, and the largest
    varying float t;
    void main() {
      gl_Position = mvp * vec4(q, 1.0);
      gl_PointSize = clamp(size.x / gl_Position.w, 1.0, size.y);
      t = clamp(height.x * q.z + height.y, 0.0, 1.0);
    }`;
  const FRAGMENT = `
    precision mediump float;
    uniform sampler2D ramp;
    uniform float alpha;
    varying float t;
    void main() {
      gl_FragColor = vec4(texture2D(ramp, vec2(t, 0.5)).rgb, alpha);
    }`;

  const rgb = (hex) =>
    [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));

  // 4 x 4 matrices, column-major.
  const multiply = (a, b) => {
    const out = new Float64Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        for (let k = 0; k < 4; k++)
          out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
    return out;
  };
  const perspective = (aspect, near, far) => {
    const f = 1 / Math.tan(FOV / 2);
    return [
      f / aspect, 0, 0, 0, 0, f, 0, 0,
      0, 0, (far + near) / (near - far), -1,
      0, 0, (2 * far * near) / (near - far), 0];
  };
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const unit = (a) => a.map((v) => v / Math.hypot(...a));

  /* Parse a scene's header. */
  const parse = (buffer) => {
    const [n, m] = new Uint32Array(buffer, 0, 2);
    const [x, y, z, scale, low, high, voxel] = new Float32Array(buffer, 8, 7);
    return {
      n, m, origin: [x, y, z], scale, low, high, voxel,
      extent: scale * 65535, loaded: 0 };
  };

  /* Frame a scene's path: its center, and the radius around it. */
  const frame = (scene) => {
    const { path, origin, scale } = scene;
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < path.length; i++) {
      min[i % 3] = Math.min(min[i % 3], path[i]);
      max[i % 3] = Math.max(max[i % 3], path[i]);
    }
    scene.center = origin.map((o, i) => o + (scale * (min[i] + max[i])) / 2);
    scene.radius = Math.max(
      5, (scale * Math.hypot(...max.map((v, i) => v - min[i]))) / 2);
  };

  const setup = (root) => {
    const view = root.querySelector(".ts-map__view");
    const canvas = root.querySelector(".ts-map__points");
    const overlay = root.querySelector(".ts-map__path");
    const status = root.querySelector(".ts-map__status");
    const buttons = [...root.querySelectorAll("[data-src]")];
    const thumbs = [...root.querySelectorAll(".ts-map__frame")];
    const panel = root.querySelector(".ts-map__sensors");
    const sizing = root.querySelector(".ts-map__size");
    const fading = root.querySelector(".ts-map__alpha");
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false });
    const ctx = overlay.getContext("2d");
    if (!gl) {
      status.textContent = "This view needs WebGL.";
      return;
    }

    const program = gl.createProgram();
    for (const [type, source] of [
      [gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    gl.useProgram(program);
    const uniform = (name) => gl.getUniformLocation(program, name);

    // The colormap, as a 256 x 1 texture.
    const stops = TURBO.map(rgb);
    const ramp = new Uint8Array(256 * 4);
    for (let i = 0; i < 256; i++) {
      const at = (i / 255) * (stops.length - 1);
      const j = Math.min(stops.length - 2, Math.floor(at));
      for (let c = 0; c < 3; c++)
        ramp[i * 4 + c] = Math.round(
          stops[j][c] + (at - j) * (stops[j + 1][c] - stops[j][c]));
      ramp[i * 4 + 3] = 255;
    }
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(
      gl.TEXTURE_2D, 0, gl.RGBA, 256, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, ramp);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.uniform1i(uniform("ramp"), 0);

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    const q = gl.getAttribLocation(program, "q");
    gl.enableVertexAttribArray(q);
    gl.vertexAttribPointer(q, 3, gl.UNSIGNED_SHORT, false, 0, 0);
    gl.enable(gl.DEPTH_TEST);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(...rgb(GROUND).map((v) => v / 255), 1);
    const largest = gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1];

    const scenes = new Map(); // src -> scene, once wholly loaded
    let scene = null; // the one shown; `loaded` of its `n` points are in
    let camera = null; // target (m), azimuth, elevation, distance (m)
    let marks = null; // where the shown scene's frames were taken (m)
    let pointed = null; // index of the frame pointed at, and of the one
    let picked = null; // picked
    let token = 0; // of the latest scene picked
    let abort = null;
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    let spinning = !still.matches;
    let visible = false;
    let queued = 0;
    let last = 0;

    const home = () => {
      camera = {
        target: [...scene.center], azimuth: -2.2, elevation: 0.85,
        distance: (1.05 * scene.radius) / Math.tan(FOV / 2) };
    };

    const draw = (now) => {
      queued = 0;
      const ratio = Math.min(devicePixelRatio || 1, 2);
      const width = Math.round(view.clientWidth * ratio);
      const height = Math.round(view.clientHeight * ratio);
      if (!visible || !width || !height) return;
      for (const c of [canvas, overlay]) {
        if (c.width !== width || c.height !== height) {
          c.width = width;
          c.height = height;
        }
      }
      gl.viewport(0, 0, width, height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      ctx.clearRect(0, 0, width, height);
      if (!scene) return;
      if (spinning) {
        camera.azimuth += SPIN * Math.min((now - last) / 1000, 0.1);
        request();
      }
      last = now;

      const { target, azimuth, elevation, distance } = camera;
      const back = [
        Math.cos(elevation) * Math.cos(azimuth),
        Math.cos(elevation) * Math.sin(azimuth), Math.sin(elevation)];
      const eye = target.map((t, i) => t + distance * back[i]);
      const right = unit(cross([0, 0, 1], back));
      const up = cross(back, right);
      camera.right = right;
      camera.up = up;
      const look = [
        right[0], up[0], back[0], 0, right[1], up[1], back[1], 0,
        right[2], up[2], back[2], 0,
        -dot(right, eye), -dot(up, eye), -dot(back, eye), 1];
      const near = distance / 50;
      const s = scene.scale;
      const model = [s, 0, 0, 0, 0, s, 0, 0, 0, 0, s, 0, ...scene.origin, 1];
      const world = multiply(
        perspective(width / height, near, distance * 4 + 2 * scene.extent),
        look);
      const mvp = multiply(world, model);

      gl.uniformMatrix4fv(uniform("mvp"), false, new Float32Array(mvp));
      const span = Math.max(scene.high - scene.low, 1e-3);
      gl.uniform2f(
        uniform("height"), s / span, (scene.origin[2] - scene.low) / span);
      // A point covers its voxel, scaled by the slider, and at least a
      // device pixel.
      gl.uniform2f(
        uniform("size"),
        (Number(sizing.value) * scene.voxel * height) /
          (2 * Math.tan(FOV / 2)),
        Math.min(MAX_SIZE * ratio, largest));
      const alpha = Number(fading.value);
      gl.uniform1f(uniform("alpha"), alpha);
      if (alpha < 1) gl.enable(gl.BLEND);
      else gl.disable(gl.BLEND);
      gl.depthMask(alpha === 1);
      gl.drawArrays(gl.POINTS, 0, scene.loaded);
      gl.depthMask(true);

      // The path, broken where it passes behind the camera.
      const place = (m, x, y, z) => {
        const w = m[3] * x + m[7] * y + m[11] * z + m[15];
        if (w < near) return null;
        return [
          (((m[0] * x + m[4] * y + m[8] * z + m[12]) / w + 1) / 2) * width,
          ((1 - (m[1] * x + m[5] * y + m[9] * z + m[13]) / w) / 2) * height];
      };
      const project = (i) =>
        place(mvp, ...scene.path.subarray(i * 3, i * 3 + 3));
      const stroke = (color, lineWidth) => {
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth * ratio;
        ctx.lineJoin = ctx.lineCap = "round";
        ctx.beginPath();
        let pen = false;
        for (let i = 0; i < scene.m; i++) {
          const p = project(i);
          if (p) ctx[pen ? "lineTo" : "moveTo"](p[0], p[1]);
          pen = !!p;
        }
        ctx.stroke();
      };
      stroke("rgba(0, 0, 0, 0.75)", 4.5);
      stroke(PATH_COLOR, 2);
      // Start (hollow) and end (filled).
      for (const [i, fill] of [[0, "#" + GROUND], [scene.m - 1, "#ffffff"]]) {
        const p = project(i);
        if (!p) continue;
        ctx.beginPath();
        ctx.arc(p[0], p[1], 4.5 * ratio, 0, 2 * Math.PI);
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 2 * ratio;
        ctx.stroke();
      }

      // Where each frame was taken; the one pointed at is tied to its
      // thumbnail, which is right over the view.
      (marks || []).forEach((mark, i) => {
        const p = place(world, ...mark);
        if (!p) return;
        const on = i === pointed || i === picked;
        if (i === pointed) {
          const thumb = thumbs[i];
          ctx.beginPath();
          ctx.moveTo((thumb.offsetLeft + thumb.offsetWidth / 2) * ratio, 0);
          ctx.lineTo(p[0], p[1]);
          ctx.strokeStyle = MARK_COLOR;
          ctx.lineWidth = 1.5 * ratio;
          ctx.stroke();
        }
        ctx.beginPath();
        ctx.arc(p[0], p[1], (on ? 6 : 3.5) * ratio, 0, 2 * Math.PI);
        ctx.fillStyle = MARK_COLOR;
        ctx.fill();
        ctx.strokeStyle = "rgba(0, 0, 0, 0.75)";
        ctx.lineWidth = 1.5 * ratio;
        ctx.stroke();
      });
    };
    const request = () => {
      queued ||= requestAnimationFrame(draw);
    };

    /* Fetch a scene, showing it as it arrives: first its header and path,
       then its points, uploaded as they come. Returns it once whole. */
    const load = async (src, id, signal) => {
      const response = await fetch(src, { signal });
      if (!response.ok) throw new Error(response.status);
      const reader = response.body.getReader();
      const head = new Uint8Array(HEADER);
      let bytes = null; // the whole file, once its size is known
      let got = 0;
      let next = null;
      for (;;) {
        const { done, value } = await reader.read();
        if (id !== token) return null;
        if (done) break;
        let chunk = value;
        if (!bytes) {
          const take = Math.min(HEADER - got, chunk.length);
          head.set(chunk.subarray(0, take), got);
          got += take;
          if (got < HEADER) continue;
          chunk = chunk.subarray(take);
          next = parse(head.buffer);
          bytes = new Uint8Array(HEADER + 6 * (next.m + next.n));
          bytes.set(head);
          gl.bufferData(gl.ARRAY_BUFFER, 6 * next.n, gl.STATIC_DRAW);
        }
        if (got + chunk.length > bytes.length) throw new Error("too long");
        bytes.set(chunk, got);
        got += chunk.length;
        const start = HEADER + 6 * next.m;
        if (got < start) continue;
        if (!next.path) {
          next.path = new Uint16Array(bytes.buffer, HEADER, 3 * next.m);
          frame(next);
          scene = next;
          home();
        }
        const have = Math.floor((got - start) / 6);
        gl.bufferSubData(gl.ARRAY_BUFFER, 6 * next.loaded, new Uint16Array(
          bytes.buffer, start + 6 * next.loaded, 3 * (have - next.loaded)));
        next.loaded = have;
        status.textContent =
          `Loading ${Math.floor((100 * have) / next.n)}%`;
        request();
      }
      if (!next || next.loaded !== next.n) throw new Error("too short");
      next.points = new Uint16Array(
        bytes.buffer, HEADER + 6 * next.m, 3 * next.n);
      return next;
    };

    /* Show frame `i` of the shown scene in every sensor it has, or none. */
    let frames = null; // the shown scene's frames: `base`, and `sensors` of
    // each
    const pick = (i) => {
      picked = i;
      thumbs.forEach((t, j) => t.setAttribute("aria-pressed", j === i));
      panel.hidden = i === null || !frames;
      if (!panel.hidden) {
        for (const img of panel.querySelectorAll("[data-sensor]")) {
          const has = frames.sensors[i].includes(img.dataset.sensor);
          img.closest("figure").hidden = !has;
          if (has)
            img.src = `${frames.base}/${i}-${img.dataset.sensor}.webp`;
        }
      }
      request();
    };
    thumbs.forEach((thumb, i) => {
      for (const type of ["pointerenter", "focus"])
        thumb.addEventListener(type, () => {
          pointed = i;
          request();
        });
      for (const type of ["pointerleave", "blur"])
        thumb.addEventListener(type, () => {
          if (pointed === i) pointed = null;
          request();
        });
      thumb.addEventListener("click", () => pick(picked === i ? null : i));
    });
    // The panel covers the view; its button, or a click between its
    // images, closes it.
    panel.addEventListener("click", (e) => {
      if (!e.target.closest("figure")) pick(null);
    });

    /* Fetch a scene's frames, and show their thumbnails. */
    const index = async (src, id) => {
      const base = src.replace(/\.bin$/, "");
      thumbs.forEach((thumb, i) => {
        thumb.firstElementChild.src = `${base}/${i}-thumb.webp`;
      });
      try {
        const response = await fetch(`${base}/frames.json`);
        if (!response.ok) throw new Error(response.status);
        const data = await response.json();
        if (id !== token) return;
        frames = { base, sensors: data.frames.map((f) => f.sensors) };
        marks = data.frames.map((f) => f.position);
        request();
      } catch {
        // The map is still worth showing without them.
      }
    };

    const show = async (button) => {
      for (const b of buttons) b.setAttribute("aria-pressed", b === button);
      const src = button.dataset.src;
      const id = ++token;
      frames = marks = null;
      pick(null);
      index(src, id);
      abort?.abort();
      abort = null;
      if (scenes.has(src)) {
        scene = scenes.get(src);
        gl.bufferData(gl.ARRAY_BUFFER, scene.points, gl.STATIC_DRAW);
        home();
      } else {
        scene = null;
        status.textContent = "Loading…";
        request();
        abort = new AbortController();
        try {
          const whole = await load(src, id, abort.signal);
          if (!whole) return;
          scenes.set(src, whole);
        } catch {
          // Unless it was dropped for another scene.
          if (id === token) {
            scene = null;
            status.textContent = "Could not load this map.";
            request();
          }
          return;
        }
      }
      status.textContent = "";
      request();
    };
    for (const b of buttons) b.addEventListener("click", () => show(b));
    for (const input of [sizing, fading])
      input.addEventListener("input", request);
    root.querySelector(".ts-map__reset").addEventListener("click", () => {
      if (scene) home();
      spinning = !still.matches;
      last = performance.now();
      request();
    });

    // Pointers down on the view, by id.
    const pointers = new Map();
    let engaged = false;
    const zoom = (factor) => {
      camera.distance = Math.min(
        Math.max(camera.distance * factor, 2), 4 * scene.extent);
    };
    const pan = (dx, dy) => {
      const k = (2 * camera.distance * Math.tan(FOV / 2)) / view.clientHeight;
      camera.target = camera.target.map(
        (t, i) => t + k * (dy * camera.up[i] - dx * camera.right[i]));
    };
    canvas.addEventListener("pointerdown", (e) => {
      if (!scene) return;
      canvas.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, e);
      spinning = false;
      engaged = true;
    });
    canvas.addEventListener("pointermove", (e) => {
      const before = pointers.get(e.pointerId);
      if (!before || !scene || !camera.right) return;
      const dx = e.clientX - before.clientX;
      const dy = e.clientY - before.clientY;
      if (pointers.size === 2) {
        // Pinch: each finger pans by half, and their spread zooms.
        const [other] = [...pointers.values()].filter((p) => p !== before);
        const spread = (p) =>
          Math.hypot(p.clientX - other.clientX, p.clientY - other.clientY);
        zoom(Math.max(spread(before), 1) / Math.max(spread(e), 1));
        pan(dx / 2, dy / 2);
      } else if (e.shiftKey || e.buttons & 6) {
        pan(dx, dy);
      } else {
        camera.azimuth -= dx * 0.008;
        camera.elevation = Math.min(
          Math.max(camera.elevation + dy * 0.008, ELEVATION[0]),
          ELEVATION[1]);
      }
      pointers.set(e.pointerId, e);
      request();
    });
    for (const type of ["pointerup", "pointercancel"])
      canvas.addEventListener(type, (e) => pointers.delete(e.pointerId));
    canvas.addEventListener("pointerleave", () => {
      if (!pointers.size) engaged = false;
    });
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    canvas.addEventListener("wheel", (e) => {
      if (!engaged || !scene) return;
      e.preventDefault();
      zoom(Math.exp(e.deltaY * (e.deltaMode ? 0.05 : 0.0015)));
      request();
    }, { passive: false });

    new ResizeObserver(request).observe(view);
    // Load the first scene as the view nears the viewport.
    let started = false;
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (!visible) return;
      if (!started)
        show(buttons.find((b) => b.getAttribute("aria-pressed") === "true"));
      started = true;
      last = performance.now();
      request();
    }, { rootMargin: "400px" }).observe(view);
  };

  const init = () => {
    for (const root of document.querySelectorAll("[data-ts-map]")) {
      if (root.dataset.tsMap) continue;
      root.dataset.tsMap = "ready";
      setup(root);
    }
  };
  // With instant navigation, the theme announces each page it swaps in.
  if (window.document$) window.document$.subscribe(init);
  else if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", init);
  else init();
})();
