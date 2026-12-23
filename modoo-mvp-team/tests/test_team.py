"""team.py 단위 테스트 — python3 -m unittest discover -s modoo-mvp-team/tests

진짜 직원(코덱스·안티그래비티) 대신 가짜 직원 스크립트(stub)로 연결·대체·한도 규칙을 검사한다.
"""

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))

import team  # noqa: E402

NOW = dt.datetime(2026, 12, 21, 9, 0, tzinfo=team.KST)


class StubTeam:
    """임시 폴더에 가짜 직원 스크립트와 team.json 을 만든다."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.run = tmp / "run"
        (self.run / "briefs").mkdir(parents=True)
        self.brief = self.run / "briefs" / "brief.md"
        self.brief.write_text("# 지시서\n검수해 주세요.\n", encoding="utf-8")

    def stub(self, name: str, body: str) -> list:
        path = self.tmp / f"{name}.py"
        counter = self.tmp / f"{name}.count"
        path.write_text(
            "import sys, pathlib\n"
            f"c = pathlib.Path({str(counter)!r})\n"
            "c.write_text(str(int(c.read_text()) + 1 if c.exists() else 1))\n"
            "data = sys.stdin.read()\n" + textwrap.dedent(body),
            encoding="utf-8",
        )
        return [sys.executable, str(path)]

    def count(self, name: str) -> int:
        c = self.tmp / f"{name}.count"
        return int(c.read_text()) if c.exists() else 0

    @staticmethod
    def config(workers: dict, review=None, draft=None) -> dict:
        return {
            "workers": workers,
            "fallback": {"review": review or list(workers) + ["lead"], "draft": draft or list(workers) + ["lead"]},
            "max_rounds": 3,
            "timeout_sec": 30,
            "limit_default_hours": 5,
        }


OK_PASS = 'print("지적 1: 예산 근거 없음\\n## 결론\\n큰 문제 없음\\n통과")\n'
OK_FIX = 'print("지적 1: 일정 모순\\n## 결론\\n일정 고칠 것\\n\\n**고침**")\n'
# 코덱스 공식 한도 문구 형식 (openai/codex codex-rs/protocol/src/error.rs) — NOW(오전 9시) 기준 2시간 뒤
CODEX_LIMIT_MSG = (
    "You\u2019ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), "
    "visit https://chatgpt.com/settings/usage to purchase more credits or try again at 11:00 AM."
)
LIMIT_2H = f"sys.stderr.write({CODEX_LIMIT_MSG!r})\nsys.exit(1)\n"


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = StubTeam(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_falls_back_and_memos_limit_until(self):
        cfg = StubTeam.config(
            {
                "a": {"label": "A", "role": "검수", "command": self.t.stub("a", LIMIT_2H)},
                "b": {"label": "B", "role": "검수", "command": self.t.stub("b", OK_PASS), "cwd": "."},
            }
        )
        status = {"workers": {}}
        res = team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_OK)
        self.assertEqual(res["worker"], "b")
        self.assertEqual(res["verdict"], "통과")
        self.assertEqual(res["conclusion"], "큰 문제 없음")
        self.assertEqual(status["workers"]["a"]["state"], "limited")
        self.assertEqual(status["workers"]["a"]["until"], (NOW + dt.timedelta(hours=2)).isoformat())
        answer = Path(res["answer"]).read_text(encoding="utf-8")
        self.assertIn("연결 기록: a=한도 → b=연결됨", answer)
        log = (self.t.run / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(json.loads(log[-1])["worker"], "b")

    def test_memo_skips_limited_worker_without_calling(self):
        cfg = StubTeam.config(
            {
                "a": {"command": self.t.stub("a", OK_PASS)},
                "b": {"command": self.t.stub("b", OK_PASS)},
            }
        )
        until = (NOW + dt.timedelta(hours=3)).isoformat()
        status = {"workers": {"a": {"state": "limited", "until": until}}}
        res = team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["worker"], "b")
        self.assertEqual(self.t.count("a"), 0, "한도 메모가 있으면 부르지 않아야 함")
        self.assertEqual(res["attempts"][0]["result"], "skipped")

    def test_recheck_limited_worker_once_when_everyone_else_fails(self):
        # 메모에는 한도지만 실제로는 풀려 있음 → 한 번은 다시 전화해서 살린다
        cfg = StubTeam.config(
            {
                "a": {"command": self.t.stub("a", OK_FIX)},
                "b": {"command": ["이런-명령은-없음-xyz"]},
            }
        )
        until = (NOW + dt.timedelta(days=1)).isoformat()
        status = {"workers": {"a": {"state": "limited", "until": until}}}
        res = team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_OK)
        self.assertEqual(res["worker"], "a")
        self.assertEqual(res["verdict"], "고침")
        self.assertEqual(self.t.count("a"), 1)
        self.assertEqual(status["workers"]["a"]["state"], "ok", "메모가 낡았으면 고쳐 써야 함")
        self.assertEqual(status["workers"]["b"]["state"], "missing")
        self.assertTrue(res["attempts"][-1]["note"].startswith("재확인 전화"))

    def test_all_down_hands_back_to_lead(self):
        cfg = StubTeam.config(
            {
                "a": {"command": ["없는-명령-1"]},
                "b": {"enabled": False, "command": None, "todo": "agy 비대화식 실행 옵션 확인"},
                "c": {"command": self.t.stub("c", LIMIT_2H)},
            }
        )
        status = {"workers": {}}
        res = team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_LEAD)
        self.assertIn("새 창", res["message"])
        self.assertIn(str(self.t.brief), res["message"])
        results = [a["result"] for a in res["attempts"]]
        self.assertEqual(results[:3], ["missing", "disabled", "limited"])
        self.assertNotIn("b", status["workers"], "설정 안 된 직원은 상태를 덮어쓰지 않음")

    def test_lead_entry_stops_chain(self):
        cfg = StubTeam.config(
            {"a": {"command": ["없는-명령"]}, "b": {"command": self.t.stub("b", OK_PASS)}}, review=["a", "lead", "b"]
        )
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_LEAD)
        self.assertEqual(self.t.count("b"), 0)

    def test_review_without_one_word_verdict(self):
        cfg = StubTeam.config(
            {
                "a": {
                    "command": self.t.stub(
                        "a", 'print("좋은 점도 있고 아쉬운 점도 있습니다. 통과인지 고침인지는 상황에 따라 다릅니다.")\n'
                    )
                }
            }
        )
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_NO_VERDICT)
        self.assertIn("한 단어", res["message"])

    def test_draft_needs_no_verdict(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", 'print("## 결론\\n초안 완료")\n')}})
        res = team.dispatch(cfg, {"workers": {}}, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_OK)
        self.assertIsNone(res["verdict"])
        self.assertTrue((self.t.run / "sandbox").is_dir(), "초안 직원은 빈 작업 폴더에서 일함")

    def test_round_limit_stops_before_calling(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", OK_PASS)}})
        res = team.dispatch(
            cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, round_no=4, now=NOW
        )
        self.assertEqual(res["exit_code"], team.EXIT_ROUND_LIMIT)
        self.assertEqual(self.t.count("a"), 0)

    def test_exclude_author_from_review(self):
        cfg = StubTeam.config(
            {"a": {"command": self.t.stub("a", OK_PASS)}, "b": {"command": self.t.stub("b", OK_PASS)}}
        )
        res = team.dispatch(
            cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, exclude=("a",), now=NOW
        )
        self.assertEqual(res["worker"], "b")
        self.assertEqual(self.t.count("a"), 0, "쓴 직원에게 검사를 맡기지 않음")

    def test_long_brief_goes_through_stdin(self):
        self.t.brief.write_text("가" * 40_000, encoding="utf-8")
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", 'print("받은 글자 수", len(data))\nprint("통과")\n')}})
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_OK)
        self.assertIn("받은 글자 수 40000", Path(res["answer"]).read_text(encoding="utf-8"))

    def test_limit_message_with_exit_zero_is_limit(self):
        cfg = StubTeam.config(
            {"a": {"command": self.t.stub("a", 'print("You\\u2019ve hit your usage limit. Try again later.")\n')}}
        )
        status = {"workers": {}}
        res = team.dispatch(cfg, status, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_LEAD)
        self.assertEqual(status["workers"]["a"]["state"], "limited")
        self.assertEqual(status["workers"]["a"]["until"], (NOW + dt.timedelta(hours=5)).isoformat())

    def test_answer_files_never_overwrite(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", OK_PASS)}})
        r1 = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        r2 = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertNotEqual(r1["answer"], r2["answer"])


class VerdictTests(unittest.TestCase):
    def test_variants(self):
        # 규칙: 비어 있지 않은 마지막 줄이 한 단어일 때만 (CLAUDE.md 4절 3항)
        self.assertEqual(team.extract_verdict("내용\n통과"), "통과")
        self.assertEqual(team.extract_verdict("내용\n**고침**"), "고침")
        self.assertEqual(team.extract_verdict("통과.\n\n"), "통과")
        self.assertIsNone(team.extract_verdict("내용\n판정: 통과"), "한 단어가 아님")
        self.assertIsNone(team.extract_verdict("통과\n## 참고\n추가 의견 있음"), "마지막 줄이 아님")
        self.assertIsNone(team.extract_verdict("통과인지 고침인지 한 단어로 끝내"))


class StatusTests(unittest.TestCase):
    def test_render_shows_until_and_todo(self):
        cfg = {
            "workers": {
                "codex": {"label": "코덱스", "role": "검수"},
                "agy": {"label": "안티그래비티", "role": "초안", "enabled": False, "todo": "옵션 확인"},
            }
        }
        status = {
            "workers": {
                "codex": {
                    "state": "limited",
                    "checked_at": NOW.isoformat(),
                    "until": "2026-12-21T14:00:00+09:00",
                    "note": "한도",
                }
            }
        }
        md = team.render_status_md(status, cfg, NOW)
        self.assertIn("| 코덱스 (`codex`) | 검수 | 한도 |", md)
        self.assertIn("2026-12-21T14:00:00+09:00", md)
        self.assertIn("| 안티그래비티 (`agy`) | 초안 | 설정 필요 |", md)
        self.assertIn("옵션 확인", md)


class SourceCheckTests(unittest.TestCase):
    PAGES = {
        "https://example.org/a": (200, "<html><body><p>지원 한도는   1인당 최대 금액입니다</p></body></html>", None),
        "https://example.org/b": (200, "<p>다른 내용</p>", None),
        "https://example.org/gone": (404, "", "HTTP 404"),
    }

    def fetch(self, url):
        return self.PAGES.get(url, (None, "", "URLError: blocked"))

    def test_open_and_quote(self):
        text = "\n".join(
            [
                '근거: https://example.org/a — "지원 한도는 1인당 최대 금액"',
                '근거: https://example.org/b — "지원 한도는 1인당 최대 금액"',
                "근거: https://example.org/gone.",
                "참고: https://example.org/a",
            ]
        )
        rep = team.check_sources(text, fetch=self.fetch)
        verdicts = [u["verdict"] for u in rep["urls"]]
        self.assertEqual(verdicts, ["확인됨", "문구 없음", "안 열림", "열림·인용 없음(사람 확인)"])
        self.assertEqual(rep["urls"][2]["url"], "https://example.org/gone", "끝 마침표 제거")
        self.assertEqual(rep["exit_code"], team.EXIT_SOURCES)

    def test_numbers_need_human_tick(self):
        rep = team.check_sources('사용자 300명, 전환율 12.5%, 단가 1,200,000원\n"인용"만 있음', fetch=self.fetch)
        self.assertEqual([n["value"] for n in rep["numbers"]], ["300명", "12.5%", "1,200,000원"])
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN)
        md = team.render_sources_md(rep, "답.md")
        self.assertIn("| [ ] | 1 | 300명 |", md)

    def test_clean_text_passes(self):
        rep = team.check_sources('근거: https://example.org/a "지원 한도는 1인당 최대 금액"', fetch=self.fetch)
        self.assertEqual(rep["exit_code"], team.EXIT_OK)


class BudgetTests(unittest.TestCase):
    TABLE = "\n".join(
        [
            "| 비목 | 단가 | 수량 | 금액 |",
            "|---|---:|---:|---:|",
            "| 노트북 | 2,500,000원 | 1대 | 2,500,000원 |",
            "| 외주 개발 | 120만 | 3개월 | 3,600,000 |",
            "| 서버 | 50,000원 | 12개월 | 500,000원 |",
            "| 홍보물 | — | — | 300,000원 |",
            "| 합계 | | | 6,900,000원 |",
        ]
    )

    def test_detects_row_total_and_missing_basis(self):
        rep = team.check_budget(self.TABLE)
        problems = {p["label"]: p["problem"] for p in rep["problems"]}
        self.assertEqual(rep["item_sum"], 6_900_000)
        self.assertIn("단가×수량=600,000 ≠ 금액 500,000", problems["서버"])
        self.assertEqual(problems["홍보물"], "단가×수량 근거 없음")
        self.assertNotIn("노트북", problems)
        self.assertNotIn("외주 개발", problems, "120만 × 3 = 3,600,000")
        self.assertNotIn("합계", problems)
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET)

    def test_total_mismatch_and_cap(self):
        text = self.TABLE.replace("| 합계 | | | 6,900,000원 |", "| 합계 | | | 7,000,000원 |")
        rep = team.check_budget(text, cap=team.parse_money("650만"))
        msgs = " / ".join(p["problem"] for p in rep["problems"])
        self.assertIn("합계 7,000,000 ≠ 이 표의 항목 합 6,900,000", msgs)
        self.assertIn("항목 합 6,900,000 > 상한 6,500,000", msgs)

    def test_clean_budget_passes(self):
        text = "| 항목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| 장비 | 100,000 | 2 | 200,000 |\n| 계 | | | 200,000 |"
        rep = team.check_budget(text, cap=1_000_000)
        self.assertEqual(rep["exit_code"], team.EXIT_OK)

    def test_parse_money_units(self):
        self.assertEqual(team.parse_money("2,500만 원"), 25_000_000)
        self.assertEqual(team.parse_money("1.5억"), 150_000_000)
        self.assertIsNone(team.parse_money("—"))


class RoundTwoFixTests(unittest.TestCase):
    """1회전 검수(새 창)가 직접 재현한 결함마다 하나씩."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = StubTeam(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    # ── 한도 해제 시각: 코덱스 공식 형식 ──
    def test_reset_at_same_day_next_day_and_dated(self):
        self.assertEqual(team.parse_reset_at(CODEX_LIMIT_MSG, NOW), NOW.replace(hour=11))
        self.assertEqual(
            team.parse_reset_at("Try again at 8:15 AM.", NOW),
            (NOW + dt.timedelta(days=1)).replace(hour=8, minute=15),
            "이미 지난 시각이면 다음 날",
        )
        self.assertEqual(
            team.parse_reset_at(" or try again at Dec 23rd, 2026 1:05 PM.", NOW),
            dt.datetime(2026, 12, 23, 13, 5, tzinfo=team.KST),
        )
        self.assertEqual(team.parse_reset_at("try again at Jan 1st, 2027 12:30 AM", NOW).hour, 0)
        res = team.classify_failure("You\u2019ve hit your usage limit. Try again later.", NOW, 5)
        self.assertEqual(res["until"], (NOW + dt.timedelta(hours=5)).isoformat())

    def test_short_draft_mentioning_hando_is_not_a_limit(self):
        draft = 'print("정부지원금 한도 안에서 앱 시제품을 만든다. 금액 [확인 필요]\\n## 결론\\n초안 완료")\n'
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", draft)}})
        status = {"workers": {}}
        res = team.dispatch(cfg, status, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_OK)
        self.assertEqual(status["workers"]["a"]["state"], "ok")

    def test_failure_in_korean_hando_still_counts(self):
        res = team.classify_failure("사용 한도를 초과했습니다.", NOW, 5)
        self.assertEqual(res["result"], "limited")

    # ── 결론 추출 ──
    def test_conclusion_skips_body_section_and_takes_last(self):
        text = "## 결론 및 기대효과\n본문 내용\n## 출처\n- a\n## 결론\n팀장이 볼 세 줄\n통과"
        self.assertEqual(team.extract_conclusion(text), "팀장이 볼 세 줄")
        self.assertEqual(team.extract_conclusion("## 결론\n첫째\n## 결론\n둘째"), "둘째")

    # ── 팀장이 본문을 붙여 넣지 않는다: {{첨부: 경로}} ──
    def test_attachment_is_expanded_mechanically(self):
        (self.t.run / "answers").mkdir()
        (self.t.run / "answers" / "draft_r1_a.md").write_text("초안 본문 123", encoding="utf-8")
        self.t.brief.write_text("검수하라\n{{첨부: answers/draft_r1_a.md}}\n끝", encoding="utf-8")
        cfg = StubTeam.config({"b": {"command": self.t.stub("b", 'print(data)\nprint("통과")\n')}})
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        body = Path(res["answer"]).read_text(encoding="utf-8")
        self.assertIn("<<<첨부 시작: answers/draft_r1_a.md>>>\n초안 본문 123\n<<<첨부 끝", body)

    def test_inline_attachment_and_backtick_example(self):
        (self.t.run / "briefs" / "cap.md").write_text("상한 표", encoding="utf-8")
        text, missing = team.expand_attachments(
            "- 공고: {{첨부: briefs/cap.md}} 참고\n> 메모: `{{첨부: 경로}}` 줄은 바뀐다", self.t.run
        )
        self.assertEqual(missing, [])
        self.assertIn("- 공고: <<<첨부 시작: briefs/cap.md>>>\n상한 표\n<<<첨부 끝: briefs/cap.md>>> 참고", text)
        self.assertIn("`{{첨부: 경로}}`", text)

    def test_templates_report_their_unfilled_attachments(self):
        tpl = Path(__file__).resolve().parent.parent / "templates" / "review-brief.md"
        _, missing = team.expand_attachments(tpl.read_text(encoding="utf-8"), self.t.run)
        self.assertIn("answers/<초안 답 파일 이름>", missing, "채우지 않은 양식은 사용법 오류로 막힘")

    def test_missing_attachment_is_usage_error(self):
        self.t.brief.write_text("{{첨부: answers/없음.md}}", encoding="utf-8")
        cfg = StubTeam.config({"b": {"command": self.t.stub("b", OK_PASS)}})
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_USAGE)
        self.assertEqual(self.t.count("b"), 0)

    # ── 초안 쓴 직원은 검수에서 자동 제외 ──
    def test_drafter_is_auto_excluded_from_review(self):
        cfg = StubTeam.config(
            {
                "agy": {"enabled": False, "command": None},
                "codex": {"command": self.t.stub("codex", 'print("## 결론\\n초안")\n')},
            },
            draft=["agy", "codex", "lead"],
            review=["codex", "agy", "lead"],
        )
        status = {"workers": {}}
        d = team.dispatch(cfg, status, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(d["worker"], "codex", "agy가 꺼져 있으면 초안이 코덱스로 넘어감")
        r = team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(r["exit_code"], team.EXIT_LEAD, "코덱스가 자기 초안을 검수하지 않음 → 새 창")
        self.assertEqual(self.t.count("codex"), 1)
        self.assertEqual(
            r["attempts"][0],
            {"worker": "codex", "result": "excluded", "note": "이 작업의 초안을 쓴 직원이라 검수에서 자동 제외"},
        )


class BudgetRoundTwoTests(unittest.TestCase):
    def test_subtotal_rows_are_not_double_counted(self):
        text = "\n".join(
            [
                "| 비목 | 단가 | 수량 | 금액 |",
                "|---|---|---|---|",
                "| 노트북 | 2,000,000 | 1 | 2,000,000 |",
                "| 모니터 | 500,000 | 2 | 1,000,000 |",
                "| 소계 | | | 3,000,000 |",
                "| 외주 | 1,000,000 | 2 | 2,000,000 |",
                "| 소계 | | | 2,000,000 |",
                "| 합계 | | | 5,000,000 |",
            ]
        )
        rep = team.check_budget(text)
        self.assertEqual(rep["problems"], [])
        self.assertEqual(rep["item_sum"], 5_000_000)
        bad = text.replace("| 소계 | | | 3,000,000 |", "| 소계 | | | 3,100,000 |")
        self.assertIn("소계 3,100,000 ≠ 위 항목 합 3,000,000", team.check_budget(bad)["problems"][0]["problem"])

    def test_each_table_total_is_checked_separately(self):
        t1 = "| 항목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| A | 100 | 2 | 200 |\n| 합계 | | | 200 |"
        t2 = "| 항목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| B | 50 | 3 | 150 |\n| 합계 | | | 150 |"
        rep = team.check_budget(t1 + "\n\n본문\n\n" + t2, cap=180)
        self.assertEqual(len(rep["tables"]), 2)
        msgs = [p["problem"] for p in rep["problems"]]
        # 5회전: 상한은 표마다, 그리고 예산표가 여러 개면 전체 합도
        self.assertEqual(msgs[0], "1행 표의 항목 합 200 > 상한 180", "합계는 표마다, 상한도 표마다")
        self.assertTrue(msgs[1].startswith("예산표 2개 전체 합 350 > 상한 180"), msgs)
        self.assertEqual(len(msgs), 2)

    def test_compound_quantity_and_basis_column(self):
        text = "\n".join(
            [
                "| 비목 | 산출근거 | 금액 |",
                "|---|---|---|",
                "| 인건비 | 1,500,000원×2명×6개월 | 18,000,000원 |",
                "| 회의비 | 30,000원 x 4회 | 120,000원 |",
                "| 기타 | 별도 견적 | 500,000원 |",
            ]
        )
        rep = team.check_budget(text)
        self.assertEqual(rep["problems"], [])
        self.assertEqual([h["label"] for h in rep["needs_human"]], ["기타"])
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN)
        self.assertEqual(team.parse_qty("2명×6개월"), 12)
        qty_table = "| 비목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| 강사 | 300,000 | 2명×6회 | 3,600,000 |"
        self.assertEqual(team.check_budget(qty_table)["exit_code"], team.EXIT_OK)

    def test_kpi_table_with_only_total_column_is_ignored(self):
        text = "| 지표 | 1분기 | 2분기 | 합계 |\n|--|--|--|--|\n| 가입자 | 100 | 200 | 300 |"
        rep = team.check_budget(text)
        self.assertEqual((rep["rows"], rep["problems"]), ([], []))
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN, "읽은 금액 줄 0개는 통과가 아니라 사람 확인")
        budget = "| 비목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| 장비 | 100 | 2 | 200 |"
        both = team.check_budget(text + "\n\n" + budget)
        self.assertEqual((len(both["tables"]), both["exit_code"]), (1, team.EXIT_OK), "지표 표는 예산표로 세지 않음")

    def test_approved_items(self):
        text = "| 비목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| 노트북 | 100 | 1 | 100 |\n| 커피 | 5 | 2 | 10 |"
        rep = team.check_budget(text, approved=["노트북", "외주 개발"])
        self.assertEqual([(p["label"], p["problem"]) for p in rep["problems"]], [("커피", "승인 품목 목록에 없음")])


