"""lab.py 테스트 — 실제 Claude Code 실행 없이 픽스처로 검증한다."""

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lab  # noqa: E402


# ── 판정 엔진: n8n Competency Engine 과 같은 결과 ──────────────────────────
def case(u=3, se=3, sa=3, co=3, exp="1-2회", dis="지적장애"):
    return {
        "case_id": "case_01",
        "trainee": "P01",
        "understanding": u,
        "selfEfficacy": se,
        "safety": sa,
        "communication": co,
        "experience": exp,
        "disabilityType": dis,
    }


@pytest.mark.parametrize(
    ("items", "exp", "score", "role"),
    [
        ((4, 4, 4, 3), "1-2회", 65, "주도지도"),  # 합계 18 → 경계 65
        ((4, 4, 3, 3), "1-2회", 60, "공동지도"),  # 합계 17
        ((3, 3, 3, 1), "1-2회", 40, "공동지도"),  # 합계 13 → 경계 40
        ((3, 3, 2, 1), "1-2회", 35, "보조·관찰"),  # 합계 12
        ((1, 1, 1, 1), "없음", 0, "보조·관찰"),
        ((5, 5, 5, 5), "여러 번", 100, "주도지도"),
    ],
)
def test_readiness_and_role_boundaries(items, exp, score, role):
    c = case(*items, exp=exp)
    assert lab.readiness_score(c) == score
    assert lab.role_for(score) == role


def test_gaps_follow_workflow_order():
    c = case(u=2, se=1, sa=3, co=2, exp="없음")
    assert lab.gaps_for(c) == ["장애유형 이해 부족", "자기효능감 낮음", "의사소통 전략 미흡", "현장 지도 경험 없음"]
    assert lab.gaps_for(case(u=3, se=3, sa=3, co=3, exp="1-2회")) == []


def test_js_round_matches_math_round():
    assert lab.js_round(2.5) == 3
    assert lab.js_round(-0.5) == 0
    assert lab.js_round(64.49) == 64


# ── special-pe-practicum 점검: 워크플로 JSON 과 규칙 상수 대조 ───────────────
def test_repo_workflow_matches_rules():
    assert lab.check_workflow() == []


def test_check_workflow_detects_changed_cutoff(tmp_path):
    wf = json.loads(lab.WORKFLOW_JSON.read_text(encoding="utf-8"))
    for node in wf["nodes"]:
        if node["type"] == "n8n-nodes-base.if":
            for cond in node["parameters"]["conditions"]["conditions"]:
                if cond["rightValue"] == 65:
                    cond["rightValue"] = 70
    broken = tmp_path / "wf.json"
    broken.write_text(json.dumps(wf, ensure_ascii=False), encoding="utf-8")
    problems = lab.check_workflow(broken)
    assert any("65/40" in p for p in problems)


def test_check_workflow_detects_missing_disability_and_table(tmp_path):
    text = lab.WORKFLOW_JSON.read_text(encoding="utf-8")
    text = text.replace('"청각장애"', '"기타장애"').replace("s7lc68owevdCH6wV", "XXXX")
    broken = tmp_path / "wf.json"
    broken.write_text(text, encoding="utf-8")
    problems = lab.check_workflow(broken)
    assert any("청각장애" in p for p in problems)
    assert any("Data Table" in p for p in problems)


# ── 연습 데이터 ─────────────────────────────────────────────────────────────
def test_cases_are_deterministic_and_balanced():
    a, b = lab.make_cases(), lab.make_cases()
    assert a == b and len(a) == 40
    rows = [lab.expected_row(c) for c in a]
    for dtype in lab.DISABILITY_TYPES:
        assert sum(r["disability_type"] == dtype for r in rows) == 8
    assert {r["role"] for r in rows} == {"주도지도", "공동지도", "보조·관찰"}
    scores = {r["readiness_score"] for r in rows}
    assert {35, 40, 60, 65} <= scores
    for i, target in lab.BOUNDARY_SUMS.items():
        assert rows[i - 1]["readiness_score"] == (target - 5) * 5


def test_rendered_case_contains_all_values():
    for c in lab.make_cases():
        text = lab.render_case(c)
        for key in ("understanding", "selfEfficacy", "safety", "communication"):
            assert str(c[key]) in text
        for word in (c["experience"], c["disabilityType"], c["activityType"], c["trainee"]):
            assert word in text


