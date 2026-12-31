import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_deck  # noqa: E402
import build_pro_deck as pro  # noqa: E402
import lint_course  # noqa: E402
import verify_evidence as ve  # noqa: E402

ROW = {"SourceID": "S01", "title": "Effects of a Practicum", "year": "2019", "type": "journal", "DOI/url": "https://doi.org/10.1/abc"}


def ref(**kw):
    return {"message": {"title": ["Effects of a Practicum: A Study"], "issued": {"date-parts": [[2019]]}, **kw}}


def test_doi_verified_and_mismatches():
    assert ve.check_row(ROW | {"DOI/url": "10.1000/abc"}, lambda u: ref())["check"] == "VERIFIED"
    row = ROW | {"DOI/url": "10.1000/abc"}
    assert ve.check_row(row, lambda u: ref(title=["Quantum chromodynamics"]))["check"] == "MISMATCH"
    assert ve.check_row(row | {"year": "2005"}, lambda u: ref())["check"] == "MISMATCH"
    assert ve.check_row(row, lambda u: ref(**{"updated-by": [{"type": "retraction"}]}))["check"] == "RETRACTED"
    assert ve.check_row(row, lambda u: None)["check"] == "NOT_FOUND"


def test_corrigendum_is_noted():
    r = ve.check_row(ROW | {"DOI/url": "10.1000/abc"}, lambda u: ref(**{"updated-by": [{"type": "corrigendum", "DOI": "10.1000/fix"}]}))
    assert r["check"] == "VERIFIED" and "10.1000/fix" in r["note"]


def test_non_crossref_doi_and_network_error():
    row = ROW | {"DOI/url": "10.1000/abc"}
    assert ve.check_row(row, lambda u: None if "crossref" in u else {"responseCode": 1})["check"] == "MANUAL"

    def boom(u):
        raise ve.NetworkError("x")

    assert ve.check_row(row, boom)["check"] == "NETWORK_ERROR"
    assert ve.check_row(ROW | {"DOI/url": ""})["check"] == "NO_ID"


def test_book_isbn():
    row = ROW | {"type": "book", "title": "Adapted Physical Education and Sport", "DOI/url": "ISBN 978-1-4925-1153-3"}
    hit = {"title": "Adapted Physical Education and Sport"}
    assert ve.check_row(row, lambda u: hit)["check"] == "VERIFIED"
    assert ve.check_row(row, lambda u: None)["check"] == "MANUAL"
    assert ve.check_row(row, lambda u: {"title": "Cooking at Home"})["check"] == "MISMATCH"


