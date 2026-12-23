# 모두의 창업 MVP 계획서 작성팀

> **현재 상태 (2026-12-22): 구성 완료 · 실제 연결 0/2**
> 팀 규칙·지시서 양식·호출 도구·테스트는 끝났다. 두 직원(코덱스·안티그래비티)이 실제로 '안녕'에 답한 적은 아직 없다.
> **완료 조건:** 사용자 컴퓨터에서 `python3 tools/team.py ping`을 돌렸을 때 두 직원이 모두 `연결됨`으로 나오는 것.
> 남은 일은 아래 2단계(설치·로그인·데이터 제공 끄기)와 3단계(안티그래비티 실행 명령 확인)다.

클로드 코드 하나에 한 줄만 쓰면 클로드가 **팀장**이 되어 직원 둘을 직접 부른다.
초안은 안티그래비티에게, 검수는 코덱스에게 맡기고, 사용자에게는 결과와 출처만 올린다.
팀 규칙(팀장이 매번 먼저 읽는 안내문)은 [CLAUDE.md](CLAUDE.md)에 있다.

## 조직도

```mermaid
flowchart LR
    U([사용자<br/>최종 승인]) -- 한 줄 요청 --> L[팀장<br/>클로드 코드<br/>지시·판정·최종 파일]
    L -- 지시서 파일 --> D[직원 1 · 초안<br/>안티그래비티 CLI agy<br/>sandbox/ 안에서만]
    D -- 답 파일 --> L
    L -- 검수 지시서 --> R[직원 2 · 검수<br/>코덱스 CLI<br/>읽기 전용]
    R -- 지적 + 통과/고침 --> L
    L -- 결과 + 출처 + 확인표 --> U
```

| 단계 | 누가 | 파일 |
|---|---|---|
| 지시 | 팀장 | `work/<run_id>/briefs/*.md` ([초안 양식](templates/brief.md), [검수 양식](templates/review-brief.md)) |
| 초안 | 안티그래비티 → (불통 시) 코덱스 → 팀장 | `answers/draft_r<N>_<직원>.md` |
| 확인 | 팀장 + 도구 | `answers/*.sources.md`(주소·숫자 확인표), `check-budget` 결과 |
| 검수 | 코덱스 → 안티그래비티 → 새 창 (초안 쓴 직원은 자동 제외) | `answers/review_r<N>_<직원>.md`(마지막 줄 `통과`/`고침`) |
| 최종 | 팀장만 | `final/` |
| 기록 | 도구 | `log.jsonl`, `status/STATUS.md`(한도 메모장) |

## 따라 하기

### 1단계: 팀장 자리 만들기 (내 컴퓨터)

1. 이 `modoo-mvp-team` 폴더를 **저장소 밖**에 새 이름(예: 바탕화면의 `AI팀`)으로 복사한다.
   - **`AI팀` 폴더를 미리 만들지 않는다.** 미리 만들어 두면 `AI팀/modoo-mvp-team` 한 단계 아래로 들어가 CLAUDE.md가 맨 위에 오지 않는다.
   - 맥 터미널: `cp -R <저장소 경로>/modoo-mvp-team ~/Desktop/AI팀`
   - 윈도우 PowerShell: `Copy-Item -Recurse <저장소 경로>\modoo-mvp-team $HOME\Desktop\AI팀`
   - 윈도우에서는 이 문서의 `python3`를 `py`로 바꿔 쓴다. 도구는 npm으로 깐 `codex.cmd` 같은 실행 파일도 경로에서 찾아 부른다.
   - 저장소 안에서 바로 열면 안 된다. 클로드 코드는 상위 폴더의 CLAUDE.md까지 읽어서 다른 프로젝트 지침이 섞인다(아래 확인 상태 표).
2. 클로드 데스크톱 앱 → Code 탭 → **로컬**을 고르고 `AI팀` 폴더를 선택한다. 자동 승인은 켜지 않는다.

### 2단계: 직원 둘 설치 (사용자가 좋다고 한 뒤에만)

클로드에게 이렇게 쓴다.

> 내 컴퓨터에 코덱스 CLI와 안티그래비티 CLI가 있는지 확인하고, 없으면 공식 설치 방법을 먼저 보여 준 다음 내가 좋다고 하면 설치해 줘.

| 직원 | 공식 설치 방법 (2026-12-22 공식 저장소에서 확인) | 로그인 |
|---|---|---|
| 코덱스 CLI | 맥·리눅스: `curl -fsSL https://chatgpt.com/codex/install.sh \| sh` · 윈도우 PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 \| iex"` (공식 README의 첫 안내). 패키지 관리자로도 된다: `npm install -g @openai/codex`(Node.js 필요) 또는 `brew install --cask codex`(Homebrew 필요) | `codex` 실행 → Sign in with ChatGPT (**사용자가 직접**). 브라우저가 없는 곳은 `codex login --device-auth` → 휴대폰에서 코드 입력 |
| 안티그래비티 CLI(`agy`) | antigravity.google의 Download 페이지 (Gemini CLI 공식 README가 안내하는 곳) | 사용자가 직접 |

