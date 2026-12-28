"""[모듈 3] 전문가 모드 비정형 기초판 미니 CAD 스케치패드 (Streamlit v2 양방향 컴포넌트, 100% 오프라인).

- 외부 CDN·서드파티 패키지 없이 HTML5 Canvas + 순수 JS로 구현 (폐쇄망 완벽 호환)
- 격자 스냅(0.5 / 0.25 / 0.1 / 0.05m), 직교 모드(Ortho, F8), 실시간 좌표·변 길이(mm) 표시
- 마스트 및 STEP 2 말뚝(외곽 연단 1.25D 가이드 포함)을 배경 도면으로 표시
- PLINE 방식 클릭 그리기 + 기존 꼭짓점 드래그 이동 + 되돌리기/초기화 + 1클릭 Python 좌표표 즉시 반영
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
      <span class="cad-title">📐 비정형 기초판 CAD 스케치</span>
      <label class="cad-lbl">스냅
        <select id="cad_snap" class="cad-sel">
          <option value="0.5">0.50 m</option>
          <option value="0.25">0.25 m</option>
          <option value="0.1" selected>0.10 m</option>
          <option value="0.05">0.05 m</option>
          <option value="0">자유</option>
        </select>
      </label>
      <button id="cad_ortho" type="button" class="cad-btn active" title="수평·수직 직교 고정 (F8)">직교 ON</button>
    </div>
    <div class="cad-group">
      <button id="cad_undo" type="button" class="cad-btn">↩ 되돌리기</button>
      <button id="cad_clear" type="button" class="cad-btn">✏️ 새로 그리기</button>
      <button id="cad_rect" type="button" class="cad-btn">⬜ 직사각형</button>
      <button id="cad_apply" type="button" class="cad-btn primary">✅ 좌표표에 반영</button>
    </div>
  </div>
  <div class="cad-canvas-wrap">
    <canvas id="cad_cv"></canvas>
  </div>
  <div class="cad-foot">
    <span id="cad_status">클릭하여 꼭짓점을 찍고 시작점(초록 원)을 클릭하면 닫힙니다. 닫힌 후에는 꼭짓점을 드래그해 미세 조정할 수 있습니다.</span>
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
.cad-title {
  font-size: 12.5px;
  font-weight: 800;
  color: #0a4f4d;
  margin-right: 4px;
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
  height: 440px;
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
      pts: [],
      closed: false,
      ortho: true,
      snap: 0.1,
      hover: null,
      dragIdx: -1,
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
    st.dragIdx = -1;
  }

  selSnap.value = String(st.snap);
  btnOrtho.classList.toggle("active", st.ortho);
  btnOrtho.textContent = st.ortho ? "직교 ON" : "직교 OFF";

  function computeWorldHalfExtent() {
    let maxCoord = Math.max((st.cfg.bx || 7.5) * 0.5, (st.cfg.by || 7.5) * 0.5, 4.5);
    (st.cfg.piles || []).forEach(pl => {
      maxCoord = Math.max(maxCoord, Math.abs(pl.x) + (pl.edgeR || 0.8), Math.abs(pl.y) + (pl.edgeR || 0.8));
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

  function emitPolygon(msg) {
    if (st.pts.length < 3) {
      elStatus.textContent = "⚠️ 최소 3개 이상의 꼭짓점을 찍어야 다각형이 완성됩니다.";
      return;
    }
    const { area } = polyAreaAndCentroid(st.pts);
    if (area <= 0.5) {
      elStatus.textContent = "⚠️ 다각형 면적이 너무 작거나 선분이 교차했습니다. 꼭짓점을 다시 확인하세요.";
      return;
    }
    st.closed = true;
    const payload = JSON.stringify({
      pts: st.pts.map(p => [Math.round(p[0] * 1000) / 1000, Math.round(p[1] * 1000) / 1000]),
      nonce: Date.now(),
    });
    setTriggerValue("applied_poly", payload);
    elStatus.textContent = msg || "✅ 다각형 꼭짓점이 아래 좌표표에 반영되었습니다.";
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

    // 3. Background piles + 1.25D minimum edge clearance guide rings
    (st.cfg.piles || []).forEach(pl => {
      const [px, py] = toScr(pl.x, pl.y);
      const rPile = Math.max((pl.d || 0.5) * 0.5 * scale, 5.5);
      const rEdge = Math.max((pl.edgeR || 0.625) * scale, rPile + 3);
      ctx.save();
      ctx.beginPath();
      ctx.arc(px, py, rEdge, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(13, 110, 253, 0.28)";
      ctx.lineWidth = 1.0;
      ctx.setLineDash([3, 3]);
      ctx.stroke();
      ctx.setLineDash([]);

      ctx.beginPath();
      ctx.arc(px, py, rPile, 0, Math.PI * 2);
      ctx.fillStyle = pl.isCenter ? "rgba(15, 118, 110, 0.22)" : "rgba(37, 99, 235, 0.18)";
      ctx.strokeStyle = pl.isCenter ? "#0f766e" : "#1d4ed8";
      ctx.lineWidth = 1.6;
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = pl.isCenter ? "#0f766e" : "#1e3a8a";
      ctx.font = "800 9px Pretendard, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(`P${pl.id}`, px, py + rPile + 11);
      ctx.restore();
    });

    // 4. Drawn polygon / polyline
    const n = st.pts.length;
    if (n > 0) {
      const scrPts = st.pts.map(p => toScr(p[0], p[1]));
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(scrPts[0][0], scrPts[0][1]);
      for (let i = 1; i < n; i++) ctx.lineTo(scrPts[i][0], scrPts[i][1]);
      if (st.closed && n >= 3) {
        ctx.closePath();
        ctx.fillStyle = "rgba(10, 79, 77, 0.12)";
        ctx.fill();
      }
      ctx.strokeStyle = "#0a4f4d";
      ctx.lineWidth = 2.4;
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
        ctx.font = "800 9.8px Pretendard, sans-serif";
        const tw = ctx.measureText(lbl).width + 8;
        ctx.fillStyle = "rgba(255, 255, 255, 0.90)";
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 0.8;
        ctx.fillRect(mx - tw * 0.5, my - 8, tw, 15);
        ctx.strokeRect(mx - tw * 0.5, my - 8, tw, 15);
        ctx.fillStyle = "#0f172a";
        ctx.textAlign = "center";
        ctx.fillText(lbl, mx, my + 3);
        ctx.restore();
      }

      // Preview rubberband segment while drawing
      if (!st.closed && st.hover) {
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
        const isStartSnap = !st.closed && idx === 0 && n >= 3 && st.hover &&
          Math.hypot(st.hover[0] - st.pts[0][0], st.hover[1] - st.pts[0][1]) < Math.max(st.snap * 1.1, 0.25);
        ctx.save();
        ctx.beginPath();
        ctx.arc(sp[0], sp[1], isStartSnap ? 7.5 : (idx === st.dragIdx ? 6.5 : 5.0), 0, Math.PI * 2);
        ctx.fillStyle = isStartSnap ? "#16a34a" : (idx === 0 && !st.closed ? "#10b981" : "#ffffff");
        ctx.strokeStyle = isStartSnap ? "#14532d" : "#0a4f4d";
        ctx.lineWidth = 2.0;
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#334155";
        ctx.font = "700 9px Pretendard, sans-serif";
        ctx.textAlign = "left";
        ctx.fillText(`V${idx + 1}(${st.pts[idx][0].toFixed(2)},${st.pts[idx][1].toFixed(2)})`, sp[0] + 7, sp[1] - 6);
        ctx.restore();
      });
    }

    // 5. Cursor crosshair & live coordinate badge
    if (st.hover) {
      const [hx, hy] = toScr(st.hover[0], st.hover[1]);
      ctx.save();
      ctx.beginPath();
      ctx.arc(hx, hy, 4.0, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(13, 110, 253, 0.35)";
      ctx.strokeStyle = "#0d6efd";
      ctx.lineWidth = 1.4;
      ctx.fill();
      ctx.stroke();
      const cTxt = `(${st.hover[0].toFixed(2)}, ${st.hover[1].toFixed(2)}) m`;
      ctx.font = "700 10px Pretendard, sans-serif";
      const tw = ctx.measureText(cTxt).width + 10;
      const bx = Math.min(W - tw - 6, hx + 10);
      const by = Math.max(20, hy - 14);
      ctx.fillStyle = "#0f172a";
      ctx.fillRect(bx, by - 12, tw, 17);
      ctx.fillStyle = "#ffffff";
      ctx.textAlign = "left";
      ctx.fillText(cTxt, bx + 5, by);
      ctx.restore();
    }

    // Footer live metrics
    if (st.pts.length >= 3) {
      const { area, cx: pcx, cy: pcy } = polyAreaAndCentroid(st.pts);
      const hc = Number(st.cfg.hcap || 1.5);
      elMetrics.textContent = `꼭짓점 ${st.pts.length}개 · 면적 ${area.toFixed(2)} m² · 체적 ${(area * hc).toFixed(1)} m³ · 도심 (${pcx >= 0 ? "+" : ""}${pcx.toFixed(2)}, ${pcy >= 0 ? "+" : ""}${pcy.toFixed(2)})`;
    } else {
      elMetrics.textContent = `꼭짓점 ${st.pts.length}개 (3개 이상 필요)`;
    }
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

  cv.onmousedown = (ev) => {
    const [sx, sy] = getMouseCanvasPos(ev);
    if (st.closed) {
      const idx = findNearVertex(sx, sy, 12);
      if (idx >= 0) {
        st.dragIdx = idx;
        cv.style.cursor = "grabbing";
        draw();
      }
    }
  };

  cv.onmousemove = (ev) => {
    const [sx, sy] = getMouseCanvasPos(ev);
    const { toWld } = getTransform();
    const [rwx, rwy] = toWld(sx, sy);

    if (st.dragIdx >= 0) {
      const [nx, ny] = resolvePoint(rwx, rwy, null);
      st.pts[st.dragIdx] = [nx, ny];
      st.hover = [nx, ny];
      draw();
      return;
    }

    if (st.closed) {
      const near = findNearVertex(sx, sy, 12);
      cv.style.cursor = near >= 0 ? "grab" : "default";
      st.hover = resolvePoint(rwx, rwy, null);
    } else {
      cv.style.cursor = "crosshair";
      const refPt = st.pts.length > 0 ? st.pts[st.pts.length - 1] : null;
      let pt = resolvePoint(rwx, rwy, refPt);
      if (st.pts.length >= 3) {
        const [s0x, s0y] = getTransform().toScr(st.pts[0][0], st.pts[0][1]);
        if (Math.hypot(sx - s0x, sy - s0y) <= 14) {
          pt = [st.pts[0][0], st.pts[0][1]];
        }
      }
      st.hover = pt;
    }
    draw();
  };

  cv.onmouseup = () => {
    if (st.dragIdx >= 0) {
      st.dragIdx = -1;
      cv.style.cursor = "grab";
      elStatus.textContent = "꼭짓점을 이동했습니다. [✅ 좌표표에 반영]을 누르면 아래 표에 반영됩니다.";
      draw();
    }
  };

  cv.onmouseleave = () => {
    st.hover = null;
    if (st.dragIdx >= 0) st.dragIdx = -1;
    draw();
  };

  cv.onclick = (ev) => {
    if (st.closed) return;
    const [sx, sy] = getMouseCanvasPos(ev);
    const { toWld, toScr } = getTransform();
    // Close polygon if clicking near V1 when >= 3 vertices
    if (st.pts.length >= 3) {
      const [s0x, s0y] = toScr(st.pts[0][0], st.pts[0][1]);
      if (Math.hypot(sx - s0x, sy - s0y) <= 14) {
        emitPolygon("✅ 다각형이 닫혀 아래 좌표표에 자동 반영되었습니다.");
        return;
      }
    }
    const [rwx, rwy] = toWld(sx, sy);
    const refPt = st.pts.length > 0 ? st.pts[st.pts.length - 1] : null;
    const pt = resolvePoint(rwx, rwy, refPt);
    if (refPt && Math.hypot(pt[0] - refPt[0], pt[1] - refPt[1]) < 1e-4) return;
    st.pts.push(pt);
    elStatus.textContent = st.pts.length >= 3
      ? `꼭짓점 ${st.pts.length}개 입력됨 — 시작점 V1(초록 원)을 클릭하거나 [✅ 좌표표에 반영]을 누르세요.`
      : `꼭짓점 ${st.pts.length}개 입력됨 — 다음 꼭짓점을 클릭하세요.`;
    draw();
  };

  selSnap.onchange = () => {
    st.snap = parseFloat(selSnap.value) || 0;
    draw();
  };

  btnOrtho.onclick = () => {
    st.ortho = !st.ortho;
    btnOrtho.classList.toggle("active", st.ortho);
    btnOrtho.textContent = st.ortho ? "직교 ON" : "직교 OFF";
    draw();
  };

  btnUndo.onclick = () => {
    if (st.closed) {
      st.closed = false;
      elStatus.textContent = "닫힘 해제 — 이어서 꼭짓점을 찍거나 되돌리기를 누르세요.";
    } else if (st.pts.length > 0) {
      st.pts.pop();
      elStatus.textContent = `마지막 꼭짓점을 취소했습니다 (현재 ${st.pts.length}개).`;
    }
    draw();
  };

  btnClear.onclick = () => {
    st.pts = [];
    st.closed = false;
    st.dragIdx = -1;
    elStatus.textContent = "새로 그리기 모드 — 첫 번째 꼭짓점을 클릭하세요.";
    draw();
  };

  btnRect.onclick = () => {
    const hx = Math.round(((st.cfg.bx || 7.5) * 0.5) * 100) / 100;
    const hy = Math.round(((st.cfg.by || 7.5) * 0.5) * 100) / 100;
    st.pts = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]];
    st.closed = true;
    emitPolygon("✅ 기본 직사각형 4점으로 초기화해 반영했습니다.");
  };

  btnApply.onclick = () => {
    emitPolygon("✅ 스케치한 다각형 좌표를 아래 표에 반영했습니다.");
  };

  draw();
}
"""

