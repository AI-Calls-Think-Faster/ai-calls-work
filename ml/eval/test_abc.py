from score_abc import score


def test_metrics_separate_unjudged_missing_and_unavailable():
    cases = [
        {"id": "i", "kind": "identify", "target": "movie:42"},
        {"id": "r", "kind": "recommend", "judgments": {"movie:42": "yes"}},
        {"id": "c", "kind": "clarify"}, {"id": "e", "kind": "clarify"},
        {"id": "f", "kind": "filter", "filters": {"duration_max_minutes": 90}},
    ]
    rows = [
        {"id": "i", "ms": 10, "items": ["compilation:42", "movie:42"], "clarification": None},
        {"id": "r", "ms": 20, "items": ["movie:42", "movie:1"], "clarification": None},
        {"id": "c", "ms": 30, "items": [], "clarification": "Год?", "checker_failed": 1},
        {"id": "e", "ms": 2, "error": "parser_unavailable"},
        {"id": "f", "ms": 40, "items": ["movie:1", "movie:2"], "clarification": None},
    ]
    result = score(cases, rows, {"movie:1": {"duration_minutes": 90}, "movie:2": {"duration_minutes": None}})
    assert result["top1"]["n"] == 0 and result["recall_at_10"]["n"] == 1
    assert result["precision_at_3_lower"]["n"] == 1 and result["precision_at_3_upper"]["n"] == 2
    assert result["precision_at_3_lower"]["of"] == 3
    assert result["filter_compliance"]["rate"] == 0.5
    assert result["clarification_when_needed"]["rate"] == 1
    assert result["clarification_rate"]["rate"] == 0.25
    assert result["latency_ms"] == {"p50": 20, "p95": 40}
    assert result["errors"] == result["answers_with_checker_failure"] == 1
