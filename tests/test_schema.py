import pytest

from catalyst_radar.extract.schema import (
    Extraction,
    json_object_from_text,
    parse_extraction,
)


def test_a_clean_reply_parses():
    extraction, status = parse_extraction(
        '{"relevant": true, "ticker": "aapl", "event_type": "earnings",'
        ' "direction": "positive", "confidence": 0.8,'
        ' "quoted_sentence": "Apple beats earnings estimates",'
        ' "summary": "Apple reported better than expected results."}'
    )
    assert status == "ok"
    assert extraction.relevant is True
    assert extraction.ticker == "AAPL"
    assert extraction.event_type == "earnings"
    assert extraction.direction == "positive"
    assert extraction.confidence == pytest.approx(0.8)


def test_a_fenced_reply_parses():
    extraction, status = parse_extraction(
        '```json\n{"relevant": false, "ticker": null, "event_type": "other",'
        ' "direction": "neutral", "confidence": 0.1, "quoted_sentence": "",'
        ' "summary": ""}\n```'
    )
    assert status == "ok"
    assert extraction.relevant is False
    assert extraction.ticker is None


def test_prose_around_the_json_still_parses():
    extraction, status = parse_extraction(
        'Here is my answer:\n{"relevant": true, "ticker": "MSFT",'
        ' "event_type": "mna", "direction": "positive", "confidence": 0.7,'
        ' "quoted_sentence": "Microsoft agrees to buy the rival",'
        ' "summary": "Microsoft is buying a rival."}\nHope that helps.'
    )
    assert status == "ok"
    assert extraction.ticker == "MSFT"


def test_an_unknown_event_type_falls_back_to_other():
    extraction, status = parse_extraction(
        '{"relevant": true, "ticker": "XOM", "event_type": "banana-split",'
        ' "direction": "sideways", "confidence": 0.5, "quoted_sentence": "x",'
        ' "summary": "y"}'
    )
    assert status == "ok"
    assert extraction.event_type == "other"
    assert extraction.direction == "unclear"


def test_a_confidence_outside_the_range_is_clamped():
    extraction, _ = parse_extraction(
        '{"relevant": true, "confidence": 4.2, "quoted_sentence": "a quoted line here",'
        ' "summary": "s"}'
    )
    assert extraction.confidence == 1.0


def test_a_confidence_that_is_a_string_is_read():
    extraction, _ = parse_extraction(
        '{"relevant": "true", "confidence": "0.6", "quoted_sentence": "a quoted line",'
        ' "summary": "s"}'
    )
    assert extraction.relevant is True
    assert extraction.confidence == pytest.approx(0.6)


def test_a_reply_that_is_not_json_is_reported():
    extraction, status = parse_extraction("I cannot help with that.")
    assert extraction is None
    assert status == "invalid_json"


def test_a_reply_that_is_not_an_object_is_reported():
    extraction, status = parse_extraction("[1, 2, 3]")
    assert extraction is None
    assert status == "invalid_json"


def test_extra_keys_are_ignored():
    extraction, status = parse_extraction(
        '{"relevant": true, "confidence": 0.5, "quoted_sentence": "a quoted line",'
        ' "summary": "s", "chain_of_thought": "long text", "citations": [1]}'
    )
    assert status == "ok"
    assert extraction.relevant is True


def test_json_object_from_text_handles_empty_text():
    assert json_object_from_text("") is None
    assert json_object_from_text(None) is None


def test_a_reply_full_of_nulls_is_still_read():
    # Gemini answers with nulls when it is unsure. "Unsure" has a value in
    # this vocabulary: other / unclear, and an empty quotation.
    extraction, status = parse_extraction(
        '{"relevant": false, "ticker": null, "event_type": null,'
        ' "direction": null, "confidence": 0.95, "quoted_sentence": null,'
        ' "summary": null}'
    )
    assert status == "ok"
    assert extraction.relevant is False
    assert extraction.ticker is None
    assert extraction.event_type == "other"
    assert extraction.direction == "unclear"
    assert extraction.quoted_sentence == ""
    assert extraction.summary == ""
    assert extraction.confidence == pytest.approx(0.95)


def test_a_null_confidence_is_read_as_zero():
    extraction, status = parse_extraction(
        '{"relevant": true, "confidence": null, "quoted_sentence": "a quoted line",'
        ' "summary": "s"}'
    )
    assert status == "ok"
    assert extraction.confidence == 0.0


def test_the_schema_defaults_are_conservative():
    extraction = Extraction()
    assert extraction.relevant is False
    assert extraction.event_type == "other"
    assert extraction.direction == "unclear"
    assert extraction.confidence == 0.0
