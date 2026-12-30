#!/usr/bin/env python3
"""보치아 코트 디자인으로 발표용 PPTX를 만든다. 입력은 build_deck.py와 같은 W01.json이다.

사용: python build_pro_deck.py W01.json --theme T01 -o W01_pro.pptx [--font "맑은 고딕"] [--images 폴더]
      미리캔버스에 올릴 파일에는 --font Pretendard --wrap-fonts 폴더 를 더한다.
      python build_pro_deck.py --master -o master.pptx [--font Pretendard]   # 미리캔버스에 등록할 배치 견본
과목을 늘릴 때는 THEMES에 색 한 줄을, 주차를 늘릴 때는 JSON 하나를 더한다. 배치 코드는 고치지 않는다.

두 칸 비교에서 "strong"은 색을 칠할 쪽이다: right(기본), left, both. 글 속 줄바꿈(\\n)은 그대로 지킨다.
layout은 build_deck.py의 여섯 가지에 다음을 더 받는다. 원고에 "pro" 값을 적으면 그 배치를 쓴다.
  goals(목표 3개)  columns(순서가 없는 3~4칸, steps를 읽음)  cards(항목 4개)  closing(마무리)
  panels(그림 4장) {"panels": [{"image", "alt", "text"}]}  venn {"venn": [왼쪽, 겹침, 오른쪽, 아래 문장]}
  observe {"observe": {"left": {"head","items"}, "right": {...}}}
본문은 24pt 이상이다. 칸을 넘칠 양이면 글자를 줄이지 않고 오류로 알린다.
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import sys
import zlib
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from build_deck import DeckError, lines_needed as estimate_lines

# (진한 색, 중간 색, 옅은 색). 흰 글자와 진한 색, 진한 글자와 옅은 색의 명암비는 모두 7:1 이상이다(test_kit.py).
THEMES = {
    "T01": ("2C3A8C", "AEB7E6", "EDEFFA"),
    "T02": ("0B5358", "9CCBC9", "E5F2F1"),
    "T03": ("74285A", "DBAFCB", "F8ECF3"),
    "T04": ("1E5637", "A6CDB4", "E8F3EC"),
    "T05": ("8A3216", "EBB7A2", "FBEDE7"),
}
MASTER_THEME = "T02"
INK, GRAY, LINE, MIST, WHITE, BALL = "17211F", "56625F", "D5DBDA", "F3F5F5", "FFFFFF", "FFC83D"
L, C, T, M = PP_ALIGN.LEFT, PP_ALIGN.CENTER, MSO_ANCHOR.TOP, MSO_ANCHOR.MIDDLE
X0, X1, Y0, Y1 = 0.7, 12.63, 1.95, 6.65  # 본문 영역(인치)
BW, BH = X1 - X0, Y1 - Y0


def blank_png(w=464, h=396):
    """그림 자리를 알리는 회색 그림(견본용)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = (b"\0" + b"\xdd\xe3\xe2" * w) * h
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


BLANK = blank_png()
WRAP_FONTS: Path | None = None


def rgb(h):
    return RGBColor.from_string(h)


