#!/usr/bin/env python3
"""과목 폴더 자동 검수. 사용: python lint_course.py out/T01 [--weeks 3]

ERROR가 하나라도 있으면 종료 코드 1. 자동 검수 통과는 '형식과 연결이 맞다'는 뜻이며
내용의 정확성·안전은 독립 검수자와 담당 교수가 판단한다.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

EVIDENCE_COLS = ["SourceID", "title", "author", "year", "type", "DOI/url", "access_date", "fulltext_or_abstract",
                 "section", "page", "claim", "limitation", "license", "status"]
CLAIM_COLS = ["학습목표", "주장", "SourceID", "근거위치", "수업응용", "반대근거", "수정사항"]
CHAPTER_HEADS = ["사례", "학습 목표", "핵심 개념", "근거", "개인차", "적용", "활동", "안전", "확인문항", "참고문헌"]
CITE = re.compile(r"\[(S\d{2,3}(?:\s*[,;]\s*S\d{2,3})*)\]")
STAT = re.compile(r"\d+(?:\.\d+)?\s*%|\bp\s*[<=]|효과크기|메타분석|선행연구|연구에 따르면|연구 결과")
ANSWER = re.compile(r"(정답|모범\s*답안|채점\s*기준\s*답|해설)\s*[:：]|정답\s*[①②③④⑤1-5]")
PII = {
    "이메일": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "휴대전화": re.compile(r"(?<!\d)01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)"),
    "학번": re.compile(r"(?<!\d)20[12]\d{5}(?!\d)"),
}


def cites(text: str) -> set[str]:
    return {s.strip() for m in CITE.finditer(text) for s in re.split(r"[,;]", m.group(1))}


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def lint(root: Path, weeks: int = 3) -> tuple[list[str], list[str]]:
    err: list[str] = []
    warn: list[str] = []
    for name in ("00_scope.md", "03_15week_plan.md", "CHANGELOG.md"):
        if not (root / name).is_file():
            err.append(f"{name} 없음")
    for name in ("05_instructor", "06_student", "07_slides", "08_assessment", "09_accessibility", "10_review"):
        if not any((root / name).glob("*")):
            err.append(f"{name}/ 비어 있음")

    sources: dict[str, dict] = {}
    ev = root / "01_evidence.csv"
    if ev.is_file():
        cols, rows = read_csv(ev)
        if cols != EVIDENCE_COLS:
            err.append(f"01_evidence.csv 열이 규격과 다름: {cols}")
        else:
            for r in rows:
                if r["SourceID"] in sources:
                    err.append(f"SourceID 중복: {r['SourceID']}")
                sources[r["SourceID"]] = r
                if r["status"] not in {"A", "B", "C", "U"}:
                    err.append(f"{r['SourceID']}: status는 A/B/C/U")
                if r["type"] not in {"journal", "book", "official"}:
                    err.append(f"{r['SourceID']}: type은 journal/book/official")
                if r["status"] == "A" and not (r["section"] or r["page"]):
                    err.append(f"{r['SourceID']}: A등급인데 원문 위치(section/page)가 없음")
            usable = [r for r in rows if r["status"] in "AB"]
            if len(usable) < 8:
                err.append(f"사용 가능한(A/B) 근거 {len(usable)}건: 8건 이상 필요")
    else:
        err.append("01_evidence.csv 없음")

    chk = root / "evidence_check.json"
    if not chk.is_file():
        err.append("evidence_check.json 없음: verify_evidence.py를 먼저 실행")
    else:
        checked = {c["SourceID"]: c["check"] for c in json.loads(chk.read_text(encoding="utf-8"))}
        for sid, row in sources.items():
            state = checked.get(sid)
            if state is None:
                err.append(f"{sid}: 실재 확인 기록 없음")
            elif state not in {"VERIFIED", "MANUAL"} and row["status"] in "AB":
                err.append(f"{sid}: 실재 확인 {state}인데 {row['status']}등급")

    cm = root / "02_claim_matrix.csv"
    if cm.is_file():
        cols, rows = read_csv(cm)
        if cols != CLAIM_COLS:
            err.append(f"02_claim_matrix.csv 열이 규격과 다름: {cols}")
        else:
            for i, r in enumerate(rows, 2):
                ids = {s for s in re.split(r"[,;\s]+", r["SourceID"] or "") if s}
                if not ids:
                    err.append(f"claim_matrix {i}행: SourceID 없음")
                for sid in ids:
                    if sources.get(sid, {}).get("status") not in {"A", "B"}:
                        err.append(f"claim_matrix {i}행: {sid}는 사용 가능한 근거가 아님")
                if not r["근거위치"]:
                    err.append(f"claim_matrix {i}행: 근거위치 없음")
    else:
        err.append("02_claim_matrix.csv 없음")

    plan = root / "03_15week_plan.md"
    if plan.is_file():
        text = plan.read_text(encoding="utf-8")
        missing = [w for w in range(1, 16) if not re.search(rf"(?<!\d)0?{w}\s*주차|W{w:02d}\b", text)]
        if missing:
            err.append(f"15주 계획에 없는 주차: {missing}")

    for w in range(1, weeks + 1):
        f = root / "04_textbook" / f"W{w:02d}.md"
        if not f.is_file():
            err.append(f"{f.name} 없음")
            continue
        text = f.read_text(encoding="utf-8")
        heads = "\n".join(re.findall(r"^#{1,4}\s+(.+)$", text, re.M))
        for h in CHAPTER_HEADS:
            if h not in heads:
                err.append(f"{f.name}: '{h}' 절 없음")
        if len(cites(text)) < 4:
            err.append(f"{f.name}: 인용 근거 {len(cites(text))}건, 4건 이상 필요")

    for f in sorted(root.rglob("*.md")):
        rel = f.relative_to(root)
        text = f.read_text(encoding="utf-8")
        if rel.parts[0] != "10_review":
            for sid in sorted(cites(text)):
                if sources.get(sid, {}).get("status") not in {"A", "B"}:
                    err.append(f"{rel}: [{sid}]는 사용 가능한 근거가 아님")
        if rel.parts[0] in {"04_textbook", "06_student"} and ANSWER.search(text):
            err.append(f"{rel}: 학생이 보는 파일에 정답·해설 노출")
        if rel.parts[0] in {"04_textbook", "05_instructor", "06_student"}:
            for n, line in enumerate(text.splitlines(), 1):
                if STAT.search(line) and not CITE.search(line):
                    warn.append(f"{rel}:{n}: 수치·연구 언급에 인용 없음: {line.strip()[:50]}")
        for label, rx in PII.items():
            if rx.search(text):
                err.append(f"{rel}: 개인정보 의심({label})")
    if any("체험" in f.read_text(encoding="utf-8") for f in root.rglob("*.md")):
        warn.append("장애 체험 언급 있음: 당사자의 경험과 같다고 쓰지 않았는지 사람이 확인")
    return err, warn


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path)
    ap.add_argument("--weeks", type=int, default=3, help="완성 교재가 있어야 하는 주차 수")
    a = ap.parse_args()
    if not a.root.is_dir():
        ap.error(f"{a.root} 폴더가 없습니다")
    err, warn = lint(a.root, a.weeks)
    for w in warn:
        print("WARN ", w)
    for e in err:
        print("ERROR", e)
    print(f"\nERROR {len(err)}건, WARN {len(warn)}건")
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
