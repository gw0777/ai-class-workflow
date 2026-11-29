# Code Mode 따라하기 — 켜고·끄고·같은 요청으로 비교하기

> 특수체육 현장 교육실습(special-pe-practicum)의 실제 판정 규칙(준비도 65/40 컷오프, 5개 장애유형)을
> 과제로 삼아, Claude Code의 실험 기능 **Code Mode**를 **적용 → 실행 → 분석**하는 단계별 실습입니다.
> 기준 PC: **macOS 터미널**. 근거: 공식 문서(code.claude.com, 2026-11-29 확인)와 참고 영상 2편.

---

## 0. 한눈에 보기

| 구분 | 내용 |
|---|---|
| Code Mode란 | Claude가 Read·Bash·Edit 같은 도구를 하나씩 부르는 대신, **도구 호출을 묶은 JavaScript를 써서** 세션 안에서 실행하는 방식 (실행 도구 이름: `REPL`) |
| 언제 유리한가 (공식) | 여러 파일에 반복되는 변경, 결과를 걸러서 읽어야 하는 검색, 동시에 돌릴 수 있는 독립 명령 등 **관련 도구 호출이 많은 작업** |
| 이번 과제 | 연습용 실습생 사전 역량진단 기록 **40건** → 준비도 점수·역할(주도지도/공동지도/보조·관찰)·결손 항목 판정 |
| 실험 방식 | 같은 데이터·같은 요청문을 **Code Mode ON 폴더**와 **OFF 폴더**에서 한 번씩 실행 → 자동 채점·비교 |
| 도구 | [`lab.py`](lab.py) (파이썬 표준 라이브러리만 사용) — 점검·설정·폴더 생성·채점·세션 집계·보고서 |

```
[1 점검] → [2 설정 추가] → [3 실험 폴더] → [4 ON 실행] → [5 코드 보기 Ctrl+O] → [6 OFF 실행] → [7 채점·비교] → (8 팀 확장) → [9 정리]
  check      settings on     init ~/ccm-lab   on/ 폴더        Code 행 펼치기       off/ 폴더 (=0)     report             team/ 폴더       settings off
```

> ⚠️ **이 실습은 내 Mac 터미널에서만 됩니다.** 공식 문서 기준 Code Mode는 *터미널의 대화형 `claude`* 에서만 동작하고,
> **VS Code 패널·데스크톱 앱·클라우드 세션(claude.ai/code, 모바일 앱에서 연 세션 포함)에서는 동작하지 않습니다.**

---

## 1. 분석 ① — 영상 내용 ↔ 공식 문서 대조

