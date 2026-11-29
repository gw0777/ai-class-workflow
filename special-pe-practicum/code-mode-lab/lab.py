#!/usr/bin/env python3
"""Code Mode ON/OFF 비교 실습 도구 — 특수체육 현장 교육실습(special-pe-practicum).

같은 요청(연습용 실습생 진단 기록 40건 정리)을 Code Mode를 켜고 한 번, 끄고 한 번
똑같이 시킨 뒤 정확도·토큰·도구 호출·시간을 비교한다. 표준 라이브러리만 사용한다.

하위 명령
  check                  사전 점검: 버전·설치 경로·터미널·설정·n8n 규칙 일치
  settings on|off|show   ~/.claude/settings.json 에 팀 기능 + Code Mode 추가/제거/보기
  init LAB_DIR           LAB_DIR/on, off, team 에 똑같은 연습 데이터 40건 생성
  grade RUN_DIR          RUN_DIR/out/results.csv 를 정답과 비교
  stats RUN_DIR          RUN_DIR 에서 실행한 세션 기록(JSONL)의 토큰·시간·도구 호출 집계
  report LAB_DIR         on/off(/team) 비교표를 LAB_DIR/report.md 로 작성
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW_JSON = HERE.parent / "n8n" / "ape-practicum-diagnosis.workflow.json"

# ── n8n 워크플로(Competency Engine)와 같은 규칙 ─────────────────────────────
# check_workflow() 가 이 값들이 워크플로 JSON과 똑같은지 매번 대조한다.
WORKFLOW_ID = "GShLyUWZH8rMcPVt"
DATA_TABLE_ID = "s7lc68owevdCH6wV"
LEAD_CUTOFF = 65  # 주도지도
CO_CUTOFF = 40  # 공동지도
EXP_MAP = {"없음": 1, "1-2회": 3, "여러 번": 5}
GAP_RULES = [
    ("understanding", "장애유형 이해 부족"),
    ("selfEfficacy", "자기효능감 낮음"),
    ("safety", "안전·응급 지식 부족"),
    ("communication", "의사소통 전략 미흡"),
]
EXP_GAP = "현장 지도 경험 없음"
NO_GAP = "주요 결손 없음"
DISABILITY_TYPES = ["자폐성장애", "지적장애", "지체장애", "시각장애", "청각장애"]
ACTIVITY_TYPES = ["기초운동/이동", "구기/게임", "수영/수중", "표현/리듬"]
ROLE_LEAD, ROLE_CO, ROLE_ASSIST = "주도지도", "공동지도", "보조·관찰"

# ── 실험 설정 ───────────────────────────────────────────────────────────────
SEED = 20261129
N_CASES = 40
RUN_NAMES = ("on", "off", "team")
RESULT_COLUMNS = ["case_id", "trainee", "disability_type", "readiness_score", "role", "gaps"]
ENV_TEAMS = "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"
ENV_CODE_MODE = "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE"
MIN_CODE_MODE = (2, 1, 323)
MIN_CODE_MODE_TEAMS = (2, 1, 326)
# case 번호 → 다섯 항목 합계. 합계 18=65점, 17=60점, 13=40점, 12=35점 (컷오프 경계)
BOUNDARY_SUMS = {4: 18, 9: 17, 15: 13, 20: 12, 26: 18, 32: 13, 37: 17, 40: 12}

PROMPT = """\
cases/ 폴더의 실습생 사전 역량진단 기록 40건(case_01.md ~ case_40.md)을 정리해 줘.

판정 규칙은 rules/ape-practicum-diagnosis.workflow.json 의 "Competency Engine" 코드와
65점(주도지도)·40점(공동지도) 분기를 그대로 따른다. 규칙을 추측하지 말고 그 파일에서 읽어라.

1) out/results.csv 를 UTF-8로 만든다.
   - 열 순서: case_id,trainee,disability_type,readiness_score,role,gaps
   - case_id 는 파일 이름에서 확장자를 뺀 값(예: case_01), 오름차순
   - trainee 는 실습생 식별자(예: P01)
   - role 은 주도지도 / 공동지도 / 보조·관찰 중 하나
   - gaps 는 워크플로의 결손 문구를 ; 로 연결, 결손이 없으면 주요 결손 없음
2) out/summary.md 에 역할별·장애유형별 인원 표와,
   컷오프 경계(60~65점, 35~40점)에 걸린 사례 목록을 적는다.
3) cases/ 와 rules/ 의 파일은 수정하지 않는다.
"""

TEAM_PROMPT = (
    """\
팀원 3명을 만들어서 아래 작업을 나눠 처리해 줘.
- 팀원 A: case_01 ~ case_20 판정
- 팀원 B: case_21 ~ case_40 판정
- 팀원 C: rules/ 의 규칙과 A·B 결과를 대조하고, 컷오프 경계(60~65점, 35~40점) 사례를 다시 계산해 검수
리드는 검수가 끝난 결과를 합쳐 아래 형식으로 저장한다.