_SKETCHPAD_COMPONENT: Any = None


def _get_sketchpad_component() -> Any:
    global _SKETCHPAD_COMPONENT
    if _SKETCHPAD_COMPONENT is None and hasattr(st, "components") and hasattr(st.components, "v2"):
        _SKETCHPAD_COMPONENT = st.components.v2.component(
            "tc_cad_polygon_sketchpad_v1",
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
    key: str = "tc_cad_poly_sketch",
) -> list[tuple[float, float]] | None:
    """비정형 기초판 미니 CAD 스케치패드를 렌더링하고, 확정 반영된 꼭짓점 좌표를 반환.

    Streamlit v2 컴포넌트 미지원 구버전 환경에서는 None을 반환(호출부에서 좌표표 단독 모드로 우아하게 폴백).
    """
    comp = _get_sketchpad_component()
    if comp is None:
        return None

    sig_src = json.dumps([[round(x, 3), round(y, 3)] for x, y in init_polygon])
    init_sig = hashlib.md5(sig_src.encode("utf-8")).hexdigest()[:12]

    payload = {
        "initSig": init_sig,
        "initPoly": [[round(float(x), 3), round(float(y), 3)] for x, y in init_polygon],
        "piles": piles_payload,
        "wmx": float(mast_wx_m),
        "wmy": float(mast_wy_m),
        "bx": float(bx_ref_m),
        "by": float(by_ref_m),
        "hcap": float(h_cap_m),
    }

    res = comp(
        data=payload,
        key=key,
        on_applied_poly_change=lambda: None,
    )
    raw_val = getattr(res, "applied_poly", None)
    if not raw_val:
        return None
    try:
        parsed = json.loads(raw_val)
        nonce = parsed.get("nonce")
        nonce_key = f"{key}_last_nonce"
        if nonce is not None and st.session_state.get(nonce_key) == nonce:
            return None
        pts = parsed.get("pts", [])
        if len(pts) >= 3:
            st.session_state[nonce_key] = nonce
            return [(round(float(p[0]), 3), round(float(p[1]), 3)) for p in pts]
    except Exception:
        return None
    return None