class Page:
    """슬라이드 한 장. 좌표는 모두 인치다."""

    def __init__(self, prs, theme, font, where, bg=WHITE):
        self.s = prs.slides.add_slide(prs.slide_layouts[5])  # 제목 자리표시자: 화면낭독기 탐색용
        self.p, self.m, self.t = theme
        self.font, self.where = font, where
        f = self.s.background.fill
        f.solid()
        f.fore_color.rgb = rgb(bg)

    def shape(self, kind, x, y, w, h, fill=None, line=None, lw=1.5, radius=None):
        s = self.s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
        flat(s)
        if fill:
            s.fill.solid()
            s.fill.fore_color.rgb = rgb(fill)
        else:
            s.fill.background()
        if line:
            s.line.color.rgb, s.line.width = rgb(line), Pt(lw)
        else:
            s.line.fill.background()
        if radius is not None:
            s.adjustments[0] = min(0.5, radius / min(w, h))
        return s

    def card(self, x, y, w, h, fill, line=None):
        return self.shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, line, radius=0.14)

    def ball(self, cx, cy, d, fill, line=None, lw=1.5):
        return self.shape(MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, fill, line, lw)

    def seg(self, x1, y1, x2, y2, color, lw=1.5, arrow=False):
        c = self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *(Inches(v) for v in (x1, y1, x2, y2)))
        flat(c)
        c.line.color.rgb, c.line.width = rgb(color), Pt(lw)
        if arrow:
            ln = c.line._get_or_add_ln()
            ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
        return c

    def text(self, text, x, y, w, h, pt, color=INK, bold=False, align=L, anchor=T, box=None):
        b = box or self.s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        b.left, b.top, b.width, b.height = (Inches(v) for v in (x, y, w, h))
        tf = b.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        paras = str(text).split("\n")
        need = sum(lines_needed(q, b.width, pt) for q in paras) * pt * 1.22
        if need > Emu(b.height).pt + 1:
            raise DeckError(f"{self.where}: 글이 칸을 넘침({need:.0f}pt > {Emu(b.height).pt:.0f}pt). 나누거나 줄이세요: {text[:30]}")
        inner = b.width / 914400
        for i, q in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment, para.line_spacing = align, 1.12
            para._p.get_or_add_pPr().set("eaLnBrk", "0")  # 한글 낱말이 줄 끝에서 잘리지 않게
            write_lines(para, wrap(q, inner, pt, bold), pt, color, bold, self.font)
        return b

    def number(self, n, cx, cy, d=0.62, fill=None, color=WHITE):
        s = self.ball(cx, cy, d, fill or self.p)
        self.text(n, cx - d / 2, cy - d / 2, d, d, 22, color, True, C, M, box=s)

    def jack(self, cx, cy, k=1.0, dark=False):
        """표식: 표적공(흰 공) 곁에 모인 공. 모든 쪽 같은 자리에 둔다."""
        self.ball(cx, cy, 0.34 * k, WHITE, WHITE if dark else self.p, 2 * k)
        self.ball(cx + 0.36 * k, cy - 0.17 * k, 0.34 * k, BALL)
        self.ball(cx + 0.33 * k, cy + 0.22 * k, 0.34 * k, self.m if dark else self.p)

    def head(self, course, title, n, sources=None, dark=False):
        fg, sub = (WHITE, self.m) if dark else (INK, self.p)
        self.text(course, X0, 0.45, 9.5, 0.32, 15, sub, True)
        self.text(title, X0, 0.84, 11.0, 0.85, 34, fg, True, L, M, box=self.s.shapes.title)
        self.jack(12.12, 0.82, dark=dark)
        self.foot(n, sources, dark)

    def foot(self, n, sources=None, dark=False):
        c = self.m if dark else GRAY
        if sources:
            self.text("근거 " + ", ".join(sources), X0, 6.88, 9.5, 0.32, 14, c)
        self.text(n, 11.63, 6.88, 1.0, 0.32, 14, c, align=PP_ALIGN.RIGHT)

    def court(self, x, y, w, h, color):
        """보치아 코트(폭 6m, 길이 12.5m)의 축소도: 투구 구역 6칸, V자 선, 십자 표시."""
        u = w / 6
        self.shape(MSO_SHAPE.RECTANGLE, x, y, w, h, line=color, lw=2)
        top = y + h - 2.5 * u
        self.seg(x, top, x + w, top, color, 2)
        for i in range(1, 6):
            self.seg(x + i * u, top, x + i * u, y + h, color, 2)
        self.seg(x, top - 3 * u, x + w / 2, top - 1.5 * u, color, 2)
        self.seg(x + w / 2, top - 1.5 * u, x + w, top - 3 * u, color, 2)
        cy = top - 5 * u
        self.seg(x + w / 2 - .14, cy, x + w / 2 + .14, cy, color, 2)
        self.seg(x + w / 2, cy - .14, x + w / 2, cy + .14, color, 2)


def flat(shape):
    """테마가 도형에 붙이는 그림자를 뺀다."""
    shape._element.find(qn("p:style")).find(qn("a:effectRef")).set("idx", "0")


def wrap(text, width, pt, bold):
    """미리캔버스는 한글을 낱말 중간에서 끊는다. --wrap-fonts를 주면 실제 글꼴 폭으로 띄어쓰기에서 줄을 나눠 둔다."""
    if not WRAP_FONTS:
        return [text]
    from PIL import ImageFont

    face = ImageFont.truetype(str(WRAP_FONTS / f"Pretendard-{'Bold' if bold else 'Regular'}.ttf"), 200)
    limit = width * 72 / pt * 200 * 0.96
    if face.getlength(text) <= limit:
        return [text]
    lines = [""]
    for word in text.split(" "):
        trial = f"{lines[-1]} {word}".strip()
        if lines[-1] and face.getlength(trial) > limit:
            lines.append(word)
        else:
            lines[-1] = trial
    return lines