class SourceRoundTwoTests(unittest.TestCase):
    def test_pdf_and_hwp_go_to_human_not_fail(self):
        pages = {
            "https://gov.example/notice.pdf": (200, "%PDF-1.7 binary", None),
            "https://gov.example/download?id=3": (200, "HWP Document File\x00\x00", None),
        }
        text = 'https://gov.example/notice.pdf — "1인당 최대 지원"\nhttps://gov.example/download?id=3 — "집행 기준"'
        rep = team.check_sources(text, fetch=lambda u: pages[u])
        self.assertEqual([u["verdict"] for u in rep["urls"]], ["문서 파일(PDF·HWP) — 사람 확인"] * 2)
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN)


class RoundThreeFixTests(unittest.TestCase):
    """2회전 검수(새 창)가 재현한 결함마다 하나씩."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = StubTeam(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def fake_codex(self, tail: str) -> list:
        # 공식 출력 형식 흉내: stderr에 머리말 + 'user' + 지시서 원문 메아리, 끝에 오류 (exit 1)
        return self.t.stub(
            "codex",
            'sys.stderr.write("OpenAI Codex v0.0.0\\n--------\\nuser\\n" + data + "\\n")\n'
            f"sys.stderr.write({tail!r})\nsys.exit(1)\n",
        )

    # B: 지시서 메아리 속 '한도'로 한도를 오판하지 않고, 오류 메모는 실제 오류 줄
    def test_prompt_echo_does_not_fake_a_limit(self):
        self.t.brief.write_text("지원 한도는 5천만 원이다. 한도를 초과하지 않게 검수하라.", encoding="utf-8")
        cfg = StubTeam.config({"codex": {"command": self.fake_codex("ERROR: 401 Unauthorized: Not logged in\n")}})
        status = {"workers": {}}
        team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(status["workers"]["codex"]["state"], "error")
        self.assertIn("401 Unauthorized", status["workers"]["codex"]["note"])

    def test_real_limit_after_echo_is_still_read(self):
        self.t.brief.write_text("검수하라", encoding="utf-8")
        cfg = StubTeam.config({"codex": {"command": self.fake_codex("ERROR: " + CODEX_LIMIT_MSG + "\n")}})
        status = {"workers": {}}
        team.dispatch(cfg, status, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(status["workers"]["codex"]["state"], "limited")
        self.assertEqual(status["workers"]["codex"]["until"], NOW.replace(hour=11).isoformat())

    # D: 명령 이름을 PATH에서 실제 파일로 찾아 실행 (윈도우 codex.cmd 대비)
    def test_command_is_resolved_through_path(self):
        bindir = self.t.tmp / "bin"
        bindir.mkdir()
        exe = bindir / "fakeworker"
        exe.write_text(f"#!{sys.executable}\nimport sys\nsys.stdin.read()\nprint('## 결론\\n안녕')\n", encoding="utf-8")
        exe.chmod(0o755)
        cfg = StubTeam.config({"w": {"command": ["fakeworker"]}})
        with mock.patch.dict(os.environ, {"PATH": str(bindir) + os.pathsep + os.environ.get("PATH", "")}):
            res = team.dispatch(
                cfg, {"workers": {}}, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW
            )
        self.assertEqual(res["exit_code"], team.EXIT_OK)

    # F: 첨부된 초안에는 직원 이름·연결 기록 머리말이 없어야 한다
    def test_attached_answer_hides_author(self):
        cfg = StubTeam.config(
            {
                "agy": {"command": self.t.stub("agy", 'print("본문 초안\\n## 결론\\n완료")\n')},
                "codex": {"command": self.t.stub("codex", 'print(data)\nprint("통과")\n')},
            }
        )
        d = team.dispatch(cfg, {"workers": {}}, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        review = self.t.run / "briefs" / "review.md"
        review.write_text(f"검수\n{{{{첨부: answers/{Path(d['answer']).name}}}}}", encoding="utf-8")
        r = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=review, run_dir=self.t.run, now=NOW)
        sent = Path(r["answer"]).read_text(encoding="utf-8").split("\n---\n", 1)[1]
        self.assertIn("본문 초안", sent)
        self.assertNotIn("agy", sent)
        self.assertNotIn("연결 기록", sent)

    # H: 머리말의 '1회전' 같은 숫자는 확인표에 들어가지 않는다
    def test_check_sources_ignores_answer_header(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", 'print("근거 없는 문장\\n## 결론\\n끝")\n')}})
        d = team.dispatch(cfg, {"workers": {}}, task="draft", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        rep = team.check_sources(Path(d["answer"]).read_text(encoding="utf-8"), fetch=lambda u: (None, "", "x"))
        self.assertEqual((rep["numbers"], rep["exit_code"]), ([], team.EXIT_OK))

    # H: --round를 빠뜨려도 로그로 회전을 세어 상한이 작동
    def test_round_is_counted_from_log(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", OK_FIX)}})
        for expected in (1, 2, 3):
            res = team.dispatch(
                cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW
            )
            self.assertTrue(res["answer"].endswith(f"review_r{expected}_a.md"))
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_ROUND_LIMIT)
        self.assertEqual(self.t.count("a"), 3)

    # 실제 운영에서 나온 결함: 1회전 기록이 빠지고 2회전만 --round 2로 적혀 있으면
    # 건수(1)+1=2가 되어 같은 회전 번호가 두 번 찍혔다. 적힌 회전 번호의 최댓값도 본다.
    def test_round_counts_past_explicit_round(self):
        (self.t.run / "log.jsonl").write_text(
            json.dumps({"task": "draft", "round": 2, "who": "lead"}, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        self.assertEqual(team.next_round(self.t.run, "draft"), 3)
        self.assertEqual(team.next_round(self.t.run, "review"), 1)


class BudgetRoundThreeTests(unittest.TestCase):
    # A: 정부지원·자부담·합계 열 양식, 상한 초과를 놓치지 않는다
    def test_support_and_self_funding_columns(self):
        text = "\n".join(
            [
                "| 비목 | 산출근거 | 정부지원사업비(원) | 자기부담사업비(원) | 합계 |",
                "|---|---|---|---|---|",
                "| 외주개발 | 40,000,000원×2회 | 70,000,000 | 10,000,000 | 80,000,000 |",
                "| 장비 | 2,625,000원×4대 | 9,000,000 | 1,500,000 | 10,500,000 |",
                "| 합계 | | 79,000,000 | 11,500,000 | 90,500,000 |",
            ]
        )
        rep = team.check_budget(text, cap=team.parse_money("5000만"))
        msgs = [p["problem"] for p in rep["problems"]]
        self.assertEqual(rep["item_sum"], 90_500_000)
        # 4회전: 지원 상한은 정부지원 열 합과 비교한다(자부담 포함 총사업비가 아니라)
        self.assertIn("1행 표의 정부지원(지원금) 열 합 79,000,000 > 상한 50,000,000", msgs)
        self.assertEqual(len(msgs), 1, "구성 열 합은 맞으므로 상한 초과 하나뿐")
        bad = text.replace("| 9,000,000 | 1,500,000 |", "| 9,000,000 | 1,000,000 |")
        self.assertIn(
            "구성 열 합 10,000,000 ≠ 합계 10,500,000", [p["problem"] for p in team.check_budget(bad)["problems"]]
        )

    # A: (단위: 천원) 표는 원으로 바꿔 상한과 비교
    def test_thousand_won_unit(self):
        text = "(단위: 천원)\n| 비목 | 단가 | 수량 | 금액 |\n|--|--|--|--|\n| 외주 | 30,000 | 2 | 60,000 |\n| 합계 | | | 60,000 |"
        rep = team.check_budget(text, cap=50_000_000)
        self.assertEqual(rep["item_sum"], 60_000_000)
        self.assertEqual([p["problem"] for p in rep["problems"]], ["2행 표의 항목 합 60,000,000 > 상한 50,000,000"])

    # E: 승인 품목은 '비목' 열로 대조, '총사업비' 행은 합계
    def test_label_column_and_total_business_cost(self):
        text = "\n".join(
            [
                "| 구분 | 비목 | 단가 | 수량 | 금액 |",
                "|--|--|--|--|--|",
                "| 1 | 노트북 | 2,000,000 | 1 | 2,000,000 |",
                "| 2 | 외주 개발 | 1,000,000 | 2 | 2,000,000 |",
                "| 총사업비 | | | | 4,000,000 |",
            ]
        )
        rep = team.check_budget(text, approved=["노트북", "외주개발"])
        self.assertEqual(rep["problems"], [])
        self.assertEqual((rep["item_sum"], len(rep["totals"])), (4_000_000, 1))


class CliTests(unittest.TestCase):
    def test_new_run_and_status_and_budget_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            cfg = tmp / "team.json"
            cfg.write_text(
                json.dumps(
                    {"workers": {"x": {"label": "X", "command": ["없는-명령"]}}, "fallback": {"review": ["x", "lead"]}}
                ),
                encoding="utf-8",
            )
            base = [
                sys.executable,
                str(TOOLS / "team.py"),
                "--config",
                str(cfg),
                "--status-file",
                str(tmp / "status" / "s.json"),
                "--work",
                str(tmp / "work"),
            ]
            out = subprocess.run(base + ["new-run", "MVP 계획서"], capture_output=True, text=True, check=True)
            run_dir = Path(out.stdout.strip())
            self.assertTrue(run_dir.name.endswith("-mvp"))
            for sub in ("briefs", "answers", "sandbox", "final"):
                self.assertTrue((run_dir / sub).is_dir())
            out = subprocess.run(base + ["ping"], capture_output=True, text=True)
            self.assertEqual(out.returncode, team.EXIT_LEAD, "연결 안 된 직원이 있으면 0이 아님")
            self.assertIn("x: 미설치", out.stdout)
            self.assertIn("연결 0/1", out.stdout)
            self.assertTrue((tmp / "status" / "STATUS.md").exists())
            brief = run_dir / "briefs" / "b.md"
            brief.write_text("검수", encoding="utf-8")
            proc = subprocess.run(
                base + ["dispatch", "--task", "review", "--brief", str(brief), "--run", str(run_dir)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, team.EXIT_LEAD)
            budget = tmp / "b.md"
            budget.write_text(BudgetTests.TABLE, encoding="utf-8")
            proc = subprocess.run(
                base + ["check-budget", str(budget), "--cap", "2,500만"], capture_output=True, text=True
            )
            self.assertEqual(proc.returncode, team.EXIT_BUDGET)
            self.assertIn("금액 대조: 고침", proc.stdout)
            proc = subprocess.run(base + ["check-budget", str(tmp / "없음.md")], capture_output=True, text=True)
            self.assertEqual(proc.returncode, team.EXIT_USAGE, "없는 파일은 트레이스백이 아니라 사용법 오류")
            answer = run_dir / "answers" / "draft_r1_lead.md"
            answer.write_text("## 결론\n팀장 직접 초안", encoding="utf-8")
            subprocess.run(
                base + ["log-lead", "--run", str(run_dir), "--task", "draft", "--answer", str(answer)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(team.last_drafter(run_dir), "lead")


if __name__ == "__main__":
    unittest.main()


NO_VERDICT = 'print("지적 1: 일정 모순\\n## 결론\\n일정을 다시 볼 것")\n'
SUPPORT_HEAD = [
    "| 비목 | 산출근거 | 정부지원사업비(원) | 자기부담사업비(원) | 합계 |",
    "|---|---|---|---|---|",
]


class RoundFourFixTests(unittest.TestCase):
    """3회전 검수(새 창)가 재현한 결함마다 하나씩."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = StubTeam(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    # 중대 2: 칸 전체를 끝까지 읽는다. 못 읽으면 None(지어내지 않는다)
    def test_parse_money_reads_whole_cell(self):
        cases = {
            "1억 5,000만원": 150_000_000,
            "1억5천만원": 150_000_000,
            "1.5억": 150_000_000,
            "120만": 1_200_000,
            "1,200,000원": 1_200_000,
            "1억 2,345만 6,789원": 123_456_789,
            "1,200천원": 1_200_000,
            "₩ 3,000": 3_000,
        }
        for cell, want in cases.items():
            self.assertEqual(team.parse_money(cell), want, cell)
        self.assertEqual(team.parse_money("1,200", 1_000), 1_200_000, "숫자만 있으면 표 단위")
        for cell in ("오천만원", "1억 5천", "70%", "1,000(부가세 별도)", "1,500,000원 + 500,000원", "", "-"):
            self.assertIsNone(team.parse_money(cell), cell)

    def test_mixed_unit_amount_over_cap_is_caught(self):
        text = "\n".join(
            ["| 비목 | 단가 | 수량 | 금액 |", "|---|---|---|---|", "| 외주용역비 | 1억 5,000만원 | 1 | 1억 5,000만원 |"]
        )
        rep = team.check_budget(text, cap=120_000_000)
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET)
        self.assertEqual(rep["item_sum"], 150_000_000)

    def test_unreadable_cells_go_to_human_not_wrong_numbers(self):
        text = "\n".join(
            SUPPORT_HEAD
            + [
                "| 인건비 | 1,500,000원×6개월 + 500,000원 | 7,000,000 | 2,500,000 | 9,500,000 |",
                "| 비율 | | 70% | 30% | 100% |",
            ]
        )
        rep = team.check_budget(text)
        self.assertEqual(rep["problems"], [], "못 읽은 칸을 틀린 숫자로 대조하지 않는다")
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN)
        self.assertEqual(len(rep["needs_human"]), 2)

    # 중대 1: 지원 상한은 정부지원 열과 비교한다(구성 열이 없을 때만 금액 열)
    def test_cap_compares_support_column(self):
        ok = "\n".join(SUPPORT_HEAD + ["| 외주용역비 | 32,500,000원×2회 | 50,000,000 | 15,000,000 | 65,000,000 |"])
        rep = team.check_budget(ok, cap=team.parse_money("5000만"))
        self.assertEqual(rep["exit_code"], team.EXIT_OK, rep["problems"])
        self.assertEqual(rep["cap_basis"], "support")
        over = "\n".join(SUPPORT_HEAD + ["| 외주용역비 | 35,000,000원×2회 | 55,000,000 | 15,000,000 | 70,000,000 |"])
        rep = team.check_budget(over, cap=team.parse_money("5000만"))
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET)
        self.assertTrue(any("정부지원" in p["problem"] for p in rep["problems"]))
        rep = team.check_budget(ok, cap=team.parse_money("5000만"), cap_basis="total")
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET, "총사업비 기준을 고르면 합계 열과 비교")

    def test_cli_rejects_unreadable_cap(self):
        budget = self.t.tmp / "b.md"
        budget.write_text(BudgetTests.TABLE, encoding="utf-8")
        for cap in ("오천만원", "1억 5천만원"):
            proc = subprocess.run(
                [sys.executable, str(TOOLS / "team.py"), "check-budget", str(budget), "--cap", cap],
                capture_output=True,
                text=True,
            )
            want = team.EXIT_USAGE if cap == "오천만원" else None
            if want:
                self.assertEqual(proc.returncode, want, proc.stdout + proc.stderr)
            else:
                self.assertIn("상한 150,000,000원", proc.stdout)

    # 경미: 승인 품목은 품목 열과 대조(비목은 재료비 같은 분류)
    def test_approved_list_matches_item_column(self):
        text = "\n".join(
            [
                "| 비목 | 품목 | 단가 | 수량 | 금액 |",
                "|---|---|---|---|---|",
                "| 재료비 | 노트북 | 2,000,000 | 1 | 2,000,000 |",
            ]
        )
        rep = team.check_budget(text, approved=["노트북"])
        self.assertEqual(rep["exit_code"], team.EXIT_OK, rep["problems"])

    # 경미: --round를 직접 줘도 로그보다 뒤로 가지 않고, 판정 없음 재전송은 같은 회전
    def test_explicit_round_cannot_go_below_log(self):
        cfg = StubTeam.config({"a": {"command": self.t.stub("a", OK_FIX)}})
        for _ in range(2):
            team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        res = team.dispatch(
            cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, round_no=1, now=NOW
        )
        self.assertTrue(res["answer"].endswith("review_r3_a.md"), res["answer"])

    def test_no_verdict_resend_keeps_round(self):
        cfg = StubTeam.config({"n": {"command": self.t.stub("n", NO_VERDICT)}})
        res = team.dispatch(cfg, {"workers": {}}, task="review", brief_path=self.t.brief, run_dir=self.t.run, now=NOW)
        self.assertEqual(res["exit_code"], team.EXIT_NO_VERDICT)
        self.assertEqual(team.next_round(self.t.run, "review"), 1, "판정 없음은 회전으로 세지 않는다")


