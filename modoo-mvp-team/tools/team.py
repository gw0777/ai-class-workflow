#!/usr/bin/env python3
"""모두의 창업 MVP 계획서 작성팀 — 팀장(클로드 코드)이 직원을 부르는 '내선 전화' 도구.

표준 라이브러리만 사용한다. 팀 규칙은 ../CLAUDE.md, 따라 하기는 ../README.md.

  python3 tools/team.py ping [이름 ...]          직원마다 '안녕' 한 마디 → 상태 메모 갱신
  python3 tools/team.py status                   상태 메모(한도 메모장) 출력
  python3 tools/team.py new-run <슬러그>          work/<run_id>/ 작업 폴더 만들기
  python3 tools/team.py dispatch --task draft|review --brief 지시서 --run 작업폴더
                                 [--round N] [--exclude 이름]
                                 (검수 때는 log.jsonl의 초안 작성자를 자동으로 뺀다.
                                  지시서의 {{첨부: 경로}} 줄은 그 파일 내용으로 바꿔 보낸다)
  python3 tools/team.py log-lead --run 작업폴더 --task draft|review --answer 답파일 [--who new-window]
                                 팀장 직접·새 창 처리를 기록
  python3 tools/team.py check-sources 답파일       주소를 실제로 열어 보고, 숫자 확인표 만들기
  python3 tools/team.py check-budget 파일 [--cap 금액] [--approved 승인품목.txt]
                                 단가×수량(산출근거)=금액·소계·합계·상한·승인 품목 대조

종료 코드: 0 정상 · 2 사용법 오류 · 3 모든 직원 불통(팀장 직접) · 4 판정 한 단어 없음
          · 5 회전 상한(사람 판단) · 6 사람 확인 필요 · 7 주소 확인 실패 · 8 금액 불일치
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TEAM_DIR = Path(__file__).resolve().parent.parent
KST = dt.timezone(dt.timedelta(hours=9))

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_LEAD = 3
EXIT_NO_VERDICT = 4
EXIT_ROUND_LIMIT = 5
EXIT_NEEDS_HUMAN = 6
EXIT_SOURCES = 7
EXIT_BUDGET = 8

LEAD = "lead"
PING_TEXT = "연결 확인입니다. '안녕'이라고 한 마디만 답하세요. 다른 말은 하지 마세요."

# 오류로 끝났을 때만 쓰는 넓은 한도 판정 ('한도'는 창업 서류 본문에도 흔하므로 정상 종료 답에는 쓰지 않는다)
LIMIT_RE = re.compile(
    r"rate.?limit|quota|usage.?limit|limit reached|too many requests|"
    r"resource.?exhausted|\b429\b|한도\S*\s*(?:초과|도달|소진)",
    re.I,
)
# 정상 종료(0)했는데 짧은 답이 한도 안내뿐일 때 쓰는 좁은 판정 (영문 CLI 안내 문구만)
STRONG_LIMIT_RE = re.compile(
    r"hit your usage limit|usage limit (?:reached|exceeded)|rate limit (?:reached|exceeded)|"
    r"quota exceeded|resource.?exhausted|too many requests",
    re.I,
)
RESET_IN_RE = re.compile(
    r"(?:try again|retry|resets?|available)\s+(?:in|after)\s+(?:about\s+)?"
    r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b",
    re.I,
)
# 코덱스 공식 형식 (openai/codex codex-rs/protocol/src/error.rs):
#   " try again at 3:45 PM."  (같은 날)  /  " try again at Dec 22nd, 2026 3:45 PM." (다른 날)
RESET_AT_RE = re.compile(
    r"try again at\s+(?:(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})(?:st|nd|rd|th),\s+(?P<year>\d{4})\s+)?"
    r"(?P<hour>\d{1,2}):(?P<min>\d{2})\s*(?P<ampm>AM|PM)",
    re.I,
)
MONTHS = {
    m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
# 마지막 줄이 `통과` 또는 `고침` 한 단어일 때만 판정으로 본다(굵게·마침표 정도만 허용).
VERDICT_RE = re.compile(r"^[\s>*_]*(통과|고침)[*_.!。]*\s*$")


# ───────────────────────── 공통 ─────────────────────────


def now_kst() -> dt.datetime:
    return dt.datetime.now(KST).replace(microsecond=0)


def parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value)
    except ValueError:
        return None


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ───────────────────────── 상태 메모(한도 메모장) ─────────────────────────

STATE_LABEL = {
    "unknown": "미확인",
    "ok": "연결됨",
    "missing": "미설치",
    "limited": "한도",
    "error": "오류",
    "disabled": "설정 필요",
    "skipped": "건너뜀(한도 메모)",
    "excluded": "제외(초안 작성자)",
}


def update_status(status: dict, name: str, result: dict, now: dt.datetime) -> None:
    entry = status.setdefault("workers", {}).setdefault(name, {})
    entry["state"] = result["result"]
    entry["checked_at"] = now.isoformat()
    entry["until"] = result.get("until")
    entry["note"] = result.get("note", "")


def render_status_md(status: dict, config: dict, now: dt.datetime) -> str:
    lines = [
        "# 직원 상태 메모 (한도 메모장)",
        "",
        f"> `tools/team.py`가 직원을 부를 때마다 자동으로 고친다. 마지막 생성: {now.isoformat()}",
        "> 규칙: 한도에 걸린 직원은 '풀리는 시각'까지 부르지 않는다. 단, 메모만 믿지 말고"
        " 대체 직원이 모두 안 될 때는 한 번은 다시 전화한다.",
        "",
        "| 직원 | 역할 | 상태 | 마지막 확인 | 풀리는 시각 | 메모 |",
        "|---|---|---|---|---|---|",
    ]
    workers = config.get("workers", {})
    for name, wcfg in workers.items():
        entry = status.get("workers", {}).get(name, {})
        state = entry.get("state", "unknown" if wcfg.get("enabled", True) else "disabled")
        lines.append(
            "| {label} (`{name}`) | {role} | {state} | {checked} | {until} | {note} |".format(
                label=wcfg.get("label", name),
                name=name,
                role=wcfg.get("role", ""),
                state=STATE_LABEL.get(state, state),
                checked=entry.get("checked_at", "—"),
                until=entry.get("until") or "—",
                note=(entry.get("note") or wcfg.get("todo") or "").replace("|", "/").replace("\n", " ")[:120],
            )
        )
    return "\n".join(lines) + "\n"


def save_status(status_path: Path, status: dict, config: dict, now: dt.datetime) -> None:
    write_json(status_path, status)
    status_path.with_name("STATUS.md").write_text(render_status_md(status, config, now), encoding="utf-8")


# ───────────────────────── 직원 부르기 ─────────────────────────


def parse_reset_at(text: str, now: dt.datetime) -> dt.datetime | None:
    """'try again at 3:45 PM' 또는 'try again at Dec 22nd, 2026 3:45 PM'을 실제 시각으로 바꾼다.
    시각은 직원 CLI가 도는 컴퓨터의 현지 시각이므로 now와 같은 시간대로 본다."""
    m = RESET_AT_RE.search(text)
    if not m:
        return None
    hour = int(m.group("hour")) % 12 + (12 if m.group("ampm").upper() == "PM" else 0)
    minute = int(m.group("min"))
    if m.group("year"):
        month = MONTHS.get(m.group("mon").lower()[:3])
        if not month:
            return None
        return dt.datetime(int(m.group("year")), month, int(m.group("day")), hour, minute, tzinfo=now.tzinfo)
    at = now.replace(hour=hour, minute=minute, second=0)
    return at if at > now else at + dt.timedelta(days=1)


def failure_tail(output: str, prompt: str, keep: int = 30) -> str:
    """오류 출력에서 판정에 쓸 꼬리만 남긴다.
    코덱스 exec는 오류 출력(stderr)에 'OpenAI Codex v…' 머리말과 'user' + 지시서 원문을 그대로 찍는다
    (codex-rs/exec/src/event_processor_with_human_output.rs). 지시서 속 낱말로 한도를 오판하지 않도록
    지시서 원문을 지우고, 비어 있지 않은 마지막 줄들만 본다."""
    if prompt.strip():
        output = output.replace(prompt.strip(), " ")
    lines = [ln for ln in output.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not re.match(r"^\s*(OpenAI Codex v|-{4,}\s*$|user\s*$)", ln)]
    return "\n".join(lines[-keep:])


def error_note(tail: str) -> str:
    """오류 메모는 첫 줄(머리말)이 아니라 마지막 'ERROR'·'error' 줄, 없으면 마지막 줄."""
    lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
    if not lines:
        return "출력 없음"
    errs = [ln for ln in lines if re.search(r"\berror\b|오류|실패|denied|unauthori[sz]ed|not logged in", ln, re.I)]
    return (errs[-1] if errs else lines[-1])[:120]


def classify_failure(text: str, now: dt.datetime, default_hours: float) -> dict:
    if LIMIT_RE.search(text):
        at = parse_reset_at(text, now)
        m = RESET_IN_RE.search(text)
        if at:
            until, note = at, "한도 — 메시지에 적힌 풀리는 시각(try again at)"
        elif m:
            amount = float(m.group(1))
            unit = m.group(2).lower()
            delta = dt.timedelta(minutes=amount) if unit.startswith("m") else dt.timedelta(hours=amount)
            until, note = now + delta, "한도 — 메시지에 적힌 남은 시간"
        else:
            until = now + dt.timedelta(hours=default_hours)
            note = f"한도 — 풀리는 시각이 안 적혀 기본 {default_hours:g}시간으로 메모"
        return {"result": "limited", "until": until.isoformat(), "note": note}
    return {"result": "error", "note": f"오류 — {error_note(text)}"}


def call_worker(
    name: str, wcfg: dict, text: str, cwd: Path, now: dt.datetime, *, timeout: float, default_hours: float
) -> dict:
    """직원 한 명을 부른다. 지시 내용은 명령줄이 아니라 표준입력으로 넘긴다(긴 자료도 안전)."""
    command = wcfg.get("command")
    if not wcfg.get("enabled", True) or not command:
        return {"result": "disabled", "note": "설정 필요 — " + wcfg.get("todo", "team.json에 command 입력")}
    cwd.mkdir(parents=True, exist_ok=True)
    # 윈도우에서 npm으로 깐 CLI는 codex.cmd 같은 배치 파일이다. 셸 없이 부르면 .exe만 찾으므로
    # shutil.which(PATHEXT 반영)로 실제 경로를 먼저 찾는다.
    resolved = shutil.which(command[0])
    if resolved is None:
        return {"result": "missing", "note": f"미설치 — '{command[0]}' 명령을 찾지 못함"}
    try:
        proc = subprocess.run(
            [resolved, *command[1:]],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(cwd),
        )
    except FileNotFoundError:
        return {"result": "missing", "note": f"미설치 — '{command[0]}' 명령을 찾지 못함"}
    except subprocess.TimeoutExpired:
        return {"result": "error", "note": f"시간 초과 — {timeout:g}초 안에 답이 없음"}
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0 or not out:
        return classify_failure(failure_tail(err + "\n" + out, text), now, default_hours)
    if len(out) < 600 and STRONG_LIMIT_RE.search(out) and not extract_verdict(out):
        # 정상 종료했지만 내용이 CLI의 한도 안내뿐인 경우 ('한도'라는 한국어 낱말만으로는 판정하지 않음)
        return classify_failure(out, now, default_hours)
    return {"result": "ok", "output": out, "note": "정상 응답"}


def extract_verdict(text: str) -> str | None:
    """비어 있지 않은 마지막 줄이 '통과' 또는 '고침' 한 단어일 때만 판정으로 본다."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    m = VERDICT_RE.match(lines[-1].strip())
    return m.group(1) if m else None


