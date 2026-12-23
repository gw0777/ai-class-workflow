# 전자데이터 기반 출판사 — Claude 프로젝트 컨텍스트 팩

다른 Claude 계정(예: 다른 Claude Max 계정)의 **Claude 프로젝트**에 올려 바로 쓰는 컨텍스트 파일 묶음이다.

- 목표: 전자책과 ISBN, 그리고 결과 자료의 데이터를 하나의 ID 체계로 쌓아, 빅데이터로 확장할 수 있는 **전자데이터 기반 1인 출판사**를 구축한다
- 기준일: 2026-12-01 (출판사 신고 전 단계)

## 올리는 방법

1. claude.ai에서 새 프로젝트를 만든다 (예: "○○출판사 운영실")
2. `00_project_instructions.md`의 내용을 **프로젝트 지침(Instructions)** 칸에 붙여넣는다
3. **프로젝트 지식(Knowledge)** 에 파일을 올린다. 둘 중 하나를 고른다
   - **간단**: `dist/PUBLISHER_CONTEXT_BUNDLE.md` 한 파일 (지침, 지식, 스키마 통합본)
   - **상세**: `01`~`07` 문서, `data/schema.json`, `data/templates/*.csv`
4. 첫 대화 예시
   - "지금 단계에서 이번 주에 할 일 정리해줘"
   - "06 파일 질문 중 Q1, Q2에 답할게: …"
   - "1순위 매뉴얼을 works·editions 행으로 등록해줘"

## 파일 지도

| 파일 | 용도 |
|---|---|
| `00_project_instructions.md` | 프로젝트 지침 (역할, 규칙, 출력 형식) |
| `01_vision_and_model.md` | 비전, 데이터 플라이휠, 수익 모델 |
| `02_setup_roadmap.md` | 설립 로드맵 0~7단계, 비용, 원문 사례 검증표 |
| `03_isbn_ebook_compliance.md` | ISBN, 납본, 도서정가제, 면세, 겸직, 저작권, 개인정보 |
| `04_data_architecture.md` | ID 체계, 9개 표, 단계별 스택, 분석 질문 |
| `05_special_pe_lineup.md` | 특수체육 출간 후보, 보유 자산 연결 |
| `06_open_questions.md` | 사용자 결정 질문 Q1~Q11 |
| `07_sources.md` | 출처와 확인일 |
| `data/schema.json` | 데이터 표 정의 (단일 기준) |
| `data/templates/*.csv` | 표별 템플릿과 예시 행 (`(예시)`·`EX` 행은 실제 기록 전에 삭제) |
| `tools/pack.py` | 검증과 번들 생성 도구 (표준 라이브러리만 사용) |
| `dist/PUBLISHER_CONTEXT_BUNDLE.md` | 자동 생성 통합본 (직접 수정 금지) |
| `study/STUDY_GUIDE_v1.1.md` | 학습 노트 마크다운 최신판 (사립대 교원 겸직 관문 추가) |
| `study/STUDY_GUIDE_v1.0.md` | 학습 노트 마크다운 이전판 (버전 비교용) |
| `study/publisher-study-guide.html` | 같은 내용의 반응형 학습 페이지 (아티팩트 원본) |

## 꼬리표 규칙

| 꼬리표 | 뜻 |
|---|---|
| `확인됨` | 공식 기관이나 1차 출처로 확인 |
| `사례` | 개인 경험담 |
| `일반 원칙` | 널리 알려진 원칙이지만 공식 원문과 대조하지 않음 |
| `⚠️ 확인 필요` | 아직 확인하지 못함. Claude가 단정하지 않고 사용자와 상의한다 |

## 갱신과 검증 (레포에서)

```bash
cd claude-project-publisher
python3 tools/pack.py build          # 문서를 고친 뒤 통합본 재생성
python3 tools/pack.py check          # 스키마, 템플릿, 용어, 번들 동기화 검증
python3 -m pytest -q tests           # 단위 테스트
python3 tools/pack.py validate sales 내정산.csv   # 실제 데이터 검증
python3 tools/pack.py isbn 979-11-XXXX-XXX-X      # ISBN 체크디지트 확인
```

`check`가 자동으로 점검하는 항목:

- ISBN 체크디지트
- 납본 기한 (발행일 + 30일)
- 도서정가제 할인 한도 (직접 10%, 직접과 간접 합계 15%)
- 정산식 (`net = gross - fee`)
- ID 일관성과 외래키
- 용어 규칙 ('특수체육' 통일)