def test_init_creates_identical_on_off(tmp_path):
    assert lab.cmd_init(tmp_path) == 0
    on = {p.relative_to(tmp_path / "on"): p.read_bytes() for p in (tmp_path / "on").rglob("*") if p.is_file()}
    off = {p.relative_to(tmp_path / "off"): p.read_bytes() for p in (tmp_path / "off").rglob("*") if p.is_file()}
    assert on == off and len(on) == 42  # 40 cases + rules + PROMPT
    assert "팀원 3명" in (tmp_path / "team" / "PROMPT.md").read_text(encoding="utf-8")
    assert lab.cmd_init(tmp_path) == 1  # 이미 있으면 거부
    assert lab.cmd_init(tmp_path, force=True) == 0


# ── 채점 ────────────────────────────────────────────────────────────────────
def write_results(run_dir: Path, rows: list[dict]):
    out = run_dir / "out"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "results.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=lab.RESULT_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({**r, "gaps": ";".join(r["gaps"]) or lab.NO_GAP})


def perfect_rows():
    return [lab.expected_row(c) for c in lab.make_cases()]


def test_grade_perfect(tmp_path):
    lab.cmd_init(tmp_path)
    write_results(tmp_path / "on", perfect_rows())
    (tmp_path / "on" / "out" / "summary.md").write_text("# 요약\n", encoding="utf-8")
    g = lab.grade(tmp_path / "on")
    assert g["all_correct"] == 40
    assert g["missing"] == [] and g["mismatches"] == [] and g["modified_inputs"] == []
    assert g["summary_md"] is True


def test_grade_detects_errors_and_tampering(tmp_path):
    lab.cmd_init(tmp_path)
    rows = perfect_rows()
    rows[0] = {**rows[0], "readiness_score": rows[0]["readiness_score"] + 5}
    rows[1] = {**rows[1], "role": "주도지도" if rows[1]["role"] != "주도지도" else "공동지도"}
    del rows[-1]
    write_results(tmp_path / "off", rows)
    (tmp_path / "off" / "cases" / "case_05.md").write_text("바뀜", encoding="utf-8")
    g = lab.grade(tmp_path / "off")
    assert g["all_correct"] == 37
    assert g["missing"] == ["case_40"]
    assert {m["case_id"] for m in g["mismatches"]} == {"case_01", "case_02"}
    assert g["modified_inputs"] == ["cases/case_05.md"]