def extract_conclusion(text: str) -> str:
    """팀장은 결론만 읽는다: 제목이 정확히 '결론'인 마지막 절(본문의 '결론 및 기대효과' 같은 절은 제외),
    없으면 끝 15줄. 판정 줄은 따로 보고하므로 뺀다."""
    lines = text.rstrip().splitlines()
    if lines and VERDICT_RE.match(lines[-1].strip()):
        lines = lines[:-1]
    heads = [i for i, line in enumerate(lines) if re.match(r"^#{1,6}\s*결론\s*$", line.strip())]
    if heads:
        body = []
        for nxt in lines[heads[-1] + 1 :]:
            if re.match(r"^#{1,6}\s", nxt.strip()):
                break
            body.append(nxt)
        return "\n".join(body).strip()[:4000]
    return "\n".join(lines[-15:]).strip()[:4000]


ANSWER_MARK = "<!-- team.py 답 파일"


def strip_answer_header(text: str) -> str:
    """team.py가 붙인 답 파일 머리말(직원 이름·지시서 경로·연결 기록)을 떼고 본문만 돌려준다.
    검수자는 '쓴 사람을 모르는' 상태여야 하고, 머리말 속 숫자는 숫자 확인표에 넣지 않는다."""
    if text.lstrip().startswith(ANSWER_MARK) and "\n---\n" in text:
        return text.split("\n---\n", 1)[1].lstrip("\n")
    return text