def lines_needed(text, width, pt):
    """글꼴 파일이 있으면 실제로 나뉜 줄 수, 없으면 넉넉하게 어림한 줄 수."""
    return len(wrap(text, width / 914400, pt, True)) if WRAP_FONTS else estimate_lines(text, width, pt)


def write_lines(para, lines, pt, color, bold, font):
    for i, line in enumerate(lines):
        if i:
            para.add_line_break()
        style(para.add_run(), line, pt, color, bold, font)


def style(r, text, pt, color, bold, font):
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(pt), bold, font
    r.font.color.rgb = rgb(color)
    pr = r._r.get_or_add_rPr()
    pr.append(pr.makeelement(qn("a:ea"), {"typeface": font}))


def split_head(s):
    """'공간: 세 구역에서 고른다' -> ('공간', '세 구역에서 고른다'). 짧은 머리말이 없으면 ('', 원문)."""
    a, sep, b = s.partition(": ")
    return (a, b) if sep and len(a) <= 8 and b else ("", s)


def split_all(items):
    """절반이 넘는 항목에 머리말이 있을 때만 나눈다. 한두 항목만 모양이 달라지지 않게 한다."""
    pairs = [split_head(i) for i in items]
    if sum(bool(h) for h, _ in pairs) * 2 > len(items):
        return pairs
    return [("", i) for i in items]


def fit(texts, w, h, sizes, bold=1.0):
    """모든 글이 칸 높이의 4분의 3 안에 드는 가장 큰 크기. 없으면 가장 작은 크기."""
    for pt in sizes:
        if all(sum(lines_needed(q, Inches(w), pt * bold) for q in t.split("\n")) * pt * 1.22 <= h * 72 * 0.75 for t in texts):
            return pt
    return sizes[-1]


def rows(p, items, dark=False, numbered=True):
    """3~5개 항목을 가로 줄로. 머리말이 있으면 왼쪽에 굵게 둔다."""
    n, gap = len(items), 0.18
    h = min(1.42, (BH - gap * (n - 1)) / n)
    for i, (hd, it) in enumerate(split_all(items)):
        y = Y0 + i * (h + gap)
        p.card(X0, y, BW, h, WHITE if dark else p.t)
        if numbered:
            p.number(i + 1, X0 + 0.62, y + h / 2)
        else:
            p.ball(X0 + 0.62, y + h / 2, 0.3, BALL)
        if hd:
            p.text(hd, X0 + 1.25, y, 2.2, h, 24, p.p, True, L, M)
            p.text(it, X0 + 3.5, y, BW - 3.9, h, 24, INK, False, L, M)
        else:
            p.text(it, X0 + 1.25, y, BW - 1.65, h, 26 if n < 5 else 24, INK, False, L, M)


def goals(p, items):
    columns(p, items, strong=True)


def columns(p, items, strong=False):
    """순서가 없는 나란한 칸. 화살표를 그리지 않는다."""
    n, gap = len(items), 0.3
    w = (BW - gap * (n - 1)) / n
    pairs = split_all(items)
    pt = fit([b for _, b in pairs], w - 0.6, 2.2 if pairs[0][0] else 3.0, (30, 28, 26, 24) if n < 4 else (26, 24))
    for i, (hd, body) in enumerate(pairs):
        x = X0 + i * (w + gap)
        p.card(x, Y0, w, BH, p.t)
        p.number(i + 1, x + 0.72, Y0 + 0.78, 0.86)
        y = Y0 + 1.5
        if hd:
            p.text(hd, x + 0.32, y, w - 0.6, 0.6, 30 if n < 4 else 26, p.p, True)
            y += 0.75
        p.text(body, x + 0.32, y, w - 0.6, Y1 - y - 0.2, pt, INK, strong)


