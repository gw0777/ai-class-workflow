#!/usr/bin/env python3
"""01_evidence.csv 의 문헌이 실제로 존재하는지, 서지가 맞는지, 철회되지 않았는지 확인한다.

사용: python verify_evidence.py out/T01/01_evidence.csv
- journal: Crossref에서 DOI를 조회해 제목·연도를 대조하고 철회 여부를 본다.
  정오표가 등록돼 있으면 메모에 DOI를 남긴다. 인용한 내용에 영향이 있는지는 사람이 확인한다.
  Crossref에 없는 DOI(국내 DOI 등록기관 등)는 doi.org 등록 여부를 확인하고 MANUAL로 남긴다.
- book:    Open Library에서 ISBN을 조회해 제목을 대조한다(DOI가 있으면 Crossref).
- official: 규정·법령·고시. 자동 확인하지 않고 MANUAL로 남긴다.
결과: 같은 폴더의 evidence_check.json. 불일치·철회·미발견·통신 오류가 있으면 종료 코드 1.
이 검사는 '문헌이 실재한다'만 증명한다. '그 문헌이 그 주장을 뒷받침한다'는 사람이 원문/초록으로 확인한다.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote

CROSSREF = "https://api.crossref.org/works/"
HANDLE = "https://doi.org/api/handles/"
BOOKS = "https://openlibrary.org/isbn/"
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
ISBN_RE = re.compile(r"(?:97[89][-\s]?)?(?:\d[-\s]?){9}[\dXx]")
BAD = {"MISMATCH", "RETRACTED", "NOT_FOUND", "NETWORK_ERROR", "NO_ID"}


class NetworkError(Exception):
    pass


def http_json(url: str):
    """JSON을 돌려준다. 404면 None, 그 밖의 실패는 NetworkError."""
    import requests

    last = ""
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "evidence-check/1.0"})
        except requests.RequestException as e:
            last = type(e).__name__
        else:
            if r.status_code == 404:
                return None
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
        if attempt < 2:  # 429는 여러 세션이 함께 쓸 때 나온다: 더 오래 쉰다
            time.sleep(8 if last == "HTTP 429" else 1 + attempt)
    raise NetworkError(last)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", re.sub(r"<[^>]+>", "", s or "")).lower()
    return re.sub(r"[\W_]+", " ", s).strip()


def similarity(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 15 and long_.startswith(short):  # 부제 생략은 같은 제목으로 본다
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def titles_of(msg: dict) -> list[str]:
    main = msg.get("title") or []
    sub = msg.get("subtitle") or []
    out = [*main, *(msg.get("original-title") or [])]
    if main and sub:
        out.append(f"{main[0]} {sub[0]}")
    return out


def years_of(msg: dict) -> set[int]:
    out = set()
    for k in ("published-print", "published-online", "published", "issued"):
        parts = ((msg.get(k) or {}).get("date-parts") or [[None]])[0]
        if parts and parts[0]:
            out.add(int(parts[0]))
    return out


def is_retracted(msg: dict) -> bool:
    if any((u.get("type") or "").lower() in {"retraction", "withdrawal", "removal"} for u in msg.get("updated-by") or []):
        return True
    return any(norm(t).startswith(("retracted", "withdrawn")) for t in msg.get("title") or [])


def corrections(msg: dict) -> str:
    """등록된 정오표 DOI. 판정은 바꾸지 않고 메모로만 알린다."""
    found = {u.get("DOI", "") for u in msg.get("updated-by") or [] if (u.get("type") or "").lower() in {"corrigendum", "erratum", "correction"}}
    return f". 정오표 있음, 내용 확인 필요: {', '.join(sorted(found))}" if found else ""


def check_doi(doi: str, row: dict, fetch) -> tuple[str, str]:
    data = fetch(CROSSREF + quote(doi, safe="/"))
    if data is None:
        handle = fetch(HANDLE + quote(doi, safe="/"))
        if handle and handle.get("responseCode") == 1:
            return "MANUAL", "doi.org 등록 확인, Crossref 서지 없음: 제목·연도를 사람이 대조"
        return "NOT_FOUND", "Crossref와 doi.org 모두 없음"
    msg = data["message"]
    if is_retracted(msg):
        return "RETRACTED", "철회·취하 표시"
    found = titles_of(msg)
    best = max((similarity(row.get("title", ""), t) for t in found), default=0.0)
    if best < 0.8:
        return "MISMATCH", f"제목 불일치({best:.2f}). 등록 제목: {found[:1]}"
    years = years_of(msg)
    year = re.search(r"\d{4}", row.get("year") or "")
    if years and (not year or all(abs(int(year.group()) - y) > 1 for y in years)):
        return "MISMATCH", f"연도 불일치. 등록 연도: {sorted(years)}"
    return "VERIFIED", f"제목 일치 {best:.2f}{corrections(msg)}"


def check_isbn(isbn: str, row: dict, fetch) -> tuple[str, str]:
    try:
        info = fetch(BOOKS + isbn + ".json")
    except NetworkError as e:
        return "MANUAL", f"Open Library 통신 실패({e}): 출판사·도서관 목록으로 사람이 확인"
    if not info:
        return "MANUAL", "Open Library에 없음: 출판사·도서관 목록으로 사람이 확인"
    best = max(similarity(row.get("title", ""), t) for t in (info.get("title", ""), f"{info.get('title', '')} {info.get('subtitle', '')}"))
    if best < 0.6:
        return "MISMATCH", f"도서명 불일치({best:.2f}). 등록 도서명: {info.get('title')}"
    return "VERIFIED", f"도서명 일치 {best:.2f}"


def check_row(row: dict, fetch=http_json) -> dict:
    ident = (row.get("DOI/url") or "").strip()
    kind = (row.get("type") or "").strip().lower()
    doi = DOI_RE.search(ident)
    try:
        if kind == "official":
            result = ("MANUAL", "공식 문서: 발행기관 원문에서 사람이 확인") if ident else ("NO_ID", "URL 없음")
        elif doi:
            result = check_doi(doi.group().rstrip(".,;"), row, fetch)
        elif kind == "book" and (isbn := ISBN_RE.search(ident)):
            result = check_isbn(re.sub(r"[-\s]", "", isbn.group()), row, fetch)
        elif ident.startswith("http"):
            result = ("MANUAL", "DOI 없음: 학술지 원문 페이지에서 사람이 확인")
        else:
            result = ("NO_ID", "DOI·ISBN·URL 없음")
    except NetworkError as e:
        result = ("NETWORK_ERROR", str(e))
    return {"SourceID": row.get("SourceID", ""), "title": row.get("title", ""), "check": result[0], "note": result[1]}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    path = Path(argv[0])
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(check_row, rows))
    out = path.with_name("evidence_check.json")
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for r in results:
        print(f"{r['check']:<14} {r['SourceID']:<5} {r['title'][:60]} | {r['note']}")
    bad = [r for r in results if r["check"] in BAD]
    print(f"\n총 {len(results)}건, 자동 확인 {sum(r['check'] == 'VERIFIED' for r in results)}건, "
          f"사람 확인 {sum(r['check'] == 'MANUAL' for r in results)}건, 문제 {len(bad)}건 -> {out}")
    return 1 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