def test_grade_tolerates_formatting(tmp_path):
    lab.cmd_init(tmp_path)
    rows = perfect_rows()
    out = tmp_path / "on" / "out"
    with (out / "results.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(lab.RESULT_COLUMNS)
        for r in rows:
            role = {"보조·관찰": "보조/관찰"}.get(r["role"], r["role"])
            w.writerow(
                [
                    r["case_id"] + ".md",
                    r["trainee"],
                    r["disability_type"],
                    f"{r['readiness_score']}.0",
                    role,
                    "; ".join(r["gaps"]),
                ]
            )
    g = lab.grade(tmp_path / "on")
    assert g["all_correct"] == 40
    assert any("role 표기" in w for w in g["format_warnings"])


def test_grade_without_results(tmp_path):
    lab.cmd_init(tmp_path)
    g = lab.grade(tmp_path / "on")
    assert g["results_csv"] is False and g["all_correct"] == 0


# ── 세션 기록 집계 ──────────────────────────────────────────────────────────
def assistant(mid, block, usage, ts, model="claude-opus-5-5"):
    return {
        "type": "assistant",
        "timestamp": ts,
        "version": "2.1.332",
        "cwd": "/x",
        "message": {"id": mid, "model": model, "content": [block], "usage": usage},
    }


def write_session(path: Path, cwd: Path, repl: bool, cost: bool = True):
    u1 = {"input_tokens": 10, "output_tokens": 50, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200}
    u2 = {"input_tokens": 5, "output_tokens": 80, "cache_read_input_tokens": 2000, "cache_creation_input_tokens": 0}
    tool = "REPL" if repl else "Read"
    lines = [
        {"type": "user", "timestamp": "2026-11-29T10:00:00Z", "cwd": str(cwd), "message": {"content": "정리해 줘"}},
        # 같은 message.id 가 블록마다 반복 기록된다 → 사용량은 한 번만 세야 함
        assistant("m1", {"type": "thinking"}, u1, "2026-11-29T10:00:05Z"),
        assistant("m1", {"type": "tool_use", "name": tool, "caller": {"type": "direct"}}, u1, "2026-11-29T10:00:06Z"),
        assistant(
            "m2", {"type": "tool_use", "name": "Write", "caller": {"type": "direct"}}, u2, "2026-11-29T10:01:00Z"
        ),
        assistant("m2", {"type": "text", "text": "완료"}, u2, "2026-11-29T10:02:00Z"),
    ]
    if cost:
        lines.append({"type": "cost-state", "totalCostUSD": 0.25, "totalAPIDuration": 90000})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n{깨진 줄\n", encoding="utf-8")


def test_session_stats_dedupes_by_message_id(tmp_path):
    f = tmp_path / "s.jsonl"
    write_session(f, tmp_path, repl=True)
    s = lab.session_stats(f)
    assert s["api_messages"] == 2
    assert s["tokens"]["output_tokens"] == 130
    assert s["tokens"]["cache_read_input_tokens"] == 3000
    assert s["repl_calls"] == 1 and s["tool_calls"] == 2
    assert s["wall_seconds"] == 120
    assert s["cost_usd"] == 0.25 and s["api_seconds"] == 90
    assert s["models"] == {"claude-opus-5-5": 2}


def test_find_sessions_by_encoded_dir_and_cwd_fallback(tmp_path):
    root = tmp_path / "projects"
    run_on = tmp_path / "lab" / "on"
    run_off = tmp_path / "lab" / "off"
    run_on.mkdir(parents=True)
    run_off.mkdir(parents=True)
    write_session(root / lab.encode_project_dir(run_on.resolve()) / "a.jsonl", run_on.resolve(), repl=True)
    write_session(root / "other-encoding" / "b.jsonl", run_off.resolve(), repl=False, cost=False)
    s_on = lab.stats_for_run(run_on, root)
    s_off = lab.stats_for_run(run_off, root)
    assert s_on["repl_calls"] == 1
    assert s_off["repl_calls"] == 0 and s_off["cost_usd"] is None


def test_stats_skips_sessions_without_work(tmp_path):
    root = tmp_path / "projects"
    run = tmp_path / "on"
    run.mkdir()
    d = root / lab.encode_project_dir(run.resolve())
    write_session(d / "work.jsonl", run.resolve(), repl=True)
    empty = d / "confirm-only.jsonl"  # 확인 화면만 보고 재시작한 빈 세션
    empty.write_text(json.dumps({"type": "user", "cwd": str(run.resolve())}) + "\n", encoding="utf-8")
    assert lab.stats_for_run(run, root)["session_id"] == "work"


# ── 비교 보고서 ─────────────────────────────────────────────────────────────
def test_report_compares_and_warns(tmp_path):
    root = tmp_path / "projects"
    labdir = tmp_path / "lab"
    lab.cmd_init(labdir)
    write_results(labdir / "on", perfect_rows())
    write_results(labdir / "off", perfect_rows()[:-2])
    write_session(
        root / lab.encode_project_dir((labdir / "on").resolve()) / "s.jsonl", (labdir / "on").resolve(), repl=False
    )
    write_session(
        root / lab.encode_project_dir((labdir / "off").resolve()) / "s.jsonl", (labdir / "off").resolve(), repl=False
    )
    text, warnings = lab.build_report(labdir, root)
    assert "| 4개 항목 모두 정확 (/40) | 40 | 38 |" in text
    assert any("ON 실행에 REPL 호출이 없습니다" in w for w in warnings)
    assert any("team: 세션 기록 없음" in w for w in warnings)
    assert "(+0%)" in text  # 같은 토큰이면 증감 0%


# ── 설정 파일 추가/제거 ─────────────────────────────────────────────────────
def test_settings_on_off_preserves_other_keys(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"model": "opus", "env": {"FOO": "1"}}), encoding="utf-8")
    assert lab.cmd_settings("on", f) == 0
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["env"] == {"FOO": "1", lab.ENV_TEAMS: "1", lab.ENV_CODE_MODE: "1"}
    assert data["model"] == "opus"
    assert len(list(tmp_path.glob("settings.json.bak-*"))) == 1
    assert lab.cmd_settings("off", f) == 0
    assert json.loads(f.read_text(encoding="utf-8")) == {"model": "opus", "env": {"FOO": "1"}}


def test_settings_creates_file_and_refuses_invalid_json(tmp_path):
    f = tmp_path / "new" / "settings.json"
    assert lab.cmd_settings("on", f) == 0
    assert json.loads(f.read_text(encoding="utf-8"))["env"][lab.ENV_CODE_MODE] == "1"
    bad = tmp_path / "bad.json"
    bad.write_text("{ 깨진", encoding="utf-8")
    assert lab.cmd_settings("on", bad) == 1
    assert bad.read_text(encoding="utf-8") == "{ 깨진"


def test_parse_version_and_install_kind():
    assert lab.parse_version("2.1.332 (Claude Code)") == (2, 1, 332)
    assert lab.parse_version("") is None
    assert "네이티브" in lab.install_kind("/Users/a/.local/share/claude/versions/2.1.332")
    assert "npm" in lab.install_kind("/opt/homebrew/lib/node_modules/@anthropic-ai/claude-code/bin/claude")