def cards(p, items):
    w, h = (BW - 0.3) / 2, (BH - 0.3) / 2
    pairs = split_all(items)
    pt = fit([b for _, b in pairs], w - 1.45, h - 0.5 - (0.6 if pairs[0][0] else 0), (28, 26, 24))
    for i, (hd, body) in enumerate(pairs):
        x, y = X0 + (i % 2) * (w + 0.3), Y0 + (i // 2) * (h + 0.3)
        p.card(x, y, w, h, p.t)
        if hd:
            p.number(i + 1, x + 0.62, y + 0.62)
            p.text(hd, x + 1.15, y + 0.33, w - 1.45, 0.58, 28, p.p, True, L, M)
            p.text(body, x + 1.15, y + 1.0, w - 1.45, h - 1.12, pt)
        else:
            p.number(i + 1, x + 0.62, y + h / 2)
            p.text(body, x + 1.15, y + 0.15, w - 1.45, h - 0.3, pt, INK, False, L, M)


def flow(p, items):
    n = len(items)
    pairs = split_all(items)
    if n >= 5 or n == 2:  # 세로 흐름: 공을 잇는 선이 순서를 보인다
        step = BH / n
        p.seg(X0 + 0.36, Y0 + step / 2, X0 + 0.36, Y1 - step / 2, p.m, 4)
        for i, (hd, body) in enumerate(pairs):
            y = Y0 + i * step
            p.number(i + 1, X0 + 0.36, y + step / 2, 0.72)
            p.card(X0 + 1.05, y + 0.07, BW - 1.05, step - 0.14, p.t)
            if hd:
                p.text(hd, X0 + 1.4, y + 0.07, 2.2, step - 0.14, 24, p.p, True, L, M)
                p.text(body, X0 + 3.7, y + 0.07, BW - 4.0, step - 0.14, 24, INK, False, L, M)
            else:
                p.text(body, X0 + 1.4, y + 0.07, BW - 1.7, step - 0.14, 24, INK, False, L, M)
        return
    gap = 0.3
    w = (BW - gap * (n - 1)) / n
    cy, top, iw = Y0 + 0.45, Y0 + 1.15, w - 0.5
    pt = fit([b for _, b in pairs], iw, 2.3 if pairs[0][0] else 3.1, (30, 28, 26, 24) if n < 4 else (26, 24))
    for i, (hd, body) in enumerate(pairs):
        x = X0 + i * (w + gap)
        if i < n - 1:
            p.seg(x + 1.0, cy, x + w + gap - 0.1, cy, p.p, 3, arrow=True)
        p.number(i + 1, x + 0.45, cy, 0.86)
        p.card(x, top, w, Y1 - top, p.t)
        y = top + 0.28
        if hd:
            p.text(hd, x + 0.25, y, iw, 0.6, 30 if n < 4 else 26, p.p, True)
            y += 0.75
        p.text(body, x + 0.25, y, iw, Y1 - y - 0.12, pt)


def column(p, x, w, side, strong):
    head_fill, fill = (p.p, p.t) if strong else (GRAY, MIST)
    p.card(x, Y0, w, BH, fill)
    s = p.card(x + 0.28, Y0 + 0.28, w - 0.56, 0.72, head_fill)
    p.text(side["head"], x + 0.28, Y0 + 0.28, w - 0.56, 0.72, 25, WHITE, True, C, M, box=s)
    items = side["items"]
    # 줄 수에 맞춰 높이를 잡고 남는 자리를 고르게 나눈다
    hs = [lines_needed(it, Inches(w - 1.15), 25) * 25 * 1.22 / 72 + 0.04 for it in items]
    gap = min(0.62, (BH - 1.4 - sum(hs)) / len(items))
    if gap < 0.08:
        raise DeckError(f"{p.where}: 비교 칸이 넘침. 항목을 줄이세요: {side['head']}")
    y = Y0 + 1.28
    for it, h in zip(items, hs):
        p.ball(x + 0.52, y + 0.22, 0.2, head_fill)
        p.text(it, x + 0.85, y, w - 1.15, h, 25)
        y += h + gap


def two(p, left, right, strong="right"):
    w = (BW - 0.35) / 2
    column(p, X0, w, left, strong in ("left", "both"))
    column(p, X0 + w + 0.35, w, right, strong in ("right", "both"))


def table(p, data):
    cols = len(data[0])
    if any(len(r) != cols for r in data):
        raise DeckError(f"{p.where}: 표의 열 수가 행마다 다름")
    # 열 너비는 가장 긴 칸의 길이를 따르되 한 열이 너무 좁아지지 않게 한다
    want = [max(6, min(20, max(len(str(r[j])) for r in data))) for j in range(cols)]
    cw = [BW * v / sum(want) for v in want]
    hs = [max(lines_needed(str(c), Inches(cw[j] - 0.4), 24) for j, c in enumerate(r)) * 24 * 1.22 + 20 for r in data]
    room = Emu(Inches(BH)).pt
    if sum(hs) > room:
        raise DeckError(f"{p.where}: 표가 화면을 넘침({sum(hs):.0f}pt > {room:.0f}pt). 행을 나누세요")
    extra = min(26, (room - sum(hs)) / len(hs))
    hs = [h + extra for h in hs]
    gf = p.s.shapes.add_table(len(data), cols, Inches(X0), Inches(Y0), Inches(BW), Pt(sum(hs)))
    t = gf.table
    gf._element.graphic.graphicData.tbl.tblPr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    for j, v in enumerate(cw):
        t.columns[j].width = Inches(v)
    for i, r in enumerate(data):
        t.rows[i].height = Pt(hs[i])
        for j, val in enumerate(r):
            c = t.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = rgb(p.p if i == 0 else (p.t if i % 2 else WHITE))
            c.vertical_anchor = M
            c.margin_left = c.margin_right = Inches(0.2)
            c.margin_top = c.margin_bottom = Inches(0.05)
            c.text_frame.word_wrap = True
            strong = i == 0 or j == 0
            write_lines(c.text_frame.paragraphs[0], wrap(str(val), cw[j] - 0.4, 24, strong), 24,
                        WHITE if i == 0 else (p.p if j == 0 else INK), strong, p.font)


def venn(p, spec, items):
    a, both, b, line = spec
    d, y = 3.55, Y0 + 0.02
    p.ball(X0 + d / 2, y + d / 2, d, p.t, p.p, 3)
    p.ball(X0 + d / 2 + 2.05, y + d / 2, d, None, p.p, 3)
    for txt, x, col, bold in ((a, X0 + 0.25, INK, False), (both, X0 + 2.18, p.p, True), (b, X0 + 3.72, INK, False)):
        p.text(txt, x, y, 1.6, d, 22, col, bold, C, M)
    p.text(line, X0, Y0 + 3.9, 5.6, 0.55, 24, p.p, True, C, M)
    side_list(p, items)


def side_list(p, items):
    x, n = 6.75, len(items)
    step = BH / n
    for i, it in enumerate(items):
        y = Y0 + i * step
        p.card(x, y, X1 - x, step - 0.18, p.t)
        p.ball(x + 0.42, y + (step - 0.18) / 2, 0.22, p.p)
        p.text(it, x + 0.78, y, X1 - x - 1.05, step - 0.18, 24, INK, False, L, M)


def observe(p, o):
    """왼쪽 기록에서 오른쪽 해석으로 화살표를 둔다. 해석 상자는 점선이다."""
    w = (BW - 1.2) / 2
    column(p, X0, w, o["left"], False)
    x = X0 + w + 1.2
    column(p, x, w, o["right"], True)
    p.seg(X0 + w + 0.15, Y0 + BH / 2, x - 0.15, Y0 + BH / 2, p.p, 5, arrow=True)


def picture(p, path, alt, items):
    if not (alt or "").strip():
        raise DeckError(f"{p.where}: 그림에 alt 필요")
    w = 5.75 if items else BW
    pic = p.s.shapes.add_picture(str(path), Inches(X0), Inches(Y0))
    k = min(Inches(w) / pic.width, Inches(BH) / pic.height)
    pic.width, pic.height = int(pic.width * k), int(pic.height * k)
    pic.left = Inches(X0) + (Inches(w) - pic.width) // 2
    pic.top = Inches(Y0) + (Inches(BH) - pic.height) // 2
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    if items:
        side_list(p, items)


def panels(p, items, images):
    """그림 네 장을 나란히 두고 설명은 그림 밖에 24pt 글로 쓴다."""
    gap = 0.25
    w = (BW - gap * 3) / 4
    ph = w * 198 / 232
    # 제목 줄 수가 달라도 설명은 같은 높이에서 시작한다.
    hh = max(lines_needed(f"{i + 1}. {it['text'].partition(chr(10))[0]}", Inches(w - 0.3), 24) for i, it in enumerate(items)) * 24 * 1.22 / 72 + 0.03
    for i, it in enumerate(items):
        if not (it.get("alt") or "").strip():
            raise DeckError(f"{p.where}: 그림에 alt 필요")
        src = io.BytesIO(BLANK) if it["image"] is BLANK else str(images / it["image"])
        x = X0 + i * (w + gap)
        p.card(x, Y0, w, BH, p.t)
        pic = p.s.shapes.add_picture(src, Inches(x + 0.12), Inches(Y0 + 0.12), Inches(w - 0.24), Inches(ph - 0.24))
        pic._element.nvPicPr.cNvPr.set("descr", it["alt"])
        hd, _, body = it["text"].partition("\n")
        y = Y0 + ph + 0.14
        p.text(f"{i + 1}. {hd}", x + 0.2, y, w - 0.3, hh, 24, p.p, True)
        p.text(body, x + 0.2, y + hh + 0.05, w - 0.3, Y1 - y - hh - 0.08, 24)


def cover(prs, theme, font, d):
    p = Page(prs, theme, font, "표지", theme[0])
    p.text(d["course"], 0.9, 1.0, 7.9, 0.5, 22, p.m, True)
    p.text(d["title"], 0.9, 1.85, 7.9, 2.3, 54, WHITE, True, L, MSO_ANCHOR.BOTTOM, box=p.s.shapes.title)
    p.text(d.get("subtitle") or " ", 0.9, 4.45, 7.9, 1.0, 26, WHITE)
    p.text(d.get("byline") or "2027학년도 1학기 · 서건우 교수", 0.9, 6.2, 7.9, 0.4, 18, p.m)
    x, y, w = 9.45, 0.7, 2.93
    p.court(x, y, w, w / 6 * 12.5, p.m)
    # 던진 공이 표적공 곁에 모인 장면. 정확한 규격 그림이 아니라 과목 공통 표식이다.
    p.ball(x + 1.62, y + 1.72, 0.3, WHITE)
    for dx, dy, c in ((1.93, 1.5, BALL), (1.36, 1.98, BALL), (2.02, 2.02, p.m), (1.2, 1.35, p.m), (2.35, 2.75, BALL)):
        p.ball(x + dx, y + dy, 0.34, c)


def kind_of(s, last):
    k = s.get("pro") or s.get("layout", "bullets")
    if k != "bullets":
        return k
    n = len(s["bullets"])
    if last:
        return "closing"
    if n == 3 and ("목표" in s["title"] or "할 수 있" in s["title"]):
        return "goals"
    return "cards" if n == 4 else "rows"


def build(d, theme, font, out, images=Path("."), notes=True):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.core_properties.title = d["title"]
    prs.core_properties.author = ""
    th = THEMES[theme]
    cover(prs, th, font, d)
    total = len(d["slides"]) + 1
    for n, s in enumerate(d["slides"], 2):
        if not s.get("title") or not (s.get("notes") or "").strip():
            raise DeckError(f"슬라이드 {n}: title과 notes(교수 원고)가 필요")
        k = kind_of(s, n == total)
        dark = k in ("big", "closing")
        p = Page(prs, th, font, f"슬라이드 {n}", th[0] if dark else WHITE)
        p.head(d.get("label") or d["course"], s["title"], n, s.get("sources"), dark)
        if k == "big":
            p.text(s["text"], X0 + 0.4, Y0 + 0.2, BW - 2.6, BH - 0.4, 44, WHITE, True, L, M)
            p.ball(11.75, 5.55, 0.9, WHITE)
            p.ball(10.85, 5.95, 0.9, BALL)
            p.ball(12.1, 4.55, 0.9, p.m)
        elif k in ("rows", "closing"):
            rows(p, s["bullets"], dark, not dark)
        elif k in ("goals", "cards"):
            {"goals": goals, "cards": cards}[k](p, s["bullets"])
        elif k == "flow":
            flow(p, s["steps"])
        elif k == "two":
            two(p, s["left"], s["right"], s.get("strong", "right"))
        elif k == "table":
            table(p, s["table"])
        elif k == "venn":
            venn(p, s["venn"], s["bullets"])
        elif k == "columns":
            columns(p, s["steps"])
        elif k == "panels":
            panels(p, s["panels"], images)
        elif k == "observe":
            observe(p, s["observe"])
        elif k == "image":
            picture(p, images / s["image"], s.get("alt"), s.get("bullets"))
        else:
            raise DeckError(f"슬라이드 {n}: 모르는 layout {k}")
        if notes:
            p.s.notes_slide.notes_text_frame.text = s["notes"]
    prs.save(out)
    return out


def master_spec():
    """배치 견본. 글은 자리를 알리는 말뿐이라 어떤 과목 내용도 들어 있지 않다."""
    def it(n, t="핵심 내용을 한 문장으로 씁니다"):
        return [t] * n

    def side(n, h):
        return {"head": h, "items": it(n, "비교할 내용을 씁니다")}

    def tbl(r, c):
        return [[f"머리 {j + 1}" for j in range(c)]] + [[f"항목 {i}" if j == 0 else "내용을 씁니다" for j in range(c)] for i in range(1, r)]

    s = [{"title": "오늘 할 수 있게 될 것", "layout": "bullets", "bullets": it(3)},
         {"title": "생각을 여는 질문", "layout": "big", "text": "한 문장으로 크게 묻습니다"},
         *({"title": f"항목 {n}개", "layout": "bullets", "pro": k, "bullets": it(n)} for n, k in ((3, "rows"), (4, "cards"), (5, "rows"))),
         {"title": "나란한 세 칸", "pro": "columns", "steps": [f"머리말: {t}" for t in it(3)]},
         *({"title": f"순서 {n}단계", "layout": "flow", "steps": it(n, "단계에서 할 일을 씁니다")} for n in (3, 4, 5)),
         *({"title": f"둘을 비교하기 {n}", "layout": "two", "left": side(n, "왼쪽"), "right": side(n, "오른쪽")} for n in (2, 3, 4)),
         *({"title": f"표 {c}열 {r}행", "layout": "table", "table": tbl(r, c)} for c, r in ((2, 4), (2, 5), (3, 3), (3, 4), (3, 5), (4, 4))),
         {"title": "겹치는 두 원", "pro": "venn", "venn": ["왼쪽\n개념", "겹치는\n개념", "오른쪽\n개념", "그림을 한 줄로 요약합니다"], "bullets": it(3)},
         {"title": "본 것에서 생각한 것으로", "pro": "observe", "observe": {"left": side(3, "본 것"), "right": side(3, "생각한 것")}},
         {"title": "그림 네 장", "pro": "panels", "panels": [{"image": BLANK, "alt": "그림 자리", "text": "그림 제목\n설명을 씁니다"}] * 4},
         {"title": "마무리 3개", "pro": "closing", "bullets": it(3)},
         {"title": "마무리 4개", "pro": "closing", "bullets": it(4)}]
    for x in s:
        x["notes"] = "배치 견본"
    return {"course": "과목명 · 주차", "title": "강의 제목을 씁니다", "subtitle": "부제를 한 줄로 씁니다",
            "byline": "학년도 학기 · 담당 교수", "slides": s}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("src", nargs="?", type=Path)
    a.add_argument("--master", action="store_true")
    a.add_argument("--theme", choices=sorted(THEMES), default=MASTER_THEME)
    a.add_argument("--font", default="맑은 고딕")
    a.add_argument("--images", type=Path)
    a.add_argument("--wrap-fonts", type=Path, help="Pretendard-Regular.ttf와 Pretendard-Bold.ttf가 있는 폴더(미리캔버스에 올릴 때)")
    a.add_argument("--no-notes", action="store_true", help="교수 원고를 뺀다. 학생에게 보일 수 있는 곳에 올릴 때 쓴다")
    a.add_argument("-o", "--out", type=Path, required=True)
    o = a.parse_args(argv)
    if o.master == bool(o.src):
        a.error("원고 JSON이나 --master 가운데 하나만 줍니다")
    global WRAP_FONTS
    WRAP_FONTS = o.wrap_fonts
    d = master_spec() if o.master else json.loads(o.src.read_text(encoding="utf-8"))
    print(build(d, o.theme, o.font, o.out, o.images or (o.src.parent if o.src else Path(".")), not o.no_notes))


if __name__ == "__main__":
    try:
        main()
    except DeckError as e:
        sys.exit(f"ERROR {e}")
