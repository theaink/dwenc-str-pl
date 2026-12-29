"""[모듈 3] 전문가 모드 비정형 기초판 + 말뚝 배치 통합 미니 CAD 스케치패드 (Streamlit v2, 100% 오프라인).

- 외부 CDN·서드파티 패키지 없이 HTML5 Canvas + 순수 JS로 구현 (폐쇄망 완벽 호환)
- 2가지 작업 모드:
  1) 📐 기초판 그리기: 격자 스냅, 직교(Ortho F8), PLINE 클릭 닫기, 꼭짓점 드래그 이동, 실시간 변 길이(m)
  2) 🔩 말뚝 배치: 클릭으로 말뚝 추가, 드래그로 말뚝 이동, 우클릭(또는 Shift+클릭)으로 말뚝 삭제,
     실시간 이웃 말뚝 최소간격(S)·연단거리 표시 및 경계 이탈·겹침 빨간색 즉시 경고
- [✅ 기초판·말뚝 반영] 클릭 시 기초판 꼭짓점과 말뚝 좌표를 Python STEP 1·STEP 2 표로 동시 이관
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import streamlit as st

_CAD_HTML = """
<div class="cad-shell">
  <div class="cad-bar">
    <div class="cad-group">
      <div class="cad-seg" role="group" aria-label="편집 모드">
        <button id="cad_mode_poly" type="button" class="cad-seg-btn active">📐 기초판 그리기</button>
        <button id="cad_mode_pile" type="button" class="cad-seg-btn">🔩 말뚝 배치</button>
      </div>
      <label class="cad-lbl">스냅
        <select id="cad_snap" class="cad-sel">
          <option value="0.5">0.50 m</option>
          <option value="0.25">0.25 m</option>
          <option value="0.1" selected>0.10 m</option>
          <option value="0.05">0.05 m</option>
          <option value="0">자유</option>
        </select>
      </label>
      <button id="cad_ortho" type="button" class="cad-btn active" title="수평·수직 직교 고정 (기초판 모드)">직교 ON</button>
    </div>
    <div class="cad-group">
      <button id="cad_undo" type="button" class="cad-btn">↩ 되돌리기</button>
      <button id="cad_clear" type="button" class="cad-btn">✏️ 새로 그리기</button>
      <button id="cad_rect" type="button" class="cad-btn">⬜ 직사각형</button>
      <button id="cad_apply" type="button" class="cad-btn primary">✅ 기초판·말뚝 반영</button>
    </div>
  </div>
  <div class="cad-cmdbar" id="cad_cmdbar">
    <div class="cad-group">
      <span class="cad-lbl">📏 수치입력</span>
      <input id="cad_cmd_in" type="text" class="cad-inp" placeholder="거리(예: 7.5) · @dx,dy · x,y · c(닫기)" />
      <button id="cad_cmd_go" type="button" class="cad-btn">↵ 입력</button>
    </div>
    <div class="cad-group" id="cad_move_grp">
      <span class="cad-lbl">✥ 기초판 이동</span>
      <input id="cad_dx" type="number" step="0.1" value="0" class="cad-num" title="X 이동량 (m)" />
      <input id="cad_dy" type="number" step="0.1" value="0" class="cad-num" title="Y 이동량 (m)" />
      <button id="cad_shift_btn" type="button" class="cad-btn">이동(m)</button>
      <button id="cad_center_btn" type="button" class="cad-btn" title="기초판 외접 중심을 마스트(0,0)에 맞춤">🎯 중심정렬</button>
    </div>
  </div>
  <div class="cad-canvas-wrap">
    <canvas id="cad_cv" tabindex="0"></canvas>
  </div>
  <div class="cad-foot">
    <span id="cad_status">기초판 모드: 클릭하여 꼭짓점을 찍고 시작점(초록 원)을 클릭하면 닫힙니다. 닫힌 후 꼭짓점 드래그 이동 가능.</span>
    <span id="cad_metrics" class="cad-metrics"></span>
  </div>