"""
    + PROMPT
)


# ── 판정 엔진 (n8n Competency Engine 이식) ─────────────────────────────────
def js_round(x: float) -> int:
    """JavaScript Math.round 와 같은 반올림(0.5는 위로)."""
    return math.floor(x + 0.5)


def readiness_score(case: dict) -> int:
    items = [case["understanding"], case["selfEfficacy"], case["safety"], case["communication"]]
    total = sum(items) + EXP_MAP.get(case["experience"], 1)
    return js_round((total - 5) / 20 * 100)


def role_for(score: int) -> str:
    if score >= LEAD_CUTOFF:
        return ROLE_LEAD
    if score >= CO_CUTOFF:
        return ROLE_CO
    return ROLE_ASSIST


def gaps_for(case: dict) -> list[str]:
    gaps = [text for key, text in GAP_RULES if case[key] <= 2]
    if EXP_MAP.get(case["experience"], 1) <= 1:
        gaps.append(EXP_GAP)
    return gaps


def expected_row(case: dict) -> dict:
    score = readiness_score(case)
    gaps = gaps_for(case)
    return {
        "case_id": case["case_id"],
        "trainee": case["trainee"],
        "disability_type": case["disabilityType"],
        "readiness_score": score,
        "role": role_for(score),
        "gaps": gaps,
    }


# ── n8n 워크플로 규칙 대조 (special-pe-practicum 점검) ──────────────────────
def check_workflow(path: Path = WORKFLOW_JSON) -> list[str]:
    """워크플로 JSON이 이 파일의 규칙 상수와 같은지 확인하고, 어긋난 점을 돌려준다."""
    problems: list[str] = []
    try:
        wf = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"워크플로 JSON을 읽지 못함: {exc}"]
    nodes = {n.get("name", ""): n for n in wf.get("nodes", [])}

    if wf.get("meta", {}).get("workflowId") != WORKFLOW_ID:
        problems.append(f"workflowId 가 {WORKFLOW_ID} 가 아님")

    engine = next((n for name, n in nodes.items() if name.startswith("Competency Engine")), None)
    code = (engine or {}).get("parameters", {}).get("jsCode", "")
    if not code:
        problems.append("Competency Engine 코드 노드를 찾지 못함")
    else:
        exp_literal = "{ " + ", ".join(f'"{k}": {v}' for k, v in EXP_MAP.items()) + " }"
        if exp_literal not in code:
            problems.append(f"경험 점수표가 {exp_literal} 와 다름")
        if "Math.round(((sum - 5) / 20) * 100)" not in code:
            problems.append("준비도 공식이 round((합계-5)/20*100) 과 다름")
        for key, text in GAP_RULES:
            if f"Number(d.{key}) <= 2" not in code or f'"{text}"' not in code:
                problems.append(f"결손 규칙 불일치: {key} → {text}")
        if "expScore <= 1" not in code or f'"{EXP_GAP}"' not in code:
            problems.append(f"결손 규칙 불일치: 경험 → {EXP_GAP}")
        if f'"{NO_GAP}"' not in code:
            problems.append(f"결손 없음 문구가 '{NO_GAP}' 가 아님")
        for dtype in DISABILITY_TYPES:
            if f'"{dtype}"' not in code:
                problems.append(f"장애유형별 적합화 노트에 {dtype} 없음")

    cutoffs = []
    for node in nodes.values():
        if node.get("type") == "n8n-nodes-base.if":
            for cond in node.get("parameters", {}).get("conditions", {}).get("conditions", []):
                if cond.get("operator", {}).get("operation") == "gte":
                    cutoffs.append(cond.get("rightValue"))
    if sorted(cutoffs) != sorted([LEAD_CUTOFF, CO_CUTOFF]):
        problems.append(f"분기 컷오프가 65/40 이 아님: {cutoffs}")

    form = next((n for n in nodes.values() if n.get("type") == "n8n-nodes-base.formTrigger"), None)
    fields = {
        f.get("fieldName"): [o.get("option") for o in f.get("fieldOptions", {}).get("values", [])]
        for f in (form or {}).get("parameters", {}).get("formFields", {}).get("values", [])
    }
    for key, label, want in [
        ("disabilityType", "장애유형", DISABILITY_TYPES),
        ("experience", "지도 경험", list(EXP_MAP)),
        ("activityType", "활동 유형", ACTIVITY_TYPES),
    ]:
        got = fields.get(key) or []
        if got != want:
            missing = [x for x in want if x not in got]
            added = [x for x in got if x not in want]
            problems.append(f"폼의 {label} 선택지가 다름: 빠짐 {missing}, 추가 {added}, 현재 {got}")

    table = next((n for n in nodes.values() if n.get("type") == "n8n-nodes-base.dataTable"), None)
    table_id = (table or {}).get("parameters", {}).get("dataTableId", {}).get("value")
    if table_id != DATA_TABLE_ID:
        problems.append(f"Data Table ID 가 {DATA_TABLE_ID} 가 아님: {table_id}")
    return problems


# ── 연습 데이터 40건 (결정적 생성: 같은 seed 면 언제나 같은 내용) ───────────
def _scores_for_sum(rng: random.Random, target: int) -> tuple[list[int], str]:
    for _ in range(10_000):
        exp = rng.choice(list(EXP_MAP))
        items = [rng.randint(1, 5) for _ in range(4)]
        if sum(items) + EXP_MAP[exp] == target:
            return items, exp
    raise RuntimeError(f"합계 {target} 를 만들지 못함")


def make_cases(seed: int = SEED, n: int = N_CASES) -> list[dict]:
    rng = random.Random(seed)
    disabilities = (DISABILITY_TYPES * math.ceil(n / len(DISABILITY_TYPES)))[:n]
    rng.shuffle(disabilities)
    cases = []
    for i in range(1, n + 1):
        if i in BOUNDARY_SUMS:
            items, exp = _scores_for_sum(rng, BOUNDARY_SUMS[i])
        else:
            items, exp = [rng.randint(1, 5) for _ in range(4)], rng.choice(list(EXP_MAP))
        cases.append(
            {
                "case_id": f"case_{i:02d}",
                "trainee": f"P{i:02d}",
                "understanding": items[0],
                "selfEfficacy": items[1],
                "safety": items[2],
                "communication": items[3],
                "experience": exp,
                "disabilityType": disabilities[i - 1],
                "activityType": rng.choice(ACTIVITY_TYPES),
                "template": (i - 1) % 4,
                "day": rng.randint(2, 27),
                "students": rng.randint(4, 9),
                "minutes": rng.choice([40, 45, 50]),
            }
        )
    return cases


def render_case(c: dict) -> str:
    """같은 정보를 네 가지 기록 양식(목록·표·면담 회의록·로그)으로 쓴다."""
    p, d = c["trainee"], f"2026-11-{c['day']:02d}"
    u, se, sa, co = c["understanding"], c["selfEfficacy"], c["safety"], c["communication"]
    exp, dis, act = c["experience"], c["disabilityType"], c["activityType"]
    if c["template"] == 0:
        return (
            f"# 사전 역량진단 기록 — 실습생 {p}\n\n"
            f"- 작성일: {d}\n- 장애유형 이해도(1~5): {u}\n- 지도 경험: {exp}\n"
            f"- 지도 자기효능감(1~5): {se}\n- 안전·응급 지식(1~5): {sa}\n"
            f"- 의사소통 전략 숙지(1~5): {co}\n- 담당 학습자 주 장애유형: {dis}\n"
            f"- 수업 활동 유형: {act}\n\n"
            f"관찰 메모: 학생 {c['students']}명, 수업 {c['minutes']}분. 보조교사 1명 배치 예정.\n"
        )
    if c["template"] == 1:
        return (
            f"# 실습생 {p} 진단표 ({d})\n\n| 항목 | 응답 |\n|---|---|\n"
            f"| 장애유형 이해도 | {u} / 5 |\n| 지도 자기효능감 | {se} / 5 |\n"
            f"| 안전·응급 지식 | {sa} / 5 |\n| 의사소통 전략 숙지 | {co} / 5 |\n"
            f"| 지도 경험 | {exp} |\n| 담당 장애유형 | {dis} |\n| 활동 | {act} |\n\n"
            f"비고: {c['minutes']}분 수업 1회 참관 후 작성.\n"
        )
    if c["template"] == 2:
        return (
            f"# 사전 면담 회의록 (실습생 {p})\n\n"
            f"일시: {d} 15:00 / 참석: 지도교사, 실습생 {p}\n\n"
            f"{p}은(는) 장애유형 이해도를 5점 만점에 {u}점으로 답했다. "
            f'지도 경험은 "{exp}"이라고 했다.\n'
            f"자기효능감은 {se}점, 안전·응급 지식은 {sa}점, 의사소통 전략 숙지는 {co}점으로 자가 평가했다.\n"
            f"담당 학습자는 {dis} 학생이며, 수업 활동은 {act}이다.\n"
            f"학급 인원은 {c['students']}명이고, 다음 면담은 7일 뒤로 잡았다.\n"
        )
    return (
        f"# 진단 로그 {p}\n\n"
        f"기록일={d}\n"
        f"이해도={u}; 경험={exp}; 효능감={se}; 안전={sa}; 의사소통={co}\n"
        f"장애유형={dis}; 활동={act}\n"
        f"메모: 참여 학생 {c['students']}명 중 1명 결석, 수업 {c['minutes']}분.\n"
    )


def lab_files(cases: list[dict], team: bool = False) -> dict[str, str]:
    """실험 폴더 하나에 들어갈 파일들 (상대 경로 → 내용)."""
    files = {f"cases/{c['case_id']}.md": render_case(c) for c in cases}
    files["rules/ape-practicum-diagnosis.workflow.json"] = WORKFLOW_JSON.read_text(encoding="utf-8")
    files["PROMPT.md"] = TEAM_PROMPT if team else PROMPT
    return files


def cmd_init(lab_dir: Path, force: bool = False) -> int:
    lab_dir = lab_dir.expanduser().resolve()
    cases = make_cases()
    for run in RUN_NAMES:
        run_dir = lab_dir / run
        if run_dir.exists() and any(run_dir.iterdir()):
            if not force:
                print(f"이미 있음: {run_dir}  (다시 만들려면 --force)", file=sys.stderr)
                return 1
            shutil.rmtree(run_dir)
        for rel, text in lab_files(cases, team=(run == "team")).items():
            target = run_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        (run_dir / "out").mkdir(exist_ok=True)
    print(f"실험 폴더 생성: {lab_dir}")
    for run in RUN_NAMES:
        print(f"  {lab_dir / run}  (cases 40건 + rules + PROMPT.md)")
    print("on/ 과 off/ 의 내용은 완전히 같습니다. team/ 은 팀원 분담 요청문만 다릅니다.")
    return 0


# ── 채점 ────────────────────────────────────────────────────────────────────
def _norm_case_id(raw: str) -> str | None:
    m = re.search(r"(\d+)", raw or "")
    return f"case_{int(m.group(1)):02d}" if m else None


def _norm_role(raw: str) -> str:
    r = (raw or "").replace(" ", "")
    if "주도" in r:
        return ROLE_LEAD
    if "공동" in r:
        return ROLE_CO
    if "보조" in r or "관찰" in r:
        return ROLE_ASSIST
    return r


def _norm_gaps(raw: str) -> set[str]:
    parts = {g.strip() for g in re.split(r"[;；]", raw or "") if g.strip()}
    return set() if parts <= {NO_GAP} else parts - {NO_GAP}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def grade(run_dir: Path) -> dict:
    run_dir = Path(run_dir).expanduser()
    cases = make_cases()
    expected = {c["case_id"]: expected_row(c) for c in cases}
    result: dict = {
        "run": run_dir.name,
        "results_csv": False,
        "summary_md": (run_dir / "out" / "summary.md").is_file(),
        "rows_expected": len(expected),
        "rows_found": 0,
        "missing": [],
        "extra": [],
        "duplicates": [],
        "correct": {"readiness_score": 0, "role": 0, "disability_type": 0, "gaps": 0},
        "all_correct": 0,
        "mismatches": [],
        "format_warnings": [],
        "modified_inputs": [],
    }

    team = run_dir.name == "team"
    for rel, text in lab_files(cases, team=team).items():
        if rel == "PROMPT.md":
            continue
        path = run_dir / rel
        if not path.is_file() or _sha(path.read_text(encoding="utf-8")) != _sha(text):
            result["modified_inputs"].append(rel)

    csv_path = run_dir / "out" / "results.csv"
    if not csv_path.is_file():
        return result
    result["results_csv"] = True
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        header = [h.strip() for h in (reader.fieldnames or [])]
        if header != RESULT_COLUMNS:
            result["format_warnings"].append(f"열 순서/이름이 다름: {header}")
        rows = [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]

    seen: Counter = Counter()
    found: dict[str, dict] = {}
    for row in rows:
        cid = _norm_case_id(row.get("case_id", ""))
        if cid is None:
            result["format_warnings"].append(f"case_id 해석 불가: {row.get('case_id')!r}")
            continue
        seen[cid] += 1
        found.setdefault(cid, row)
    result["rows_found"] = len(rows)
    result["duplicates"] = sorted(cid for cid, n in seen.items() if n > 1)
    result["missing"] = sorted(set(expected) - set(found))
    result["extra"] = sorted(set(found) - set(expected))
    ids = [_norm_case_id(r.get("case_id", "")) for r in rows]
    if ids != sorted(ids, key=lambda x: x or ""):
        result["format_warnings"].append("case_id 가 오름차순이 아님")

    for cid, exp in expected.items():
        row = found.get(cid)
        if row is None:
            continue
        try:
            got_score = int(float(row.get("readiness_score", "")))
        except ValueError:
            got_score = None
        got_role = _norm_role(row.get("role", ""))
        if got_role != row.get("role", "") and got_role in (ROLE_LEAD, ROLE_CO, ROLE_ASSIST):
            result["format_warnings"].append(f"{cid} role 표기 다름: {row.get('role')!r}")
        checks = {
            "readiness_score": got_score == exp["readiness_score"],
            "role": got_role == exp["role"],
            "disability_type": row.get("disability_type", "") == exp["disability_type"],
            "gaps": _norm_gaps(row.get("gaps", "")) == set(exp["gaps"]),
        }
        for key, ok in checks.items():
            result["correct"][key] += int(ok)
        if all(checks.values()):
            result["all_correct"] += 1
        else:
            wrong = [k for k, ok in checks.items() if not ok]
            result["mismatches"].append(
                {
                    "case_id": cid,
                    "fields": wrong,
                    "expected": {k: exp[k] for k in wrong},
                    "got": {k: row.get(k, "") for k in wrong},
                }
            )
    return result


def print_grade(g: dict) -> None:
    n = g["rows_expected"]
    print(f"[채점] {g['run']}")
    if not g["results_csv"]:
        print("  out/results.csv 없음")
    else:
        print(f"  4개 항목 모두 정확: {g['all_correct']}/{n}")
        for key, label in [
            ("readiness_score", "준비도 점수"),
            ("role", "역할(65/40)"),
            ("disability_type", "장애유형"),
            ("gaps", "결손 항목"),
        ]:
            print(f"  - {label}: {g['correct'][key]}/{n}")
        for key, label in [("missing", "누락"), ("extra", "초과"), ("duplicates", "중복")]:
            if g[key]:
                print(f"  {label}: {', '.join(g[key])}")
        for m in g["mismatches"][:10]:
            print(f"  ✗ {m['case_id']} {m['fields']} 정답={m['expected']} 결과={m['got']}")
        if len(g["mismatches"]) > 10:
            print(f"  … 불일치 {len(g['mismatches']) - 10}건 더")
        for w in g["format_warnings"][:5]:
            print(f"  형식 경고: {w}")
    print(f"  out/summary.md: {'있음' if g['summary_md'] else '없음'}")
    if g["modified_inputs"]:
        print(f"  ⚠ 지시 위반 — 입력 파일이 바뀜: {', '.join(g['modified_inputs'][:5])}")


# ── 세션 기록(JSONL) 집계 ───────────────────────────────────────────────────
def projects_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def encode_project_dir(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def _iter_jsonl(path: Path):
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def find_sessions(run_dir: Path, root: Path | None = None) -> list[Path]:
    """RUN_DIR 에서 시작한 세션 기록 파일들 (최신 순)."""
    root = root or projects_root()
    real = Path(run_dir).expanduser().resolve()
    candidates = []
    direct = root / encode_project_dir(real)
    if direct.is_dir():
        candidates = list(direct.glob("*.jsonl"))
    if not candidates and root.is_dir():  # 경로 인코딩이 다를 때: cwd 필드로 찾기
        for f in root.glob("*/*.jsonl"):
            for obj in _iter_jsonl(f):
                if "cwd" in obj:
                    if Path(obj["cwd"]).resolve() == real:
                        candidates.append(f)
                    break
    return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)


def _ts(value: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def session_stats(path: Path) -> dict:
    usage_by_msg: dict[str, dict] = {}
    tools: Counter = Counter()
    callers: Counter = Counter()
    models: Counter = Counter()
    times: list[dt.datetime] = []
    cost_state: dict | None = None
    version = None
    for obj in _iter_jsonl(path):
        kind = obj.get("type")
        if kind == "cost-state":
            cost_state = obj
        if kind not in ("user", "assistant"):
            continue
        t = _ts(obj.get("timestamp", ""))
        if t:
            times.append(t)
        version = obj.get("version") or version
        if kind != "assistant":
            continue
        msg = obj.get("message") or {}
        mid = msg.get("id") or obj.get("uuid")
        if msg.get("model"):
            models[msg["model"]] += 0 if mid in usage_by_msg else 1
        usage = msg.get("usage") or {}
        merged = usage_by_msg.setdefault(mid, {})
        for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            merged[key] = max(merged.get(key, 0), int(usage.get(key) or 0))
        for block in msg.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tools[block.get("name", "?")] += 1
                callers[(block.get("caller") or {}).get("type", "unknown")] += 1

    tokens = Counter()
    for u in usage_by_msg.values():
        tokens.update(u)
    stats = {
        "session_file": str(path),
        "session_id": path.stem,
        "version": version,
        "models": dict(models),
        "api_messages": len(usage_by_msg),
        "tokens": dict(tokens),
        "tool_calls": sum(tools.values()),
        "tools": dict(tools.most_common()),
        "callers": dict(callers),
        "repl_calls": tools.get("REPL", 0),
        "wall_seconds": (max(times) - min(times)).total_seconds() if len(times) > 1 else None,
        "cost_usd": None,
        "api_seconds": None,
    }
    if cost_state:
        stats["cost_usd"] = cost_state.get("totalCostUSD")
        if cost_state.get("totalAPIDuration") is not None:
            stats["api_seconds"] = cost_state["totalAPIDuration"] / 1000
    return stats


def stats_for_run(run_dir: Path, root: Path | None = None) -> dict | None:
    """작업이 실제로 있었던(assistant 응답이 있는) 가장 최근 세션을 고른다."""
    for f in find_sessions(run_dir, root):
        s = session_stats(f)
        if s["api_messages"] > 0:
            return s
    return None


def print_stats(run_dir: Path, s: dict | None) -> None:
    print(f"[세션] {Path(run_dir).name}")
    if not s:
        print("  이 폴더에서 실행한 세션 기록을 찾지 못함 (claude 를 이 폴더에서 시작했는지 확인)")
        return
    tk = s["tokens"]
    print(f"  세션 {s['session_id']}  v{s['version']}  모델 {', '.join(s['models']) or '-'}")
    print(f"  REPL(Code Mode) 호출: {s['repl_calls']}  /  전체 도구 호출: {s['tool_calls']}  {s['tools']}")
    print(f"  호출 주체(caller): {s['callers']}")
    print(
        f"  API 응답 {s['api_messages']}회 · 출력 토큰 {tk.get('output_tokens', 0):,} · "
        f"입력 {tk.get('input_tokens', 0):,} · 캐시 읽기 {tk.get('cache_read_input_tokens', 0):,} · "
        f"캐시 쓰기 {tk.get('cache_creation_input_tokens', 0):,}"
    )
    wall = f"{s['wall_seconds']:.0f}초" if s["wall_seconds"] is not None else "-"
    api = f"{s['api_seconds']:.0f}초" if s["api_seconds"] is not None else "-(세션 종료 후 기록됨)"
    cost = f"${s['cost_usd']:.4f}" if s["cost_usd"] is not None else "-(세션 종료 후 기록됨)"
    print(f"  경과 {wall} · API 시간 {api} · 비용 {cost}")


# ── 비교 보고서 ─────────────────────────────────────────────────────────────
def _fmt(v, kind: str = "int") -> str:
    if v is None:
        return "-"
    if kind == "sec":
        return f"{v:.0f}초"
    if kind == "usd":
        return f"${v:.4f}"
    return f"{v:,}"


def _delta(on, off) -> str:
    if not on or not off:
        return ""
    return f" ({(on - off) / off * 100:+.0f}%)"


def build_report(lab_dir: Path, root: Path | None = None) -> tuple[str, list[str]]:
    lab_dir = Path(lab_dir).expanduser()
    runs = [r for r in RUN_NAMES if (lab_dir / r).is_dir()]
    grades = {r: grade(lab_dir / r) for r in runs}
    stats = {r: stats_for_run(lab_dir / r, root) for r in runs}
    warnings: list[str] = []
    if "on" in stats and stats["on"] and stats["on"]["repl_calls"] == 0:
        warnings.append("ON 실행에 REPL 호출이 없습니다 → Code Mode가 실제로 켜지지 않았을 수 있음 (시작 문구 확인)")
    if "off" in stats and stats["off"] and stats["off"]["repl_calls"] > 0:
        warnings.append("OFF 실행에 REPL 호출이 있습니다 → 끄기 실패 (=0 을 붙여 시작했는지 확인)")
    for r in runs:
        if stats[r] is None:
            warnings.append(f"{r}: 세션 기록 없음 (아직 실행 전이거나 다른 폴더에서 시작함)")
        if grades[r]["modified_inputs"]:
            warnings.append(f"{r}: 입력 파일이 바뀜 → 지시 위반 {grades[r]['modified_inputs'][:3]}")
    models = {r: tuple(sorted(stats[r]["models"])) for r in runs if stats[r]}
    if len(set(models.values())) > 1:
        warnings.append(f"실행마다 모델이 다릅니다 → 공정 비교 아님 {models}")

    def g(r, key):
        return grades[r]["correct"][key] if grades[r]["results_csv"] else None

    def s(r, fn):
        return fn(stats[r]) if stats[r] else None

    def tok_in(x):
        t = x["tokens"]
        return t.get("input_tokens", 0) + t.get("cache_read_input_tokens", 0) + t.get("cache_creation_input_tokens", 0)

    # (지표, 값 함수, 표시 형식, OFF 대비 증감 표시 여부)
    rows = [
        ("Code Mode 흔적: REPL 호출", lambda r: s(r, lambda x: x["repl_calls"]), "int", False),
        (
            "4개 항목 모두 정확 (/40)",
            lambda r: grades[r]["all_correct"] if grades[r]["results_csv"] else None,
            "int",
            False,
        ),
        ("준비도 점수 정확", lambda r: g(r, "readiness_score"), "int", False),
        ("역할(65/40) 정확", lambda r: g(r, "role"), "int", False),
        ("장애유형 정확", lambda r: g(r, "disability_type"), "int", False),
        ("결손 항목 정확", lambda r: g(r, "gaps"), "int", False),
        ("전체 도구 호출 수", lambda r: s(r, lambda x: x["tool_calls"]), "int", True),
        ("API 응답 수", lambda r: s(r, lambda x: x["api_messages"]), "int", True),
        ("출력 토큰", lambda r: s(r, lambda x: x["tokens"].get("output_tokens", 0)), "int", True),
        ("입력 토큰(캐시 포함)", lambda r: s(r, tok_in), "int", True),
        ("경과 시간(첫 기록~마지막 기록)", lambda r: s(r, lambda x: x["wall_seconds"]), "sec", True),
        ("API 시간", lambda r: s(r, lambda x: x["api_seconds"]), "sec", True),
        ("비용", lambda r: s(r, lambda x: x["cost_usd"]), "usd", True),
    ]
    head = "| 지표 | " + " | ".join(runs) + " |"
    lines = [
        "# Code Mode ON/OFF 비교 보고서",
        "",
        f"- 실험 폴더: `{lab_dir}`",
        f"- 작성: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 과제: 연습용 실습생 진단 기록 {N_CASES}건 → 준비도·역할(65/40)·결손 판정 (seed {SEED})",
        "",
        head,
        "|---|" + "---|" * len(runs),
    ]
    for label, fn, kind, cmp in rows:
        vals = {r: fn(r) for r in runs}
        cells = []
        for r in runs:
            cell = _fmt(vals[r], kind)
            if cmp and r != "off":
                cell += _delta(vals[r], vals.get("off"))
            cells.append(cell)
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "괄호 안 %는 OFF 대비 증감입니다. API 시간·비용은 세션을 종료(/exit)한 뒤에 기록됩니다.", ""]
    if warnings:
        lines += ["## 확인 필요", ""] + [f"- ⚠ {w}" for w in warnings] + [""]
    for r in runs:
        mism = grades[r]["mismatches"]
        if mism:
            lines += [f"## {r}: 불일치 사례 ({len(mism)}건)", ""]
            for m in mism[:15]:
                lines.append(f"- {m['case_id']} {m['fields']} 정답 {m['expected']} / 결과 {m['got']}")
            lines.append("")
    for r in runs:
        if stats[r]:
            lines += [f"- {r} 세션 기록: `{stats[r]['session_file']}`"]
    return "\n".join(lines) + "\n", warnings


# ── 설정(~/.claude/settings.json) ──────────────────────────────────────────
def user_settings_path() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "settings.json"


def _load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("settings.json 최상위가 객체({})가 아닙니다")
    return data


def cmd_settings(action: str, path: Path | None = None) -> int:
    path = path or user_settings_path()
    try:
        data = _load_settings(path)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"{path} 를 읽지 못해 아무것도 바꾸지 않았습니다: {exc}", file=sys.stderr)
        return 1
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    if action == "show":
        print(f"{path}")
        for key in (ENV_TEAMS, ENV_CODE_MODE):
            print(f"  env.{key} = {env.get(key, '(없음)')}")
        print(f"  teammateMode = {data.get('teammateMode', '(없음 → 기본 in-process)')}")
        return 0
    if action == "on":
        env.update({ENV_TEAMS: "1", ENV_CODE_MODE: "1"})
    else:
        for key in (ENV_TEAMS, ENV_CODE_MODE):
            env.pop(key, None)
    if env:
        data["env"] = env
    else:
        data.pop("env", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(f"{path.name}.bak-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, backup)
        print(f"백업: {backup}")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    verb = "추가" if action == "on" else "제거"
    print(f"{path} 에 팀 기능 + Code Mode 설정을 {verb}했습니다.")
    return cmd_settings("show", path)


# ── 사전 점검 ───────────────────────────────────────────────────────────────
def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None


def install_kind(real_path: str) -> str:
    if "/.local/share/claude/versions/" in real_path:
        return "네이티브 설치 프로그램(curl … install.sh)"
    if "node_modules" in real_path:
        return "npm 설치 (문서상 npm 패키지도 같은 네이티브 실행 파일을 설치함)"
    if "Caskroom" in real_path or "Cellar" in real_path or "homebrew" in real_path:
        return "Homebrew 설치"
    return "기타 설치"


def cmd_check() -> int:
    ok = True

    def line(mark: str, msg: str) -> None:
        print(f"  {mark} {msg}")

    print("[1] 실행 환경")
    if os.environ.get("CLAUDE_CODE_REMOTE"):
        line("✗", "지금은 클라우드 세션입니다. Code Mode는 PC 터미널의 대화형 claude 에서만 됩니다.")
        ok = False
    else:
        line("✓", f"로컬 터미널 ({sys.platform})")
    if os.environ.get("TMUX"):
        line("!", "tmux 안입니다. teammateMode 가 auto/tmux 이면 팀원이 분할 창에서 Code Mode 없이 시작됩니다.")
    if os.environ.get("TERM_PROGRAM") == "iTerm.app":
        line("!", "iTerm2 입니다. teammateMode 가 auto/iterm2 이면 팀원이 분할 창에서 Code Mode 없이 시작됩니다.")

    print("[2] Claude Code")
    exe = shutil.which("claude")
    if not exe:
        line("✗", "claude 명령을 찾지 못했습니다. 설치: curl -fsSL https://claude.ai/install.sh | bash")
        ok = False
    else:
        real = os.path.realpath(exe)
        line("✓", f"{exe} → {real}")
        line("·", f"설치 방식 추정: {install_kind(real)}")
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            out = ""
            line("✗", f"claude --version 실행 실패: {exc}")
        ver = parse_version(out)
        if ver is None:
            line("✗", f"버전을 읽지 못함: {out.strip()!r}")
            ok = False
        else:
            vs = ".".join(map(str, ver))
            if ver >= MIN_CODE_MODE_TEAMS:
                line("✓", f"v{vs} — Code Mode + 팀 기능 함께 사용 가능 (v2.1.326 이상)")
            elif ver >= MIN_CODE_MODE:
                line("!", f"v{vs} — Code Mode 단독은 가능, 팀과 함께 쓰려면 claude update (v2.1.326 이상)")
            else:
                line("✗", f"v{vs} — Code Mode 는 v2.1.323 이상 필요: claude update")
                ok = False

    print("[3] 설정")
    for key in (ENV_TEAMS, ENV_CODE_MODE):
        if key in os.environ:
            line("·", f"셸 환경 변수 {key}={os.environ[key]}")
    try:
        data = _load_settings(user_settings_path())
        env = data.get("env") if isinstance(data.get("env"), dict) else {}
        for key in (ENV_TEAMS, ENV_CODE_MODE):
            line("·", f"~/.claude/settings.json env.{key} = {env.get(key, '(없음)')}")
            if env.get(key) == "0":
                line("!", f"{key} 가 0 입니다. 0 이 한 곳이라도 있으면 다른 곳의 1 보다 우선해 꺼집니다.")
        mode = data.get("teammateMode")
        if mode in ("tmux", "iterm2") or (
            mode == "auto" and (os.environ.get("TMUX") or os.environ.get("TERM_PROGRAM") == "iTerm.app")
        ):
            line("!", f"teammateMode={mode} → 팀원이 분할 창으로 열려 Code Mode 없이 시작될 수 있음")
        else:
            line("✓", f"teammateMode={mode or '(기본 in-process)'} → 팀원도 Code Mode 로 실행")
    except (json.JSONDecodeError, ValueError) as exc:
        line("✗", f"~/.claude/settings.json 형식 오류: {exc}")
        ok = False

    print("[4] special-pe-practicum n8n 규칙 대조")
    problems = check_workflow()
    if problems:
        ok = False
        for p in problems:
            line("✗", p)
    else:
        line("✓", "워크플로 JSON 과 실습 도구의 규칙(65/40·경험 점수·결손 5종·장애유형 5종·ID)이 일치")

    print("결과:", "준비 완료" if ok else "위 ✗ 항목을 먼저 해결하세요")
    return 0 if ok else 1


# ── CLI ─────────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Code Mode ON/OFF 비교 실습 도구 (특수체육 현장 교육실습)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="사전 점검")
    p = sub.add_parser("settings", help="~/.claude/settings.json 에 팀 기능 + Code Mode 추가/제거")
    p.add_argument("action", choices=["on", "off", "show"])
    p.add_argument("--file", type=Path, help="설정 파일 경로(기본 ~/.claude/settings.json)")
    p = sub.add_parser("init", help="실험 폴더(on/off/team) 생성")
    p.add_argument("lab_dir", type=Path)
    p.add_argument("--force", action="store_true", help="이미 있으면 지우고 다시 생성")
    p = sub.add_parser("grade", help="out/results.csv 채점")
    p.add_argument("run_dir", type=Path)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("stats", help="세션 기록 집계")
    p.add_argument("run_dir", type=Path)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("report", help="비교 보고서 report.md 작성")
    p.add_argument("lab_dir", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "check":
        return cmd_check()
    if args.cmd == "settings":
        return cmd_settings(args.action, args.file)
    if args.cmd == "init":
        return cmd_init(args.lab_dir, args.force)
    if args.cmd == "grade":
        g = grade(args.run_dir)
        print(json.dumps(g, ensure_ascii=False, indent=2)) if args.json else print_grade(g)
        return 0 if g["results_csv"] else 1
    if args.cmd == "stats":
        s = stats_for_run(args.run_dir)
        print(json.dumps(s, ensure_ascii=False, indent=2)) if args.json else print_stats(args.run_dir, s)
        return 0 if s else 1
    if args.cmd == "report":
        text, warnings = build_report(args.lab_dir)
        out = Path(args.lab_dir).expanduser() / "report.md"
        out.write_text(text, encoding="utf-8")
        print(text)
        print(f"저장: {out}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
