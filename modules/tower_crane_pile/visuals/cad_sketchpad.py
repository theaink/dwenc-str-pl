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
  <div class="cad-canvas-wrap">
    <canvas id="cad_cv"></canvas>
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
      dragType: null,
      dragIdx: -1,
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

    // 2. Mast footprint
    const wmx = st.cfg.wmx || 2.0;
    const wmy = st.cfg.wmy || 2.0;
    const [mx0, my0] = toScr(-wmx * 0.5, wmy * 0.5);
    ctx.save();
    ctx.fillStyle = "rgba(148, 163, 184, 0.28)";
    ctx.strokeStyle = "#475569";
    ctx.lineWidth = 1.5;
    ctx.fillRect(mx0, my0, wmx * scale, wmy * scale);
    ctx.strokeRect(mx0, my0, wmx * scale, wmy * scale);
    ctx.fillStyle = "#334155";
    ctx.font = "700 9.5px Pretendard, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`MAST ${wmx.toFixed(1)}×${wmy.toFixed(1)}m`, cx, my0 + 12);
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

    // 5. Cursor preview & live readout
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
      if (st.mode === "pile") {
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
      ctx.fillStyle = "#0f172a";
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

  cv.onmousedown = (ev) => {
    if (ev.button !== 0) return;
    st.didDrag = false;
    const [sx, sy] = getMouseCanvasPos(ev);
    if (st.mode === "poly" && st.closed) {
      const idx = findNearVertex(sx, sy, 12);
      if (idx >= 0) {
        st.dragType = "poly";
        st.dragIdx = idx;
        cv.style.cursor = "grabbing";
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
        cv.style.cursor = near >= 0 ? "grab" : "default";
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
      st.dragType = null;
      st.dragIdx = -1;
      cv.style.cursor = "grab";
      if (st.didDrag) {
        elStatus.textContent = kind === "pile"
          ? "말뚝 위치를 이동했습니다. [✅ 기초판·말뚝 반영]을 누르면 아래 표에 반영됩니다."
          : "꼭짓점을 이동했습니다. [✅ 기초판·말뚝 반영]을 누르면 아래 표에 반영됩니다.";
      }
      draw();
    }
  };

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
    elStatus.textContent = st.pts.length >= 3
      ? `꼭짓점 ${st.pts.length}개 입력됨 — 시작점 V1(초록 원) 클릭으로 닫거나 [✅ 기초판·말뚝 반영]을 누르세요.`
      : `꼭짓점 ${st.pts.length}개 입력됨 — 다음 꼭짓점을 클릭하세요.`;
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
      st.dragType = null;
      st.dragIdx = -1;
      elStatus.textContent = "새로 그리기 모드 — 첫 번째 기초판 꼭짓점을 클릭하세요.";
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