class RoundFiveFixTests(unittest.TestCase):
    """4회전 검수(새 창)가 재현한 결함마다 하나씩."""

    # 중대: 합계 줄의 구성 열(정부지원·자부담)도 위 항목들의 세로 합과, 그 줄의 구성 합=합계와 대조
    def test_total_row_part_columns_are_checked(self):
        rows = [
            "| 외주용역비 | 25,000,000원×2회 | 40,000,000 | 10,000,000 | 50,000,000 |",
            "| 장비 | 3,750,000원×4대 | 10,000,000 | 5,000,000 | 15,000,000 |",
        ]
        bad = "\n".join(SUPPORT_HEAD + rows + ["| 합계 | | 45,000,000 | 15,000,000 | 65,000,000 |"])
        rep = team.check_budget(bad, cap=team.parse_money("5000만"))
        msgs = [p["problem"] for p in rep["problems"]]
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET)
        self.assertTrue(any("정부지원사업비(원) 45,000,000 ≠ 위 항목 합 50,000,000" in m for m in msgs), msgs)
        self.assertTrue(any("구성 열 합 60,000,000 ≠ 합계 65,000,000" in m for m in msgs), msgs)
        good = "\n".join(SUPPORT_HEAD + rows + ["| 합계 | | 50,000,000 | 15,000,000 | 65,000,000 |"])
        self.assertEqual(team.check_budget(good, cap=team.parse_money("5000만"))["exit_code"], team.EXIT_OK)

    # 중대: 예산표가 여러 개면 전체 정부지원 합도 상한과 비교
    def test_cap_is_checked_across_tables(self):
        stage = SUPPORT_HEAD + ["| 외주용역비 | 20,000,000원×2회 | 30,000,000 | 10,000,000 | 40,000,000 |"]
        text = "\n".join(["## 1단계", *stage, "", "## 2단계", *stage])
        rep = team.check_budget(text, cap=team.parse_money("5000만"))
        self.assertEqual(rep["exit_code"], team.EXIT_BUDGET)
        self.assertTrue(any("전체" in p["problem"] and "60,000,000" in p["problem"] for p in rep["problems"]))

    # 경미: 숫자 확인표가 복합 금액을 한 덩어리로, 긴 단위를 먼저 잡는다
    def test_number_extraction_keeps_compound_amounts(self):
        rep = team.check_sources(
            "기간 6개월, 예산 1억 5,000만원, 인건비 1,500,000원×2명×6개월", fetch=lambda u: (None, "", "x")
        )
        nums = [n["value"] for n in rep["numbers"]]
        self.assertIn("1억 5,000만원", nums)
        self.assertIn("6개월", nums)
        self.assertNotIn("6개", nums)

    # 경미: 검수자(코덱스)는 작업 폴더 전체가 아니라 빈 검수 폴더에서 돈다
    def test_reviewer_runs_in_empty_folder(self):
        cfg = json.loads((TOOLS.parent / "team.json").read_text(encoding="utf-8"))
        self.assertNotEqual(cfg["workers"]["codex"]["cwd"], ".")


