from delay_copilot.rights.golden import score_all


def test_golden_set_size_is_in_range() -> None:
    assert 60 <= score_all()["cases"] <= 100


def test_golden_set_exact_match() -> None:
    report = score_all()
    failures = [
        f"{r['id']}: failed {[k for k, v in r['checks'].items() if not v]}; "
        f"got {r['got']}; want {r['expected']}"
        for r in report["failures"]
    ]
    assert not failures, "\n".join(failures)