@pytest.fixture
def course(tmp_path):
    r = tmp_path / "T01"
    for d in ("04_textbook", "05_instructor", "06_student", "07_slides", "08_assessment", "09_accessibility", "10_review"):
        (r / d).mkdir(parents=True)
        (r / d / "note.md").write_text("내용", encoding="utf-8")
    for n in ("00_scope.md", "CHANGELOG.md"):
        (r / n).write_text("x", encoding="utf-8")
    (r / "03_15week_plan.md").write_text("\n".join(f"{w}주차" for w in range(1, 16)), encoding="utf-8")
    ids = [f"S{i:02d}" for i in range(1, 9)]
    with (r / "01_evidence.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, lint_course.EVIDENCE_COLS)
        w.writeheader()
        for i in ids:
            w.writerow({"SourceID": i, "type": "journal", "status": "B"})
    with (r / "02_claim_matrix.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, lint_course.CLAIM_COLS)
        w.writeheader()
        w.writerow({"학습목표": "a", "주장": "b", "SourceID": "S01", "근거위치": "초록"})
    (r / "evidence_check.json").write_text(json.dumps([{"SourceID": i, "check": "VERIFIED"} for i in ids]), encoding="utf-8")
    (r / "04_textbook/W01.md").write_text(
        "\n".join(f"## {h}" for h in lint_course.CHAPTER_HEADS) + "\n[S01] [S02, S03] [S04]", encoding="utf-8")
    return r


def test_lint_clean(course):
    assert lint_course.lint(course, 1)[0] == []


def test_lint_catches_leaks_and_bad_sources(course):
    (course / "06_student/a.md").write_text("정답: ③\n담당 a@b.kr\n[S99]", encoding="utf-8")
    err = "\n".join(lint_course.lint(course, 1)[0])
    assert "정답" in err and "이메일" in err and "S99" in err


def test_phone_check_ignores_doi_digits(course):
    page = course / "06_student/a.md"
    page.write_text("https://doi.org/10.1080/07303084.2019.1568932", encoding="utf-8")
    assert lint_course.lint(course, 1)[0] == []
    page.write_text("연락처 010-1234-5678", encoding="utf-8")
    assert any("휴대전화" in e for e in lint_course.lint(course, 1)[0])


def test_lint_rejects_unverified(course):
    data = json.loads((course / "evidence_check.json").read_text())
    data[0]["check"] = "NOT_FOUND"
    (course / "evidence_check.json").write_text(json.dumps(data))
    assert any("S01" in e for e in lint_course.lint(course, 1)[0])


def deck(tmp_path, slides):
    p = tmp_path / "W01.json"
    p.write_text(json.dumps({"course": "과목", "title": "제목", "subtitle": "부제", "slides": slides}), encoding="utf-8")
    return p


def test_deck_all_layouts(tmp_path):
    from PIL import Image
    from pptx import Presentation

    Image.new("RGB", (400, 200), "gray").save(tmp_path / "a.png")
    n = {"title": "제목", "notes": "비공개 교수 원고", "sources": ["S01"]}
    out, md = build_deck.build(deck(tmp_path, [
        n | {"layout": "bullets", "bullets": ["가", "나"]},
        n | {"layout": "two", "left": {"head": "가", "items": ["1"]}, "right": {"head": "나", "items": ["2"]}},
        n | {"layout": "table", "table": [["가", "나"], ["1", "2"]]},
        n | {"layout": "flow", "steps": ["가", "나", "다"]},
        n | {"layout": "big", "text": "한 문장"},
        n | {"layout": "image", "image": "a.png", "alt": "회색 상자", "bullets": ["가"]},
    ]))
    prs = Presentation(out)
    assert len(prs.slides) == 7
    assert all(s.shapes.title.text_frame.text for s in prs.slides)
    assert "비공개 교수 원고" not in md.read_text(encoding="utf-8")


def test_deck_overflow_is_error(tmp_path):
    with pytest.raises(build_deck.DeckError):
        build_deck.build(deck(tmp_path, [{"title": "제목", "notes": "n", "bullets": ["긴 문장입니다 " * 60] * 5}]))


def contrast(a, b):
    def lum(h):
        v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        r, g, bl = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in v)
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("name", sorted(pro.THEMES))
def test_pro_theme_contrast(name):
    dark, _, light = pro.THEMES[name]
    for fg, bg in ((pro.WHITE, dark), (dark, light), (pro.INK, light)):
        assert contrast(fg, bg) >= 7


@pytest.mark.parametrize("name", sorted(pro.THEMES))
def test_pro_master_builds_every_layout(tmp_path, name):
    from pptx import Presentation

    spec = pro.master_spec()
    prs = Presentation(pro.build(spec, name, "맑은 고딕", tmp_path / "m.pptx"))
    assert len(prs.slides) == len(spec["slides"]) + 1
    assert all(s.shapes.title.text_frame.text for s in prs.slides)
    for s in prs.slides:
        for sh in s.shapes:
            assert sh.left >= 0 and sh.top >= 0
            assert sh.left + sh.width <= prs.slide_width and sh.top + sh.height <= prs.slide_height


def test_pro_notes_can_be_left_out(tmp_path):
    from pptx import Presentation

    src = deck(tmp_path, [{"title": "제목", "notes": "비공개 교수 원고", "bullets": ["가", "나"]}])
    for flag, kept in (([], True), (["--no-notes"], False)):
        out = tmp_path / "o.pptx"
        pro.main([str(src), "--theme", "T01", "-o", str(out), *flag])
        assert Presentation(out).slides[1].has_notes_slide is kept


def test_pro_overflow_is_error(tmp_path):
    d = json.loads(deck(tmp_path, [{"title": "제목", "notes": "n", "bullets": ["긴 문장입니다 " * 60] * 5}]).read_text(encoding="utf-8"))
    with pytest.raises(pro.DeckError):
        pro.build(d, "T01", "맑은 고딕", tmp_path / "o.pptx")


def test_pro_quiz_answer_only_in_notes(tmp_path):
    from pptx import Presentation

    s = {"title": "확인", "notes": "n", "pro": "quiz", "quiz": {"q": "물음", "options": ["가", "나"]}}
    d = json.loads(deck(tmp_path, [s | {"answer": "비밀 정답"}]).read_text(encoding="utf-8"))
    page = Presentation(pro.build(d, "T01", "맑은 고딕", tmp_path / "a.pptx")).slides[1]
    assert not any("비밀 정답" in sh.text_frame.text for sh in page.shapes if sh.has_text_frame)
    assert "비밀 정답" in page.notes_slide.notes_text_frame.text
    assert not Presentation(pro.build(d, "T01", "맑은 고딕", tmp_path / "b.pptx", notes=False)).slides[1].has_notes_slide
    d["slides"] = [s]
    with pytest.raises(pro.DeckError):
        pro.build(d, "T01", "맑은 고딕", tmp_path / "c.pptx")


def test_pro_chart_rejects_bad_ranges(tmp_path):
    bad = [{"pro": "bars", "bars": {"items": [["가", 120, "120"]], "max": 100}},
           {"pro": "forest", "forest": {"items": [["가", 0.5, 0.6, 0.8]], "min": 0, "max": 1}}]
    for b in bad:
        d = json.loads(deck(tmp_path, [{"title": "그래프", "notes": "n"} | b]).read_text(encoding="utf-8"))
        with pytest.raises(pro.DeckError):
            pro.build(d, "T01", "맑은 고딕", tmp_path / "o.pptx")


def test_pro_source_label_shown_with_sources(tmp_path):
    from pptx import Presentation

    a = {"title": "가", "layout": "bullets", "notes": "n", "bullets": ["하나", "둘"], "sources": ["S01"]}
    b = a | {"title": "나", "sources": ["S02"], "source_label": "수업용 정리 · 참고"}
    d = json.loads(deck(tmp_path, [a, b]).read_text(encoding="utf-8"))
    pages = Presentation(pro.build(d, "T01", "맑은 고딕", tmp_path / "a.pptx")).slides
    texts = [[sh.text_frame.text for sh in p.shapes if sh.has_text_frame] for p in pages]
    assert "근거 S01" in texts[1]
    assert "수업용 정리 · 참고 S02" in texts[2]