- 로그인 창이 안 뜨면 프로그램을 한 번 직접 켜서 로그인한다. 비밀번호를 클로드 채팅창에 쓰지 않는다.
- **안티그래비티 설정에서 데이터 제공(학습 활용)을 끈다.** 공개 전 창업 아이디어가 넘어가기 때문이다. 설정 위치는 공식 화면에서 확인한다.

### 3단계: 전화 확인

클로드에게 이렇게 쓴다.

> `python3 tools/team.py ping`을 돌려서 결과를 그대로 보여 줘.
> 안티그래비티가 '설정 필요'로 나오면 `agy --help`를 보고, 한 줄 실행(비대화식)이 되는지와 지시를 표준입력으로 받는지 확인해 줘.
> 그다음 team.json의 agy.command에 넣을 값을 먼저 보여 줘. 자동 승인이나 전체 권한 옵션은 넣지 마.
> 내가 좋다고 하면 넣고 enabled를 true로 바꾼 뒤 다시 ping 해 줘.

- 두 직원이 모두 `연결됨`이고 마지막 줄이 `연결 2/2`이면 완료다. 하나라도 안 되면 `ping`은 종료 코드 3을 낸다.
- 코덱스는 도움말에 `--sandbox read-only` 옵션이 있는지도 함께 대조된다.
- 한도 메모장은 `python3 tools/team.py status`로 본다.
- **안티그래비티에 한 줄 실행이나 표준입력이 없으면** 셋 중 하나를 고른다. 공식 README는 `agy`를 대화형 터미널로, 에이전트용 명령은 `gemini-api`로 따로 안내한다(아래 확인 상태 표).
  1. 코덱스 1명 운영: 초안은 코덱스, 검수는 새 창. `team.json`의 `fallback`에서 `agy`만 빼면 된다.
  2. `gemini-api` 사용: API 키가 필요하다. 무료 등급(Free Tier)은 제한된 모델만 쓸 수 있고, 기본 모델은 유료 키가 필요하다(아래 확인 상태 표). 키는 채팅창에 쓰지 않고 사용자가 직접 설정한다.
  3. 안티그래비티는 사람이 직접 쓰는 자료 조사용으로만 두고, 팀에서는 뺀다.

### 첫 한 바퀴

기준 자료를 먼저 준비한다: 계획서 양식(목차), 공고문·집행지침 발췌(텍스트), 사업 기간·투입 인력, 지원 상한, 승인 품목 목록. 그다음 클로드에게 이렇게만 쓴다.

> 모두의 창업 MVP 계획서 ○장 초안은 안티그래비티한테 시키고, 검수는 코덱스한테 받아와. 기준 자료는 이 파일들이야. 고침이 나오면 두 번까지 다시 돌려보내.

클로드(팀장)는 아래를 순서대로 한다. `<작업폴더>`와 `<답 파일>`은 앞 명령이 출력한 경로를 그대로 받아 쓴다.

```bash
python3 tools/team.py new-run mvp-ch2                       # → <작업폴더> 출력
python3 tools/team.py dispatch --task draft  --brief <작업폴더>/briefs/draft.md  --run <작업폴더>   # → 답 파일: <답 파일>
python3 tools/team.py check-sources <답 파일>
python3 tools/team.py check-budget  <답 파일> --cap <지원 상한> --approved <작업폴더>/briefs/승인품목.txt
python3 tools/team.py dispatch --task review --brief <작업폴더>/briefs/review.md --run <작업폴더>
# 검수 지시서에는 초안 본문 대신 {{첨부: answers/<답 파일 이름>}} 한 줄만 쓴다
# 초안을 쓴 직원은 검수에서 자동으로 빠진다
# 고침이면: 지적을 이유로 적어 --task draft → 다시 --task review (회전 수는 log.jsonl에서 자동으로 센다, 최대 3회전)
```

## 도구 `tools/team.py`

표준 라이브러리만 쓴다. 명령과 종료 코드는 [CLAUDE.md](CLAUDE.md) 9절에 있다.

| 명령 | 하는 일 | 영상 노하우 |
|---|---|---|
| `ping` | 직원마다 '안녕' 한 마디를 받고, 코덱스 옵션을 대조한다. 연결 안 된 직원이 있으면 종료 코드 3 | 전화 확인 |
| `dispatch` | 대체 순서대로 부르고, 한도 메모를 반영하고, 초안 작성자를 검수에서 빼고, `{{첨부}}`를 묶어 보낸다. 답 파일을 저장하고 결론만 출력한다 | 1 · 2 · 3 · 5 |
| `log-lead` | 팀장 직접 처리·새 창 검수를 기록한다 | 5 |
| `check-sources` | 주소를 실제로 열고 인용 문구가 페이지 안에 있는지 대조한다. PDF·HWP는 사람 확인으로 보내고, 숫자 확인표를 만든다 | 확인 규칙 |
| `check-budget` | 단가×수량(산출근거)=금액, 소계, 표별 합계, 상한, 승인 품목을 대조한다 | 금액 점검 |
| `new-run` | `briefs/ answers/ sandbox/ final/` 작업 폴더를 만든다 | 4 (최종 파일 분리) |

