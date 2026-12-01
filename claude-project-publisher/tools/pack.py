#!/usr/bin/env python3
"""Claude 프로젝트 컨텍스트 팩 검증·번들 도구.

사용법 (claude-project-publisher/ 에서 실행):
  python3 tools/pack.py check                   # 스키마·템플릿·용어·번들 동기화 검증
  python3 tools/pack.py build                   # dist/ 통합 번들 재생성
  python3 tools/pack.py validate TABLE FILE.csv # 실제 데이터 CSV 한 개 검증
  python3 tools/pack.py isbn 979-11-XXXX-XXX-X   # ISBN-13 체크디지트 확인

외부 의존성 없음 (표준 라이브러리만 사용).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "data" / "schema.json"
TEMPLATE_DIR = ROOT / "data" / "templates"
BUNDLE_PATH = ROOT / "dist" / "PUBLISHER_CONTEXT_BUNDLE.md"

DOC_ORDER = [
    "00_project_instructions.md",
    "01_vision_and_model.md",
    "02_setup_roadmap.md",
    "03_isbn_ebook_compliance.md",
    "04_data_architecture.md",
    "05_special_pe_lineup.md",
    "06_open_questions.md",
    "07_sources.md",
]

# 사용자 규칙: Adapted PE의 한국어 표기는 '특수체육'으로 통일. 금지어를 이 파일에
# 그대로 쓰면 자기 자신이 검사에 걸리므로 조합해서 만든다.
FORBIDDEN_TERMS = ("적응" + "체육", "적응 " + "체육")
SCANNED_SUFFIXES = {".md", ".csv", ".json", ".py", ".yml", ".yaml", ".txt"}

DEPOSIT_DAYS = 30  # 도서관법: 발행일부터 30일 이내 납본
MAX_DIRECT_DISCOUNT = 0.10  # 도서정가제: 직접 할인 10% 이내
MAX_TOTAL_DISCOUNT = 0.15  # 도서정가제: 직접+간접 15% 이내
_EPS = 1e-9


# ---------------------------------------------------------------- ISBN


def normalize_isbn(value: str) -> str:
    """하이픈·공백을 제거한다."""
    return re.sub(r"[\s-]", "", value)


def isbn13_check_digit(first12: str) -> int:
    """ISBN-13 앞 12자리로 체크디지트를 계산한다 (가중치 1,3 교대)."""
    if len(first12) != 12 or not first12.isdigit():
        raise ValueError("ISBN-13 앞 12자리 숫자가 필요합니다")
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(first12))
    return (10 - total % 10) % 10


def is_valid_isbn13(value: str) -> bool:
    digits = normalize_isbn(value)
    if len(digits) != 13 or not digits.isdigit():
        return False
    if digits[:3] not in ("978", "979"):
        return False
    return isbn13_check_digit(digits[:12]) == int(digits[12])


# ---------------------------------------------------------------- 스키마·CSV


def load_schema(path: Path = SCHEMA_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def _check_cell(col: dict, raw: str) -> str | None:
    """셀 하나를 검사해 오류 메시지(없으면 None)를 돌려준다."""
    value = raw.strip()
    if value == "":
        return "필수값 누락" if col.get("required") else None

    ctype = col["type"]
    try:
        if ctype == "string":
            pattern = col.get("pattern")
            if pattern and not re.fullmatch(pattern, value):
                return f"형식 불일치 ({pattern})"
        elif ctype in ("int", "number"):
            num = int(value) if ctype == "int" else float(value)
            if "min" in col and num < col["min"]:
                return f"최솟값 {col['min']} 미만"
            if "max" in col and num > col["max"]:
                return f"최댓값 {col['max']} 초과"
        elif ctype == "date":
            date.fromisoformat(value)
        elif ctype == "datetime":
            datetime.fromisoformat(value)
        elif ctype == "bool":
            if value not in ("true", "false"):
                return "true/false 만 허용"
        elif ctype == "enum":
            if value not in col["enum"]:
                return f"허용값 아님 ({'/'.join(col['enum'])})"
        elif ctype == "tags":
            bad = [t for t in value.split(";") if t.strip() not in col["enum"]]
            if bad:
                return f"허용되지 않은 태그 {bad}"
        elif ctype == "isbn13":
            if not is_valid_isbn13(value):
                return "ISBN-13 체크디지트·접두(978/979) 오류"
        else:
            return f"스키마에 정의되지 않은 타입 {ctype}"
    except ValueError:
        return f"{ctype} 형식 아님"
    return None


def _table_rules(table: str, row: dict[str, str]) -> list[str]:
    """표별 업무 규칙 (납본 기한, 도서정가제, 정산식, ID 일관성)."""
    errs: list[str] = []
    g = {k: (v or "").strip() for k, v in row.items()}
    try:
        if table == "editions" and g["edition_id"] and g["work_id"]:
            expected = f"{g['work_id']}-{g['format']}-{g['edition_no']}"
            if g["edition_id"] != expected:
                errs.append(f"edition_id는 {expected} 이어야 함")
        elif table == "deposits" and g["pub_date"] and g["due_date"]:
            due = date.fromisoformat(g["pub_date"]) + timedelta(days=DEPOSIT_DAYS)
            if date.fromisoformat(g["due_date"]) != due:
                errs.append(f"납본 기한은 발행일+{DEPOSIT_DAYS}일 = {due.isoformat()}")
        elif table == "channel_listings":
            direct = float(g["direct_discount_rate"] or 0)
            indirect = float(g["indirect_benefit_rate"] or 0)
            if direct > MAX_DIRECT_DISCOUNT + _EPS:
                errs.append("도서정가제 위반 가능: 직접 할인 10% 초과")
            if direct + indirect > MAX_TOTAL_DISCOUNT + _EPS:
                errs.append("도서정가제 위반 가능: 직접+간접 15% 초과")
        elif table == "sales":
            if int(g["gross_krw"]) - int(g["fee_krw"]) != int(g["net_krw"]):
                errs.append("net_krw ≠ gross_krw - fee_krw")
        elif table == "content_units" and g["work_id"]:
            expected = f"{g['work_id']}-c{int(g['chapter_no']):02d}-s{int(g['section_no']):02d}"
            if g["unit_id"] != expected:
                errs.append(f"unit_id는 {expected} 이어야 함")
    except (KeyError, ValueError):
        pass  # 셀 단위 검사에서 이미 보고됨
    return errs


def validate_table(
    table: str, header: list[str], rows: list[dict[str, str]], schema: dict
) -> list[str]:
    """한 표의 헤더·셀·업무 규칙을 검증한다. 오류 문자열 목록을 돌려준다."""
    if table not in schema["tables"]:
        return [f"{table}: 스키마에 없는 표"]
    columns = schema["tables"][table]["columns"]
    expected_header = [c["name"] for c in columns]
    if header != expected_header:
        return [f"{table}: 헤더 불일치\n  기대: {expected_header}\n  실제: {header}"]

    errors: list[str] = []
    seen_ids: set[str] = set()
    id_col = expected_header[0]
    for line_no, row in enumerate(rows, start=2):
        row_id = (row.get(id_col) or "").strip()
        if row_id in seen_ids:
            errors.append(f"{table}:{line_no} {id_col} 중복 ({row_id})")
        seen_ids.add(row_id)
        for col in columns:
            msg = _check_cell(col, row.get(col["name"]) or "")
            if msg:
                errors.append(f"{table}:{line_no} {col['name']} — {msg}")
        for msg in _table_rules(table, row):
            errors.append(f"{table}:{line_no} — {msg}")
    return errors


def validate_refs(tables: dict[str, list[dict[str, str]]], schema: dict) -> list[str]:
    """ref 로 선언된 외래키를 검사한다. 참조 대상 표가 있을 때만 검사."""
    errors: list[str] = []
    for table, rows in tables.items():
        for col in schema["tables"][table]["columns"]:
            ref = col.get("ref")
            if not ref:
                continue
            ref_table, ref_col = ref.split(".")
            if ref_table not in tables:
                continue
            valid = {(r.get(ref_col) or "").strip() for r in tables[ref_table]}
            for line_no, row in enumerate(rows, start=2):
                value = (row.get(col["name"]) or "").strip()
                if value and value not in valid:
                    errors.append(f"{table}:{line_no} {col['name']} — {ref}에 없는 값 ({value})")
    return errors


def check_templates(schema: dict) -> list[str]:
    errors: list[str] = []
    tables: dict[str, list[dict[str, str]]] = {}
    for table in schema["tables"]:
        path = TEMPLATE_DIR / f"{table}.csv"
        if not path.exists():
            errors.append(f"템플릿 없음: {path.relative_to(ROOT)}")
            continue
        header, rows = read_csv(path)
        errors += validate_table(table, header, rows, schema)
        tables[table] = rows
    extra = {p.stem for p in TEMPLATE_DIR.glob("*.csv")} - set(schema["tables"])
    errors += [f"스키마에 없는 템플릿: {name}.csv" for name in sorted(extra)]
    errors += validate_refs(tables, schema)
    return errors


# ---------------------------------------------------------------- 용어·문서·번들


def check_terms(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in SCANNED_SUFFIXES:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8")
        for term in FORBIDDEN_TERMS:
            if term in text:
                errors.append(
                    f"금지 용어 '{term}' 발견: {path.relative_to(root)} → '특수체육'으로 수정"
                )
    return errors


def check_docs() -> list[str]:
    return [f"문서 없음: {name}" for name in DOC_ORDER if not (ROOT / name).exists()]


def schema_markdown(schema: dict) -> str:
    """schema.json 을 사람이 읽는 표로 변환한다 (번들 부록)."""
    lines = [
        f"## 부록 A. 데이터 스키마 (schema.json v{schema['version']}, 기준일 {schema['as_of']})",
        "",
        schema["description"],
        "",
    ]
    for table, spec in schema["tables"].items():
        lines += [
            f"### {table}",
            "",
            spec["description"],
            "",
            "| 컬럼 | 타입 | 필수 | 설명 / 허용값 |",
            "|---|---|---|---|",
        ]
        for col in spec["columns"]:
            extra = []
            if "enum" in col:
                extra.append("허용: " + ", ".join(col["enum"]))
            if "ref" in col:
                extra.append(f"참조: {col['ref']}")
            if "pattern" in col:
                extra.append(f"형식: `{col['pattern']}`")
            desc = col["description"] + ("<br>" + "<br>".join(extra) if extra else "")
            required = "✔" if col.get("required") else ""
            lines.append(f"| {col['name']} | {col['type']} | {required} | {desc} |")
        lines.append("")
    return "\n".join(lines)


def build_bundle_text(schema: dict | None = None) -> str:
    schema = schema or load_schema()
    parts = [
        "# 전자데이터 기반 출판사 — Claude 프로젝트 통합 컨텍스트",
        "",
        "> 자동 생성 파일입니다 (`python3 tools/pack.py build`). 직접 수정하지 말고 원본 문서를 고친 뒤 다시 생성하세요.",
        f"> 스키마 v{schema['version']} · 기준일 {schema['as_of']}",
        "> 이 파일 하나만 프로젝트 지식에 올려도 되고, 개별 파일을 올려도 됩니다.",
        "",
    ]
    for name in DOC_ORDER:
        body = (ROOT / name).read_text(encoding="utf-8").strip()
        parts += ["---", "", f"<!-- 원본: {name} -->", "", body, ""]
    parts += ["---", "", schema_markdown(schema)]
    return "\n".join(parts).rstrip() + "\n"


def check_bundle(schema: dict) -> list[str]:
    if not BUNDLE_PATH.exists():
        return ["번들 없음: python3 tools/pack.py build 실행 필요"]
    if BUNDLE_PATH.read_text(encoding="utf-8") != build_bundle_text(schema):
        return ["번들이 원본과 다름: python3 tools/pack.py build 실행 필요"]
    return []


def run_check() -> list[str]:
    schema = load_schema()
    errors = check_docs()
    errors += check_templates(schema)
    errors += check_terms()
    if not check_docs():
        errors += check_bundle(schema)
    return errors


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="팩 전체 검증")
    sub.add_parser("build", help="통합 번들 생성")
    p_val = sub.add_parser("validate", help="데이터 CSV 한 개 검증")
    p_val.add_argument("table")
    p_val.add_argument("csv_path", type=Path)
    p_isbn = sub.add_parser("isbn", help="ISBN-13 검증")
    p_isbn.add_argument("value")
    args = parser.parse_args(argv)

    if args.cmd == "build":
        BUNDLE_PATH.parent.mkdir(parents=True, exist_ok=True)
        BUNDLE_PATH.write_text(build_bundle_text(), encoding="utf-8")
        print(f"생성: {BUNDLE_PATH.relative_to(ROOT)}")
        return 0

    if args.cmd == "isbn":
        digits = normalize_isbn(args.value)
        ok = is_valid_isbn13(digits)
        hint = ""
        if len(digits) >= 12 and digits[:12].isdigit():
            hint = f" (12자리 기준 올바른 체크디지트: {isbn13_check_digit(digits[:12])})"
        print(("유효" if ok else "무효") + f": {args.value}{hint}")
        return 0 if ok else 1

    if args.cmd == "validate":
        header, rows = read_csv(args.csv_path)
        errors = validate_table(args.table, header, rows, load_schema())
    else:
        errors = run_check()

    for err in errors:
        print(f"✗ {err}")
    print("통과" if not errors else f"오류 {len(errors)}건")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
