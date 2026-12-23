# 🧑‍🏫 특수체육 현장 교육실습 — 파이프라인 산출물

**파이프라인**: Scholar Gateway + PubMed (논문 수집) → Notion (실습 5영역 DB화) → n8n (역량진단·교수적합화 워크플로)
**생성일**: 2026-05-31

> **2026-12-21 소유자 결정: n8n은 더 쓰지 않습니다.** 역량진단(준비도·결손 영역·65/40 역할)은 [`practicum-loop/`](practicum-loop/README.md)과 게임 「한 명도 빠짐없이」 시작 화면의 1분 자가진단이 같은 식으로 대신합니다. 이 계산은 외부 서비스 없이 파일 안에서 끝납니다. 아래 3단계의 n8n 워크플로와 `n8n/` export는 기록과 규칙 출처로만 남겨 둡니다.

예비·현직 교사의 **특수체육 현장 교육실습(field practicum)** 을 지원하는 지식 베이스 + 자동화 워크플로입니다.
운동·근골격계 자가진단 앱([ai-workout PR #2](https://github.com/gw0777/ai-workout/pull/2))과 **병렬**로 제작된 대칭 구조이며,
이 저장소의 직접교수·개별화 지도모형 자료(`9장 직접교수_개별화 지도모형.pdf`)와 연계됩니다.

사전 키워드는 **최신 트렌드 + 미국·일본 연구 중심**:
- 🇺🇸 미국: Adapted Physical Education(APE), PETE, preservice practicum, self-efficacy(APAQ 저널), specially designed instruction
- 🇯🇵 일본: 특별지원교육, inclusive education teacher training, 패럴림픽 교육, para-sports practical sessions

---

## 1단계 — 논문 수집 (Scholar Gateway + PubMed)
- 총 **13편** 큐레이션 → [`evidence/evidence-library.csv`](evidence/evidence-library.csv)
- 지역 분포: 미국/서구 5 (APAQ 실습·자기효능감 핵심) · 일본 3 · 글로벌/리뷰 5
- 각 논문을 실습 5개 영역(①~⑤)에 매핑

## 2단계 — Notion 데이터베이스화
사용자 Notion 워크스페이스에 프로젝트 허브 + 2개 DB 생성:
- **프로젝트 허브**: https://www.notion.so/371f66a55e938112ba25c84f922cccf3
- **📚 근거 논문 라이브러리 (Practicum Evidence)**: 13편
- **🧭 현장 교육실습 매뉴얼 (5개 영역)**: [`manual/practicum-manual.md`](manual/practicum-manual.md)와 동기화

## 3단계 — n8n 역량진단·교수적합화 워크플로
- 워크플로: https://aigw2026.app.n8n.cloud/workflow/GShLyUWZH8rMcPVt
- 정의 export: [`n8n/ape-practicum-diagnosis.workflow.json`](n8n/ape-practicum-diagnosis.workflow.json)
- 구조 (11개 노드, 5영역 매핑):
  ```
  역량진단 폼(①) → Competency Engine(①②) → 주도지도?(≥65)(③) ─T→ 주도지도 적합화(③④) → 결과(⑤) → Data Table 기록
                                              └F→ 공동지도?(≥40)(③) ─T→ 공동지도 적합화(③④) → 결과(⑤) → 기록
                                                              └F→ 보조·관찰 배정(③④) → 결과(⑤) → 기록
  ```

### 준비도 컷오프 + 장애유형별 교수적합화
- **낮음 0–39(보조·관찰) / 중간 40–64(공동지도) / 높음 65–100(주도지도)** — 자가진단 앱과 동일한 65/40 컷오프
- 장애유형별 적합화 자동 분기: 자폐성장애·지적장애·지체장애·시각장애·청각장애
- 모든 결과는 n8n **Data Table**(`s7lc68owevdCH6wV`)에 자동 기록 → 실습생 추이·코호트 분석

### 검증 결과 (실제 실행)
| 테스트 케이스 | 입력 | 준비도 | 판정 | 장애 적합화 | 기록 |
|---|---|---|---|---|---|
| 저준비 | 이해2·경험없음·효능감2 / 자폐 | 25 | 보조·관찰 ✅ | 구조화·시각단서 | id:1 ✅ |
| 고준비 | 이해5·여러번·효능감5 / 지적 | 90 | 주도지도 ✅ | 과제단순화·반복 | id:2 ✅ |

(execution #97·#98 — 모두 `success`, 장애유형별 적합화 정확 전환, Data Table 기록 누적 확인)

### 준비도 산출 로직 (영역①②)
- 5개 항목(장애이해·자기효능감·안전지식·의사소통·경험, 각 1–5점) → readiness = round((합계−5)/20×100)
- 결손 영역 자동 식별(gaps), 장애유형별 핵심 적합화 노트 생성 → ③④에서 역할·전략 추천

---

## 디렉터리 구조
```
special-pe-practicum/
├── README.md                              # 본 문서
├── evidence/
│   └── evidence-library.csv               # 근거 논문 13편
├── manual/
│   ├── practicum-manual.md                # 현장 교육실습 5영역 매뉴얼
│   └── practicum-journal-4mode.md         # 네 칸 실습 일지 (야생 학습 4모드, ⑤ 성찰일지 확장)
├── n8n/
│   └── ape-practicum-diagnosis.workflow.json  # n8n 워크플로 정의 (import 가능)
├── practicum-loop/                        # 자가진단 → 맞춤 연습(게임) → 네 칸 실습 일지 연결 (외부 서비스 없음)
│   ├── README.md                          # 처방 규칙, 따라하기, 검증
│   ├── bridge.mjs                         # CLI: prescribe · journal
│   ├── cases/                             # 검증 사례 3개 (#97 저준비, #98 고준비, 중간)
│   └── tests/bridge.test.mjs
└── code-mode-lab/                         # Claude Code「Code Mode」켜고·끄고 비교 실습 (따라하기)
    ├── README.md                          # 영상↔공식 문서 대조, 실험 설계, macOS 따라하기 9단계
    ├── lab.py                             # 점검·설정 추가·실험 폴더·채점·세션 집계·보고서
    └── tests/test_lab.py
```

## 부록 — 수업 운영 게임 「한 명도 빠짐없이」 ([`loop-station/deliverables/20261208-225803-no-one-sits-out/`](../loop-station/deliverables/20261208-225803-no-one-sits-out/README.md))
[HKUDS/Game-Anything](https://github.com/HKUDS/Game-Anything)(MIT) 방법론을 이 파이프라인에 적용한 브라우저 게임입니다.
위 n8n `Competency Engine`의 장애유형별 핵심 적합화 5종과 65/40 컷오프가 그대로 게임의 결정 규칙(K1–K6)이 됩니다.
실습생은 스테이션 수업 40분 동안 5분마다 지원 포인트를 나눠 쓰고, 공이 굴러오면 학생이 지각할 수 있는 정지 신호(호루라기·깃발)를 고릅니다.
`index.html` 한 파일로 열리며, 헤드리스 에이전트 환경(`agents/run.mjs`)과 6가지 자동 검증(`qa/verify.mjs`, 6/6 통과)을 함께 제공합니다.

## 부록 — 실습 한 바퀴 연결 ([`practicum-loop/`](practicum-loop/README.md))
역량진단 5개 항목(게임 시작 화면의 1분 자가진단 또는 진단 링크)으로 게임 「한 명도 빠짐없이」의 수업 난도와 집중할 규칙을 정하고, 게임 한 판의 기록으로 [네 칸 실습 일지](manual/practicum-journal-4mode.md) 초안을 만듭니다.
- 65/40 → 첫 수업 / 통합 수업 / 공개 수업, 장애유형·결손 영역 → 집중 규칙 K1–K5 (최대 3개)
- 게임 결과 화면 ‘네 칸 실습 일지로 옮기기’: ①옵션 3개 이상 ②가설(숫자 기준) ③액관해(게임에서 본 사실) ④지도(교훈 1줄), 복사·내려받기(.md)
- 검증: 진단 식 1,875개 조합이 명세와 일치, 저준비·고준비·중간 사례, 화면 자가진단 = Node 처방, 브라우저 일지 = Node 일지 (`node --test practicum-loop/tests/*.test.mjs` 9/9)
- n8n은 쓰지 않습니다. 모든 계산은 게임 파일 안에서 끝나고 자가진단 입력값은 저장하지 않습니다.

## 부록 — Code Mode 비교 실습 ([`code-mode-lab/`](code-mode-lab/README.md))
같은 연습용 진단 기록 40건을 Code Mode **켜고 한 번, 끄고 한 번** 똑같이 판정시켜 정확도·도구 호출·토큰·시간을 비교합니다.
판정 정답은 위 n8n `Competency Engine`(65/40 컷오프·결손 5종·장애유형 5종)을 그대로 옮긴 엔진이며,
`lab.py check`가 워크플로 JSON과 규칙이 같은지 매번 대조합니다.

> ⚠️ 본 산출물은 실습 지도·자기개발 참고용이며 공식 평가를 대체하지 않습니다.
> 준비도 가중치·컷오프(65/40)는 연구 기반 제안값이며, Data Table 누적 기록으로 현장 보정이 가능합니다.
