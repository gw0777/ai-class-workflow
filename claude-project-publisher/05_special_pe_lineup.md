# 05. 특수체육 첫 라인업과 보유 자산 연결

> 이 프로젝트의 Claude는 아래 레포 경로에 직접 접근할 수 없다. 경로는 **사용자가 가진 원천 자료를 가리키는 참조값**이다. 내용이 필요하면 사용자에게 해당 파일을 업로드해 달라고 요청한다.

## 1. 출간 후보 (우선순위 제안)

| 순위 | 가제 | 원천 자산 | 형태 | 연결 데이터 | 권리 상태 |
|---|---|---|---|---|---|
| 1 | 특수체육 현장 교육실습 매뉴얼 — 5개 영역 | `special-pe-practicum/manual/practicum-manual.md` + 근거 논문 13편 DB(`evidence-library.csv`) | EPUB + PDF | 역량진단 결과 → `outcomes` | 본인 저작으로 추정 ⚠️ 근거 논문 인용 범위 점검 |
| 2 | 네 칸 실습 일지 워크북 | `special-pe-practicum/manual/practicum-journal-4mode.md` | PDF + POD (쓰는 워크북) | 실습 성찰 기록 (가명) | ⚠️ 다른 책 『2장 에센스 체험』의 '야생 학습 네 가지 모드' 적용 → 인용 범위·출처 점검 |
| 3 | 시각장애 학생을 위한 특수체육 (인터랙티브) | `special_pe_visual_impairment/index.html` | 웹 뷰어 + EPUB3 | 이용 로그 → `usage_events` | ⚠️ 확인 |
| 4 | 직접교수·개별화 지도모형 | 레포 루트 `9장 직접교수 _ 개별화 지도모형.pdf` | 미정 | — | ⚠️ 저작권 귀속 확인 후 결정 |
| 5 | 스포츠교육 기초 / 협동학습 | `sports_education_foundations_….pdf`, `cooperative_learning_sports_education_….pptx` | 미정 | — | ⚠️ 저작권 귀속 확인 후 결정 |

**1·2순위를 함께 내는 이유**

- 매뉴얼(이론과 흐름)과 워크북(실습 기록)은 한 세트다
- 교보 종이책 신규 거래의 최소 2종 조건을 충족한다
- 워크북 사용 기록이 그대로 결과 데이터가 된다

## 2. 1순위 매뉴얼의 구조 → content_units 예시

매뉴얼은 5개 영역으로 이루어져 있다. 각 영역이 장(chapter)이 된다.

| unit_id | 장 | 제목 |
|---|---|---|
| W2027001-c01-s01 | 1 | 사전준비·역량진단 |
| W2027001-c02-s01 | 2 | (영역 ② 제목, 원고 확인 후 기입) |
| … | 3~5 | 영역 ③~⑤ (⑤는 성찰·평가·피드백) |

- 영역 ①의 판정 로직: 5개 항목(각 1~5점)을 정규화해 준비도 0~100점으로 만든다
- 근거 논문 예: Kwon & Block 2021, Sato & Haegele 2019

## 3. 보유 시스템과 데이터 레이어 연결

| 보유 자산 (레포 경로) | 지금 가진 것 | 데이터 레이어에서의 역할 | 부족한 것 (2단계 과제) |
|---|---|---|---|
| `book-publishing-app/` (Node·Express·PostgreSQL·Prisma, React) | 교재, 장, 절, 평가문항 모델 / 출판 규정 DB(저작권·ISBN·유통 등 카테고리) / PDF·PPTX → 교재 변환기 / 승인 워크플로 | 원고 구조화, 규정 관리, 2단계 DB의 바탕 | Edition, ISBN 신청, 납본, 채널, 판매, 결과 모델 추가 (`schema.json` 기준) |
| `projects/toss-payment/` (Firebase Functions, TypeScript) | 결제 승인, 환불, 웹훅, 구독 갱신과 만료 처리 | 자사몰 전자책 결제 → 웹훅으로 `sales` 자동 적재 | 원래 다른 서비스용 템플릿이므로 상품을 전자책 `edition_id`로 바꿔야 함. 도서정가제 할인 한도 검사 추가 |
| `special-pe-practicum/` | 매뉴얼, 근거 논문 DB, n8n 역량진단 워크플로 | 1순위 콘텐츠 + 교육 결과 데이터 원천 | 진단 결과를 가명 `outcomes` 형식으로 내보내기 |
| n8n 워크플로 `GShLyUWZH8rMcPVt` / Data Table `s7lc68owevdCH6wV` | 역량진단, 교수적합화, 장애유형별 분기 | `outcomes` 적재 원천 | 내보내기 노드, 가명처리 단계 |
| `claude-project-publisher/` (이 팩) | 스키마, 템플릿, 검증 도구(`tools/pack.py`) | 데이터 표준과 자동 점검 | — |

## 4. 출간 전 체크 (작품마다)

- [ ] `works` 행 등록 (`rights_status` 포함)
- [ ] 03 파일 6절 저작권 점검표 통과
- [ ] 장·절을 `content_units`로 추출
- [ ] 형태 결정 → `editions` 행
- [ ] ISBN 신청 → 발급 → 기록
- [ ] 발행 → `deposits` (30일)
- [ ] 채널 등록 → `channel_listings` (정가제 한도)