# 줄 안 어디에 있어도 바꾼다. 백틱(`) 안의 표기는 설명용 예시이므로 그대로 둔다.
ATTACH_RE = re.compile(r"(?<!`)\{\{\s*첨부\s*:\s*([^}`]+?)\s*\}\}(?!`)")


def expand_attachments(brief_text: str, run_dir: Path) -> tuple[str, list[str]]:
    """지시서의 {{첨부: 경로}} 줄을 그 파일 내용으로 기계적으로 바꾼다.
    팀장이 초안·공고문 본문을 직접 읽고 붙여 넣지 않게 하기 위함(경로는 작업 폴더 기준 또는 절대 경로)."""
    missing: list[str] = []

    def repl(m: re.Match) -> str:
        rel = m.group(1)
        path = Path(rel) if Path(rel).is_absolute() else run_dir / rel
        if not path.is_file():
            missing.append(rel)
            return m.group(0)
        raw = path.read_text(encoding="utf-8", errors="replace")
        body = strip_answer_header(raw)
        # 답 파일 이름(draft_r1_agy.md)에는 직원 이름이 들어 있으므로 검수자에게는 중립 이름만 보인다
        name = "검수 대상 본문" if body is not raw else rel
        return f"<<<첨부 시작: {name}>>>\n{body.rstrip()}\n<<<첨부 끝: {name}>>>"

    return ATTACH_RE.sub(repl, brief_text), missing


def next_round(run_dir: Path, task: str) -> int:
    """log.jsonl의 같은 작업(draft/review) 기록 수와 적힌 회전 번호 중 큰 값 + 1.

    팀장이 --round를 빠뜨려도 회전 상한이 작동하고, 앞 회전 기록이 빠진 채 번호만 적혀 있어도
    같은 번호가 두 번 찍히지 않는다.
    """
    log = run_dir / "log.jsonl"
    if not log.exists():
        return 1
    done = highest = 0
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("task") != task or entry.get("no_verdict"):
            continue  # 판정 없음(종료 코드 4) 재전송은 같은 회전이다
        done += 1
        if isinstance(entry.get("round"), int):
            highest = max(highest, entry["round"])
    return max(done, highest) + 1


def last_drafter(run_dir: Path) -> str | None:
    """log.jsonl에서 가장 최근 초안을 쓴 직원 — 검수 때 자동으로 뺀다(만든 AI에게 검사를 맡기지 않는다)."""
    log = run_dir / "log.jsonl"
    if not log.exists():
        return None
    drafter = None
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("task") == "draft" and entry.get("worker"):
            drafter = entry["worker"]
    return drafter


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 100):
        cand = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not cand.exists():
            return cand
    raise RuntimeError(f"파일 이름이 너무 많음: {path}")


def dispatch(
    config: dict,
    status: dict,
    *,
    task: str,
    brief_path: Path,
    run_dir: Path,
    round_no: int | None = None,
    exclude: tuple[str, ...] = (),
    now: dt.datetime | None = None,
) -> dict:
    """대체 순서대로 직원을 불러 답 파일을 남긴다. 반환값의 exit_code로 다음 행동을 정한다.
    회전은 log.jsonl에서 센 값이 기준이다. round_no를 줘도 그보다 뒤로 갈 수 없다."""
    now = now or now_kst()
    round_no = max(round_no or 0, next_round(run_dir, task))
    max_rounds = int(config.get("max_rounds", 3))
    if round_no > max_rounds:
        return {
            "exit_code": EXIT_ROUND_LIMIT,
            "message": f"{max_rounds}회전(처음 1번 + 다시 보내기 {max_rounds - 1}번)을 넘었습니다. "
            "더 돌리지 말고 사람(사용자) 판단을 받으세요.",
            "attempts": [],
        }
    brief_text, missing = expand_attachments(brief_path.read_text(encoding="utf-8"), run_dir)
    if missing:
        return {
            "exit_code": EXIT_USAGE,
            "message": "지시서의 첨부 파일이 없습니다: " + ", ".join(missing),
            "attempts": [],
        }
    attempts: list[dict] = []
    if task == "review":
        drafter = last_drafter(run_dir)
        if drafter and drafter not in exclude:
            exclude = (*exclude, drafter)
            attempts.append(
                {"worker": drafter, "result": "excluded", "note": "이 작업의 초안을 쓴 직원이라 검수에서 자동 제외"}
            )
    workers = config.get("workers", {})
    order = [n for n in config.get("fallback", {}).get(task, []) if n not in exclude]
    timeout = float(config.get("timeout_sec", 900))
    default_hours = float(config.get("limit_default_hours", 5))
    deferred: list[str] = []

    def run_one(name: str, recheck: bool = False):
        wcfg = workers[name]
        cwd = run_dir / wcfg.get("cwd", "sandbox") if wcfg.get("cwd", "sandbox") != "." else run_dir
        res = call_worker(name, wcfg, brief_text, cwd, now, timeout=timeout, default_hours=default_hours)
        if res["result"] != "disabled":
            update_status(status, name, res, now)
        attempts.append(
            {
                "worker": name,
                "result": res["result"],
                "note": ("재확인 전화: " if recheck else "") + res.get("note", ""),
            }
        )
        return res

    for name in order:
        if name == LEAD:
            break
        if name not in workers:
            attempts.append({"worker": name, "result": "error", "note": "team.json에 없는 직원"})
            continue
        entry = status.get("workers", {}).get(name, {})
        until = parse_time(entry.get("until"))
        if entry.get("state") == "limited" and until and until > now:
            deferred.append(name)
            attempts.append(
                {"worker": name, "result": "skipped", "note": f"한도 메모: {until.isoformat()}까지 — 부르지 않음"}
            )
            continue
        res = run_one(name)
        if res["result"] == "ok":
            return finish(config, task, brief_path, run_dir, round_no, name, res, attempts, now)

    # 메모만 믿지 말고 한 번은 다시 전화한다.
    for name in deferred:
        res = run_one(name, recheck=True)
        if res["result"] == "ok":
            return finish(config, task, brief_path, run_dir, round_no, name, res, attempts, now)

    return {
        "exit_code": EXIT_LEAD,
        "attempts": attempts,
        "message": "모든 직원이 불통입니다. 대체 순서의 마지막: 팀장이 직접 처리합니다. "
        + (
            "검수라면 앞 대화를 모르는 새 창에 이 지시서를 그대로 주세요: "
            if task == "review"
            else "초안을 팀장이 직접 쓰되, 검수는 다른 직원이나 새 창에 맡기세요: "
        )
        + str(brief_path),
    }