| 영상 내용 | 공식 문서 | 판정 |
|---|---|---|
| "먼저 팀 기능을 켜 두세요" | 팀 기능(`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)은 **별도 옵션**. Code Mode 단독 사용에는 필요 없음. 팀과 **함께** 쓰려면 v2.1.326 이상 | 보완 필요 — 팀원까지 쓸 때만 필요 |
| `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 claude` | 동일. 또는 `~/.claude/settings.json`의 `env`에 `"1"` | ✅ 일치 |
| "Yes, turn on Code Mode" 확인 화면 | 첫 Code Mode 세션 전에 확인을 묻고 **Yes, turn on Code Mode** 선택 | ✅ 일치 |
| "첫 확인 뒤 재시작" | 확인 후 `… will be on after you quit and start Claude Code again the same way …` 문구가 보이면 **종료 후 같은 방법으로 다시 시작** | ✅ 일치 (그 문구가 보일 때만) |
| 상단 안내로 활성화 확인 | `Code Mode (experimental) is on · this session can be resumed only with Code Mode on` | ✅ 일치 |
| Ctrl+O로 코드 보기, Code 행 펼치기 | `Ctrl+O` → 접힌 **Code** 행 펼치기 → 다시 `Ctrl+O`로 대화 복귀 | ✅ 일치 |
| 네이티브 빌드 필요 | 요구사항: "the native build of Claude Code" (참고: 문서상 npm 패키지도 같은 네이티브 실행 파일을 설치) | ✅ 일치 |
| 비대화형 실행은 팀원 없음 | `-p` 비대화형·Agent SDK 세션에서는 팀원을 만들지 않음 | ✅ 일치 |
| 분할 창 팀원은 Code Mode 꺼짐 | 기본 **in-process** 표시 방식에서는 팀원도 Code Mode, **분할 창(tmux·iTerm2)에서는 Code Mode 없이 시작** | ✅ 일치 |
| (2번째 영상) 켜고·끄고 같은 요청 두 번 | 문서에는 비교 실험 절차 없음 | 이 실습에서 재현 설계 |

**영상에 없지만 꼭 알아야 할 제약 (공식 문서)**

- 버전: Code Mode **v2.1.323 이상**, 팀과 함께 **v2.1.326 이상**
- 모델: **Opus 5.5 · Sonnet 5.5 · Haiku 5.5 · Fable 5.2** 만 지원
- 프로젝트 설정 파일(`.claude/settings.json`)에 넣은 Code Mode 변수는 **무시됨** → 사용자 설정(`~/.claude/settings.json`)이나 셸에서만 켤 수 있음
- **`0`이 한 곳이라도 있으면** 다른 곳에 `1`이 있어도 꺼짐 (이 실습의 OFF 실행 원리)
- 코드는 **10분** 지나면 멈춤 (백그라운드 실행은 최대 2시간)
- Code Mode로 시작한 세션은 **Code Mode를 켠 상태로만 재개** 가능 (`claude --continue/--resume`)
- Remote Control · Claude in Chrome · computer use 와 함께 쓸 수 없음

---

## 2. 적용 — 실험 설계

| 항목 | 설계 |
|---|---|
| 독립 변수 | Code Mode **ON** / **OFF** (OFF는 `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=0`으로 시작) |
| 통제 변수 | 같은 연습 데이터 40건(seed 고정), 같은 요청문(`PROMPT.md`), 같은 규칙 파일(n8n 워크플로 JSON), 같은 모델(`--model claude-opus-5-5`), 새 세션, 같은 권한 응답 방식 |
| 종속 변수 | ① 정확도(준비도 점수·역할·장애유형·결손 항목) ② 도구 호출 수 ③ API 응답 수 ④ 토큰 ⑤ 시간 ⑥ 비용(추정) |
| 정답 기준 | n8n `Competency Engine`을 그대로 옮긴 판정 엔진 — `lab.py check`가 워크플로 JSON과 규칙이 같은지 매번 대조 |
| 지시 준수 | `cases/`·`rules/` 파일이 바뀌면 "지시 위반"으로 표시 |

**연습 데이터 40건의 특징** (일부러 섞어 둔 것)

- 같은 정보가 **4가지 기록 양식**(목록 · 표 · 면담 회의록 · 로그)으로 적혀 있음 → 영상의 "회의록 40개 정리"에 대응
- 장애유형 5종 각 **8건**, 역할 3종 모두 포함
- 컷오프 **경계 사례**(35·40·60·65점)가 다수 → 65/40 분기를 정확히 적용했는지 드러남
- "수업 45분, 학생 6명" 같은 **방해 숫자**가 메모에 섞여 있음
- 모든 이름은 가상 식별자(P01~P40)이며 실제 실습생 정보가 아님

준비도 공식(워크플로 그대로): 5개 항목(장애유형 이해도·자기효능감·안전·응급 지식·의사소통 전략, 경험은 없음=1 / 1-2회=3 / 여러 번=5)의 합계로
`준비도 = round((합계 − 5) / 20 × 100)` → **65점 이상 주도지도 / 40점 이상 공동지도 / 그 밖 보조·관찰**.

---

## 3. 실행 — 따라하기 (macOS)

각 단계 끝의 ☐를 체크하며 진행하세요. 휴대폰에서 체크하며 볼 수 있는 페이지: https://claude.ai/artifact/KQVqguDcDsoNoKot1jY2JL (비공개 — 소유자만 열람, 공유는 페이지의 Share 메뉴)

### 1단계. 저장소 받기 + 사전 점검

```bash
cd ~/ai-class-workflow            # 저장소 위치에 맞게 바꾸세요
git pull                          # 이 가이드가 병합된 뒤 기준
# 병합 전이라면: git fetch origin claude/stoic-dijkstra-qok0ms && git checkout claude/stoic-dijkstra-qok0ms
python3 special-pe-practicum/code-mode-lab/lab.py check
```

- `[2] Claude Code`가 **v2.1.326 이상**이 아니면: `claude update`
- `claude` 명령이 없거나 Code Mode가 계속 안 켜지면 네이티브 설치: `curl -fsSL https://claude.ai/install.sh | bash`
- `[4] n8n 규칙 대조`가 ✓ 이어야 합니다 (워크플로를 수정했다면 여기서 바로 드러남)

☐ `결과: 준비 완료`

### 2단계. 팀 기능 + Code Mode 설정 추가

```bash
python3 special-pe-practicum/code-mode-lab/lab.py settings on
```

`~/.claude/settings.json`의 `env`에 아래 두 줄을 **기존 설정을 보존한 채** 추가하고, 원본은 `settings.json.bak-날짜`로 백업합니다.

```json
{
  "env": {
    "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1",
    "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE": "1"
  }
}
```

> 이 설정은 **내 Mac의 모든 새 Claude Code 세션**에 적용됩니다. 실험이 끝나면 9단계에서 되돌릴 수 있습니다.
> 저장소의 `.claude/settings.json`에 넣으면 Code Mode 변수는 무시되므로 사용자 설정에 넣습니다.

☐ `env.CLAUDE_CODE_EXPERIMENTAL_CODE_MODE = 1` 표시

### 3단계. 실험 폴더 만들기

```bash
python3 special-pe-practicum/code-mode-lab/lab.py init ~/ccm-lab
```

```
~/ccm-lab/
├── on/    cases/case_01.md … case_40.md · rules/(n8n 워크플로) · PROMPT.md · out/
├── off/   on/ 과 완전히 같음
└── team/  같은 데이터 + 팀원 분담 요청문 (8단계)
```

☐ 세 폴더 생성 확인

### 4단계. ON 실행 — Code Mode 켜고 시작

```bash
cd ~/ccm-lab/on
pbcopy < PROMPT.md                            # 요청문을 클립보드에 복사
claude --model claude-opus-5-5
```

1. 새 폴더라 **폴더 신뢰 확인**이 먼저 나오면 허용 (연습 데이터만 들어 있는 폴더)
   이어서 **처음이라면** Code Mode 확인 화면에서 **Yes, turn on Code Mode** 선택
2. 상단에 아래 문구가 보이는지 확인

   ```
   Code Mode (experimental) is on · this session can be resumed only with Code Mode on
   ```

   - `… will be on after you quit and start Claude Code again the same way …` 가 보이면 → `/exit` 후 같은 명령으로 다시 시작
   - `Code Mode (experimental) isn't available …` 가 보이면 → 문구 뒤의 이유를 보고 [문제 해결](#6-문제-해결)
3. `Cmd+V`로 요청문을 붙여넣고 실행. 권한 질문이 나오면 **OFF 실행 때도 똑같이** 답할 방식으로 답합니다.

☐ `is on` 문구 확인 ☐ `out/results.csv`, `out/summary.md` 생성

### 5단계. Ctrl+O로 Claude가 쓴 코드 보기

1. 작업이 끝나면 `Ctrl+O` → 대화 기록 보기
2. 접혀 있는 **Code** 행을 펼쳐 JavaScript 확인 (40개 파일을 어떻게 읽고 계산했는지)
3. 다시 `Ctrl+O`로 대화로 돌아오기
4. 관찰한 내용을 한 줄로 메모 (예: "파일 40개를 한 코드에서 모두 읽고 점수 계산")
5. `/exit`로 종료 — **종료해야 비용·API 시간이 기록됩니다**

☐ Code 행의 JavaScript 확인 ☐ `/exit`

### 6단계. OFF 실행 — 같은 요청, Code Mode 끄고

```bash
cd ~/ccm-lab/off
pbcopy < PROMPT.md
CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=0 claude --model claude-opus-5-5
```

- 이번에는 `is on` 문구가 **없어야** 합니다 (`0`이 설정 파일의 `1`보다 우선)
- `Cmd+V`로 **똑같은 요청문**을 붙여넣고, 끝나면 `/exit`

☐ `is on` 문구 없음 ☐ `out/results.csv` 생성 ☐ `/exit`

### 7단계. 채점·비교 보고서

```bash
cd ~/ai-class-workflow
python3 special-pe-practicum/code-mode-lab/lab.py report ~/ccm-lab
open ~/ccm-lab/report.md
```

개별 확인이 필요하면:

```bash
python3 special-pe-practicum/code-mode-lab/lab.py grade ~/ccm-lab/on     # 정확도와 틀린 사례
python3 special-pe-practicum/code-mode-lab/lab.py stats ~/ccm-lab/off    # 토큰·도구 호출·시간
```

☐ `report.md`의 표 확인 → [4. 분석 ②](#4-분석--결과-읽는-법)

### 8단계. (확장) 팀 + Code Mode

```bash
cd ~/ccm-lab/team
pbcopy < PROMPT.md       # 팀원 A(1~20번)·B(21~40번)·C(검수) 분담 요청문
claude --model claude-opus-5-5
```

- 팀원이 Code Mode로 돌려면 **기본 in-process 표시 방식**이어야 합니다. `lab.py check`의 `teammateMode` 줄이 ✓ 인지 확인하세요.
  tmux 안이나 iTerm2에서 `teammateMode`를 `auto`·`tmux`·`iterm2`로 바꿔 두었다면 팀원은 분할 창에서 **Code Mode 없이** 시작됩니다.
- `claude -p`(비대화형)로는 팀원이 만들어지지 않습니다.
- 팀은 단일 세션보다 **토큰을 훨씬 많이** 씁니다(공식 문서). `/resume`으로는 in-process 팀원이 복원되지 않습니다.
- 보고서의 `team` 열은 **리드 세션 기록만** 집계합니다(팀원 기록은 별도로 저장될 수 있음). 정확도 채점은 결과 파일 기준이라 그대로 유효합니다.

☐ 팀원 3명 생성 확인 ☐ `report` 다시 실행해 `team` 열 확인

### 9단계. 정리 · 되돌리기

```bash
python3 special-pe-practicum/code-mode-lab/lab.py settings off   # 두 변수 제거(백업 후)
```

- 계속 쓰려면 그대로 두어도 됩니다. Code Mode로 만든 세션을 나중에 재개하려면 Code Mode가 켜져 있어야 합니다.
- 한 번만 끄고 싶으면 `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=0 claude`

☐ 설정 정리 여부 결정

---

## 4. 분석 ② — 결과 읽는 법

| 보고서에서 보이는 것 | 해석 | 다음 행동 |
|---|---|---|
| ON의 `REPL 호출`이 0 | Code Mode가 실제로 쓰이지 않음 → **무효 실험** | 4단계 문구 확인 후 다시 실행 |
| OFF의 `REPL 호출`이 1 이상 | 끄기 실패 | `=0`을 붙여 시작했는지 확인 |
| 정확도 같음 + ON의 도구 호출·API 응답·토큰 감소 | 공식 문서가 말한 "도구 호출이 많은 작업"에서의 이점이 이 과제에서도 확인됨 | 2회 반복으로 재확인 |
| 정확도 차이 | `불일치 사례`가 경계 점수(35·40·60·65)인지 확인 → **규칙 적용 오류**(65/40 분기) vs **추출 오류**(양식별 숫자 읽기) 구분 | 틀린 case 파일을 직접 열어 비교 |
| `지시 위반 — 입력 파일이 바뀜` | 요청문 3)을 어김 | 해당 실행은 정확도 해석 시 주의 |
| 모델이 실행마다 다름 경고 | 공정 비교 아님 | 같은 `--model`로 다시 실행 |

**공정성 메모**

- 한 번의 비교는 우연 변동이 큽니다. 순서를 바꿔 한 번 더 하면 좋습니다: `lab.py init ~/ccm-lab-2` → 이번엔 OFF 먼저, ON 나중.
- 경과 시간에는 권한 질문에 답하던 **사람 시간**이 섞입니다. `API 시간`(종료 후 기록)을 우선 보세요.
- 비용은 세션 기록의 추정치이며, 구독 요금제의 실제 청구와 다를 수 있습니다.
- Code Mode의 세션 기록 형식은 이 저장소에서 **실제 Code Mode 실행으로 확인하지 못했습니다**(클라우드 세션에서는 Code Mode 불가).
  `REPL` 도구 이름은 공식 문서 기준입니다. 첫 실행 후 `stats` 결과의 도구 목록이 예상과 다르면 공유해 주세요 — 집계 기준을 함께 조정합니다.

---

## 5. 파일 구성

```
special-pe-practicum/code-mode-lab/
├── README.md        # 본 가이드 (분석·설계·따라하기)
├── lab.py           # check · settings · init · grade · stats · report
├── ruff.toml
└── tests/test_lab.py  # 판정 엔진·n8n 규칙 대조·채점·세션 집계·설정 병합 테스트
```

```bash
cd special-pe-practicum/code-mode-lab
ruff format --check . && ruff check . && python3 -m pytest -q tests
```

---

## 6. 문제 해결

공식 문서의 표에서 이 실습에 해당할 만한 것만 옮겼습니다. 상단 문구 `Code Mode (experimental) isn't available` 뒤의 이유와 `/status`를 보세요.

| 이유 문구에 포함된 말 | 할 일 |
|---|---|
| `it isn't open to your account in this version` / `yet` | v2.1.323 미만이면 업데이트. 아니면 네트워크 확인 후 다시 시작, 계속되면 다른 날 재시도 |
| `Anthropic has turned it off for now` | 업데이트하거나 나중에 다시 시작 |
| `it only works with Opus 5.5, Sonnet 5.5 and later models` | `--model claude-opus-5-5`처럼 지원 모델의 전체 이름 사용 |
| `it doesn't work in background jobs` | 포그라운드에서, `--remote-control` 없이 시작. 팀원 분할 창에서 보이면 in-process 표시 방식 사용 |
| `it can't be used together with agent teams yet` | v2.1.326 이상으로 업데이트 (또는 팀 기능 변수 해제) |
| `it doesn't work with an API key helper` | `apiKeyHelper` 등 제거 후 로그인 |
| `it doesn't yet work with the plugin` / `an installed mod` | 업데이트(v2.1.327 이상) 또는 `/plugin`에서 해당 항목 끄기 |
| `couldn't save your answer` | `~/.claude.json`을 쓰기 가능하게 |
| 문구가 아예 없음 | `claude --version` 확인 → 변수 값이 `1`인지, 어딘가에 `0`이 없는지 확인 |

---

## 출처

- Run tool calls from code with Code Mode — https://code.claude.com/docs/en/code-mode
- Agent teams — https://code.claude.com/docs/en/agent-teams
- Setup (설치) — https://code.claude.com/docs/en/setup
- 참고 영상: @AIINFOMAP "코드 모드로 팀도 쓸까? | 클로드 코드 …" / @builderjoshkim "클로드 코드 코드 모드 — 회의록 40개 정리 …"

> ⚠️ Code Mode는 실험 기능이며 어느 릴리스에서든 바뀌거나 제거될 수 있습니다(공식 문서). 본 실습 결과는 수업·연구 참고용입니다.