테스트는 가짜 직원 스크립트로 연결·대체·한도·재확인·판정·첨부·주소·금액 규칙을 검사한다.

```bash
python3 -m unittest discover -s tests      # 복사한 팀 폴더(AI팀) 안에서
```

## 확인 상태 (2026-12-22~23, 한국 시각)

출처 칸은 `check-sources`로 다시 열어 대조할 수 있다(주소 — "그 페이지 안의 문구").

| 내용 | 상태 | 출처 |
|---|---|---|
| 코덱스 CLI 설치 명령, ChatGPT 계정 로그인 | 확인 | https://raw.githubusercontent.com/openai/codex/main/README.md — "chatgpt.com/codex/install.sh" "Codex CLI can also be installed via the following package managers" "Sign in with ChatGPT" |
| `gemini-api` 무료 등급은 제한 모델, 기본 모델은 유료 키 | 확인 | https://raw.githubusercontent.com/google-gemini/gemini-api-cli/main/README.md — "On the Free Tier, pass" "require a Paid API key" |
| `codex exec` 비대화식 실행, 표준입력(`-`), `--skip-git-repo-check` | 확인 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/exec/src/cli.rs — "instructions are read from stdin" "skip-git-repo-check" |
| `--sandbox` 옵션 | 확인 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/utils/cli/src/shared_options.rs — "Select the sandbox policy to use when executing model-generated shell" |
| `read-only` 값 | 확인 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/utils/cli/src/sandbox_mode_cli_arg.rs — "SandboxModeCliArg::ReadOnly => SandboxMode::ReadOnly" |
| 코덱스 한도 안내 문구(`try again at …`) | 확인 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/protocol/src/error.rs — "Try again at {formatted}." |
| 개인·무료 계정과 Google AI Pro/Ultra가 Gemini CLI에서 안티그래비티 CLI(`agy`)로 옮겨짐 | 확인 | https://raw.githubusercontent.com/google-gemini/gemini-cli/main/README.md — "Free individual access and **Google AI Pro / Ultra** (Google One) moved to" "June 18, 2026" |
| 클로드 코드는 상위 폴더의 CLAUDE.md까지 읽는다 | 확인 | https://code.claude.com/docs/en/memory — "Across the directory tree, content is ordered from the highest directory down to your working directory" |
| `agy`는 대화형 터미널, 에이전트용 명령은 `gemini-api`로 따로 안내됨 | 확인 | https://raw.githubusercontent.com/google-gemini/gemini-cli/main/README.md — "Interactive multi-agent coding terminal" "Stateless API CLI" |
| `agy` 비대화식 실행·표준입력 지원 | **미확인** | 공식 페이지가 이 환경에서 열리지 않는다 → 3단계에서 `agy --help`로 확인 |
| 코덱스 exec는 오류 출력에 머리말과 지시서 원문을 다시 찍는다 | 확인 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/exec/src/event_processor_with_human_output.rs — "OpenAI Codex v{VERSION}" |
| 안티그래비티 데이터 제공 끄기 설정 위치 | **미확인** | 공식 화면에서 사용자가 직접 확인 |
| 요금(클로드 코드 유료 요금제부터 등), 무료 계정 한도, 안티그래비티 약관 해석 | **영상 주장 — 미확인** | 시작 전 각 공식 문서 확인 |
| 클라우드 세션에서 코덱스 연결 | 준비됨 · 로그인 대기 | 코덱스 v0.179.0 설치, `codex exec --help`에서 `--sandbox read-only`·`--skip-git-repo-check`·표준입력 확인. 로그인(`auth.openai.com`)·작업(`chatgpt.com`) 주소를 허용한 개인 환경으로 옮김. 사용자의 기기 코드 로그인이 남음 |
| 클라우드 세션에서 안티그래비티 연결 | 불가(현재) | 공식 사이트 antigravity.google이 네트워크 허용 목록에 없음 |

## 폴더

```
modoo-mvp-team/
├── CLAUDE.md          팀 규칙 (팀장이 먼저 읽음)
├── README.md          이 문서
├── team.json          직원 명부 · 호출 명령 · 대체 순서
├── templates/         초안 지시서 · 검수 지시서 양식
├── tools/team.py      내선 전화 도구
├── tests/             단위 테스트
├── status/            한도 메모장 (git 제외, 도구가 생성)
└── work/              실행별 작업 폴더 (git 제외 — 계획서 원문이 들어가므로)
```
