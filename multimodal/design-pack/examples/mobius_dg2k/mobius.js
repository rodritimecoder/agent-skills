(function (root) {
  "use strict";

  const SPEC = {
    schema: "motion-forge.trace.v1",
    width: 420,
    height: 420,
    fps: 30.0,
    frames: 89,
    durationSec: 2.9667,
    periodSec: 12.0,
    secondaryPeriodSec: 2.0,
    bg: "#e4e2e0",
    bgRgb: [228, 226, 224],
    ink: "#1b1a1f",
    inkRgb: [27, 26, 31],
  };

  const DEFAULT_PARAMS = {
    radius: 0.3125,
    halfW: 0.101,
    halfD: 0.0875,
    scale: 1.0,
    yScale: 1.0,
    camDist: 10.2438,
    angX: 0.0403,
    twistOffset: -1.72,
    twistWobble: 0.06,
    rollRate: 0.25,
    rollOffset: 1.7312,
    yawOffset: 0.0713,
    yawRate: -0.5236,
    pitchAmp: 0,
    pitchPhase: 0,
    nu: 192,
    nv: 8,
    diffuseAmt: 0.06,
    fresnelAmt: 0.7,
    fresnelPow: 2.2,
    specPow: 55,
    specAmt: 1.0,
    baseTone: 0.015,
    edgeDarken: 0.1,
    lightX: 0.48,
    lightY: -0.6,
    lightZ: 0.64,
    lineCount: 38,
    wallLineCount: 12,
    lineAlpha: 0.9,
    lineOcclTol: 3,
    lineDarken: 0.45,
    lineWidth: 1.0,
    cxBase: 0.5,
    cyBase: 0.514,
    bobCx0: 0.1099,
    bobCx1c: -0.076,
    bobCx1s: -0.1043,
    bobCx6c: -0.025,
    bobCx6s: -0.0055,
    bobCy0: 0.0352,
    bobCy1c: -0.0349,
    bobCy1s: -0.0215,
    bobCy6c: -0.0049,
    bobCy6s: 0.0144,
  };

  let params = Object.assign({}, DEFAULT_PARAMS);

  function setParams(overrides) {
    if (overrides && typeof overrides === "object") {
      params = Object.assign({}, params, overrides);
    }
    return getParams();
  }

  function getParams() {
    return Object.assign({}, params);
  }

  let cachedGrainKey = "";
  let cachedGrainCanvas = null;

  function makeGrain(width, height) {
    const key = width + "x" + height;
    if (cachedGrainCanvas && cachedGrainKey === key) return cachedGrainCanvas;
    const off = document.createElement("canvas");
    off.width = width;
    off.height = height;
    const octx = off.getContext("2d", { willReadFrequently: true });
    const img = octx.createImageData(width, height);
    const data = img.data;
    let seed = 0x9e3779b9;
    for (let y = 0; y < height; y++) {
      let t0 = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t0 = (t0 + Math.imul(t0 ^ (t0 >>> 7), 61 | t0)) ^ t0;
      const rowBias = (((t0 ^ (t0 >>> 14)) >>> 0) / 4294967295 - 0.5) * 4.0;
      for (let x = 0; x < width; x++) {
        seed = (seed + 0x6d2b79f5) | 0;
        let z = Math.imul(seed ^ (seed >>> 15), 1 | seed);
        z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z;
        const n = (((z ^ (z >>> 14)) >>> 0) / 4294967295 - 0.5) * 9.0 + rowBias;
        const idx = (y * width + x) * 4;
        data[idx] = Math.max(0, Math.min(255, Math.round(SPEC.bgRgb[0] + n)));
        data[idx + 1] = Math.max(0, Math.min(255, Math.round(SPEC.bgRgb[1] + n)));
        data[idx + 2] = Math.max(0, Math.min(255, Math.round(SPEC.bgRgb[2] + n - 1)));
        data[idx + 3] = 255;
      }
    }
    octx.putImageData(img, 0, 0);
    cachedGrainKey = key;
    cachedGrainCanvas = off;
    return off;
  }

  function normPhase(tSec) {
    const P = SPEC.periodSec;
    return (((tSec % P) + P) % P);
  }

  function sampleState(tSec) {
    const t = normPhase(tSec);
    const thetaY = params.yawOffset + params.yawRate * t;
    const twistPhase = (2 * Math.PI * t) / SPEC.secondaryPeriodSec;
    const ph = (2 * Math.PI * t) / SPEC.periodSec;
    const cx = params.cxBase - 0.026 + 0.024 * Math.cos(twistPhase)
      + params.bobCx0 + params.bobCx1c * Math.cos(ph) + params.bobCx1s * Math.sin(ph)
      + params.bobCx6c * Math.cos(6 * ph) + params.bobCx6s * Math.sin(6 * ph);
    const cy = params.cyBase - 0.008 + 0.008 * Math.cos(twistPhase) - 0.030 * Math.sin(twistPhase)
      + params.bobCy0 + params.bobCy1c * Math.cos(ph) + params.bobCy1s * Math.sin(ph)
      + params.bobCy6c * Math.cos(6 * ph) + params.bobCy6s * Math.sin(6 * ph);
    const angXdyn = params.angX + params.pitchAmp * Math.sin(twistPhase + params.pitchPhase);
    return { tSec: t, thetaY, twistPhase, cx, cy, angXdyn };
  }

  function rotPoint(p, sinY, cosY, sinX, cosX) {
    const x1 = p[0] * cosY + p[2] * sinY;
    const y1 = p[1];
    const z1 = -p[0] * sinY + p[2] * cosY;
    const y2 = y1 * cosX - z1 * sinX;
    const z2 = y1 * sinX + z1 * cosX;
    return [x1, y2, z2];
  }

  function buildScene(state, width, height) {
    const P = params;
    const size = Math.min(width, height) * P.scale;
    const R = size * P.radius;
    const halfW = size * P.halfW;
    const halfD = size * P.halfD;
    const Nu = Math.max(24, Math.round(P.nu));
    const Nv = Math.max(2, Math.round(P.nv));
    const cxPx = state.cx * width;
    const cyPx = state.cy * height;
    const sinY = Math.sin(state.thetaY), cosY = Math.cos(state.thetaY);
    const angXd = state.angXdyn !== undefined ? state.angXdyn : P.angX;
    const sinX = Math.sin(angXd), cosX = Math.cos(angXd);
    const camDist = size * P.camDist;
    const roll = P.rollRate * state.twistPhase + P.rollOffset;

    function twistAngle(u) {
      return 0.5 * u + roll + P.twistWobble * Math.sin(u - P.twistOffset);
    }

    const frames = [];
    for (let i = 0; i <= Nu; i++) {
      const u = (i / Nu) * Math.PI * 2;
      const cu = Math.cos(u), su = Math.sin(u);
      const a = twistAngle(u);
      const ca = Math.cos(a), sa = Math.sin(a);
      frames.push({
        center: [R * cu, R * su, 0],
        e1: [ca * cu, ca * su, sa],
        e2: [-sa * cu, -sa * su, ca],
      });
    }

    function project(p) {
      const r = rotPoint(p, sinY, cosY, sinX, cosX);
      const persp = camDist / (camDist - r[2]);
      return [cxPx + r[0] * persp, cyPx + r[1] * persp, r[2]];
    }

    function surfPoint(fr, x, y) {
      return [
        fr.center[0] + x * fr.e1[0] + y * fr.e2[0],
        (fr.center[1] + x * fr.e1[1] + y * fr.e2[1]) * P.yScale,
        fr.center[2] + x * fr.e1[2] + y * fr.e2[2],
      ];
    }

    const ll = Math.hypot(P.lightX, P.lightY, P.lightZ) || 1;
    const L = [P.lightX / ll, P.lightY / ll, P.lightZ / ll];
    const hx = L[0], hy = L[1], hz = L[2] + 1.0;
    const hl = Math.hypot(hx, hy, hz) || 1;
    const H = [hx / hl, hy / hl, hz / hl];

    function shadeVal(nLocal) {
      const n = rotPoint(nLocal, sinY, cosY, sinX, cosX);
      const nl = Math.hypot(n[0], n[1], n[2]) || 1;
      const nx = n[0] / nl, ny = n[1] / nl, nz = n[2] / nl;
      const diffRaw = nx * L[0] + ny * L[1] + nz * L[2];
      const diff = Math.min(1, Math.max(0, (diffRaw + 0.32) / 1.32));
      const fres = Math.pow(1 - Math.abs(nz), P.fresnelPow);
      const specBase = Math.max(0, nx * H[0] + ny * H[1] + nz * H[2]);
      const spec = Math.pow(specBase, P.specPow) * P.specAmt;
      let val = P.baseTone + P.diffuseAmt * Math.pow(diff, 1.35) + P.fresnelAmt * fres + spec;
      return Math.max(0, Math.min(1, val));
    }

    function rgbOf(val) {
      return [
        Math.round(SPEC.inkRgb[0] + (238 - SPEC.inkRgb[0]) * val),
        Math.round(SPEC.inkRgb[1] + (236 - SPEC.inkRgb[1]) * val),
        Math.round(SPEC.inkRgb[2] + (234 - SPEC.inkRgb[2]) * val),
      ];
    }

    function neg(v) { return [-v[0], -v[1], -v[2]]; }

    const surfaces = [];
    for (const faceSign of [1, -1]) {
      surfaces.push({
        cols: Nv + 1,
        point(i, j) {
          const fr = frames[i];
          const x = -halfW + (2 * halfW * j) / Nv;
          return {
            q: project(surfPoint(fr, x, faceSign * halfD)),
            n: faceSign > 0 ? fr.e2 : neg(fr.e2),
            xf: Math.abs(x) / halfW,
          };
        },
      });
    }
    for (const wallSign of [1, -1]) {
      surfaces.push({
        cols: 3,
        point(i, j) {
          const fr = frames[i];
          const y = -halfD + (2 * halfD * j) / 2;
          return {
            q: project(surfPoint(fr, wallSign * halfW, y)),
            n: wallSign > 0 ? fr.e1 : neg(fr.e1),
            xf: 1,
          };
        },
      });
    }

    const quads = [];
    for (const surf of surfaces) {
      const grid = [];
      for (let i = 0; i <= Nu; i++) {
        const row = [];
        for (let j = 0; j < surf.cols; j++) row.push(surf.point(i, j));
        grid.push(row);
      }
      for (let i = 0; i < Nu; i++) {
        for (let j = 0; j < surf.cols - 1; j++) {
          const a = grid[i][j], b = grid[i + 1][j], c = grid[i + 1][j + 1], d = grid[i][j + 1];
          const nAvg = [
            0.25 * (a.n[0] + b.n[0] + c.n[0] + d.n[0]),
            0.25 * (a.n[1] + b.n[1] + c.n[1] + d.n[1]),
            0.25 * (a.n[2] + b.n[2] + c.n[2] + d.n[2]),
          ];
          const nr = rotPoint(nAvg, sinY, cosY, sinX, cosX);
          const nl = Math.hypot(nr[0], nr[1], nr[2]) || 1;
          if (nr[2] / nl < -0.08) continue;
          const depth = 0.25 * (a.q[2] + b.q[2] + c.q[2] + d.q[2]);
          const xf = 0.25 * (a.xf + b.xf + c.xf + d.xf);
          let val = shadeVal(nAvg) * (1 - P.edgeDarken * Math.pow(xf, 6));
          const rgb = rgbOf(val);
          quads.push({ pts: [a.q, b.q, c.q, d.q], depth, color: "rgb(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + ")" });
        }
      }
    }
    quads.sort((p1, p2) => p1.depth - p2.depth);

    const lineWidthPx = Math.max(0.7, P.lineWidth * (size / 420));
    const segs = [];

    function addLineRun(points, normals) {
      for (let i = 0; i < points.length - 1; i++) {
        const nMid = [
          0.5 * (normals[i][0] + normals[i + 1][0]),
          0.5 * (normals[i][1] + normals[i + 1][1]),
          0.5 * (normals[i][2] + normals[i + 1][2]),
        ];
        const nr = rotPoint(nMid, sinY, cosY, sinX, cosX);
        const nl = Math.hypot(nr[0], nr[1], nr[2]) || 1;
        if (nr[2] / nl < -0.10) continue;
        const val = shadeVal(nMid);
        if (val < 0.05) continue;
        const rgb = rgbOf(val * P.lineDarken);
        const alpha = P.lineAlpha * Math.min(1, val * 2.5 + 0.10);
        segs.push({
          pts: [points[i], points[i + 1]],
          depth: 0.5 * (points[i][2] + points[i + 1][2]),
          color: "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + "," + alpha.toFixed(3) + ")",
          width: lineWidthPx,
        });
      }
    }

    const lineCount = Math.max(2, Math.round(P.lineCount));
    for (const faceSign of [1, -1]) {
      for (let k = 0; k < lineCount; k++) {
        const x = -halfW + (2 * halfW * k) / (lineCount - 1);
        const points = [];
        const normals = [];
        for (let i = 0; i <= Nu; i++) {
          const fr = frames[i];
          points.push(project(surfPoint(fr, x, faceSign * halfD)));
          normals.push(faceSign > 0 ? fr.e2 : neg(fr.e2));
        }
        addLineRun(points, normals);
      }
    }
    const wallLineCount = Math.max(1, Math.round(P.wallLineCount));
    for (const wallSign of [1, -1]) {
      for (let wli = 0; wli < wallLineCount; wli++) {
        const yFrac = wallLineCount === 1 ? 0 : -1 + (2 * wli) / (wallLineCount - 1);
        const points = [];
        const normals = [];
        for (let i = 0; i <= Nu; i++) {
          const fr = frames[i];
          points.push(project(surfPoint(fr, wallSign * halfW, yFrac * halfD)));
          normals.push(wallSign > 0 ? fr.e1 : neg(fr.e1));
        }
        addLineRun(points, normals);
      }
    }
    segs.sort((p1, p2) => p1.depth - p2.depth);

    return { quads, segs };
  }

  function renderFrame(ctx, tSec, width, height) {
    const grain = makeGrain(width, height);
    ctx.drawImage(grain, 0, 0);
    const state = sampleState(tSec);
    const scene = buildScene(state, width, height);
    ctx.lineJoin = "miter";
    ctx.lineWidth = 1.1;
    for (let i = 0; i < scene.quads.length; i++) {
      const q = scene.quads[i];
      const pts = q.pts;
      ctx.fillStyle = q.color;
      ctx.strokeStyle = q.color;
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      ctx.lineTo(pts[1][0], pts[1][1]);
      ctx.lineTo(pts[2][0], pts[2][1]);
      ctx.lineTo(pts[3][0], pts[3][1]);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
    const depthBuf = new Float32Array(width * height).fill(Infinity);
    function splatTri(p0, p1, p2) {
      const minX = Math.max(0, Math.floor(Math.min(p0[0], p1[0], p2[0])));
      const maxX = Math.min(width - 1, Math.ceil(Math.max(p0[0], p1[0], p2[0])));
      const minY = Math.max(0, Math.floor(Math.min(p0[1], p1[1], p2[1])));
      const maxY = Math.min(height - 1, Math.ceil(Math.max(p0[1], p1[1], p2[1])));
      const denom = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1]);
      if (!denom) return;
      for (let y = minY; y <= maxY; y++) {
        for (let x = minX; x <= maxX; x++) {
          const a = ((p1[1] - p2[1]) * (x - p2[0]) + (p2[0] - p1[0]) * (y - p2[1])) / denom;
          const b = ((p2[1] - p0[1]) * (x - p2[0]) + (p0[0] - p2[0]) * (y - p2[1])) / denom;
          const c = 1 - a - b;
          if (a < -0.001 || b < -0.001 || c < -0.001) continue;
          const z = a * p0[2] + b * p1[2] + c * p2[2];
          const idx = y * width + x;
          if (z < depthBuf[idx]) depthBuf[idx] = z;
        }
      }
    }
    for (let i = 0; i < scene.quads.length; i++) {
      const q = scene.quads[i].pts;
      splatTri(q[0], q[1], q[2]);
      splatTri(q[0], q[2], q[3]);
    }
    ctx.lineCap = "round";
    const tol = params.lineOcclTol;
    for (let i = 0; i < scene.segs.length; i++) {
      const s = scene.segs[i];
      const x0 = s.pts[0][0], y0 = s.pts[0][1], z0 = s.pts[0][2];
      const x1 = s.pts[1][0], y1 = s.pts[1][1], z1 = s.pts[1][2];
      const len = Math.hypot(x1 - x0, y1 - y0);
      const steps = Math.max(1, Math.ceil(len));
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width;
      let inRun = false;
      for (let k = 0; k <= steps; k++) {
        const f = k / steps;
        const x = x0 + (x1 - x0) * f;
        const y = y0 + (y1 - y0) * f;
        const z = z0 + (z1 - z0) * f;
        const ix = Math.round(x), iy = Math.round(y);
        let pass = true;
        if (ix >= 0 && iy >= 0 && ix < width && iy < height) {
          pass = z <= depthBuf[iy * width + ix] + tol;
        }
        if (pass) {
          if (!inRun) {
            ctx.beginPath();
            ctx.moveTo(x, y);
            inRun = true;
          } else {
            ctx.lineTo(x, y);
          }
        } else if (inRun) {
          ctx.stroke();
          inRun = false;
        }
      }
      if (inRun) ctx.stroke();
    }
    return state;
  }

  function mount(canvas, opts) {
    const options = opts || {};
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const reduced = root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let paused = Boolean(reduced || options.paused);
    let currentT = 0;
    let startWall = performance.now();
    let rafId = 0;

    function drawAt(tSec) {
      currentT = tSec;
      renderFrame(ctx, tSec, canvas.width, canvas.height);
      if (typeof options.onFrame === "function") options.onFrame(currentT, paused);
    }

    function tick(now) {
      if (!paused) {
        drawAt((now - startWall) / 1000);
        rafId = root.requestAnimationFrame(tick);
      }
    }

    drawAt(0);
    if (!paused) rafId = root.requestAnimationFrame(tick);

    return {
      seek(tSec) {
        paused = true;
        if (rafId) root.cancelAnimationFrame(rafId);
        drawAt(Number(tSec) || 0);
      },
      setPaused(next) {
        paused = Boolean(next);
        if (rafId) root.cancelAnimationFrame(rafId);
        if (!paused) {
          startWall = performance.now() - currentT * 1000;
          rafId = root.requestAnimationFrame(tick);
        }
      },
      isPaused() { return paused; },
      getTime() { return currentT; },
      setParams(overrides) {
        const next = setParams(overrides);
        drawAt(currentT);
        return next;
      },
      getParams() { return getParams(); },
    };
  }

  root.MotionSketch = { SPEC, DEFAULT_PARAMS, sampleState, renderFrame, mount, setParams, getParams };
})(typeof window !== "undefined" ? window : globalThis);
