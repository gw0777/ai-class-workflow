#!/usr/bin/env python3
"""슬라이드 JSON 하나로 편집 가능한 PPTX(16:9)와 미리캔버스용 원고(.md)를 만든다.

사용: python build_deck.py out/T01/07_slides/W01.json   -> 같은 폴더에 W01.pptx, W01_miricanvas.md
JSON: {"course": "...", "title": "...", "subtitle": "...", "accent": "#1F5FA8", "slides": [ ... ]}
slide 공통: title(필수), notes(필수, 교수 원고), sources(["S01"])
layout별:  bullets {"bullets": [..최대 5]}       two {"left": {"head","items"}, "right": {...}}
           table {"table": [[머리행],[행]..]}    flow {"steps": [..2~5]}
           big {"text": "한 문장"}               image {"image": "경로", "alt": "대체텍스트(필수)", "bullets": []}
본문은 24pt 이상이며 넘칠 양이면 줄이지 않고 오류로 알린다. 슬라이드를 나누거나 문장을 줄인다.
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

FONT = "맑은 고딕"
INK, SUB, PALE = RGBColor(0x1B, 0x24, 0x30), RGBColor(0x5A, 0x66, 0x75), RGBColor(0xF1, 0xF4, 0xF8)
WHITE = RGBColor(255, 255, 255)
W, H = Inches(13.333), Inches(7.5)
LAYOUTS = {"bullets", "two", "table", "flow", "big", "image"}


class DeckError(ValueError):
    pass


def lines_needed(text: str, width: int, pt: float) -> int:
    """한글 1em, 라틴 0.55em으로 보고 줄 수를 넉넉하게 추정한다."""
    em = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else 0.55 for c in text)
    per_line = max(1.0, Emu(width).pt / pt * 0.94)
    return max(1, int(-(-em // per_line)))


def write(shape, paras, pt, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, gap=8, where=""):
    paras = [str(p) for p in paras]
    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    inner_w = shape.width - tf.margin_left - tf.margin_right
    need = sum(lines_needed(p, inner_w, pt) * pt * 1.25 + gap for p in paras)
    if need > Emu(shape.height).pt:
        raise DeckError(f"{where}: 글이 칸을 넘침({need:.0f}pt > {Emu(shape.height).pt:.0f}pt). 나누거나 줄이세요: {paras[0][:30]}")
    for i, text in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment, p.space_after = align, Pt(gap)
        r = p.add_run()
        r.text = text
        r.font.size, r.font.bold, r.font.name = Pt(pt), bold, FONT
        r.font.color.rgb = color
        ea = r._r.get_or_add_rPr().makeelement(qn("a:ea"), {"typeface": FONT})
        r._r.get_or_add_rPr().append(ea)


def box(slide, x, y, w, h, fill=None, shape=MSO_SHAPE.RECTANGLE):
    if fill is None:
        return slide.shapes.add_textbox(x, y, w, h)
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def add_table(slide, rows, accent, where):
    cols = len(rows[0])
    if any(len(r) != cols for r in rows):
        raise DeckError(f"{where}: 표의 열 수가 행마다 다름")
    top, width = Inches(1.75), W - Inches(1.4)
    cw = width // cols
    heights = [max(lines_needed(str(c), cw - Inches(0.24), 24) for c in r) * 24 * 1.25 + 14 for r in rows]
    if sum(heights) > Emu(Inches(4.95)).pt:
        raise DeckError(f"{where}: 표가 화면을 넘침. 행을 나누세요")
    t = slide.shapes.add_table(len(rows), cols, Inches(0.7), top, width, Pt(sum(heights))).table
    for i, row in enumerate(rows):
        t.rows[i].height = Pt(heights[i])
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = accent if i == 0 else (PALE if i % 2 else WHITE)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left = c.margin_right = Inches(0.12)
            p = c.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = str(val)
            r.font.size, r.font.name, r.font.bold = Pt(24), FONT, i == 0
            r.font.color.rgb = WHITE if i == 0 else INK


def add_slide(prs, s, n, accent, base: Path):
    where = f"슬라이드 {n}"
    kind = s.get("layout", "bullets")
    if kind not in LAYOUTS:
        raise DeckError(f"{where}: 모르는 layout {kind}")
    if not s.get("title") or not (s.get("notes") or "").strip():
        raise DeckError(f"{where}: title과 notes(교수 원고)가 필요")
    sl = prs.slides.add_slide(prs.slide_layouts[5])  # 제목 자리표시자: 화면낭독기 탐색용
    x, y, w = Inches(0.7), Inches(1.75), W - Inches(1.4)
    box(sl, 0, 0, Inches(0.22), H, accent)
    t = sl.shapes.title
    t.left, t.top, t.width, t.height = x, Inches(0.4), w, Inches(1.1)
    write(t, [s["title"]], 32, bold=True, anchor=MSO_ANCHOR.MIDDLE, gap=0, where=where)
    if kind == "bullets":
        if not 1 <= len(s["bullets"]) <= 5:
            raise DeckError(f"{where}: 항목은 1~5개")
        write(box(sl, x, y, w, Inches(4.95)), ["•  " + b for b in s["bullets"]], 26, gap=14, where=where)
    elif kind == "two":
        half = (w - Inches(0.4)) // 2
        for k, side in enumerate(("left", "right")):
            bx = x + k * (half + Inches(0.4))
            write(box(sl, bx, y, half, Inches(0.75), accent), [s[side]["head"]], 24, WHITE, True, anchor=MSO_ANCHOR.MIDDLE, gap=0, where=where)
            write(box(sl, bx, y + Inches(0.75), half, Inches(4.2), PALE), ["•  " + b for b in s[side]["items"]], 24, gap=10, where=where)
    elif kind == "table":
        add_table(sl, s["table"], accent, where)
    elif kind == "flow":
        steps = s["steps"]
        if not 2 <= len(steps) <= 5:
            raise DeckError(f"{where}: 단계는 2~5개")
        h = (Inches(4.95) - Inches(0.18) * (len(steps) - 1)) // len(steps)
        for k, step in enumerate(steps):
            by = y + k * (h + Inches(0.18))
            write(box(sl, x, by, Inches(0.8), h, accent), [str(k + 1)], 26, WHITE, True, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, 0, where)
            write(box(sl, x + Inches(0.8), by, w - Inches(0.8), h, PALE), [step], 24, anchor=MSO_ANCHOR.MIDDLE, gap=0, where=where)
    elif kind == "big":
        write(box(sl, x, y, w, Inches(4.6), PALE), [s["text"]], 40, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, gap=0, where=where)
    elif kind == "image":
        if not (s.get("alt") or "").strip():
            raise DeckError(f"{where}: 그림에 alt 필요")
        half = (w - Inches(0.4)) // 2
        items = s.get("bullets") or []
        maxw, maxh = (half if items else w), Inches(4.95)
        pic = sl.shapes.add_picture(str(base / s["image"]), x, y)
        k = min(maxw / pic.width, maxh / pic.height)
        pic.width, pic.height = int(pic.width * k), int(pic.height * k)
        pic._element.nvPicPr.cNvPr.set("descr", s["alt"])
        if items:
            write(box(sl, x + half + Inches(0.4), y, half, Inches(4.95)), ["•  " + b for b in items], 24, gap=12, where=where)
    foot = "근거 " + ", ".join(s["sources"]) if s.get("sources") else ""
    write(box(sl, x, Inches(6.9), Inches(10.5), Inches(0.45)), [foot or " "], 14, SUB, gap=0, where=where)
    write(box(sl, W - Inches(1.5), Inches(6.9), Inches(0.9), Inches(0.45)), [str(n)], 14, SUB, align=PP_ALIGN.RIGHT, gap=0, where=where)
    sl.notes_slide.notes_text_frame.text = s["notes"]


def build(src: Path) -> tuple[Path, Path]:
    d = json.loads(src.read_text(encoding="utf-8"))
    accent = RGBColor.from_string(d.get("accent", "#1F5FA8").lstrip("#"))
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    prs.core_properties.title = d["title"]
    cover = prs.slides.add_slide(prs.slide_layouts[5])
    box_bg = cover.background.fill
    box_bg.solid()
    box_bg.fore_color.rgb = accent
    t = cover.shapes.title
    t.left, t.top, t.width, t.height = Inches(0.9), Inches(2.2), W - Inches(1.8), Inches(2.1)
    write(t, [d["title"]], 48, WHITE, True, anchor=MSO_ANCHOR.BOTTOM, gap=0, where="표지")
    write(box(cover, Inches(0.9), Inches(1.1), W - Inches(1.8), Inches(0.8)), [d["course"]], 24, WHITE, gap=0, where="표지")
    write(box(cover, Inches(0.9), Inches(4.5), W - Inches(1.8), Inches(1.3)), [d.get("subtitle") or " "], 26, WHITE, gap=0, where="표지")
    for n, s in enumerate(d["slides"], 2):
        add_slide(prs, s, n, accent, src.parent)
    out = src.with_suffix(".pptx")
    prs.save(out)
    md = src.with_name(src.stem + "_miricanvas.md")
    md.write_text(manuscript(d), encoding="utf-8")
    return out, md


def manuscript(d: dict) -> str:
    """미리캔버스 템플릿에 넣을 원고. 발표자 원고(notes)는 넣지 않는다."""
    out = [f"# {d['title']}", "", d["course"], d.get("subtitle", ""), ""]
    for n, s in enumerate(d["slides"], 2):
        out += [f"## {n}. {s['title']}"]
        k = s.get("layout", "bullets")
        if k == "two":
            for side in ("left", "right"):
                out += [f"**{s[side]['head']}**", *(f"- {i}" for i in s[side]["items"])]
        elif k == "table":
            head, *body = s["table"]
            out += ["| " + " | ".join(map(str, head)) + " |", "|" + "---|" * len(head)]
            out += ["| " + " | ".join(map(str, r)) + " |" for r in body]
        elif k == "flow":
            out += [f"{i}. {x}" for i, x in enumerate(s["steps"], 1)]
        elif k == "big":
            out += [s["text"]]
        else:
            if k == "image":
                out += [f"(그림: {s['alt']})"]
            out += [f"- {b}" for b in s.get("bullets") or []]
        if s.get("sources"):
            out += [f"근거: {', '.join(s['sources'])}"]
        out += [""]
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        for p in build(Path(sys.argv[1])):
            print(p)
    except DeckError as e:
        sys.exit(f"ERROR {e}")