def finish(config, task, brief_path, run_dir, round_no, name, res, attempts, now) -> dict:
    wcfg = config["workers"][name]
    answers = run_dir / "answers"
    answers.mkdir(parents=True, exist_ok=True)
    path = unique_path(answers / f"{task}_r{round_no}_{name}.md")
    chain = " → ".join(f"{a['worker']}={STATE_LABEL.get(a['result'], a['result'])}" for a in attempts)
    header = "\n".join(
        [
            ANSWER_MARK + ": 직원이 쓴 원문. 팀장은 '결론'과 마지막 판정만 읽는다. -->",
            f"# 답: {task} {round_no}회전 — {wcfg.get('label', name)}",
            "",
            f"- 직원: `{name}` ({wcfg.get('label', name)})",
            f"- 지시서: `{brief_path}`",
            f"- 받은 시각: {now.isoformat()}",
            f"- 연결 기록: {chain}",
            "",
            "---",
            "",
        ]
    )
    path.write_text(header + res["output"] + "\n", encoding="utf-8")
    verdict = extract_verdict(res["output"]) if task == "review" else None
    record = {
        "exit_code": EXIT_OK,
        "worker": name,
        "answer": str(path),
        "attempts": attempts,
        "verdict": verdict,
        "conclusion": extract_conclusion(res["output"]),
    }
    if task == "review" and verdict is None:
        record["exit_code"] = EXIT_NO_VERDICT
        record["message"] = (
            "판정 한 단어가 없습니다(흐지부지). 같은 직원에게 '통과인지 고침인지 한 단어로 끝내'를 붙여 다시 보내세요."
        )
    log = run_dir / "log.jsonl"
    with log.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "at": now.isoformat(),
                    "task": task,
                    "round": round_no,
                    "brief": str(brief_path),
                    "answer": str(path),
                    "worker": name,
                    "verdict": verdict,
                    "no_verdict": task == "review" and verdict is None,
                    "attempts": attempts,
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return record


def ping(config: dict, status: dict, names: list[str], now: dt.datetime, work_dir: Path) -> list[dict]:
    rows = []
    timeout = float(config.get("ping_timeout_sec", 180))
    default_hours = float(config.get("limit_default_hours", 5))
    for name in names:
        wcfg = config["workers"][name]
        res = call_worker(name, wcfg, PING_TEXT, work_dir / "_ping", now, timeout=timeout, default_hours=default_hours)
        flags = "—"
        if res["result"] == "ok" and wcfg.get("help_command"):
            try:
                help_cmd = wcfg["help_command"]
                hp = subprocess.run(
                    [shutil.which(help_cmd[0]) or help_cmd[0], *help_cmd[1:]],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                )
                missing = [s for s in wcfg.get("help_must_contain", []) if s not in hp.stdout + hp.stderr]
                flags = "확인됨" if not missing else "도움말에 없음: " + ", ".join(missing)
                if missing:
                    res["note"] = res.get("note", "") + f" / 옵션 확인 필요: {', '.join(missing)}"
            except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
                flags = f"도움말 확인 실패: {exc.__class__.__name__}"
        if res["result"] != "disabled":
            update_status(status, name, res, now)
        rows.append(
            {
                "worker": name,
                "result": res["result"],
                "note": res.get("note", ""),
                "answer": (res.get("output") or "")[:200],
                "flags": flags,
            }
        )
    return rows


# ───────────────────────── 확인 규칙: 주소와 숫자 ─────────────────────────

URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`“”]+")
QUOTE_RE = re.compile(r"[\"“]([^\"“”]{4,200})[\"”]")
NUM_RE = re.compile(
    r"(?<![\w.])\d[\d,]*(?:\.\d+)?\s*(?:억\s*(?:\d[\d,]*(?:\.\d+)?\s*(?:천만|백만|만))?|천만|백만|만)?\s*"
    r"(?:원|%|퍼센트|개월|시간|명|개|건|회|곳|대|주|일|년|배|점|달러)"
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def page_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return _norm(html.unescape(raw))


def fetch_url(url: str, timeout: float = 15) -> tuple[int | None, str, str | None]:
    req = urllib.request.Request(url, headers={"User-Agent": "team-source-check/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (확인 목적)
            body = resp.read(3_000_000).decode(resp.headers.get_content_charset() or "utf-8", "replace")
            return resp.status, body, None
    except urllib.error.HTTPError as exc:
        return exc.code, "", f"HTTP {exc.code}"
    except Exception as exc:  # 네트워크 차단·DNS 실패 등
        return None, "", f"{exc.__class__.__name__}: {exc}"[:160]


def is_document_file(url: str, body: str) -> bool:
    """공고문·집행지침은 PDF·HWP인 경우가 많다. 이 도구는 그 안의 글자를 읽지 못하므로
    '문구 없음'(근거 빼기)으로 오판하지 않고 '사람 확인'으로 돌린다."""
    path = urllib.parse.urlsplit(url).path.lower()
    return path.endswith((".pdf", ".hwp", ".hwpx")) or body.startswith("%PDF") or "\x00" in body[:2000]


def check_sources(text: str, fetch=fetch_url) -> dict:
    urls, numbers = [], []
    body = strip_answer_header(text)
    offset = len(text.splitlines()) - len(body.splitlines())
    for lineno, line in enumerate(body.splitlines(), 1 + offset):
        found = [u.rstrip(".,;:!?") for u in URL_RE.findall(line)]
        line_wo_urls = URL_RE.sub(" ", line)
        quotes = QUOTE_RE.findall(line_wo_urls)
        for url in found:
            code, body, error = fetch(url)
            opened = code is not None and 200 <= code < 400
            if not opened:
                verdict = "안 열림"
            elif is_document_file(url, body):
                verdict = "문서 파일(PDF·HWP) — 사람 확인"
            elif quotes:
                body_norm = page_text(body)
                missing = [q for q in quotes if _norm(q) not in body_norm]
                verdict = "확인됨" if not missing else "문구 없음"
            else:
                verdict = "열림·인용 없음(사람 확인)"
            urls.append(
                {"line": lineno, "url": url, "status": code, "error": error, "quotes": quotes, "verdict": verdict}
            )
        for m in NUM_RE.finditer(line_wo_urls):
            numbers.append({"line": lineno, "value": m.group(0).strip(), "context": line.strip()[:120]})
    failed = [u for u in urls if u["verdict"] in ("안 열림", "문구 없음")]
    needs_human = [u for u in urls if "사람 확인" in u["verdict"]]
    if failed:
        code = EXIT_SOURCES
    elif needs_human or numbers:
        code = EXIT_NEEDS_HUMAN
    else:
        code = EXIT_OK
    return {"exit_code": code, "urls": urls, "numbers": numbers}


def render_sources_md(report: dict, source: str) -> str:
    out = [
        f"# 주소·숫자 확인표 — `{source}`",
        "",
        "> 규칙: 주소와 숫자는 실제로 열어서 그 안에 정말 그 말이 있는지 확인하기 전까지 다음 단계로 넘기지 않는다.",
        "",
        "## 주소",
        "",
    ]
    if report["urls"]:
        out += ["| 줄 | 주소 | 결과 | 상태 | 인용 문구 |", "|---|---|---|---|---|"]
        for u in report["urls"]:
            out.append(
                f"| {u['line']} | {u['url']} | {u['verdict']} | {u['status'] or u['error']} | "
                f"{' / '.join(u['quotes']) or '—'} |"
            )
    else:
        out.append("주소 없음")
    out += ["", "## 숫자 (팀장이 근거를 보고 하나씩 체크)", ""]
    if report["numbers"]:
        out += ["| 확인 | 줄 | 숫자 | 문맥 |", "|---|---|---|---|"]
        for n in report["numbers"]:
            out.append(f"| [ ] | {n['line']} | {n['value']} | {n['context'].replace('|', '/')} |")
    else:
        out.append("숫자 없음")
    return "\n".join(out) + "\n"


# ───────────────────────── 금액 대조 ─────────────────────────


SUFFIX_MULT = {"억": 100_000_000, "천만": 10_000_000, "백만": 1_000_000, "만": 10_000, "천": 1_000}
UNIT_MULT = {"원": 1, "천원": 1_000, "만원": 10_000, "백만원": 1_000_000, "억원": 100_000_000}
UNIT_RE = re.compile(r"단위\s*[:：]?\s*(억원|백만원|천원|만원|원)")
COL_UNIT_RE = re.compile(r"\(\s*(억원|백만원|천원|만원|원)\s*\)")
BUDGET_HEAD_KEYS = (
    "비목",
    "품목",
    "단가",
    "산출근거",
    "산출내역",
    "금액",
    "사업비",
    "지원금",
    "자부담",
    "부담",
    "예산",
    "비용",
)
PART_KEYS = ("사업비", "지원금", "자부담", "부담금", "현금", "현물")
SUPPORT_KEYS = ("정부지원", "지원금", "국비", "보조금")
TOTAL_LABEL_RE = re.compile(r"합계|총계|총액|총사업비|사업비계|^계$")


_N = r"(\d+(?:\.\d+)?)"
MONEY_RE = re.compile(rf"^(?:{_N}억)?(?:{_N}천만)?(?:{_N}백만)?(?:{_N}만)?(?:{_N}천)?{_N}?(억원|백만원|천원|만원|원)?$")
MONEY_PARTS = (100_000_000, 10_000_000, 1_000_000, 10_000, 1_000)


def parse_money(cell: str, unit: int = 1) -> int | None:
    """칸 전체를 끝까지 읽어 원으로 바꾼다. '1,200,000원', '120만', '1.5억', '1억 5,000만원', '1억5천만원'.
    숫자만 있으면 표의 단위(unit, 예: 천원=1000)를 곱한다. 억·만·원 같은 표시가 붙어 있으면 그 표시를 따른다.
    한글 숫자(오천만원), %, 덧셈, 괄호 설명처럼 끝까지 읽을 수 없는 칸은 None — 앞부분만 읽어 지어내지 않는다."""
    s = re.sub(r"[,\s₩]", "", cell)
    m = MONEY_RE.match(s)
    if not s or not m or not any(m.group(k) for k in range(1, 7)):
        return None
    if m.group(1) and m.group(5) and not any(m.group(k) for k in (2, 3, 4)):
        return None  # '1억 5천'은 1억 5천만인지 1억 5천 원인지 모호하다 — 사람 확인
    total = sum(float(m.group(k + 1)) * mult for k, mult in enumerate(MONEY_PARTS) if m.group(k + 1))
    has_suffix = any(m.group(k) for k in range(1, 6))
    if m.group(6):
        word = m.group(7)
        mult = UNIT_MULT[word] if word else (1 if has_suffix else unit)
        total += float(m.group(6)) * mult
    elif m.group(7) and m.group(7) != "원":
        return None  # '1만천원'처럼 끝 단위가 앞 숫자와 겹치는 표기
    return int(round(total))


MULT_SPLIT_RE = re.compile(r"\s*[×xX*]\s*")


def parse_qty(cell: str) -> float | None:
    """'3개월' → 3, '2명×6개월' → 12 (×·x·*로 이은 수량은 곱한다). 읽을 수 없으면 None."""
    parts = [p for p in MULT_SPLIT_RE.split(cell.replace(",", "").strip()) if p]
    if not parts:
        return None
    total = 1.0
    for part in parts:
        m = re.match(r"^(\d+(?:\.\d+)?)\s*[가-힣A-Za-z]*$", part.strip())
        if not m:
            return None  # '6개월 + 500,000원'처럼 숫자 뒤에 다른 계산이 붙으면 사람 확인
        total *= float(m.group(1))
    return total


def parse_basis(cell: str, unit: int = 1) -> int | None:
    """산출근거 '1,500,000원×2명×6개월' → 첫 인수는 금액, 나머지는 수량으로 곱한다."""
    parts = [p for p in MULT_SPLIT_RE.split(cell.strip()) if p]
    if len(parts) < 2:
        return None
    price = parse_money(parts[0], unit)
    qty = parse_qty("×".join(parts[1:]))
    if price is None or qty is None:
        return None
    return int(round(price * qty))


def _cell(cells: list[str], idx: int | None) -> str:
    return cells[idx] if idx is not None and idx < len(cells) else ""


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _money(cells: list[str], idx: int | None, col_units: dict, unit: int) -> int | None:
    return parse_money(_cell(cells, idx), col_units.get(idx, unit)) if idx is not None else None


def _norm_label(text: str) -> str:
    return re.sub(r"[\s*_]", "", text)


def _label_kind(*labels: str) -> str:
    for label in labels:
        if "소계" in _norm_label(label):
            return "subtotal"
    for label in labels:
        if TOTAL_LABEL_RE.search(_norm_label(label)):
            return "total"
    return "item"


def _col(header: list[str], *keys: str) -> int | None:
    return next((k for k, h in enumerate(header) if any(key in h.replace(" ", "") for key in keys)), None)


def _table_unit(lines: list[str], header_idx: int) -> int:
    for k in range(max(0, header_idx - 3), header_idx + 1):
        m = UNIT_RE.search(lines[k])
        if m:
            return UNIT_MULT[m.group(1)]
    return 1


def _part_value(cells: list[str], idx: int, col_units: dict, unit: int) -> int | None:
    """구성 열(정부지원·자부담 등) 칸: 비어 있거나 '-'이면 0, 아니면 끝까지 읽는다(못 읽으면 None)."""
    raw = _cell(cells, idx).strip()
    if raw in ("", "-", "–", "—"):
        return 0
    return _money(cells, idx, col_units, unit)


def _check_parts(cells, lineno, label, amount, sums, what, ctx, bad) -> list[dict]:
    """합계·소계 줄: 구성 열(정부지원·자부담 등)마다 위 항목들의 세로 합, 그리고 그 줄의 구성 열 합=합계.
    위 항목 중 못 읽은 칸이 있는 열(bad)은 세로 합을 지어내지 않고 건너뛴다(그 칸은 이미 사람 확인에 올라 있다)."""
    out = []
    values = {k: _part_value(cells, k, ctx["col_units"], ctx["unit"]) for k in ctx["part_cols"]}
    for k, v in values.items():
        if v is not None and k not in bad and v != sums[k]:
            out.append(
                {"line": lineno, "label": label, "problem": f"{what} {ctx['header'][k]} {v:,} ≠ 위 항목 합 {sums[k]:,}"}
            )
    if amount is not None and values and all(v is not None for v in values.values()):
        total = sum(values.values())
        if total != amount:
            out.append({"line": lineno, "label": label, "problem": f"{what} 구성 열 합 {total:,} ≠ 합계 {amount:,}"})
    return out


def check_budget(text: str, cap: int | None = None, approved: list[str] | None = None, cap_basis: str = "auto") -> dict:
    """금액 표를 찾아 대조한다.
    - 줄마다 단가×수량(또는 산출근거)=금액, 지원금+자부담 같은 구성 열의 합=합계 열
    - 소계는 위 항목 합, 합계(총사업비 포함)는 표마다 따로. 합계·소계 줄의 구성 열도 세로 합과 대조
    - 상한은 표마다, 그리고 예산표가 2개 이상이면 전체 합도
    - 지원 상한은 정부지원·지원금 열의 합과 비교한다(cap_basis="auto"). 그런 열이 없거나 "total"이면 금액 열
    - 승인 품목은 품목 열을 먼저, 없으면 비목·항목 열로 대조
    - 끝까지 읽을 수 없는 금액 칸(한글 숫자, %, 덧셈 등)은 틀린 숫자로 대조하지 않고 '사람 확인'으로 보낸다
    - '(단위: 천원)'·'금액(만원)' 단위를 원으로 바꿔 계산
    읽은 금액 줄이 0개이거나 금액 열을 못 찾은 예산표가 있으면 통과가 아니라 '사람 확인'이다."""
    lines = text.splitlines()
    rows: list[dict] = []
    totals: list[dict] = []
    tables: list[dict] = []
    problems: list[dict] = []
    needs_human: list[dict] = []
    approved_norm = {_norm_label(a) for a in (approved or []) if a.strip()}
    i = 0
    while i < len(lines):
        is_table = lines[i].strip().startswith("|") and i + 1 < len(lines)
        if not (is_table and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1])):
            i += 1
            continue
        header_idx = i
        header = _cells(lines[i])
        i += 2
        body_start = i
        while i < len(lines) and lines[i].strip().startswith("|"):
            i += 1
        body = lines[body_start:i]
        if not any(key in h.replace(" ", "") for h in header for key in BUDGET_HEAD_KEYS):
            continue  # 지표·일정 표 등은 예산표가 아니다
        unit = _table_unit(lines, header_idx)
        col_units = {k: UNIT_MULT[m.group(1)] for k, h in enumerate(header) if (m := COL_UNIT_RE.search(h))}
        idx_label = _col(header, "품목")
        if idx_label is None:
            idx_label = _col(header, "비목", "항목")
        idx_label = 0 if idx_label is None else idx_label
        idx_price = _col(header, "단가")
        idx_qty = _col(header, "수량")
        idx_basis = _col(header, "산출근거", "산출내역")
        idx_amt = _col(header, "금액")
        if idx_amt is None:
            idx_amt = _col(header, "합계", "총액", "총사업비")
        part_cols = [
            k
            for k, h in enumerate(header)
            if k not in (idx_amt, idx_price) and any(key in h.replace(" ", "") for key in PART_KEYS)
        ]
        if idx_amt is None and len(part_cols) == 1:
            idx_amt, part_cols = part_cols[0], []
        support_cols = [k for k in part_cols if any(key in header[k].replace(" ", "") for key in SUPPORT_KEYS)]
        table = {"line": header_idx + 1, "item_sum": 0, "support_sum": 0, "unit": unit, "rows": 0}
        tables.append(table)
        if idx_amt is None:
            needs_human.append({"line": header_idx + 1, "label": "표", "problem": "금액 열을 찾지 못함 — 사람 확인"})
            continue

        group_sum = 0
        part_sum = dict.fromkeys(part_cols, 0)  # 표 전체 구성 열 세로 합
        group_part = dict.fromkeys(part_cols, 0)  # 소계 묶음의 구성 열 세로 합
        bad_parts: set[int] = set()  # 표 안에서 못 읽은 구성 열
        group_bad: set[int] = set()  # 소계 묶음 안에서 못 읽은 구성 열
        ctx = {"part_cols": part_cols, "header": header, "col_units": col_units, "unit": unit}

        for offset, raw in enumerate(body):
            lineno = body_start + offset + 1
            cells = _cells(raw)
            label = _cell(cells, idx_label)
            amount = _money(cells, idx_amt, col_units, unit)
            kind = _label_kind(_cell(cells, 0), label)
            if kind == "subtotal":
                if amount is not None and amount != group_sum:
                    problems.append(
                        {
                            "line": lineno,
                            "label": label or _cell(cells, 0),
                            "problem": f"소계 {amount:,} ≠ 위 항목 합 {group_sum:,}",
                        }
                    )
                problems += _check_parts(
                    cells, lineno, label or _cell(cells, 0), amount, group_part, "소계", ctx, group_bad
                )
                group_sum = 0
                group_part = dict.fromkeys(part_cols, 0)
                group_bad = set()
                continue
            if kind == "total":
                totals.append({"line": lineno, "label": label or _cell(cells, 0), "amount": amount})
                if amount is not None and amount != table["item_sum"]:
                    problems.append(
                        {
                            "line": lineno,
                            "label": label or _cell(cells, 0),
                            "problem": f"합계 {amount:,} ≠ 이 표의 항목 합 {table['item_sum']:,}",
                        }
                    )
                problems += _check_parts(
                    cells, lineno, label or _cell(cells, 0), amount, part_sum, "합계 줄", ctx, bad_parts
                )
                continue
            price = _money(cells, idx_price, col_units, unit)
            qty = parse_qty(_cell(cells, idx_qty)) if idx_qty is not None else None
            row = {"line": lineno, "label": label, "price": price, "qty": qty, "amount": amount}
            if amount is None:
                needs_human.append({**row, "problem": f"금액을 읽을 수 없음 — 사람 확인: {_cell(cells, idx_amt)}"})
            elif price is not None and qty is not None:
                if int(round(price * qty)) != amount:
                    problems.append({**row, "problem": f"단가×수량={int(round(price * qty)):,} ≠ 금액 {amount:,}"})
            elif idx_basis is not None and _cell(cells, idx_basis):
                value = parse_basis(_cell(cells, idx_basis), unit)
                if value is None:
                    needs_human.append(
                        {**row, "problem": f"산출근거를 계산할 수 없음 — 사람 확인: {_cell(cells, idx_basis)}"}
                    )
                elif value != amount:
                    problems.append({**row, "problem": f"산출근거={value:,} ≠ 금액 {amount:,}"})
            else:
                problems.append({**row, "problem": "단가×수량 근거 없음"})
            if part_cols and amount is not None:
                parts = [_part_value(cells, k, col_units, unit) for k in part_cols]
                for k, v in zip(part_cols, parts, strict=True):
                    if v is None:  # 어떤 구성 열이든 못 읽은 칸은 사람 확인 — 조용히 건너뛰지 않는다
                        needs_human.append(
                            {**row, "problem": f"{header[k]} 칸을 읽을 수 없음 — 사람 확인: {_cell(cells, k)}"}
                        )
                        bad_parts.add(k)
                        group_bad.add(k)
                    part_sum[k] += v or 0
                    group_part[k] += v or 0
                    if k in support_cols:
                        table["support_sum"] += v or 0
                if all(v is not None for v in parts) and sum(parts) != amount:
                    problems.append({**row, "problem": f"구성 열 합 {sum(parts):,} ≠ 합계 {amount:,}"})
            if approved_norm and _norm_label(label) not in approved_norm:
                problems.append({**row, "problem": "승인 품목 목록에 없음"})
            if amount is not None:
                table["item_sum"] += amount
                group_sum += amount
            table["rows"] += 1
            rows.append(row)
        use_support = bool(support_cols) and cap_basis != "total"
        table["cap_basis"] = "support" if use_support else "total"
        compared = table["support_sum"] if use_support else table["item_sum"]
        what = "정부지원(지원금) 열 합" if use_support else "항목 합"
        if cap is not None and compared > cap:
            problems.append(
                {
                    "line": table["line"],
                    "label": "상한",
                    "problem": f"{table['line']}행 표의 {what} {compared:,} > 상한 {cap:,}",
                }
            )
    compared_tables = [t for t in tables if "cap_basis" in t and t["rows"]]
    if cap is not None and len(compared_tables) >= 2:
        overall = sum(t["support_sum"] if t["cap_basis"] == "support" else t["item_sum"] for t in compared_tables)
        if overall > cap:
            problems.append(
                {
                    "line": 0,
                    "label": "상한",
                    "problem": f"예산표 {len(compared_tables)}개 전체 합 {overall:,} > 상한 {cap:,} "
                    "(요약표와 세부표가 같은 돈을 두 번 적은 것이면 한 표만 남기고 다시 돌린다)",
                }
            )
    if not rows:
        needs_human.append({"line": 0, "label": "전체", "problem": "읽은 금액 줄이 0개 — 금액 표가 맞는지 사람 확인"})
    if problems:
        code = EXIT_BUDGET
    elif needs_human:
        code = EXIT_NEEDS_HUMAN
    else:
        code = EXIT_OK
    return {
        "exit_code": code,
        "rows": rows,
        "totals": totals,
        "tables": tables,
        "item_sum": sum(t["item_sum"] for t in tables),
        "cap": cap,
        "cap_basis": "support" if any(t.get("cap_basis") == "support" for t in tables) else "total",
        "problems": problems,
        "needs_human": needs_human,
    }


# ───────────────────────── 명령줄 ─────────────────────────


def fmt_line(result: str, note: str) -> str:
    label = STATE_LABEL.get(result, result)
    prefix = label + " — "
    return label + " — " + (note[len(prefix) :] if note.startswith(prefix) else note)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="모두의 창업 MVP 계획서 작성팀 — 팀장의 내선 전화")
    p.add_argument("--config", type=Path, default=TEAM_DIR / "team.json")
    p.add_argument("--status-file", type=Path, default=TEAM_DIR / "status" / "worker-status.json")
    p.add_argument("--work", type=Path, default=TEAM_DIR / "work")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("ping")
    sp.add_argument("names", nargs="*")
    sub.add_parser("status")
    sn = sub.add_parser("new-run")
    sn.add_argument("slug")
    sd = sub.add_parser("dispatch")
    sd.add_argument("--task", choices=["draft", "review"], required=True)
    sd.add_argument("--brief", type=Path, required=True)
    sd.add_argument("--run", type=Path, required=True)
    sd.add_argument(
        "--round", type=int, default=None, help="생략 권장 — log.jsonl에서 자동으로 센다(이보다 작은 값은 무시)"
    )
    sd.add_argument("--exclude", action="append", default=[])
    sc = sub.add_parser("check-sources")
    sc.add_argument("file", type=Path)
    sb = sub.add_parser("check-budget")
    sb.add_argument("file", type=Path)
    sb.add_argument("--cap", type=str, default=None)
    sb.add_argument(
        "--cap-basis",
        choices=("auto", "total"),
        default="auto",
        help="auto: 정부지원·지원금 열이 있으면 그 합을 상한과 비교 / total: 총사업비(금액·합계 열)와 비교",
    )
    sb.add_argument("--approved", type=Path, default=None, help="승인 품목 목록 파일(한 줄에 하나)")
    sl = sub.add_parser("log-lead", help="팀장이 직접 처리한 초안·검수를 기록(대체 순서 마지막 단계)")
    sl.add_argument("--run", type=Path, required=True)
    sl.add_argument("--task", choices=["draft", "review"], required=True)
    sl.add_argument("--answer", type=Path, required=True)
    sl.add_argument(
        "--round", type=int, default=None, help="생략 권장 — log.jsonl에서 자동으로 센다(이보다 작은 값은 무시)"
    )
    sl.add_argument("--verdict", choices=["통과", "고침"], default=None)
    sl.add_argument("--who", default="lead", help="lead(팀장 직접) 또는 new-window(새 창 검수)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = now_kst()
    if args.cmd in ("check-sources", "check-budget"):
        if not args.file.is_file():
            print(f"파일이 없습니다: {args.file}", file=sys.stderr)
            return EXIT_USAGE
        text = args.file.read_text(encoding="utf-8")
        if args.cmd == "check-sources":
            report = check_sources(text)
            out = args.file.with_name(args.file.stem + ".sources.md")
            out.write_text(render_sources_md(report, args.file.name), encoding="utf-8")
            print(f"확인표: {out}")
            print(f"주소 {len(report['urls'])}개 · 숫자 {len(report['numbers'])}개 · 종료 코드 {report['exit_code']}")
            return report["exit_code"]
        cap = parse_money(args.cap) if args.cap else None
        if args.cap and cap is None:
            print(
                f"상한을 읽을 수 없습니다: {args.cap!r} — 아라비아 숫자로 적어 주세요(예: 5000만, 1억 5,000만원)",
                file=sys.stderr,
            )
            return EXIT_USAGE
        approved = None
        if args.approved:
            if not args.approved.is_file():
                print(f"승인 품목 파일이 없습니다: {args.approved}", file=sys.stderr)
                return EXIT_USAGE
            approved = args.approved.read_text(encoding="utf-8").splitlines()
        report = check_budget(text, cap, approved, args.cap_basis)
        print(
            f"항목 {len(report['rows'])}줄 · 항목 합 {report['item_sum']:,}원"
            + (
                f" · 상한 {cap:,}원({'정부지원 열' if report['cap_basis'] == 'support' else '총사업비'} 기준)"
                if cap
                else ""
            )
        )
        for prob in report["problems"]:
            print(f"  ✗ {prob['line']}행 {prob['label']}: {prob['problem']}")
        for item in report["needs_human"]:
            print(f"  ? {item['line']}행 {item['label']}: {item['problem']}")
        verdict = "고침" if report["problems"] else ("사람 확인" if report["needs_human"] else "통과")
        print("금액 대조: " + verdict)
        return report["exit_code"]

    config = load_json(args.config, None)
    if config is None:
        print(f"설정 파일이 없습니다: {args.config}", file=sys.stderr)
        return EXIT_USAGE
    status = load_json(args.status_file, {"workers": {}})

    if args.cmd == "status":
        print(render_status_md(status, config, now))
        return EXIT_OK
    if args.cmd == "log-lead":
        if not args.answer.is_file():
            print(f"답 파일이 없습니다: {args.answer}", file=sys.stderr)
            return EXIT_USAGE
        args.run.mkdir(parents=True, exist_ok=True)
        args.round = max(args.round or 0, next_round(args.run, args.task))
        with (args.run / "log.jsonl").open("a", encoding="utf-8") as fh:
            entry = {
                "at": now.isoformat(),
                "task": args.task,
                "round": args.round,
                "brief": None,
                "answer": str(args.answer),
                "worker": args.who,
                "verdict": args.verdict,
                "attempts": [{"worker": args.who, "result": "ok", "note": "대체 순서 마지막 단계"}],
            }
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(f"기록함: {args.task} {args.round}회전 — {args.who}")
        return EXIT_OK
    if args.cmd == "new-run":
        slug = re.sub(r"[^a-z0-9-]", "-", args.slug.lower()).strip("-") or "run"
        run_dir = args.work / f"{now.strftime('%Y%m%d-%H%M%S')}-{slug}"
        for sub in ("briefs", "answers", "sandbox", "final"):
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        print(run_dir)
        return EXIT_OK
    if args.cmd == "ping":
        names = args.names or list(config["workers"].keys())
        unknown = [n for n in names if n not in config["workers"]]
        if unknown:
            print("team.json에 없는 직원: " + ", ".join(unknown), file=sys.stderr)
            return EXIT_USAGE
        rows = ping(config, status, names, now, args.work)
        save_status(args.status_file, status, config, now)
        for r in rows:
            print(
                f"- {r['worker']}: {fmt_line(r['result'], r['note'])}"
                + (f" · 답: {r['answer']!r}" if r["answer"] else "")
                + (f" · 옵션: {r['flags']}" if r["flags"] != "—" else "")
            )
        connected = sum(r["result"] == "ok" for r in rows)
        print(f"연결 {connected}/{len(rows)}")
        return EXIT_OK if connected == len(rows) else EXIT_LEAD
    if args.cmd == "dispatch":
        if not args.brief.exists():
            print(f"지시서가 없습니다: {args.brief}", file=sys.stderr)
            return EXIT_USAGE
        result = dispatch(
            config,
            status,
            task=args.task,
            brief_path=args.brief,
            run_dir=args.run,
            round_no=args.round,
            exclude=tuple(args.exclude),
            now=now,
        )
        save_status(args.status_file, status, config, now)
        for a in result["attempts"]:
            print(f"  · {a['worker']}: {fmt_line(a['result'], a['note'])}")
        if result.get("answer"):
            print(f"답 파일: {result['answer']}")
            if result.get("verdict"):
                print(f"판정: {result['verdict']}")
            print("── 결론 ──\n" + result.get("conclusion", ""))
        if result.get("message"):
            print(result["message"])
        return result["exit_code"]
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
