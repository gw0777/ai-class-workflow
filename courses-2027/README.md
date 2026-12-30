# 2027 특수체육 교재 제작 도구

과목별 Claude Code 세션이 같은 기준으로 교재를 만들 때 쓰는 도구와 기준서입니다.

**이 저장소는 공개입니다.** 과목 산출물에는 교수용 정답과 미확정 시간표가 들어가므로 `out/` 아래에서만 만들고 커밋하지 않습니다.

| 파일 | 하는 일 |
|---|---|
| [`kit/AUTHORING_GUIDE.md`](./kit/AUTHORING_GUIDE.md) | 산출물 구성, 근거 규칙, 검수, 전달 방법 |
| [`kit/verify_evidence.py`](./kit/verify_evidence.py) | 문헌이 실재하는지 Crossref·doi.org·Open Library로 확인하고 제목, 연도, 철회 여부 대조 |
| [`kit/lint_course.py`](./kit/lint_course.py) | 인용 연결, 학생용 정답 노출, 개인정보, 빠진 파일 검사 |
| [`kit/build_deck.py`](./kit/build_deck.py) | JSON 하나로 편집 가능한 PPTX와 미리캔버스 원고 생성. 글이 넘치면 오류로 멈춤 |
| [`kit/build_pro_deck.py`](./kit/build_pro_deck.py) | 같은 JSON으로 보치아 코트 디자인의 발표용 PPTX 생성. 과목마다 색만 다르고 배치는 같음 |

```bash
pip install python-pptx requests
python courses-2027/kit/verify_evidence.py courses-2027/out/T01/01_evidence.csv
python courses-2027/kit/lint_course.py courses-2027/out/T01 --weeks 3
python courses-2027/kit/build_deck.py courses-2027/out/T01/07_slides/W01.json
python courses-2027/kit/build_pro_deck.py courses-2027/out/T01/07_slides/W01.json --theme T01 -o courses-2027/out/T01/07_slides/W01_pro.pptx
python -m pytest -q courses-2027/kit/tests
```

## 1차 제작 범위

서건우 교수 1학기 담당 과목(가안) 다섯 개만 만듭니다: T01 지적장애체육교육론, T02 지체장애체육교육론, T03 특수체육교육과 서비스러닝, T04 현장관찰 및 실습, T05 운동실기. 다른 과목은 만들지 않습니다.

## 자동 검사가 증명하는 것과 증명하지 못하는 것

`verify_evidence.py`는 문헌이 실재하고 서지가 맞다는 것까지만 확인합니다. 그 문헌이 본문의 주장을 뒷받침하는지는 작성자가 원문이나 초록을 읽고, 독립 검수자가 다시 확인합니다. 수업 투입은 담당 교수가 결정합니다.
