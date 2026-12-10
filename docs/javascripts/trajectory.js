/* Trajectories section (templates/trajectory.html, which documents it): a
   WebGL point map, with the path stroked over it on a 2D canvas. */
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
  const STRIDE = 8; // bytes of a point: uint16[3], and its normal, int8[2]
  const MAX_SIZE = 64; // of a point, in CSS px

  const VERTEX = `
    attribute vec3 q;
    attribute vec2 e;     // octahedral normal x127; -128: none
    uniform mat4 mvp;
    uniform vec2 height;  // t = height.x * q.z + height.y
    uniform vec2 size;    // px at w = 1, max
    uniform vec3 eye;     // camera, in q's units
    uniform bool cull;    // hide back faces
    varying float t;
    varying vec3 normal;
    void main() {
      vec3 n = vec3(e / 127.0, 0.0);
      n.z = 1.0 - abs(n.x) - abs(n.y);
      if (n.z < 0.0)
        n.xy = (1.0 - abs(n.yx)) * (step(0.0, n.xy) * 2.0 - 1.0);
      n = normalize(n);
      bool has = e.x > -127.5;
      normal = has ? n * 0.5 + 0.5 : vec3(0.5);
      gl_Position = mvp * vec4(q, 1.0);
      gl_PointSize = clamp(size.x / gl_Position.w, 1.0, size.y);
      // Culled: outside the clip volume.
      if (cull && has && dot(eye - q, n) <= 0.0)
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      t = clamp(height.x * q.z + height.y, 0.0, 1.0);
    }`;
  const FRAGMENT = `
    precision mediump float;
    uniform sampler2D ramp;
    uniform float alpha;
    uniform bool normals; // else height
    varying float t;
    varying vec3 normal;
    void main() {
      vec3 color = normals ? normal : texture2D(ramp, vec2(t, 0.5)).rgb;
      gl_FragColor = vec4(color, alpha);
    }`;

  const rgb = (hex) =>
    [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));

  // A switch's pressed value.
  const choice = (group) =>
    group.querySelector('[aria-pressed="true"]').dataset.value;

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

  const parse = (buffer) => {
    const [n, m] = new Uint32Array(buffer, 0, 2);
    const [x, y, z, scale, low, high, voxel] = new Float32Array(buffer, 8, 7);
    return {
      n, m, origin: [x, y, z], scale, low, high, voxel,
      extent: scale * 65535, loaded: 0 };
  };

  // The path's center and radius.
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
    const coloring = root.querySelector(".ts-map__color");
    const culling = root.querySelector(".ts-map__cull");
    const poster = root.querySelector(".ts-map__poster");
    const loader = root.querySelector(".ts-map__load");
    const reset = root.querySelector(".ts-map__reset");
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false });
    const ctx = overlay.getContext("2d");
    if (!gl) {
      status.textContent = "This view needs WebGL.";
      loader.hidden = true;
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

    // Colormap texture.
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
    gl.vertexAttribPointer(q, 3, gl.UNSIGNED_SHORT, false, STRIDE, 0);
    const encoded = gl.getAttribLocation(program, "e");
    gl.enableVertexAttribArray(encoded);
    gl.vertexAttribPointer(encoded, 2, gl.BYTE, false, STRIDE, 6);
    gl.enable(gl.DEPTH_TEST);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(...rgb(GROUND).map((v) => v / 255), 1);
    const largest = gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1];

    const scenes = new Map(); // src -> fully loaded scene
    let scene = null; // shown
    let camera = null; // target, azimuth, elevation, distance
    let marks = null; // frame positions
    let pointed = null; // hovered frame
    let picked = null; // clicked frame
    let token = 0; // latest scene request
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
      // A voxel wide, times the slider.
      gl.uniform2f(
        uniform("size"),
        (Number(sizing.value) * scene.voxel * height) /
          (2 * Math.tan(FOV / 2)),
        Math.min(MAX_SIZE * ratio, largest));
      gl.uniform3f(
        uniform("eye"), ...eye.map((v, i) => (v - scene.origin[i]) / s));
      gl.uniform1i(uniform("cull"), choice(culling) === "front");
      gl.uniform1i(uniform("normals"), choice(coloring) === "normal");
      const alpha = Number(fading.value);
      gl.uniform1f(uniform("alpha"), alpha);
      if (alpha < 1) gl.enable(gl.BLEND);
      else gl.disable(gl.BLEND);
      gl.depthMask(alpha === 1);
      gl.drawArrays(gl.POINTS, 0, scene.loaded);
      gl.depthMask(true);

      // The path, broken behind the camera.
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

      // Frame marks; the hovered one is tied to its thumbnail.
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

    // Stream a scene in, drawing it as it arrives.
    const load = async (src, id, signal) => {
      const response = await fetch(src, { signal });
      if (!response.ok) throw new Error(response.status);
      const reader = response.body.getReader();
      const head = new Uint8Array(HEADER);
      let bytes = null; // whole file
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
          bytes = new Uint8Array(HEADER + 6 * next.m + STRIDE * next.n);
          bytes.set(head);
          gl.bufferData(gl.ARRAY_BUFFER, STRIDE * next.n, gl.STATIC_DRAW);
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
        const have = Math.floor((got - start) / STRIDE);
        gl.bufferSubData(gl.ARRAY_BUFFER, STRIDE * next.loaded, bytes.subarray(
          start + STRIDE * next.loaded, start + STRIDE * have));
        next.loaded = have;
        status.textContent =
          `Loading ${Math.floor((100 * have) / next.n)}%`;
        request();
      }
      if (!next || next.loaded !== next.n) throw new Error("too short");
      next.points = bytes.subarray(HEADER + 6 * next.m);
      return next;
    };

    // Pick frame `i` (or null), and show its sensors.
    let frames = null; // shown scene's { base, sensors }
    const pick = (i) => {
      picked = i;
      thumbs.forEach((t, j) => t.setAttribute("aria-pressed", j === i));
      panel.hidden = i === null || !frames;
      if (!panel.hidden) {
        const shown = buttons.find(
          (b) => b.getAttribute("aria-pressed") === "true");
        panel.querySelector(".ts-map__scene-name").textContent =
          shown.dataset.name;
        panel.querySelector(".ts-map__frame-number").textContent =
          `Frame ${i + 1} of ${thumbs.length}`;
        for (const img of panel.querySelectorAll("[data-sensor]")) {
          const has = frames.sensors[i].includes(img.dataset.sensor);
          img.closest("figure").hidden = !has;
          if (has)
            img.src = `${frames.base}/${i}-${img.dataset.sensor}.webp`;
        }
        // Hide cards with no images.
        for (const card of panel.querySelectorAll(".ts-map__card"))
          card.hidden = !card.querySelector("figure:not([hidden])");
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
    // Close on the button, or outside the cards.
    panel.addEventListener("click", (e) => {
      if (e.target.closest(".ts-map__close")
          || !e.target.closest(".ts-map__card")) pick(null);
    });

    // Load a scene's frames.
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
        // The map works without them.
      }
    };

    // Show a scene: cached, loaded if `wanted`, else its still.
    const show = async (button, wanted = false) => {
      for (const b of buttons) b.setAttribute("aria-pressed", b === button);
      const src = button.dataset.src;
      const id = ++token;
      frames = marks = null;
      pick(null);
      index(src, id);
      abort?.abort();
      abort = null;
      poster.src = button.dataset.still;
      loader.querySelector("small").textContent = button.dataset.size;
      const waiting = !scenes.has(src) && !wanted;
      poster.hidden = loader.hidden = !waiting;
      reset.hidden = waiting;
      status.textContent = "";
      if (scenes.has(src)) {
        scene = scenes.get(src);
        gl.bufferData(gl.ARRAY_BUFFER, scene.points, gl.STATIC_DRAW);
        home();
      } else if (waiting) {
        scene = null;
        request();
        return;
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
          // Unless superseded.
          if (id === token) {
            scene = null;
            poster.hidden = loader.hidden = false;
            reset.hidden = true;
            status.textContent = "Could not load this map.";
            request();
          }
          return;
        }
      }
      status.textContent = "";
      request();
    };
    loader.addEventListener("click", () => show(
      buttons.find((b) => b.getAttribute("aria-pressed") === "true"), true));
    for (const b of buttons) b.addEventListener("click", () => show(b));
    for (const input of [sizing, fading])
      input.addEventListener("input", request);
    for (const group of [coloring, culling]) {
      const options = [...group.querySelectorAll("[data-value]")];
      for (const b of options)
        b.addEventListener("click", () => {
          for (const o of options)
            o.setAttribute("aria-pressed", String(o === b));
          request();
        });
    }
    reset.addEventListener("click", () => {
      if (scene) home();
      spinning = !still.matches;
      last = performance.now();
      request();
    });

    // Active pointers by id.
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
        // Pinch: zoom by spread, pan by half.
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
    // Start once near the viewport.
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
  // Instant navigation swaps pages in.
  if (window.document$) window.document$.subscribe(init);
  else if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", init);
  else init();
})();
