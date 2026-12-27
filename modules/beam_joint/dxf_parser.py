"""[모듈 2] AutoCAD DXF 보 일람표 파싱 엔진."""

from __future__ import annotations

import math
import os
import re
import tempfile
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
import pandas as pd
import streamlit as st

from modules.beam_joint.engine import BAR_LIST, REBAR_AREA


def _nearest_valid_bar(dia_val: int, default: int = 19) -> int:
    if dia_val in BAR_LIST:
        return dia_val
    if dia_val <= 0:
        return default
    return min(BAR_LIST, key=lambda b: abs(b - dia_val))


def parse_dxf_table(file_path: str) -> Tuple[Dict[str, Dict[str, Any]], pd.DataFrame]:
    doc = ezdxf.readfile(file_path)
    msp = doc.modelspace()

    off_frozen_layers = set()
    excluded_layers = {"DEFPOINT", "DEFPOINTS"}
    try:
        for lyr in doc.layers:
            try:
                lname_up = str(lyr.dxf.name).upper()
                if lyr.is_off() or lyr.is_frozen():
                    off_frozen_layers.add(lname_up)
                    excluded_layers.add(lname_up)
                elif int(lyr.dxf.get("plot", 1)) == 0:
                    excluded_layers.add(lname_up)
            except Exception:
                continue
    except Exception:
        pass

    data: List[Dict[str, Any]] = []
    v_lines: List[Dict[str, float]] = []
    h_lines: List[Dict[str, float]] = []
    cell_boxes: List[Dict[str, float]] = []
    cad_segs: List[Tuple[float, float, float, float, str]] = []
    cad_circles: List[Tuple[float, float, float]] = []

    def process_entity(e: Any, depth: int = 0) -> None:
        if depth > 6 or getattr(e.dxf, "invisible", 0):
            return
        t = e.dxftype()
        ent_layer_up = str(getattr(e.dxf, "layer", "") or "").upper()
        if t == "INSERT":
            if ent_layer_up in off_frozen_layers:
                return
            try:
                bname_up = (e.dxf.name if e.dxf.hasattr("name") else "").upper()
                if "BARDOT" in bname_up:
                    if ent_layer_up not in excluded_layers:
                        cad_circles.append((float(e.dxf.insert.x), float(e.dxf.insert.y), 18.0))
                else:
                    for sub_e in e.virtual_entities():
                        if getattr(sub_e.dxf, "invisible", 0):
                            continue
                        process_entity(sub_e, depth + 1)
            except Exception:
                pass
            return

        if ent_layer_up in excluded_layers:
            return

        if t == "CIRCLE":
            try:
                cx_c, cy_c = float(e.dxf.center.x), float(e.dxf.center.y)
                r_c = float(e.dxf.radius)
                if 2.0 <= r_c <= 80.0:
                    cad_circles.append((cx_c, cy_c, r_c))
            except Exception:
                pass

        elif t in ("TEXT", "MTEXT"):
            if t == "MTEXT":
                try:
                    raw_txt = e.plain_text()
                except Exception:
                    raw_txt = getattr(e, "text", "") or ""
            else:
                raw_txt = e.dxf.text if e.dxf.hasattr("text") else ""
            val = str(raw_txt).replace("\\P", " ").replace("\n", " ").strip()
            val = re.sub(r"\\A\d+;", "", val)
            val = re.sub(r"\{\\[^;]+;([^}]*)\}", r"\1", val).strip()
            if val:
                data.append({
                    "text": val,
                    "x": float(e.dxf.insert.x),
                    "y": float(e.dxf.insert.y),
                    "kind": "TEXT",
                    "orient": "TEXT",
                })

        elif t == "DIMENSION":
            try:
                val = str(int(round(e.dxf.actual_measurement)))
                x = float(e.dxf.text_midpoint.x if e.dxf.hasattr("text_midpoint") else e.dxf.defpoint.x)
                y = float(e.dxf.text_midpoint.y if e.dxf.hasattr("text_midpoint") else e.dxf.defpoint.y)
                dim_orient = "UNKNOWN"
                for de in e.virtual_entities():
                    if de.dxftype() == "LINE":
                        dx1, dy1 = float(de.dxf.start.x), float(de.dxf.start.y)
                        dx2, dy2 = float(de.dxf.end.x), float(de.dxf.end.y)
                        dlen = math.hypot(dx2 - dx1, dy2 - dy1)
                        if dlen > 25:
                            cad_segs.append((dx1, dy1, dx2, dy2, "DIM"))
                        if dlen > 300:
                            if abs(dy1 - dy2) < 10 and abs(dx2 - dx1) > 300:
                                dim_orient = "H"
                            elif abs(dx1 - dx2) < 10 and abs(dy2 - dy1) > 300 and dim_orient == "UNKNOWN":
                                dim_orient = "V"
                if val:
                    data.append({"text": val, "x": x, "y": y, "kind": "DIM", "orient": dim_orient})
            except Exception:
                pass

        elif t == "LINE":
            x1, y1 = float(e.dxf.start.x), float(e.dxf.start.y)
            x2, y2 = float(e.dxf.end.x), float(e.dxf.end.y)
            seg_len = math.hypot(x2 - x1, y2 - y1)
            if seg_len > 25:
                cad_segs.append((x1, y1, x2, y2, "LINE"))
            if abs(x1 - x2) < 50:
                v_lines.append({"x": (x1 + x2) / 2.0, "y_min": min(y1, y2), "y_max": max(y1, y2), "len": abs(y2 - y1)})
            if abs(y1 - y2) < 50:
                h_lines.append({"y": (y1 + y2) / 2.0, "x_min": min(x1, x2), "x_max": max(x1, x2), "len": abs(x2 - x1)})

        elif t == "LWPOLYLINE":
            try:
                pts_full = list(e.get_points("xyseb"))
                pts = [(float(p[0]), float(p[1])) for p in pts_full]
                if len(pts) == 2 and any(abs(float(p[4])) > 0.5 for p in pts_full):
                    d_poly = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
                    if 4.0 <= d_poly <= 90.0:
                        cad_circles.append(((pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0, d_poly / 2.0))
                if len(pts) >= 2:
                    pts_loop = pts + [pts[0]] if (e.closed and len(pts) >= 3) else pts
                    for idx in range(len(pts_loop) - 1):
                        x1, y1 = pts_loop[idx]
                        x2, y2 = pts_loop[idx + 1]
                        if math.hypot(x2 - x1, y2 - y1) > 25:
                            cad_segs.append((x1, y1, x2, y2, "POLY"))
                        if abs(x1 - x2) < 50:
                            v_lines.append({"x": (x1 + x2) / 2.0, "y_min": min(y1, y2), "y_max": max(y1, y2), "len": abs(y2 - y1)})
                        if abs(y1 - y2) < 50:
                            h_lines.append({"y": (y1 + y2) / 2.0, "x_min": min(x1, x2), "x_max": max(x1, x2), "len": abs(x2 - x1)})
                if len(pts) >= 4:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    w, h = max(xs) - min(xs), max(ys) - min(ys)
                    if 2000 <= w <= 12000 and 2500 <= h <= 6500:
                        cell_boxes.append({"x_min": min(xs), "x_max": max(xs), "y_min": min(ys), "y_max": max(ys)})
            except Exception:
                pass

    for entity in msp:
        process_entity(entity)

    dedup_data = []
    seen_items = set()
    for d in data:
        key = (round(d["x"], 0), round(d["y"], 0), d["text"], d["kind"])
        if key not in seen_items:
            seen_items.add(key)
            dedup_data.append(d)
    df = pd.DataFrame(dedup_data)
    if df.empty:
        return {}, df

    _single_beam_pat = (
        r"(?:(?:-?\d+(?:~-?\d+)?|[B]?\d+F|RF|R|PH\d*)\s*)?"
        r"(?:\d+)?(?:RaWG|RaWB|RWG|RWB|RHG|RHB|RTG|RTB|RG|RB|TG|TB|RaG|RaB|WG|WB|FG|FB|MG|MB|CG|CB|SG|SB|HG|HB|PG|PB|G|B)\d+[A-Z]*(?:-\d+)?\*?(?:\s*\([^)]+\))?"
    )
    beam_token_re = re.compile(rf"^{_single_beam_pat}(?:\s*,\s*{_single_beam_pat})*$", re.IGNORECASE)
    section_pattern = re.compile(
        r"^\s*(END\s*\([^)]+\)|END|CENTER|CEN|MID|BOTH|ALL|EXT\.?|INT\.?|전단면|전구간|양단부?|단부|중앙부?|중간부?|좌단부?|우단부?|외단부?|내단부?)",
        re.IGNORECASE,
    )
    sub_sec_pattern = re.compile(r"(연속|불연속|내부|외부|CONT\.?|DISCONT\.?|EXT\.?|INT\.?)", re.IGNORECASE)
    stirrup_pattern = re.compile(r"(?:(\d+)\s*[-–~]\s*)?[A-Z]*D(\d+)\s*@\s*(\d+)", re.IGNORECASE)
    # 2단/3단 다단 표기(6+6+4-D29) 및 동열 이종 직경 병기(4-D25+2-D22) 지원
    main_term_re = re.compile(r"(\d+(?:\s*\+\s*\d+)*)\s*[-–~]\s*[A-Z]*D(\d+)(?!\s*@)", re.IGNORECASE)
    combined_size_strict_re = re.compile(
        r"^\(?\s*(\d{1},?\d{3}|\d{3,4})\s*[×xX*]\s*(\d{1},?\d{3}|\d{3,4})\s*(?:mm)?\s*\)?$",
        re.IGNORECASE,
    )
    size_pattern = re.compile(r"^(\d{1},?\d{3}|\d{3,4})$")

    lbl_header_re = re.compile(r"^부\s*호|^NAME$|MARK|MEMBER", re.IGNORECASE)
    lbl_top_re = re.compile(r"상\s*부\s*근|상\s*단\s*근|상\s*부\s*철\s*근|TOP\s*BAR|^TOP$", re.IGNORECASE)
    lbl_bot_re = re.compile(r"하\s*부\s*근|하\s*단\s*근|하\s*부\s*철\s*근|BOT(?:TOM)?\s*BAR|^BOT$", re.IGNORECASE)
    lbl_st_re = re.compile(r"늑\s*근|스터럽|스트럽|스타럽|STIRRUP|전\s*단\s*철\s*근|띠\s*철\s*근", re.IGNORECASE)
    lbl_skin_re = re.compile(r"SKIN\s*BAR|SKIN|보\s*조\s*근|복\s*부\s*근|복\s*부\s*철\s*근|측\s*면\s*근|SIDE\s*BAR|WEB\s*BAR", re.IGNORECASE)

    text_df = df[df["kind"] == "TEXT"]
    beam_headers_raw = []
    for _, row in text_df.iterrows():
        text = row["text"].strip()
        if len(text) <= 24 and beam_token_re.match(text):
            beam_headers_raw.append({"name": text, "x": float(row["x"]), "y": float(row["y"])})

    beam_headers_raw = sorted(beam_headers_raw, key=lambda h: (-round(h["y"] / 500) * 500, h["x"]))
    beam_data: Dict[str, Dict[str, Any]] = {}

    for b_header in beam_headers_raw:
        bx, by = b_header["x"], b_header["y"]
        is_left_header_layout = False
        label_col_x0 = None

        matching_boxes = [
            b
            for b in cell_boxes
            if b["x_min"] - 50 <= bx <= b["x_max"] + 50 and b["y_max"] - 600 <= by <= b["y_max"] + 100
        ]
        if matching_boxes:
            cbox = matching_boxes[0]
            start_x, end_x = cbox["x_min"], cbox["x_max"]
            bottom_y, top_y = cbox["y_min"], cbox["y_max"]
        else:
            valid_v = sorted(set(
                round(vl["x"], 1)
                for vl in v_lines
                if vl["len"] >= 1000 and vl["y_min"] - 150 <= by <= vl["y_max"] + 150
            ))
            left_v = [x for x in valid_v if x < bx - 20]
            right_v = [x for x in valid_v if x > bx + 20]
            v_l = max(left_v) if left_v else bx - 2000.0
            v_r = min(right_v) if right_v else bx + 2000.0

            if 250 <= (v_r - v_l) <= 1450:
                col_below_texts = text_df[
                    (text_df["x"] >= v_l - 30)
                    & (text_df["x"] <= v_r + 30)
                    & (text_df["y"] < by - 30)
                    & (text_df["y"] >= by - 2200)
                ]["text"].tolist()
                has_left_col_indicators = any(
                    combined_size_strict_re.match(t.replace(",", "").strip())
                    or lbl_top_re.search(t)
                    or lbl_st_re.search(t)
                    or "주철근" in t
                    for t in col_below_texts
                )
                if has_left_col_indicators:
                    is_left_header_layout = True
                    label_col_x0 = v_l
                    start_x = v_r
                    same_row_right_bh = [
                        h["x"]
                        for h in beam_headers_raw
                        if v_r + 300 < h["x"] <= start_x + 6800.0 and abs(h["y"] - by) < 200
                    ]
                    spanning_h = [
                        hl["x_max"]
                        for hl in h_lines
                        if hl["len"] >= 2000
                        and hl["x_min"] <= start_x + 100
                        and (start_x + 1200.0 < hl["x_max"] <= start_x + 6600.0)
                        and abs(hl["y"] - by) < 500
                    ]
                    if same_row_right_bh:
                        next_bx = min(same_row_right_bh)
                        next_left_walls = [x for x in valid_v if start_x + 500 < x < next_bx - 20]
                        end_x = max(next_left_walls) if next_left_walls else next_bx - 200.0
                    elif spanning_h:
                        end_x = max(spanning_h)
                    else:
                        right_walls = [x for x in valid_v if start_x + 800 < x <= start_x + 6500.0]
                        end_x = max(right_walls) if right_walls else start_x + 5400.0
                else:
                    start_x, end_x = v_l, v_r
            else:
                start_x, end_x = v_l, v_r

            # [유형 B 보강] 내부 구간 구분선(END/CENTER/EXT)이 상단 헤더 행까지 연장된 격자표 확장 감지
            if not is_left_header_layout:
                while True:
                    older_left = [x for x in valid_v if x < start_x - 250]
                    if not older_left:
                        break
                    cand_l = max(older_left)
                    if start_x - cand_l > 3200:
                        break
                    adj_txts = text_df[
                        (text_df["x"] >= cand_l - 10)
                        & (text_df["x"] <= start_x + 10)
                        & (text_df["y"] >= by - 1200)
                        & (text_df["y"] <= by + 200)
                    ]["text"].tolist()
                    has_other_beam = any(
                        abs(h["y"] - by) < 350 and (cand_l - 10 <= h["x"] <= start_x - 10)
                        for h in beam_headers_raw
                    )
                    is_lbl_col = any(lbl_header_re.search(t) or lbl_top_re.search(t) or lbl_st_re.search(t) for t in adj_txts)
                    has_sec_hdr = any(section_pattern.search(t.strip()) for t in adj_txts)
                    if (not has_other_beam) and (not is_lbl_col) and has_sec_hdr:
                        start_x = cand_l
                    else:
                        break

                while True:
                    further_right = [x for x in valid_v if x > end_x + 250]
                    if not further_right:
                        break
                    cand_r = min(further_right)
                    if cand_r - end_x > 3200:
                        break
                    adj_txts = text_df[
                        (text_df["x"] >= end_x - 10)
                        & (text_df["x"] <= cand_r + 10)
                        & (text_df["y"] >= by - 1200)
                        & (text_df["y"] <= by + 200)
                    ]["text"].tolist()
                    has_other_beam = any(
                        abs(h["y"] - by) < 350 and (end_x + 10 <= h["x"] <= cand_r + 10)
                        for h in beam_headers_raw
                    )
                    has_sec_hdr = any(section_pattern.search(t.strip()) for t in adj_txts)
                    if (not has_other_beam) and has_sec_hdr:
                        end_x = cand_r
                    else:
                        break

            cell_cx = (start_x + end_x) / 2.0
            valid_h = sorted(
                list(set(
                    round(hl["y"], 1)
                    for hl in h_lines
                    if hl["len"] >= (end_x - start_x) * 0.5
                    and hl["x_min"] - 300 <= cell_cx <= hl["x_max"] + 300
                )),
                reverse=True,
            )

            top_candidates = [y for y in valid_h if y > by and (y - by) < 900]
            top_y = min(top_candidates) if top_candidates else by + 150.0

            below_h = [y for y in valid_h if y < by and (by - y) < 8500]
            bottom_y = by - (1500.0 if is_left_header_layout else 3850.0)
            min_sec_zone_h = 650.0 if is_left_header_layout else 1100.0
            if below_h:
                passed_section_zone = False
                curr_y = top_y
                for hy in below_h:
                    step_h = curr_y - hy
                    if step_h >= min_sec_zone_h:
                        if not passed_section_zone:
                            passed_section_zone = True
                            curr_y = hy
                            bottom_y = hy
                        else:
                            break
                    else:
                        if passed_section_zone:
                            chk_x0 = (label_col_x0 - 50) if label_col_x0 is not None else (start_x - 2500)
                            strip_texts = text_df[
                                (text_df["y"] < curr_y - 10)
                                & (text_df["y"] > hy + 10)
                                & (text_df["x"] >= chk_x0)
                                & (text_df["x"] <= end_x)
                            ]
                            if strip_texts.empty:
                                break
                            has_next_header = any(
                                lbl_header_re.search(t) or beam_token_re.match(t.strip())
                                for t in strip_texts["text"]
                            )
                            if has_next_header:
                                break
                            curr_y = hy
                            bottom_y = hy
                            if any("COMMENT" in t.upper() or "비고" in t for t in strip_texts["text"]):
                                break
                        else:
                            curr_y = hy

        header_companions = text_df[
            (text_df["x"] > bx + 10)
            & (text_df["x"] <= (start_x if is_left_header_layout else end_x - 20))
            & (abs(text_df["y"] - by) < 80)
        ].sort_values(by="x")
        full_header_str = b_header["name"].strip()
        for _, hc in header_companions.iterrows():
            hc_txt = hc["text"].strip()
            if hc_txt.startswith("(") and hc_txt.endswith(")"):
                full_header_str = f"{full_header_str} {hc_txt}"

        base_beam_name = " ".join(full_header_str.split()).upper()
        beam_name = base_beam_name
        if beam_name in beam_data:
            dup_idx = 2
            while f"{beam_name} (#{dup_idx})" in beam_data:
                dup_idx += 1
            beam_name = f"{beam_name} (#{dup_idx})"

        beam_df = df[
            (df["x"] >= start_x - 10)
            & (df["x"] <= end_x + 10)
            & (df["y"] >= bottom_y - 10)
            & (df["y"] <= top_y + 10)
        ]

        left_search_x0 = (label_col_x0 - 100) if label_col_x0 is not None else (start_x - 2200)
        left_label_df = text_df[
            (text_df["x"] >= left_search_x0)
            & (text_df["x"] < start_x - 10)
            & (text_df["y"] >= bottom_y - 20)
            & (text_df["y"] <= top_y + 20)
        ]
        _row_lbl_kw_re = re.compile(
            r"부\s*호|NAME|MARK|단\s*면|형\s*태|크\s*기|상\s*부|하\s*부|주\s*근|늑\s*근|스터럽|전\s*단|SKIN|복\s*부|표\s*피|보\s*조|비\s*고|TOP|BOT|STIRRUP|COMMENT|SIZE",
            re.IGNORECASE,
        )
        left_row_labels = [
            {"text": r["text"], "x": float(r["x"]), "y": float(r["y"]), "dy": round(float(r["y"] - bottom_y), 1)}
            for _, r in left_label_df.iterrows()
            if is_left_header_layout or _row_lbl_kw_re.search(r["text"])
        ]

        shared_left_size = None
        for lbl in left_row_labels:
            clean_lbl = lbl["text"].replace(",", "").strip()
            cm_left = combined_size_strict_re.match(clean_lbl)
            if cm_left and "D" not in clean_lbl.upper() and "@" not in clean_lbl:
                w_val, h_val = int(cm_left.group(1)), int(cm_left.group(2))
                if 150 <= w_val <= 3500 and 200 <= h_val <= 4500:
                    shared_left_size = {
                        "bw": w_val,
                        "depth": h_val,
                        "x": lbl["x"],
                        "y": lbl["y"],
                        "dy": lbl["dy"],
                        "text": lbl["text"],
                        "kind": "TEXT (좌측열)",
                    }
                    break

        cell_cx = (start_x + end_x) / 2.0
        cell_h_lines_dy = sorted(
            list(set(
                round(float(hl["y"] - bottom_y), 1)
                for hl in h_lines
                if hl["len"] >= (end_x - start_x) * 0.45
                and hl["x_min"] - 250 <= cell_cx <= hl["x_max"] + 250
                and bottom_y + 30 < hl["y"] < top_y - 30
            )),
            reverse=True,
        )

        sec_hdr_upper_y = (top_y + 20) if is_left_header_layout else (by - 60)
        sec_hdr_candidates = []
        for _, r in beam_df[beam_df["kind"] == "TEXT"].iterrows():
            ry = float(r["y"])
            rtxt = r["text"].strip()
            if bottom_y + (top_y - bottom_y) * 0.25 <= ry <= sec_hdr_upper_y:
                if section_pattern.search(rtxt):
                    sec_hdr_candidates.append({"text": rtxt, "x": float(r["x"]), "y": ry})
        sec_hdr_candidates = sorted(sec_hdr_candidates, key=lambda item: item["x"])

        sec_cols = []
        for cand in sec_hdr_candidates:
            if not sec_cols or abs(cand["x"] - sec_cols[-1]["x"]) > 450:
                sec_cols.append(cand)

        inner_dividers: List[float] = []
        min_v_div_len = max((top_y - bottom_y) * 0.5, 700.0)
        if len(sec_cols) >= 2:
            for j in range(len(sec_cols) - 1):
                lx, rx = sec_cols[j]["x"], sec_cols[j + 1]["x"]
                cand_v = [
                    vl
                    for vl in v_lines
                    if lx + 120 < vl["x"] <= rx - 10
                    and (min(vl["y_max"], top_y + 50) - max(vl["y_min"], bottom_y - 50)) >= min_v_div_len
                ]
                if cand_v:
                    best_v = max(
                        cand_v,
                        key=lambda item: (min(item["y_max"], top_y + 50) - max(item["y_min"], bottom_y - 50)),
                    )
                    inner_dividers.append(round(best_v["x"], 1))
                else:
                    h_dim_xs = sorted(
                        float(r["x"])
                        for _, r in beam_df[(beam_df["kind"] == "DIM") & (beam_df["orient"] == "H")].iterrows()
                        if bottom_y + (top_y - bottom_y) * 0.35 <= float(r["y"]) <= top_y - 30
                    )
                    lx_dim = min(h_dim_xs, key=lambda xh: abs(xh - (lx + 260.0))) if h_dim_xs else None
                    rx_dim = min(h_dim_xs, key=lambda xh: abs(xh - (rx + 260.0))) if h_dim_xs else None
                    if (
                        lx_dim is not None
                        and rx_dim is not None
                        and rx_dim - lx_dim > 400.0
                        and lx < (lx_dim + rx_dim) / 2.0 < rx
                    ):
                        inner_dividers.append(round((lx_dim + rx_dim) / 2.0, 1))
                    else:
                        inner_dividers.append(round((lx + rx) / 2.0, 1))

        if is_left_header_layout and sec_cols:
            last_hdr_x = sec_cols[-1]["x"]
            trailing_v = sorted(list(set(
                round(vl["x"], 1)
                for vl in v_lines
                if last_hdr_x + 700.0 < vl["x"] < end_x - 700.0
                and (min(vl["y_max"], top_y + 30) - max(vl["y_min"], bottom_y - 30)) >= (top_y - bottom_y) * 0.85
            )))
            for tv in trailing_v:
                if not inner_dividers or all(abs(tv - iv) > 400.0 for iv in inner_dividers):
                    inner_dividers.append(tv)
            inner_dividers = sorted(inner_dividers)

        col_bounds = [start_x] + inner_dividers + [end_x]
        inner_dividers_dx = [round(x - start_x, 1) for x in inner_dividers]

        cell_cad_circles = []
        seen_circles = set()
        for cx_c, cy_c, r_c in cad_circles:
            if start_x <= cx_c <= end_x and bottom_y <= cy_c <= top_y:
                ckey = (round(cx_c - start_x, 0), round(cy_c - bottom_y, 0))
                if ckey not in seen_circles:
                    seen_circles.add(ckey)
                    cell_cad_circles.append((round(cx_c - start_x, 1), round(cy_c - bottom_y, 1), round(r_c, 1)))

        cell_cad_lines = []
        seen_segs = set()
        for x1, y1, x2, y2, skind in cad_segs:
            if abs(y1 - y2) < 20 and bottom_y - 30 <= (y1 + y2) / 2.0 <= top_y + 30:
                seg_xmin, seg_xmax = min(x1, x2), max(x1, x2)
                if seg_xmax >= start_x + 20 and seg_xmin <= end_x - 20:
                    cx1 = max(seg_xmin, start_x)
                    cx2 = min(seg_xmax, end_x)
                    if cx2 - cx1 > 25:
                        skey = (round(cx1 - start_x, 0), round(y1 - bottom_y, 0), round(cx2 - start_x, 0), round(y2 - bottom_y, 0))
                        if skey not in seen_segs:
                            seen_segs.add(skey)
                            cell_cad_lines.append((round(cx1 - start_x, 1), round(y1 - bottom_y, 1), round(cx2 - start_x, 1), round(y2 - bottom_y, 1), skind))
                continue
            if abs(x1 - x2) < 20 and start_x - 30 <= (x1 + x2) / 2.0 <= end_x + 30:
                seg_ymin, seg_ymax = min(y1, y2), max(y1, y2)
                if seg_ymax >= bottom_y + 20 and seg_ymin <= top_y - 20:
                    cy1 = max(seg_ymin, bottom_y)
                    cy2 = min(seg_ymax, top_y)
                    if cy2 - cy1 > 25:
                        skey = (round(x1 - start_x, 0), round(cy1 - bottom_y, 0), round(x2 - start_x, 0), round(cy2 - bottom_y, 0))
                        if skey not in seen_segs:
                            seen_segs.add(skey)
                            cell_cad_lines.append((round(x1 - start_x, 1), round(cy1 - bottom_y, 1), round(x2 - start_x, 1), round(cy2 - bottom_y, 1), skind))
                continue
            if (
                start_x - 30 <= min(x1, x2)
                and max(x1, x2) <= end_x + 30
                and bottom_y - 30 <= min(y1, y2)
                and max(y1, y2) <= top_y + 30
            ):
                skey = (round(x1 - start_x, 0), round(y1 - bottom_y, 0), round(x2 - start_x, 0), round(y2 - bottom_y, 0))
                if skey not in seen_segs:
                    seen_segs.add(skey)
                    cell_cad_lines.append((
                        round(x1 - start_x, 1),
                        round(y1 - bottom_y, 1),
                        round(x2 - start_x, 1),
                        round(y2 - bottom_y, 1),
                        skind,
                    ))

        cell_cad_texts = [
            {
                "text": r["text"],
                "dx": round(float(r["x"] - start_x), 1),
                "dy": round(float(r["y"] - bottom_y), 1),
                "x": round(float(r["x"]), 1),
                "y": round(float(r["y"]), 1),
                "kind": r["kind"],
            }
            for _, r in beam_df.iterrows()
        ]

        sections_data: Dict[str, Any] = {}
        for col_idx in range(len(col_bounds) - 1):
            s_start_x = col_bounds[col_idx]
            s_end_x = col_bounds[col_idx + 1]
            sec_df = beam_df[(beam_df["x"] >= s_start_x - 5) & (beam_df["x"] < s_end_x + 5)].sort_values(
                by="y", ascending=False
            )

            s_name = "ALL"
            sub_label = ""
            for _, r in sec_df[sec_df["kind"] == "TEXT"].iterrows():
                ry = float(r["y"])
                if bottom_y + (top_y - bottom_y) * 0.25 <= ry <= sec_hdr_upper_y:
                    m_sec = section_pattern.search(r["text"])
                    if m_sec and s_name == "ALL":
                        raw_sname = m_sec.group(1).upper().replace(" ", "")
                        if raw_sname in ("전단면", "전구간"):
                            s_name = "ALL(전단면)"
                        elif raw_sname in ("양단", "양단부"):
                            s_name = "BOTH(양단)"
                        elif raw_sname in ("중앙", "중앙부", "중간", "중간부", "MID"):
                            s_name = "CENTER"
                        elif raw_sname in ("단부", "좌단", "좌단부", "우단", "우단부", "외단", "외단부", "내단", "내단부"):
                            s_name = f"END({raw_sname})"
                        else:
                            s_name = raw_sname
                    m_sub = sub_sec_pattern.search(r["text"])
                    if m_sub and not sub_label:
                        sub_label = m_sub.group(1).upper()

            display_s_name = f"{s_name}({sub_label})" if (sub_label and sub_label not in s_name) else s_name
            unique_s_name = display_s_name
            if unique_s_name in sections_data:
                unique_s_name = f"{display_s_name}_{col_idx + 1}"

            rebar_zone_top_y = bottom_y + (top_y - bottom_y) * 0.35
            sizes_found = []
            combined_found = None
            for _, r in sec_df.iterrows():
                ry = float(r["y"])
                clean_t = r["text"].replace(",", "").strip()
                cm = combined_size_strict_re.match(clean_t)
                if cm and "D" not in clean_t.upper() and "@" not in clean_t:
                    w_cand = int(cm.group(1))
                    h_cand = int(cm.group(2))
                    if 150 <= w_cand <= 3500 and 200 <= h_cand <= 4500:
                        combined_found = (w_cand, h_cand, r)
                        break
                if ry > rebar_zone_top_y and ry < sec_hdr_upper_y:
                    sm = size_pattern.search(clean_t)
                    if sm:
                        val = int(sm.group(1).replace(",", ""))
                        if val % 10 == 0 and 150 <= val <= 4500:
                            sizes_found.append({
                                "val": val,
                                "x": float(r["x"]),
                                "y": ry,
                                "dy": round(ry - bottom_y, 0),
                                "text": r["text"],
                                "kind": r["kind"],
                                "orient": r.get("orient", "UNKNOWN"),
                            })

            if combined_found:
                bw, depth = combined_found[0], combined_found[1]
                bw_src = depth_src = {
                    "val": bw,
                    "x": float(combined_found[2]["x"]),
                    "y": float(combined_found[2]["y"]),
                    "dy": round(float(combined_found[2]["y"]) - bottom_y, 0),
                    "text": combined_found[2]["text"],
                    "kind": combined_found[2]["kind"],
                }
            elif len(sizes_found) >= 2:
                h_dims = [s for s in sizes_found if s["orient"] == "H"]
                v_dims = [s for s in sizes_found if s["orient"] == "V"]
                if h_dims and v_dims:
                    bw_src, depth_src = h_dims[0], v_dims[0]
                else:
                    sizes_sorted = sorted(sizes_found, key=lambda item: (-item["y"], -item["x"]))
                    bw_src, depth_src = sizes_sorted[0], sizes_sorted[1]
                bw, depth = bw_src["val"], depth_src["val"]
            elif shared_left_size is not None:
                bw, depth = shared_left_size["bw"], shared_left_size["depth"]
                bw_src = depth_src = shared_left_size
            elif len(sizes_found) == 1:
                bw = max(sizes_found[0]["val"], 150)
                depth = max(sizes_found[0]["val"], 200)
                bw_src = depth_src = sizes_found[0]
            else:
                bw, depth = 600, 600
                bw_src = depth_src = None

            bw = max(int(bw), 150)
            depth = max(int(depth), 200)

            top_bar_info: Optional[Dict[str, Any]] = None
            bot_bar_info: Optional[Dict[str, Any]] = None
            unassigned_main_bars: List[Dict[str, Any]] = []
            st_legs, st_dia, st_spacing = 2, 10, 250
            st_src = None
            extra_bars = []

            lower_h_lines = [d for d in cell_h_lines_dy if 20 < d < (top_y - bottom_y) * 0.65]
            rebar_table_top_dy = max(lower_h_lines) if len(lower_h_lines) >= 2 else None
            skin_bar_txt_re = re.compile(
                r"^\s*(?:[Xx×]\s*[:=\-–~]|SKIN|S\.?B\.?\s*[:=\-–~]|SIDE|WEB|표\s*피|복\s*부|측\s*면|보\s*조)",
                re.IGNORECASE,
            )

            for _, r in sec_df[sec_df["kind"] == "TEXT"].iterrows():
                txt = r["text"].strip()
                ry = float(r["y"])
                dy = ry - bottom_y
                if not is_left_header_layout and ry >= by - 60:
                    continue

                matched_lbl = ""
                for lbl in left_row_labels:
                    if abs(lbl["y"] - ry) < 95:
                        matched_lbl += " " + lbl["text"]

                if len(txt) > 14 and ("적용" in txt or "철근" in txt or "스터럽" in txt):
                    continue

                if skin_bar_txt_re.search(txt) or (
                    ("X" in txt.upper() or "×" in txt or "대각" in txt) and ("D" in txt.upper() or "@" in txt)
                ):
                    if not combined_size_strict_re.match(txt.replace(",", "").strip()):
                        extra_bars.append({
                            "text": txt,
                            "x": round(float(r["x"]), 1),
                            "y": round(ry, 1),
                            "dy": round(dy, 0),
                            "role": "SKIN BAR(표피/복부철근)",
                        })
                        continue

                st_match = stirrup_pattern.search(txt)
                if st_match and (lbl_st_re.search(matched_lbl) or dy < (top_y - bottom_y) * 0.52):
                    if st_src is None:
                        raw_legs = int(st_match.group(1)) if st_match.group(1) else 2
                        raw_st_dia = int(st_match.group(2))
                        raw_st_sp = int(st_match.group(3))
                        st_legs = max(raw_legs, 2) if raw_legs <= 0 else raw_legs
                        st_dia = _nearest_valid_bar(raw_st_dia, default=10)
                        st_spacing = max(raw_st_sp, 50)
                        st_src = {"text": txt, "x": round(float(r["x"]), 1), "y": round(ry, 1), "dy": round(dy, 0)}
                    continue

                main_matches = list(main_term_re.finditer(txt))
                if main_matches and dy < (top_y - bottom_y) * 0.55:
                    total_b_cnt = 0
                    all_layers: List[int] = []
                    dias_seen: List[int] = []
                    exact_area_sum = 0.0
                    for mm in main_matches:
                        parts_cnt = [max(int(p.strip()), 0) for p in mm.group(1).split("+") if p.strip().isdigit()]
                        term_cnt = sum(parts_cnt)
                        term_dia = _nearest_valid_bar(int(mm.group(2)), default=19)
                        total_b_cnt += term_cnt
                        if len(main_matches) == 1 and len(parts_cnt) >= 2:
                            all_layers.extend([c for c in parts_cnt if c > 0])
                        dias_seen.append(term_dia)
                        exact_area_sum += term_cnt * REBAR_AREA.get(term_dia, 286.5)

                    b_cnt = max(total_b_cnt, 1)
                    b_dia = dias_seen[0] if dias_seen else 19
                    t_layers = all_layers if (len(all_layers) >= 2 and sum(all_layers) == b_cnt) else None
                    is_mixed_dia = len(set(dias_seen)) >= 2

                    b_item = {
                        "count": b_cnt,
                        "dia": b_dia,
                        "exact_as": round(exact_area_sum, 2) if (is_mixed_dia and exact_area_sum > 0) else None,
                        "txt_layers": t_layers,
                        "text": txt,
                        "x": round(float(r["x"]), 1),
                        "y": round(ry, 1),
                        "dy": round(dy, 0),
                    }
                    is_above_rebar_table = rebar_table_top_dy is not None and dy > rebar_table_top_dy + 15.0
                    if lbl_skin_re.search(matched_lbl) or is_above_rebar_table:
                        extra_bars.append({**b_item, "role": "SKIN BAR(표피/복부철근)"})
                    elif lbl_top_re.search(matched_lbl) and top_bar_info is None:
                        top_bar_info = b_item
                    elif lbl_bot_re.search(matched_lbl) and bot_bar_info is None:
                        bot_bar_info = b_item
                    else:
                        unassigned_main_bars.append(b_item)

            for ub in unassigned_main_bars:
                if top_bar_info is None:
                    top_bar_info = ub
                elif bot_bar_info is None:
                    bot_bar_info = ub
                else:
                    extra_bars.append({**ub, "role": "SKIN BAR(복부근)"})

            if bot_bar_info is None and top_bar_info is not None:
                bot_bar_info = top_bar_info
            if top_bar_info is None and bot_bar_info is not None:
                top_bar_info = bot_bar_info

            if top_bar_info is None and bot_bar_info is None and st_src is None:
                continue

            top_count = max(int(top_bar_info["count"]), 1) if top_bar_info else 3
            bot_count = max(int(bot_bar_info["count"]), 1) if bot_bar_info else 3
            main_bar_val = _nearest_valid_bar(int(top_bar_info["dia"]), 19) if top_bar_info else 19
            bot_bar_val = _nearest_valid_bar(int(bot_bar_info["dia"]), main_bar_val) if bot_bar_info else main_bar_val

            col_dx0 = s_start_x - start_x
            col_dx1 = s_end_x - start_x
            col_circles = [
                (cdx, cdy, cr)
                for cdx, cdy, cr in cell_cad_circles
                if col_dx0 + 20 <= cdx <= col_dx1 - 20 and (top_y - bottom_y) * 0.25 <= cdy <= (top_y - bottom_y) * 0.96
            ]
            row_clusters: List[Dict[str, Any]] = []
            for cdx, cdy, _ in sorted(col_circles, key=lambda item: item[1]):
                if not row_clusters or abs(cdy - row_clusters[-1]["y_mean"]) > 18.0:
                    row_clusters.append({"y_vals": [cdy], "x_vals": [cdx], "y_mean": cdy})
                else:
                    rc = row_clusters[-1]
                    rc["y_vals"].append(cdy)
                    rc["x_vals"].append(cdx)
                    rc["y_mean"] = sum(rc["y_vals"]) / len(rc["y_vals"])

            dxf_top_layers: List[int] = []
            dxf_bot_layers: List[int] = []
            if len(row_clusters) >= 2:
                y_mid = (row_clusters[0]["y_mean"] + row_clusters[-1]["y_mean"]) / 2.0
                top_cls = sorted([rc for rc in row_clusters if rc["y_mean"] > y_mid], key=lambda item: -item["y_mean"])
                bot_cls = sorted([rc for rc in row_clusters if rc["y_mean"] <= y_mid], key=lambda item: item["y_mean"])
                dxf_top_layers = [len(rc["x_vals"]) for rc in top_cls]
                dxf_bot_layers = [len(rc["x_vals"]) for rc in bot_cls]

            w_ctc_est = max(float(bw) - 100.0 - 2.0 * float(st_dia) - float(main_bar_val), 40.0)
            s_ctc_est = max(3.6 * float(main_bar_val), float(main_bar_val) + 25.0)
            cad_l1_cap = max(int(w_ctc_est // s_ctc_est) + 1, 2)
            if len(dxf_top_layers) >= 2 and sum(dxf_top_layers) == top_count:
                cad_l1_cap = dxf_top_layers[0]
            elif len(dxf_bot_layers) >= 2 and sum(dxf_bot_layers) == bot_count:
                cad_l1_cap = dxf_bot_layers[0]

            def _resolve_bar_layers(
                total_cnt: int,
                dxf_lyrs: List[int],
                txt_lyrs: Optional[List[int]],
                l1_cap: int,
            ) -> List[int]:
                if txt_lyrs and sum(txt_lyrs) == total_cnt:
                    return list(txt_lyrs)
                if dxf_lyrs and sum(dxf_lyrs) == total_cnt:
                    return list(dxf_lyrs)
                if dxf_lyrs and len(dxf_lyrs) >= 2 and dxf_lyrs[0] < total_cnt:
                    l1_c = max(dxf_lyrs[0], 1)
                    out_l = []
                    rem_l = total_cnt
                    while rem_l > 0:
                        c_i = min(rem_l, l1_c)
                        out_l.append(c_i)
                        rem_l -= c_i
                    return out_l
                if total_cnt <= l1_cap:
                    return [int(total_cnt)]
                out_l = []
                rem_l = int(total_cnt)
                while rem_l > 0:
                    c_i = min(rem_l, l1_cap)
                    out_l.append(c_i)
                    rem_l -= c_i
                return out_l

            top_layers = _resolve_bar_layers(
                top_count, dxf_top_layers, top_bar_info.get("txt_layers") if top_bar_info else None, cad_l1_cap
            )
            bot_layers = _resolve_bar_layers(
                bot_count, dxf_bot_layers, bot_bar_info.get("txt_layers") if bot_bar_info else None, cad_l1_cap
            )
            top_layer_desc = (
                f" (1열 {top_layers[0]} + 2열 {top_layers[1]})"
                if len(top_layers) == 2
                else (f" ({'+'.join(str(x) for x in top_layers)})" if len(top_layers) > 2 else "")
            )
            bot_layer_desc = (
                f" (1열 {bot_layers[0]} + 2열 {bot_layers[1]})"
                if len(bot_layers) == 2
                else (f" ({'+'.join(str(x) for x in bot_layers)})" if len(bot_layers) > 2 else "")
            )

            evidence_rows = [
                {
                    "구분": "부재 부호 (Header)",
                    "DXF 원본 텍스트": full_header_str,
                    "CAD 원본 좌표 (X, Y)": f"({bx:.0f}, {by:.0f})",
                    "셀 내 높이 (dy)": f"{by - bottom_y:.0f}",
                    "파싱 반영 결과": beam_name,
                },
                {
                    "구분": "단면 위치 (Zone)",
                    "DXF 원본 텍스트": unique_s_name,
                    "CAD 원본 좌표 (X, Y)": f"X={s_start_x:.0f}~{s_end_x:.0f}",
                    "셀 내 높이 (dy)": "단면 상단 구분",
                    "파싱 반영 결과": unique_s_name,
                },
                {
                    "구분": "보 폭 (bw)",
                    "DXF 원본 텍스트": f"{bw_src['kind']}: {bw_src['text']}" if bw_src else "기본값",
                    "CAD 원본 좌표 (X, Y)": f"({bw_src['x']:.0f}, {bw_src['y']:.0f})" if bw_src else "-",
                    "셀 내 높이 (dy)": f"{bw_src['dy']:.0f} (단면 상단 수평치수)" if bw_src else "-",
                    "파싱 반영 결과": f"{bw:.0f} mm",
                },
                {
                    "구분": "보 춤 (H)",
                    "DXF 원본 텍스트": f"{depth_src['kind']}: {depth_src['text']}" if depth_src else "기본값",
                    "CAD 원본 좌표 (X, Y)": f"({depth_src['x']:.0f}, {depth_src['y']:.0f})" if depth_src else "-",
                    "셀 내 높이 (dy)": f"{depth_src['dy']:.0f} (단면 좌측 수직치수)" if depth_src else "-",
                    "파싱 반영 결과": f"{depth:.0f} mm",
                },
                {
                    "구분": "상부 주근 (TOP BAR)",
                    "DXF 원본 텍스트": top_bar_info["text"] if top_bar_info else "-",
                    "CAD 원본 좌표 (X, Y)": f"({top_bar_info['x']:.0f}, {top_bar_info['y']:.0f})" if top_bar_info else "-",
                    "셀 내 높이 (dy)": f"{top_bar_info['dy']:.0f} (상부근 행)" if top_bar_info else "-",
                    "파싱 반영 결과": f"{top_count}-D{main_bar_val}{top_layer_desc}",
                },
                {
                    "구분": "하부 주근 (BOT BAR)",
                    "DXF 원본 텍스트": bot_bar_info["text"] if bot_bar_info else "-",
                    "CAD 원본 좌표 (X, Y)": f"({bot_bar_info['x']:.0f}, {bot_bar_info['y']:.0f})" if bot_bar_info else "-",
                    "셀 내 높이 (dy)": f"{bot_bar_info['dy']:.0f} (하부근 행)" if bot_bar_info else "-",
                    "파싱 반영 결과": f"{bot_count}-D{bot_bar_val}{bot_layer_desc}",
                },
                {
                    "구분": "전단 스터럽 (늑근/STIRRUP)",
                    "DXF 원본 텍스트": st_src["text"] if st_src else "-",
                    "CAD 원본 좌표 (X, Y)": f"({st_src['x']:.0f}, {st_src['y']:.0f})" if st_src else "-",
                    "셀 내 높이 (dy)": f"{st_src['dy']:.0f} (늑근/STIRRUP 행)" if st_src else "-",
                    "파싱 반영 결과": f"{st_legs}-D{st_dia}@{st_spacing:.0f}",
                },
            ]
            if extra_bars:
                evidence_rows.append({
                    "구분": "SKIN BAR / 복부·보조근",
                    "DXF 원본 텍스트": ", ".join(eb["text"] for eb in extra_bars),
                    "CAD 원본 좌표 (X, Y)": f"({extra_bars[0]['x']:.0f}, {extra_bars[0]['y']:.0f})",
                    "셀 내 높이 (dy)": f"{extra_bars[0]['dy']:.0f} ({extra_bars[0].get('role', '보조근')})",
                    "파싱 반영 결과": ", ".join(eb["text"] for eb in extra_bars),
                })

            sections_data[unique_s_name] = {
                "bw": float(bw),
                "depth": float(depth),
                "main_bar_idx": BAR_LIST.index(main_bar_val) if main_bar_val in BAR_LIST else BAR_LIST.index(19),
                "top_dia": int(main_bar_val),
                "bot_dia": int(bot_bar_val),
                "top_count": int(top_count),
                "bot_count": int(bot_count),
                "top_exact_as": top_bar_info.get("exact_as") if top_bar_info else None,
                "bot_exact_as": bot_bar_info.get("exact_as") if bot_bar_info else None,
                "top_layers": top_layers,
                "bot_layers": bot_layers,
                "st_legs": int(st_legs),
                "st_dia": int(st_dia),
                "st_spacing": float(st_spacing),
                "extra_bars": [eb["text"] for eb in extra_bars],
                "raw_texts": sec_df["text"].tolist(),
                "evidence_rows": evidence_rows,
                "col_dx_range": (round(s_start_x - start_x, 1), round(s_end_x - start_x, 1)),
                "cell_meta": {
                    "start_x": round(start_x, 1),
                    "end_x": round(end_x, 1),
                    "bottom_y": round(bottom_y, 1),
                    "top_y": round(top_y, 1),
                    "width": round(end_x - start_x, 1),
                    "height": round(top_y - bottom_y, 1),
                    "header_dy": round(by - bottom_y, 1),
                    "h_lines_dy": cell_h_lines_dy,
                    "left_labels": left_row_labels,
                    "inner_dividers_dx": inner_dividers_dx,
                    "cad_lines": cell_cad_lines,
                    "cad_circles": cell_cad_circles,
                    "cad_texts": cell_cad_texts,
                },
            }
        if sections_data:
            beam_data[beam_name] = sections_data
    return beam_data, df


@st.cache_data(show_spinner=False)
def cached_parse_dxf(file_bytes: bytes, file_name: str, schema_ver: int = 14) -> Tuple[Dict[str, Any], int]:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".dxf") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    try:
        beams, df = parse_dxf_table(tmp_path)
        return beams, len(df)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def split_floor_and_beam(full_name: str) -> Tuple[str, str]:
    """층/동 표기와 보 부호를 분리 (중복 구분자 '(#2)' 오인식 방지)."""
    s = full_name.strip()
    dup_suffix = ""
    m_dup = re.match(r"^(.*?)\s*(\(#\d+\))$", s)
    if m_dup:
        s_core = m_dup.group(1).strip()
        dup_suffix = f" {m_dup.group(2)}"
    else:
        s_core = s

    m_dong = re.match(r"^(\S+)\s+\(([^#)][^)]*)\)(.*)$", s_core)
    if m_dong:
        return m_dong.group(2), f"{s_core}{dup_suffix}"

    s_first = s_core.split(",")[0].strip() if "," in s_core else s_core
    parts = s_first.split()
    if len(parts) >= 2:
        mark_part = s_core if "," in s_core else " ".join(parts[1:])
        return parts[0], f"{mark_part}{dup_suffix}"

    m_fl_attached = re.match(
        r"^(-?\d+F?|B\d+F?)(RWG\d+.*|RWB\d+.*|RHG\d+.*|RHB\d+.*|RTG\d+.*|RTB\d+.*|RG\d+.*|RB\d+.*|TG\d+.*|TB\d+.*|HG\d+.*|HB\d+.*|WG\d+.*|WB\d+.*|CG\d+.*|CB\d+.*|SG\d+.*|SB\d+.*|FG\d+.*|FB\d+.*|MG\d+.*|MB\d+.*|G\d+.*|B\d+.*)$",
        s_first,
        re.IGNORECASE,
    )
    if m_fl_attached:
        fl_tok = m_fl_attached.group(1)
        if fl_tok.isdigit():
            return f"{fl_tok}층", f"{s_core}{dup_suffix}"
        return fl_tok, f"{s_core}{dup_suffix}"

    m_roof = re.match(
        r"^R(TG\d+.*|TB\d+.*|HG\d+.*|HB\d+.*|WG\d+.*|WB\d+.*|G\d+.*|B\d+.*)$",
        s_first,
        re.IGNORECASE,
    )
    if m_roof:
        return "R", f"{s_core}{dup_suffix}"
    return "공통", f"{s_core}{dup_suffix}"