</div>
"""

_CAD_CSS = """
.cad-shell {
  font-family: "Pretendard Variable", Pretendard, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif;
  background: #ffffff;
  border: 1px solid #d1d5db;
  border-radius: 10px;
  overflow: hidden;
  user-select: none;
}
.cad-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #f8fafc;
  border-bottom: 1px solid #e5e7eb;
}
.cad-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.cad-seg {
  display: inline-flex;
  background: #e5e7eb;
  border-radius: 7px;
  padding: 2px;
  gap: 2px;
}
.cad-seg-btn {
  font-size: 11.5px;
  font-weight: 800;
  color: #4b5563;
  background: transparent;
  border: none;
  border-radius: 5px;
  padding: 4px 10px;
  cursor: pointer;
  transition: all 0.12s ease;
}
.cad-seg-btn.active {
  background: #0a4f4d;
  color: #ffffff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
}
.cad-seg-btn.active.pile-mode {
  background: #0d6efd;
  color: #ffffff;
}
.cad-lbl {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  font-weight: 700;
  color: #374151;
}
.cad-sel {
  font-size: 11.5px;
  font-weight: 700;
  color: #111827;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 3px 6px;
  cursor: pointer;
}
.cad-btn {
  font-size: 11.5px;
  font-weight: 700;
  color: #1f2937;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 4px 9px;
  cursor: pointer;
  transition: all 0.12s ease;
}
.cad-btn:hover {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.cad-btn.active {
  background: #e6f0ef;
  color: #0a4f4d;
  border-color: #0a4f4d;
}
.cad-btn.primary {
  background: #0a4f4d;
  color: #ffffff;
  border-color: #0a4f4d;
}
.cad-btn.primary:hover {
  background: #073b39;
}
.cad-cmdbar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  background: #f1f5f9;
  border-bottom: 1px solid #e2e8f0;
}
.cad-inp {
  width: 215px;
  font-size: 11.5px;
  font-weight: 700;
  color: #0f172a;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 3.5px 8px;
  outline: none;
}
.cad-inp:focus {
  border-color: #0a4f4d;
  box-shadow: 0 0 0 2px rgba(10, 79, 77, 0.16);
}
.cad-num {
  width: 60px;
  font-size: 11.5px;
  font-weight: 700;
  color: #0f172a;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 3.5px 6px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
#cad_cv:focus {
  outline: none;
}
.cad-canvas-wrap {
  width: 100%;
  height: 455px;
  background: #fbfcfd;
  position: relative;
}
#cad_cv {
  width: 100%;
  height: 100%;
  display: block;
  cursor: crosshair;
}
.cad-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  background: #f8fafc;
  border-top: 1px solid #e5e7eb;
  font-size: 11.2px;
  color: #4b5563;
  font-variant-numeric: tabular-nums;
}
.cad-metrics {
  font-weight: 800;
  color: #0a4f4d;
}
"""

_CAD_JS = r"""
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  const cv = parentElement.querySelector("#cad_cv");
  const wrap = parentElement.querySelector(".cad-canvas-wrap");
  const btnModePoly = parentElement.querySelector("#cad_mode_poly");
  const btnModePile = parentElement.querySelector("#cad_mode_pile");
  const selSnap = parentElement.querySelector("#cad_snap");
  const btnOrtho = parentElement.querySelector("#cad_ortho");
  const btnUndo = parentElement.querySelector("#cad_undo");
  const btnClear = parentElement.querySelector("#cad_clear");
  const btnRect = parentElement.querySelector("#cad_rect");
  const btnApply = parentElement.querySelector("#cad_apply");
  const inpCmd = parentElement.querySelector("#cad_cmd_in");
  const btnCmdGo = parentElement.querySelector("#cad_cmd_go");
  const inpDx = parentElement.querySelector("#cad_dx");
  const inpDy = parentElement.querySelector("#cad_dy");
  const btnShift = parentElement.querySelector("#cad_shift_btn");
  const btnCenter = parentElement.querySelector("#cad_center_btn");
  const elStatus = parentElement.querySelector("#cad_status");
  const elMetrics = parentElement.querySelector("#cad_metrics");
  if (!cv || !wrap) return;

  const ctx = cv.getContext("2d");
  const cfg = data || {};
  const initSig = cfg.initSig || "";

  if (!parentElement._cadState) {
    parentElement._cadState = {
      mode: "poly",
      pts: [],
      piles: [],
      closed: false,
      ortho: true,
      snap: 0.1,
      hover: null,
      lastDir: [1, 0],
      typedBuf: "",
      dragType: null,
      dragIdx: -1,
      moveOriginWld: null,
      moveOrigPts: null,
      moveDelta: [0, 0],
      didDrag: false,
      initSig: "",
    };
  }
  const st = parentElement._cadState;
  st.cfg = cfg;

  if (st.initSig !== initSig) {
    st.initSig = initSig;
    const rawPts = Array.isArray(cfg.initPoly) ? cfg.initPoly : [];
    st.pts = rawPts.map(p => [Number(p[0]) || 0, Number(p[1]) || 0]);
    st.closed = st.pts.length >= 3;
    const rawPiles = Array.isArray(cfg.piles) ? cfg.piles : [];
    st.piles = rawPiles.map(pl => ({
      x: Number(pl.x) || 0,
      y: Number(pl.y) || 0,
      isCenter: Boolean(pl.isCenter),
    }));
    st.dragType = null;
    st.dragIdx = -1;
  }

  function syncToolbarUI() {
    const allowPiles = st.cfg.allowPiles !== false;
    if (!allowPiles && st.mode !== "poly") st.mode = "poly";
    selSnap.value = String(st.snap);
    btnOrtho.classList.toggle("active", st.ortho);
    btnOrtho.textContent = st.ortho ? "직교 ON" : "직교 OFF";
    btnOrtho.style.display = st.mode === "poly" ? "inline-block" : "none";
    btnModePoly.classList.toggle("active", st.mode === "poly");
    btnModePile.style.display = allowPiles ? "inline-block" : "none";
    btnModePile.classList.toggle("active", st.mode === "pile");
    btnModePile.classList.toggle("pile-mode", st.mode === "pile");
    btnClear.textContent = st.mode === "poly" ? "✏️ 기초판 새로 그리기" : "🗑️ 말뚝 초기화";
    btnApply.textContent = allowPiles ? "✅ 기초판·말뚝 반영" : "✅ 기초판 형상 반영";
  }
  syncToolbarUI();

  function computeWorldHalfExtent() {
    let maxCoord = Math.max((st.cfg.bx || 7.5) * 0.5, (st.cfg.by || 7.5) * 0.5, 4.5);
    const edgeR = Number(st.cfg.edgeR || 0.625);
    st.piles.forEach(pl => {
      maxCoord = Math.max(maxCoord, Math.abs(pl.x) + edgeR, Math.abs(pl.y) + edgeR);
    });
    st.pts.forEach(pt => {
      maxCoord = Math.max(maxCoord, Math.abs(pt[0]), Math.abs(pt[1]));
    });
    return Math.ceil((maxCoord + 1.4) * 2) / 2;
  }

  function getTransform() {
    const rect = wrap.getBoundingClientRect();
    const W = Math.max(rect.width, 360);
    const H = Math.max(rect.height, 360);
    const halfExt = computeWorldHalfExtent();
    const pad = 34;
    const scale = Math.min((W - 2 * pad) / (2 * halfExt), (H - 2 * pad) / (2 * halfExt));
    const cx = W * 0.5;
    const cy = H * 0.5;
    return {
      W, H, halfExt, scale, cx, cy,
      toScr: (wx, wy) => [cx + wx * scale, cy - wy * scale],
      toWld: (sx, sy) => [(sx - cx) / scale, (cy - sy) / scale],
    };
  }

  function snapVal(v, step) {
    if (!step || step <= 0) return Math.round(v * 1000) / 1000;
    return Math.round(v / step) * step;
  }

  function resolvePoint(rawWx, rawWy, useOrthoRefPt) {
    let wx = snapVal(rawWx, st.snap);
    let wy = snapVal(rawWy, st.snap);
    if (st.ortho && useOrthoRefPt) {
      const dx = Math.abs(wx - useOrthoRefPt[0]);
      const dy = Math.abs(wy - useOrthoRefPt[1]);
      if (dx >= dy) wy = useOrthoRefPt[1];
      else wx = useOrthoRefPt[0];
    }
    return [Math.round(wx * 1000) / 1000, Math.round(wy * 1000) / 1000];
  }

  function polyAreaAndCentroid(pts) {
    const n = pts.length;
    if (n < 3) return { area: 0, cx: 0, cy: 0 };
    let s2 = 0, cx6 = 0, cy6 = 0;
    for (let i = 0; i < n; i++) {
      const [x0, y0] = pts[i];
      const [x1, y1] = pts[(i + 1) % n];
      const cr = x0 * y1 - x1 * y0;
      s2 += cr;
      cx6 += (x0 + x1) * cr;
      cy6 += (y0 + y1) * cr;
    }
    const area = 0.5 * Math.abs(s2);
    if (Math.abs(s2) < 1e-9) return { area: 0, cx: 0, cy: 0 };
    return { area, cx: cx6 / (3 * s2), cy: cy6 / (3 * s2) };
  }

  function distToPolyEdges(px, py, pts) {
    const n = pts.length;
    if (n < 2) return Infinity;
    let minD = Infinity;
    for (let i = 0; i < n; i++) {
      const [x0, y0] = pts[i];
      const [x1, y1] = pts[(i + 1) % n];
      const dx = x1 - x0, dy = y1 - y0;
      const len2 = dx * dx + dy * dy;
      let d;
      if (len2 <= 1e-12) d = Math.hypot(px - x0, py - y0);
      else {
        const t = Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / len2));
        d = Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
      }
      if (d < minD) minD = d;
    }
    return minD;
  }

  function pointInPoly(px, py, pts) {
    const n = pts.length;
    if (n < 3) return true;
    if (distToPolyEdges(px, py, pts) <= 1e-5) return true;
    let inside = false;
    for (let i = 0, j = n - 1; i < n; j = i++) {
      const [xi, yi] = pts[i], [xj, yj] = pts[j];
      if (((yi > py) !== (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi) + xi)) {
        inside = !inside;
      }
    }
    return inside;
  }

  function minPileDist(px, py, skipIdx) {
    let minD = Infinity;
    for (let i = 0; i < st.piles.length; i++) {
      if (i === skipIdx) continue;
      const d = Math.hypot(px - st.piles[i].x, py - st.piles[i].y);
      if (d < minD) minD = d;
    }
    return minD;
  }

  function emitAll(msg) {
    if (st.pts.length < 3) {
      elStatus.textContent = "⚠️ 기초판 꼭짓점은 최소 3개 이상 필요합니다.";
      return;
    }
    const { area } = polyAreaAndCentroid(st.pts);
    if (area <= 0.5) {
      elStatus.textContent = "⚠️ 다각형 면적이 너무 작거나 선분이 교차했습니다.";
      return;
    }
    const allowPiles = st.cfg.allowPiles !== false;
    if (allowPiles && st.piles.length < 3) {
      elStatus.textContent = "⚠️ 말뚝은 최소 3본 이상 배치해야 합니다.";
      return;
    }
    st.closed = true;
    const payload = JSON.stringify({
      pts: st.pts.map(p => [Math.round(p[0] * 1000) / 1000, Math.round(p[1] * 1000) / 1000]),
      piles: st.piles.map(pl => ({
        x: Math.round(pl.x * 1000) / 1000,
        y: Math.round(pl.y * 1000) / 1000,
        isCenter: Boolean(pl.isCenter),
      })),
      nonce: Date.now(),
    });
    setTriggerValue("applied_cad", payload);
    elStatus.textContent = msg || "✅ 기초판 꼭짓점과 말뚝 좌표가 아래 표에 동시 반영되었습니다.";
    draw();
  }

  function draw() {
    const dpr = window.devicePixelRatio || 1;
    const tr = getTransform();
    const { W, H, halfExt, scale, cx, cy, toScr } = tr;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    // 1. CAD Grid (0.5m minor, 1.0m major)
    const gLim = Math.ceil(halfExt) + 1;
    for (let g = -gLim; g <= gLim; g += 0.5) {
      const isMaj = Math.abs(g - Math.round(g)) < 1e-6;
      const [sx] = toScr(g, 0);
      const [, sy] = toScr(0, g);
      ctx.strokeStyle = isMaj ? "#e5e7eb" : "#f3f4f6";
      ctx.lineWidth = isMaj ? 0.9 : 0.6;
      ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, H); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(W, sy); ctx.stroke();
      if (isMaj && g !== 0 && Math.abs(g) <= halfExt) {
        ctx.fillStyle = "#9ca3af";
        ctx.font = "600 9.5px Pretendard, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(String(g), sx, cy + 12);
        ctx.textAlign = "right";
        ctx.fillText(String(g), cx - 5, sy + 3);
      }
    }

    // Centerlines (0, 0)
    ctx.save();
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 1.0;
    ctx.setLineDash([8, 4, 2, 4]);
    ctx.beginPath(); ctx.moveTo(0, cy); ctx.lineTo(W, cy); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(cx, 0); ctx.lineTo(cx, H); ctx.stroke();
    ctx.restore();

    // 2. Mast footprint (supports offset + rotation angle)
    const wmx = st.cfg.wmx || 2.0;
    const wmy = st.cfg.wmy || 2.0;
    const mox = st.cfg.mox || 0.0;
    const moy = st.cfg.moy || 0.0;
    const mang = st.cfg.mang || 0.0;
    const mRad = mang * Math.PI / 180.0;
    const mCos = Math.cos(mRad), mSin = Math.sin(mRad);
    const mCornersScr = [
      [-wmx * 0.5, -wmy * 0.5],
      [wmx * 0.5, -wmy * 0.5],
      [wmx * 0.5, wmy * 0.5],
      [-wmx * 0.5, wmy * 0.5],
    ].map(([lx, ly]) => toScr(mox + lx * mCos - ly * mSin, moy + lx * mSin + ly * mCos));
    const [mcx, mcy] = toScr(mox, moy);
    ctx.save();
    ctx.fillStyle = "rgba(148, 163, 184, 0.28)";
    ctx.strokeStyle = "#475569";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(mCornersScr[0][0], mCornersScr[0][1]);
    for (let i = 1; i < 4; i++) ctx.lineTo(mCornersScr[i][0], mCornersScr[i][1]);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#334155";
    ctx.font = "700 9.5px Pretendard, sans-serif";
    ctx.textAlign = "center";
    const mLbl = Math.abs(mang) > 1e-3 ? `MAST ${wmx.toFixed(1)}×${wmy.toFixed(1)}m (${mang.toFixed(0)}°)` : `MAST ${wmx.toFixed(1)}×${wmy.toFixed(1)}m`;
    ctx.fillText(mLbl, mcx, mcy + 3);
    ctx.restore();

    // 3. Drawn polygon / polyline
    const n = st.pts.length;
    if (n > 0) {
      const scrPts = st.pts.map(p => toScr(p[0], p[1]));
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(scrPts[0][0], scrPts[0][1]);
      for (let i = 1; i < n; i++) ctx.lineTo(scrPts[i][0], scrPts[i][1]);
      if (st.closed && n >= 3) {
        ctx.closePath();
        ctx.fillStyle = "rgba(10, 79, 77, 0.10)";
        ctx.fill();
      }
      ctx.strokeStyle = "#0a4f4d";
      ctx.lineWidth = st.mode === "poly" ? 2.4 : 1.9;
      ctx.lineJoin = "round";
      ctx.stroke();
      ctx.restore();

      // Segment dimension labels
      const segCount = st.closed ? n : n - 1;
      for (let i = 0; i < segCount; i++) {
        const a = st.pts[i], b = st.pts[(i + 1) % n];
        const segLen = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (segLen < 0.05) continue;
        const [ax, ay] = scrPts[i], [bx, by] = scrPts[(i + 1) % n];
        const mx = 0.5 * (ax + bx), my = 0.5 * (ay + by);
        const lbl = `${segLen.toFixed(2)}m`;
        ctx.save();
        ctx.font = "800 9.5px Pretendard, sans-serif";
        const tw = ctx.measureText(lbl).width + 8;
        ctx.fillStyle = "rgba(255, 255, 255, 0.88)";
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 0.8;
        ctx.fillRect(mx - tw * 0.5, my - 8, tw, 15);
        ctx.strokeRect(mx - tw * 0.5, my - 8, tw, 15);
        ctx.fillStyle = "#0f172a";
        ctx.textAlign = "center";
        ctx.fillText(lbl, mx, my + 3);
        ctx.restore();
      }

      // Preview rubberband segment while drawing polygon
      if (st.mode === "poly" && !st.closed && st.hover) {
        const last = st.pts[n - 1];
        const [lx, ly] = scrPts[n - 1];
        const [hx, hy] = toScr(st.hover[0], st.hover[1]);
        const previewLen = Math.hypot(st.hover[0] - last[0], st.hover[1] - last[1]);
        ctx.save();
        ctx.strokeStyle = "#0d6efd";
        ctx.lineWidth = 1.6;
        ctx.setLineDash([5, 4]);
        ctx.beginPath(); ctx.moveTo(lx, ly); ctx.lineTo(hx, hy); ctx.stroke();
        ctx.setLineDash([]);
        if (previewLen >= 0.05) {
          const pmx = 0.5 * (lx + hx), pmy = 0.5 * (ly + hy);
          const plbl = `L=${previewLen.toFixed(2)}m`;
          ctx.font = "800 10px Pretendard, sans-serif";
          const tw = ctx.measureText(plbl).width + 10;
          ctx.fillStyle = "#0d6efd";
          ctx.fillRect(pmx - tw * 0.5, pmy - 9, tw, 16);
          ctx.fillStyle = "#ffffff";
          ctx.textAlign = "center";
          ctx.fillText(plbl, pmx, pmy + 3);
        }
        ctx.restore();
      }

      // Vertex handles
      scrPts.forEach((sp, idx) => {
        const isStartSnap = st.mode === "poly" && !st.closed && idx === 0 && n >= 3 && st.hover &&
          Math.hypot(st.hover[0] - st.pts[0][0], st.hover[1] - st.pts[0][1]) < Math.max(st.snap * 1.1, 0.25);
        const isDrag = st.dragType === "poly" && idx === st.dragIdx;
        ctx.save();
        ctx.beginPath();
        ctx.arc(sp[0], sp[1], isStartSnap ? 7.5 : (isDrag ? 6.5 : (st.mode === "poly" ? 5.0 : 3.5)), 0, Math.PI * 2);
        ctx.fillStyle = isStartSnap ? "#16a34a" : (idx === 0 && !st.closed ? "#10b981" : "#ffffff");
        ctx.strokeStyle = isStartSnap ? "#14532d" : "#0a4f4d";
        ctx.lineWidth = st.mode === "poly" ? 2.0 : 1.3;
        ctx.fill();
        ctx.stroke();
        if (st.mode === "poly") {
          ctx.fillStyle = "#334155";
          ctx.font = "700 8.8px Pretendard, sans-serif";
          ctx.textAlign = "left";
          ctx.fillText(`V${idx + 1}(${st.pts[idx][0].toFixed(2)},${st.pts[idx][1].toFixed(2)})`, sp[0] + 7, sp[1] - 6);
        }
        ctx.restore();
      });
    }

    // 4. Interactive piles (always visible; editable in pile mode!)
    const pileD = Number(st.cfg.pileD || 0.5);
    const edgeR = Number(st.cfg.edgeR || 0.625);
    const minSpReq = Number(st.cfg.minSpReq || 1.25);
    let warnCount = 0;

    st.piles.forEach((pl, idx) => {
      const [px, py] = toScr(pl.x, pl.y);
      const rPile = Math.max(pileD * 0.5 * scale, 6.0);
      const rEdge = Math.max(edgeR * scale, rPile + 3);
      const isOut = st.closed && st.pts.length >= 3 && (!pointInPoly(pl.x, pl.y, st.pts) || distToPolyEdges(pl.x, pl.y, st.pts) < 0.5 * pileD - 1e-4);
      const isTooClose = minPileDist(pl.x, pl.y, idx) < minSpReq - 1e-4;
      const isWarn = isOut || isTooClose;
      if (isWarn) warnCount++;
      const isDrag = st.dragType === "pile" && st.dragIdx === idx;

      ctx.save();
      // 1.25D edge guide ring
      ctx.beginPath();
      ctx.arc(px, py, rEdge, 0, Math.PI * 2);
      ctx.strokeStyle = isWarn ? "rgba(220, 38, 38, 0.45)" : "rgba(13, 110, 253, 0.28)";
      ctx.lineWidth = isDrag ? 1.5 : 1.0;
      ctx.setLineDash([3, 3]);
      ctx.stroke();
      ctx.setLineDash([]);

      // Pile circle
      ctx.beginPath();
      ctx.arc(px, py, isDrag ? rPile + 1.5 : rPile, 0, Math.PI * 2);
      if (isWarn) {
        ctx.fillStyle = "rgba(239, 68, 68, 0.25)";
        ctx.strokeStyle = "#dc2626";
      } else if (pl.isCenter) {
        ctx.fillStyle = "rgba(15, 118, 110, 0.25)";
        ctx.strokeStyle = "#0f766e";
      } else {
        ctx.fillStyle = "rgba(13, 110, 253, 0.22)";
        ctx.strokeStyle = "#0d6efd";
      }
      ctx.lineWidth = st.mode === "pile" ? 2.1 : 1.5;
      ctx.fill();
      ctx.stroke();

      // Inner hollow core dot
      ctx.beginPath();
      ctx.arc(px, py, Math.max(rPile * 0.42, 2.2), 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();

      // Label
      const tag = isWarn ? `P${idx + 1}!` : `P${idx + 1}`;
      ctx.fillStyle = isWarn ? "#b91c1c" : (pl.isCenter ? "#0f766e" : "#1e3a8a");
      ctx.font = "800 9.2px Pretendard, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(tag, px, py + rPile + 11);
      if (st.mode === "pile") {
        ctx.fillStyle = "#64748b";
        ctx.font = "600 8.2px Pretendard, sans-serif";
        ctx.fillText(`(${pl.x.toFixed(2)},${pl.y.toFixed(2)})`, px, py + rPile + 20);
      }
      ctx.restore();
    });

    // 5. Cursor preview, direct distance preview & live readout
    if (st.mode === "poly" && !st.closed && st.pts.length > 0 && st.typedBuf) {
      const distPreview = parseFloat(st.typedBuf);
      if (isFinite(distPreview) && distPreview > 0 && !st.typedBuf.includes(",") && !st.typedBuf.startsWith("@")) {
        const lastPt = st.pts[st.pts.length - 1];
        const [ux, uy] = getCurrentDirection(lastPt);
        const tx = Math.round((lastPt[0] + ux * distPreview) * 1000) / 1000;
        const ty = Math.round((lastPt[1] + uy * distPreview) * 1000) / 1000;
        const [lsx, lsy] = toScr(lastPt[0], lastPt[1]);
        const [tsx, tsy] = toScr(tx, ty);
        ctx.save();
        ctx.strokeStyle = "#0d6efd";
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(lsx, lsy);
        ctx.lineTo(tsx, tsy);
        ctx.stroke();
        ctx.fillStyle = "#0d6efd";
        ctx.beginPath();
        ctx.arc(tsx, tsy, 5.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.restore();
      }
    }

    if (st.hover) {
      const [hx, hy] = toScr(st.hover[0], st.hover[1]);
      ctx.save();
      if (st.mode === "pile" && st.dragType !== "pile") {
        const rGhost = Math.max(pileD * 0.5 * scale, 6.0);
        ctx.beginPath();
        ctx.arc(hx, hy, rGhost, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(13, 110, 253, 0.20)";
        ctx.strokeStyle = "#0d6efd";
        ctx.lineWidth = 1.6;
        ctx.setLineDash([3, 2]);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        ctx.beginPath();
        ctx.arc(hx, hy, 4.0, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(13, 110, 253, 0.35)";
        ctx.strokeStyle = "#0d6efd";
        ctx.lineWidth = 1.4;
        ctx.fill();
        ctx.stroke();
      }

      let cTxt = `(${st.hover[0].toFixed(2)}, ${st.hover[1].toFixed(2)}) m`;
      if (st.dragType === "poly_move" && st.moveDelta) {
        cTxt = `전체 이동 ΔX=${st.moveDelta[0] >= 0 ? "+" : ""}${st.moveDelta[0].toFixed(2)}, ΔY=${st.moveDelta[1] >= 0 ? "+" : ""}${st.moveDelta[1].toFixed(2)} m`;
      } else if (st.mode === "poly" && !st.closed && st.typedBuf) {
        cTxt = `입력: ${st.typedBuf}_  [Enter]`;
      } else if (st.mode === "pile") {
        const sNear = minPileDist(st.hover[0], st.hover[1], st.dragType === "pile" ? st.dragIdx : -1);
        const eNear = st.pts.length >= 3 ? distToPolyEdges(st.hover[0], st.hover[1], st.pts) : Infinity;
        const sPart = isFinite(sNear) ? ` · S=${sNear.toFixed(2)}m` : "";
        const ePart = isFinite(eNear) ? ` · 연단=${eNear.toFixed(2)}m` : "";
        cTxt += sPart + ePart;
      }
      ctx.font = "700 10px Pretendard, sans-serif";
      const tw = ctx.measureText(cTxt).width + 10;
      const bx = Math.min(W - tw - 6, Math.max(6, hx + 10));
      const by = Math.max(20, hy - 14);
      ctx.fillStyle = (st.mode === "poly" && !st.closed && st.typedBuf) ? "#0d6efd" : "#0f172a";
      ctx.fillRect(bx, by - 12, tw, 17);
      ctx.fillStyle = "#ffffff";
      ctx.textAlign = "left";
      ctx.fillText(cTxt, bx + 5, by);
      ctx.restore();
    }

    // 6. Footer live metrics
    const hc = Number(st.cfg.hcap || 1.5);
    const polyTxt = st.pts.length >= 3
      ? (() => {
          const { area } = polyAreaAndCentroid(st.pts);
          return `기초판 ${st.pts.length}각 · ${area.toFixed(1)} m² (${(area * hc).toFixed(1)} m³)`;
        })()
      : `기초판 ${st.pts.length}점`;
    const warnTxt = warnCount > 0 ? ` · ⚠️ 이탈/간격경고 ${warnCount}본` : "";
    const allowPiles = st.cfg.allowPiles !== false;
    elMetrics.textContent = allowPiles
      ? `${polyTxt}  |  말뚝 ${st.piles.length}본${warnTxt}`
      : `${polyTxt}`;
  }

  function getMouseCanvasPos(ev) {
    const r = cv.getBoundingClientRect();
    return [ev.clientX - r.left, ev.clientY - r.top];
  }

  function findNearVertex(sx, sy, tolPx) {
    const { toScr } = getTransform();
    for (let i = 0; i < st.pts.length; i++) {
      const [vx, vy] = toScr(st.pts[i][0], st.pts[i][1]);
      if (Math.hypot(sx - vx, sy - vy) <= tolPx) return i;
    }
    return -1;
  }

  function findNearPile(sx, sy, tolPx) {
    const { toScr } = getTransform();
    for (let i = 0; i < st.piles.length; i++) {
      const [vx, vy] = toScr(st.piles[i].x, st.piles[i].y);
      if (Math.hypot(sx - vx, sy - vy) <= tolPx) return i;
    }
    return -1;
  }

  cv.oncontextmenu = (ev) => {
    ev.preventDefault();
    if (st.mode !== "pile") return;
    const [sx, sy] = getMouseCanvasPos(ev);
    const idx = findNearPile(sx, sy, 14);
    if (idx >= 0) {
      st.piles.splice(idx, 1);
      elStatus.textContent = `P${idx + 1} 말뚝을 삭제했습니다 (현재 ${st.piles.length}본). [✅ 기초판·말뚝 반영]을 누르면 표에 반영됩니다.`;
      draw();
    }
  };

  function round3(v) {
    return Math.round(v * 1000) / 1000;
  }

  function getCurrentDirection(lastPt) {
    if (st.hover && lastPt) {
      const dx = st.hover[0] - lastPt[0];
      const dy = st.hover[1] - lastPt[1];
      const len = Math.hypot(dx, dy);
      if (len > 1e-4) {
        st.lastDir = [dx / len, dy / len];
        return st.lastDir;
      }
    }
    return st.lastDir || [1, 0];
  }

  function applyCommandInput(rawStr) {
    const s = String(rawStr || "").trim();
    if (!s) return;
    if (st.mode !== "poly") {
      st.mode = "poly";
      syncToolbarUI();
    }
    if (s.toLowerCase() === "c") {
      if (st.pts.length >= 3) {
        st.typedBuf = "";
        if (inpCmd) inpCmd.value = "";
        emitAll("✅ 닫기(C) 명령으로 기초판이 좌표표에 반영되었습니다.");
      } else {
        elStatus.textContent = "⚠️ 닫기(C)는 꼭짓점이 3개 이상일 때 가능합니다.";
      }
      return;
    }
    if (st.closed) {
      elStatus.textContent = "ℹ️ 기초판이 이미 닫혀 있습니다. 새로 그리려면 [✏️ 기초판 새로 그리기] 후 입력하세요.";
      return;
    }

    let nextPt = null;
    if (s.startsWith("@") && s.includes(",")) {
      const parts = s.slice(1).split(",");
      const dx = parseFloat(parts[0]);
      const dy = parseFloat(parts[1]);
      if (isFinite(dx) && isFinite(dy)) {
        const base = st.pts.length > 0 ? st.pts[st.pts.length - 1] : [0, 0];
        nextPt = [round3(base[0] + dx), round3(base[1] + dy)];
      }
    } else if (s.includes(",")) {
      const parts = s.split(",");
      const ax = parseFloat(parts[0]);
      const ay = parseFloat(parts[1]);
      if (isFinite(ax) && isFinite(ay)) {
        nextPt = [round3(ax), round3(ay)];
      }
    } else {
      const dist = parseFloat(s);
      if (isFinite(dist) && Math.abs(dist) > 1e-5) {
        if (st.pts.length === 0) {
          elStatus.textContent = "⚠️ 거리 입력 전 먼저 시작점(V1)을 클릭하거나 절대좌표(예: -3.75,-3.8)를 입력하세요.";
          return;
        }
        const lastPt = st.pts[st.pts.length - 1];
        const [ux, uy] = getCurrentDirection(lastPt);
        nextPt = [round3(lastPt[0] + ux * dist), round3(lastPt[1] + uy * dist)];
      }
    }

    if (!nextPt) {
      elStatus.textContent = "⚠️ 입력 형식 오류 — 거리(예: 7.5), 상대좌표(@-0.8,0), 절대좌표(-3.75,-3.8), 닫기(c) 중 입력";
      return;
    }

    // 시작점(V1)과 일치하면 자동 닫기
    if (st.pts.length >= 3 && Math.hypot(nextPt[0] - st.pts[0][0], nextPt[1] - st.pts[0][1]) <= 0.02) {
      st.typedBuf = "";
      if (inpCmd) inpCmd.value = "";
      emitAll("✅ 시작점(V1)에 도달하여 기초판이 자동 닫힘·반영되었습니다.");
      return;
    }

    st.pts.push(nextPt);
    st.typedBuf = "";
    if (inpCmd) inpCmd.value = "";
    elStatus.textContent = `V${st.pts.length} (${nextPt[0].toFixed(2)}, ${nextPt[1].toFixed(2)}) m 입력됨 — 다음 방향 가리키고 숫자+Enter (닫기: c)`;
    draw();
  }

  function shiftWholePolygon(dx, dy, msg) {
    if (st.pts.length < 3) {
      elStatus.textContent = "⚠️ 이동할 기초판 다각형이 없습니다.";
      return;
    }
    st.pts = st.pts.map(([x, y]) => [round3(x + dx), round3(y + dy)]);
    elStatus.textContent = msg || `✥ 기초판 전체를 (ΔX=${dx >= 0 ? "+" : ""}${dx.toFixed(2)}, ΔY=${dy >= 0 ? "+" : ""}${dy.toFixed(2)}) m 이동했습니다. [✅ 반영]으로 저장하세요.`;
    draw();
  }

  cv.onmousedown = (ev) => {
    if (ev.button !== 0) return;
    cv.focus();
    st.didDrag = false;
    const [sx, sy] = getMouseCanvasPos(ev);
    const { toWld } = getTransform();
    const [rwx, rwy] = toWld(sx, sy);
    if (st.mode === "poly" && st.closed) {
      const idx = findNearVertex(sx, sy, 12);
      if (idx >= 0) {
        st.dragType = "poly";
        st.dragIdx = idx;
        cv.style.cursor = "grabbing";
        draw();
      } else if (pointInPoly(rwx, rwy, st.pts)) {
        st.dragType = "poly_move";
        st.moveOriginWld = [rwx, rwy];
        st.moveOrigPts = st.pts.map(p => [p[0], p[1]]);
        st.moveDelta = [0, 0];
        cv.style.cursor = "move";
        draw();
      }
    } else if (st.mode === "pile") {
      const idx = findNearPile(sx, sy, 14);
      if (idx >= 0) {
        if (ev.shiftKey) {
          st.piles.splice(idx, 1);
          st.didDrag = true;
          elStatus.textContent = `P${idx + 1} 말뚝을 삭제했습니다 (현재 ${st.piles.length}본).`;
          draw();
          return;
        }
        st.dragType = "pile";
        st.dragIdx = idx;
        cv.style.cursor = "grabbing";
        draw();
      }
    }
  };

  cv.onmousemove = (ev) => {
    const [sx, sy] = getMouseCanvasPos(ev);
    const { toWld, toScr } = getTransform();
    const [rwx, rwy] = toWld(sx, sy);

    if (st.dragType === "poly_move" && st.moveOriginWld && st.moveOrigPts) {
      const rawDx = rwx - st.moveOriginWld[0];
      const rawDy = rwy - st.moveOriginWld[1];
      const sdx = snapVal(rawDx, st.snap);
      const sdy = snapVal(rawDy, st.snap);
      if (Math.abs(sdx) > 1e-6 || Math.abs(sdy) > 1e-6) st.didDrag = true;
      st.moveDelta = [sdx, sdy];
      st.pts = st.moveOrigPts.map(([x, y]) => [round3(x + sdx), round3(y + sdy)]);
      st.hover = [rwx, rwy];
      draw();
      return;
    }

    if (st.dragType === "poly" && st.dragIdx >= 0) {
      const [nx, ny] = resolvePoint(rwx, rwy, null);
      if (nx !== st.pts[st.dragIdx][0] || ny !== st.pts[st.dragIdx][1]) st.didDrag = true;
      st.pts[st.dragIdx] = [nx, ny];
      st.hover = [nx, ny];
      draw();
      return;
    }

    if (st.dragType === "pile" && st.dragIdx >= 0) {
      const [nx, ny] = resolvePoint(rwx, rwy, null);
      if (nx !== st.piles[st.dragIdx].x || ny !== st.piles[st.dragIdx].y) st.didDrag = true;
      st.piles[st.dragIdx].x = nx;
      st.piles[st.dragIdx].y = ny;
      st.piles[st.dragIdx].isCenter = Math.hypot(nx, ny) < 0.05;
      st.hover = [nx, ny];
      draw();
      return;
    }

    if (st.mode === "poly") {
      if (st.closed) {
        const near = findNearVertex(sx, sy, 12);
        if (near >= 0) cv.style.cursor = "grab";
        else if (pointInPoly(rwx, rwy, st.pts)) cv.style.cursor = "move";
        else cv.style.cursor = "default";
        st.hover = resolvePoint(rwx, rwy, null);
      } else {
        cv.style.cursor = "crosshair";
        const refPt = st.pts.length > 0 ? st.pts[st.pts.length - 1] : null;
        let pt = resolvePoint(rwx, rwy, refPt);
        if (st.pts.length >= 3) {
          const [s0x, s0y] = toScr(st.pts[0][0], st.pts[0][1]);
          if (Math.hypot(sx - s0x, sy - s0y) <= 14) pt = [st.pts[0][0], st.pts[0][1]];
        }
        st.hover = pt;
        if (refPt) getCurrentDirection(refPt);
      }
    } else {
      const nearP = findNearPile(sx, sy, 14);
      cv.style.cursor = nearP >= 0 ? "grab" : "crosshair";
      st.hover = resolvePoint(rwx, rwy, null);
    }
    draw();
  };

  cv.onmouseup = () => {
    if (st.dragType) {
      const kind = st.dragType;
      const dMove = st.moveDelta ? [...st.moveDelta] : [0, 0];
      st.dragType = null;
      st.dragIdx = -1;
      st.moveOriginWld = null;
      st.moveOrigPts = null;
      cv.style.cursor = kind === "poly_move" ? "move" : "grab";
      if (st.didDrag) {
        if (kind === "poly_move") {
          elStatus.textContent = `✥ 기초판 전체를 (ΔX=${dMove[0] >= 0 ? "+" : ""}${dMove[0].toFixed(2)}, ΔY=${dMove[1] >= 0 ? "+" : ""}${dMove[1].toFixed(2)}) m 이동했습니다. [✅ 반영]으로 저장하세요.`;
        } else {
          elStatus.textContent = kind === "pile"
            ? "말뚝 위치를 이동했습니다. [✅ 기초판·말뚝 반영]을 누르면 아래 표에 반영됩니다."
            : "꼭짓점을 이동했습니다. [✅ 반영]을 누르면 아래 표에 반영됩니다.";
        }
      }
      draw();
    }
  };

  // AutoCAD식 캔버스 위 직접 숫자 타이핑 + Enter (그리기 중 마우스 방향 거리 즉시 입력)
  cv.onkeydown = (ev) => {
    if (st.mode !== "poly" || st.closed) return;
    if (ev.key === "Enter") {
      ev.preventDefault();
      if (st.typedBuf) applyCommandInput(st.typedBuf);
      return;
    }
    if (ev.key === "Escape") {
      st.typedBuf = "";
      if (inpCmd) inpCmd.value = "";
      draw();
      return;
    }
    if (ev.key === "Backspace") {
      ev.preventDefault();
      st.typedBuf = st.typedBuf.slice(0, -1);
      if (inpCmd) inpCmd.value = st.typedBuf;
      draw();
      return;
    }
    if (/^[0-9.\-,@cC]$/.test(ev.key)) {
      ev.preventDefault();
      st.typedBuf += ev.key;
      if (inpCmd) inpCmd.value = st.typedBuf;
      draw();
    }
  };

  if (inpCmd) {
    inpCmd.oninput = () => {
      st.typedBuf = inpCmd.value;
      draw();
    };
    inpCmd.onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        applyCommandInput(inpCmd.value);
      }
    };
  }
  if (btnCmdGo) {
    btnCmdGo.onclick = () => applyCommandInput(inpCmd ? inpCmd.value : st.typedBuf);
  }
  if (btnShift) {
    btnShift.onclick = () => {
      const dx = parseFloat(inpDx ? inpDx.value : "0") || 0;
      const dy = parseFloat(inpDy ? inpDy.value : "0") || 0;
      if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) {
        elStatus.textContent = "ℹ️ 이동할 ΔX 또는 ΔY (m) 값을 입력한 뒤 [이동(m)]을 누르세요 (또는 기초판 내부를 직접 드래그).";
        return;
      }
      shiftWholePolygon(dx, dy);
    };
  }
  if (btnCenter) {
    btnCenter.onclick = () => {
      if (st.pts.length < 3) return;
      const xs = st.pts.map(p => p[0]);
      const ys = st.pts.map(p => p[1]);
      const cxB = 0.5 * (Math.min(...xs) + Math.max(...xs));
      const cyB = 0.5 * (Math.min(...ys) + Math.max(...ys));
      shiftWholePolygon(-cxB, -cyB, "🎯 기초판 외접 중심을 마스트 중심(0, 0)에 정렬했습니다. [✅ 반영]으로 저장하세요.");
    };
  }

  cv.onmouseleave = () => {
    st.hover = null;
    st.dragType = null;
    st.dragIdx = -1;
    draw();
  };

  cv.onclick = (ev) => {
    if (st.didDrag) {
      st.didDrag = false;
      return;
    }
    const [sx, sy] = getMouseCanvasPos(ev);
    const { toWld, toScr } = getTransform();

    if (st.mode === "pile") {
      if (findNearPile(sx, sy, 14) >= 0) return;
      const [rwx, rwy] = toWld(sx, sy);
      const [nx, ny] = resolvePoint(rwx, rwy, null);
      if (minPileDist(nx, ny, -1) < 0.05) return;
      st.piles.push({ x: nx, y: ny, isCenter: Math.hypot(nx, ny) < 0.05 });
      elStatus.textContent = `P${st.piles.length} (${nx.toFixed(2)}, ${ny.toFixed(2)}) 추가됨 — 드래그 이동 · 우클릭 삭제 · [✅ 기초판·말뚝 반영]으로 표에 이관`;
      draw();
      return;
    }

    if (st.closed) return;
    if (st.pts.length >= 3) {
      const [s0x, s0y] = toScr(st.pts[0][0], st.pts[0][1]);
      if (Math.hypot(sx - s0x, sy - s0y) <= 14) {
        emitAll("✅ 기초판이 닫혀 기초판·말뚝 좌표표에 자동 반영되었습니다.");
        return;
      }
    }
    const [rwx, rwy] = toWld(sx, sy);
    const refPt = st.pts.length > 0 ? st.pts[st.pts.length - 1] : null;
    const pt = resolvePoint(rwx, rwy, refPt);
    if (refPt && Math.hypot(pt[0] - refPt[0], pt[1] - refPt[1]) < 1e-4) return;
    st.pts.push(pt);
    st.typedBuf = "";
    if (inpCmd) inpCmd.value = "";
    cv.focus();
    elStatus.textContent = st.pts.length >= 3
      ? `꼭짓점 ${st.pts.length}개 입력됨 — 방향 가리키고 숫자+Enter (예: 7.5), 또는 V1(초록 원) 클릭·'c'+Enter로 닫기`
      : `꼭짓점 ${st.pts.length}개 입력됨 — 마우스로 방향을 가리킨 채 바로 거리(m) 입력 후 Enter 또는 다음 점 클릭`;
    draw();
  };

  btnModePoly.onclick = () => {
    st.mode = "poly";
    syncToolbarUI();
    elStatus.textContent = "📐 기초판 그리기 모드 — 꼭짓점 드래그 이동 또는 [✏️ 기초판 새로 그리기] 후 클릭";
    draw();
  };

  btnModePile.onclick = () => {
    st.mode = "pile";
    syncToolbarUI();
    elStatus.textContent = "🔩 말뚝 배치 모드 — 빈 곳 클릭: 말뚝 추가 · 드래그: 이동 · 우클릭(또는 Shift+클릭): 삭제";
    draw();
  };

  selSnap.onchange = () => {
    st.snap = parseFloat(selSnap.value) || 0;
    draw();
  };

  btnOrtho.onclick = () => {
    st.ortho = !st.ortho;
    syncToolbarUI();
    draw();
  };

  btnUndo.onclick = () => {
    if (st.mode === "pile") {
      if (st.piles.length > 0) {
        st.piles.pop();
        elStatus.textContent = `마지막 말뚝을 취소했습니다 (현재 ${st.piles.length}본).`;
      }
    } else {
      if (st.closed) {
        st.closed = false;
        elStatus.textContent = "닫힘 해제 — 이어서 꼭짓점을 찍거나 되돌리기를 누르세요.";
      } else if (st.pts.length > 0) {
        st.pts.pop();
        elStatus.textContent = `마지막 꼭짓점을 취소했습니다 (현재 ${st.pts.length}개).`;
      }
    }
    draw();
  };

  btnClear.onclick = () => {
    if (st.mode === "pile") {
      st.piles = [{ x: 0, y: 0, isCenter: true }];
      elStatus.textContent = "말뚝 초기화 완료 (중심 P1 유지) — 원하는 위치에 클릭하여 말뚝을 배치하세요.";
    } else {
      st.pts = [];
      st.closed = false;
      st.typedBuf = "";
      if (inpCmd) inpCmd.value = "";
      st.dragType = null;
      st.dragIdx = -1;
      cv.focus();
      elStatus.textContent = "새로 그리기 모드 — 시작점(V1) 클릭 후 마우스 방향으로 숫자+Enter로 정확한 거리 입력 가능!";
    }
    draw();
  };

  btnRect.onclick = () => {
    const hx = Math.round(((st.cfg.bx || 7.5) * 0.5) * 100) / 100;
    const hy = Math.round(((st.cfg.by || 7.5) * 0.5) * 100) / 100;
    st.pts = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]];
    st.closed = true;
    elStatus.textContent = "기초판을 기본 직사각형 4점으로 초기화했습니다. [✅ 기초판·말뚝 반영]으로 저장하세요.";
    draw();
  };

  btnApply.onclick = () => {
    emitAll("✅ CAD 스케치의 기초판 꼭짓점과 말뚝 좌표를 아래 표에 동시 반영했습니다.");
  };

  draw();
}
"""

_SKETCHPAD_COMPONENT: Any = None


def _get_sketchpad_component() -> Any:
    global _SKETCHPAD_COMPONENT
    if _SKETCHPAD_COMPONENT is None and hasattr(st, "components") and hasattr(st.components, "v2"):
        _SKETCHPAD_COMPONENT = st.components.v2.component(
            "tc_cad_polygon_sketchpad_v2",
            html=_CAD_HTML,
            css=_CAD_CSS,
            js=_CAD_JS,
        )
    return _SKETCHPAD_COMPONENT


def render_cad_polygon_sketchpad(
    *,
    init_polygon: list[tuple[float, float]],
    piles_payload: list[dict[str, Any]],
    mast_wx_m: float,
    mast_wy_m: float,
    bx_ref_m: float,
    by_ref_m: float,
    h_cap_m: float,
    pile_diameter_m: float = 0.5,
    edge_offset_m: float = 0.625,
    min_spacing_m: float = 1.25,
    allow_piles: bool = True,
    mast_offset_x_m: float = 0.0,
    mast_offset_y_m: float = 0.0,
    mast_angle_deg: float = 0.0,
    key: str = "tc_cad_poly_sketch",
) -> tuple[list[tuple[float, float]], list[dict[str, Any]]] | None:
    """비정형 기초판 (+ 선택 말뚝 배치) 통합 미니 CAD 스케치패드를 렌더링하고 (꼭짓점, 말뚝) 튜플 반환."""
    comp = _get_sketchpad_component()
    if comp is None:
        return None

    sig_obj = {
        "poly": [[round(x, 3), round(y, 3)] for x, y in init_polygon],
        "piles": (
            [[round(float(p["x"]), 3), round(float(p["y"]), 3), bool(p.get("isCenter", False))] for p in piles_payload]
            if allow_piles
            else []
        ),
        "allowPiles": bool(allow_piles),
        "mox": round(float(mast_offset_x_m), 3),
        "moy": round(float(mast_offset_y_m), 3),
        "mang": round(float(mast_angle_deg), 2),
    }
    init_sig = hashlib.md5(json.dumps(sig_obj).encode("utf-8")).hexdigest()[:12]

    payload = {
        "initSig": init_sig,
        "initPoly": sig_obj["poly"],
        "piles": (
            [
                {"x": round(float(p["x"]), 3), "y": round(float(p["y"]), 3), "isCenter": bool(p.get("isCenter", False))}
                for p in piles_payload
            ]
            if allow_piles
            else []
        ),
        "allowPiles": bool(allow_piles),
        "wmx": float(mast_wx_m),
        "wmy": float(mast_wy_m),
        "mox": float(mast_offset_x_m),
        "moy": float(mast_offset_y_m),
        "mang": float(mast_angle_deg),
        "bx": float(bx_ref_m),
        "by": float(by_ref_m),
        "hcap": float(h_cap_m),
        "pileD": float(pile_diameter_m),
        "edgeR": float(edge_offset_m),
        "minSpReq": float(min_spacing_m),
    }

    res = comp(
        data=payload,
        key=key,
        on_applied_cad_change=lambda: None,
    )
    raw_val = getattr(res, "applied_cad", None)
    if not raw_val:
        return None
    try:
        parsed = json.loads(raw_val)
        nonce = parsed.get("nonce")
        nonce_key = f"{key}_last_nonce"
        if nonce is not None and st.session_state.get(nonce_key) == nonce:
            return None
        pts = parsed.get("pts", [])
        piles_out = parsed.get("piles", [])
        if len(pts) >= 3 and (not allow_piles or len(piles_out) >= 3):
            st.session_state[nonce_key] = nonce
            poly_res = [(round(float(p[0]), 3), round(float(p[1]), 3)) for p in pts]
            piles_res = [
                {
                    "x": round(float(pl["x"]), 3),
                    "y": round(float(pl["y"]), 3),
                    "isCenter": bool(pl.get("isCenter", False)),
                }
                for pl in piles_out
            ]
            return poly_res, piles_res
    except Exception:
        return None
    return None
