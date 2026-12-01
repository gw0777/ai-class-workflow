"""컨텍스트 팩 검증 도구 테스트: python3 -m pytest -q tests"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import pack

SCHEMA = pack.load_schema()


def _header(table):
    return [c["name"] for c in SCHEMA["tables"][table]["columns"]]


def _row(table, **values):
    row = dict.fromkeys(_header(table), "")
    row.update({k: str(v) for k, v in values.items()})
    return row


# ---------------------------------------------------------------- ISBN


def test_isbn13_known_valid_example():
    # ISBN 표준 설명에 널리 쓰이는 예시 번호
    assert pack.is_valid_isbn13("978-0-306-40615-7")
    assert pack.is_valid_isbn13("9780306406157")


def test_isbn13_wrong_check_digit():
    assert not pack.is_valid_isbn13("978-0-306-40615-8")


def test_isbn13_rejects_bad_prefix_and_length():
    assert not pack.is_valid_isbn13("977-0-306-40615-7")
    assert not pack.is_valid_isbn13("978030640615")
    assert not pack.is_valid_isbn13("97803064061X7")


def test_isbn13_check_digit_calculation():
    assert pack.isbn13_check_digit("978030640615") == 7


def test_isbn_cli_exit_codes(capsys):
    assert pack.main(["isbn", "978-0-306-40615-7"]) == 0
    assert pack.main(["isbn", "978-0-306-40615-8"]) == 1
    assert "올바른 체크디지트: 7" in capsys.readouterr().out


# ---------------------------------------------------------------- 업무 규칙


def test_deposit_due_date_must_be_pub_plus_30():
    ok = _row(
        "deposits",
        deposit_id="D2027001",
        edition_id="W2027001-EPUB-1",
        pub_date="2027-01-15",
        due_date="2027-02-14",
        method="온라인",
        status="대기",
    )
    bad = {**ok, "deposit_id": "D2027002", "due_date": "2027-02-15"}
    errors = pack.validate_table("deposits", _header("deposits"), [ok, bad], SCHEMA)
    assert len(errors) == 1 and "2027-02-14" in errors[0]


def test_book_price_law_discount_limits():
    base = {
        "listing_id": "L2027001",
        "edition_id": "W2027001-EPUB-1",
        "channel": "자사몰",
        "status": "판매중",
    }
    ok = _row("channel_listings", **base, direct_discount_rate="0.10", indirect_benefit_rate="0.05")
    over_direct = _row(
        "channel_listings",
        **{**base, "listing_id": "L2027002"},
        direct_discount_rate="0.12",
        indirect_benefit_rate="0",
    )
    over_total = _row(
        "channel_listings",
        **{**base, "listing_id": "L2027003"},
        direct_discount_rate="0.10",
        indirect_benefit_rate="0.06",
    )
    errors = pack.validate_table(
        "channel_listings", _header("channel_listings"), [ok, over_direct, over_total], SCHEMA
    )
    assert any(":3" in e and "10%" in e for e in errors)
    assert any(":4" in e and "15%" in e for e in errors)
    assert not any(":2" in e for e in errors)


def test_sales_net_equals_gross_minus_fee():
    row = _row(
        "sales",
        sale_id="S2027001",
        sale_date="2027-02-01",
        channel="자사몰",
        edition_id="W2027001-EPUB-1",
        quantity=1,
        gross_krw=15000,
        fee_krw=561,
        net_krw=14000,
        is_refund="false",
        source="웹훅",
    )
    errors = pack.validate_table("sales", _header("sales"), [row], SCHEMA)
    assert any("net_krw" in e for e in errors)


def test_edition_id_must_match_work_format_edition():
    row = _row(
        "editions",
        edition_id="W2027001-PDF-1",
        work_id="W2027001",
        format="EPUB",
        edition_no=1,
        status="준비",
    )
    errors = pack.validate_table("editions", _header("editions"), [row], SCHEMA)
    assert any("W2027001-EPUB-1" in e for e in errors)


def test_invalid_isbn_in_table_is_reported():
    row = _row(
        "editions",
        edition_id="W2027001-EPUB-1",
        work_id="W2027001",
        format="EPUB",
        edition_no=1,
        isbn13="9780306406158",
        status="ISBN발급",
    )
    errors = pack.validate_table("editions", _header("editions"), [row], SCHEMA)
    assert any("isbn13" in e for e in errors)


def test_pseudonym_rejects_real_name_like_values():
    row = _row(
        "outcomes",
        record_id="O2027001",
        pseudonym_id="홍길동",
        measure="readiness_score",
        value=70,
        collected_date="2027-03-02",
        consent_scope="내부분석",
        source="수기",
    )
    errors = pack.validate_table("outcomes", _header("outcomes"), [row], SCHEMA)
    assert any("pseudonym_id" in e for e in errors)


def test_header_mismatch_is_reported():
    errors = pack.validate_table("works", ["work_id", "title"], [], SCHEMA)
    assert errors and "헤더 불일치" in errors[0]


def test_foreign_key_violation_is_reported():
    works = [_row("works", work_id="W2027001")]
    editions = [_row("editions", edition_id="W2027999-EPUB-1", work_id="W2027999")]
    errors = pack.validate_refs({"works": works, "editions": editions}, SCHEMA)
    assert any("W2027999" in e for e in errors)


# ---------------------------------------------------------------- 팩 전체


def test_templates_match_schema_and_rules():
    assert pack.check_templates(SCHEMA) == []


def test_all_documents_present():
    assert pack.check_docs() == []


def test_forbidden_terms_absent():
    assert pack.check_terms() == []


def test_forbidden_term_detector_works(tmp_path):
    (tmp_path / "x.md").write_text(
        "이 문서는 " + pack.FORBIDDEN_TERMS[0] + " 을 씀", encoding="utf-8"
    )
    assert pack.check_terms(tmp_path)


def test_bundle_in_sync_with_sources():
    assert pack.check_bundle(SCHEMA) == []