class RoundFiveFollowUpTests(unittest.TestCase):
    """5회전 검수(새 창)가 재현한 결함 — 품질 게이트 회전을 다 쓴 뒤 고친 것(재검수 전)."""

    HEAD = [
        "| 비목 | 품목 | 산출근거 | 정부지원사업비(원) | 자기부담사업비(원) | 합계 |",
        "|---|---|---|---|---|---|",
    ]

    # 중대: 어떤 구성 열이든 읽을 수 없는 칸은 사람 확인(6) — 조용히 건너뛰어 통과시키지 않는다
    def test_unreadable_self_funding_cell_needs_human(self):
        for cell in ("9,000,000(현물)", "오백만원"):
            text = "\n".join(self.HEAD + [f"| 재료비 | 노트북 | 2,000,000원×10대 | 15,000,000 | {cell} | 20,000,000 |"])
            rep = team.check_budget(text, cap=team.parse_money("5000만"), approved=["노트북"])
            self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN, cell)
            self.assertTrue(any("자기부담사업비(원) 칸을 읽을 수 없음" in h["problem"] for h in rep["needs_human"]))

    def test_dash_means_zero_in_part_column(self):
        text = "\n".join(self.HEAD + ["| 재료비 | 노트북 | 2,000,000원×10대 | 20,000,000 | - | 20,000,000 |"])
        rep = team.check_budget(text, cap=team.parse_money("5000만"))
        self.assertEqual(rep["exit_code"], team.EXIT_OK, rep["problems"] + rep["needs_human"])

    # 경미: 읽을 수 없는 구성 칸이 있는 묶음의 소계·합계 줄은 세로 합 대조를 지어내지 않는다
    def test_unreadable_part_skips_vertical_sum(self):
        text = "\n".join(
            self.HEAD
            + [
                "| 재료비 | 노트북 | 2,000,000원×1대 | 오백만원 | 0 | 2,000,000 |",
                "| 소계 | | | 2,000,000 | 0 | 2,000,000 |",
            ]
        )
        rep = team.check_budget(text)
        self.assertEqual(rep["problems"], [], "지어낸 '≠ 위 항목 합 0'이 없어야 한다")
        self.assertEqual(rep["exit_code"], team.EXIT_NEEDS_HUMAN)
