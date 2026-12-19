"""Offline regression tests for scenario isolation and portfolio guardrails."""
from math import isclose, isnan

import pandas as pd

from lending import CASES, CHAMPION, assess, payment_steps, schedule
from policy import (COLUMNS, LIMITS, best_candidate, compare, export_policy, guard,
                    metrics, read_cases, read_policy, replay, scenarios, score_batch, validate)


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"{fn.__name__} accepted invalid settings or data")


def check():
    base = {k: assess(v) for k, v in CASES.items()}
    tight = dict(CHAMPION, dsr_pct=35)
    assert read_policy(export_policy(tight, LIMITS)) == (tight, LIMITS)
    reject(read_policy, "{}")
    for tweak in [dict(min_income=True), dict(b_max_pct=20), dict(a_rate_pct=17),
                  dict(dsr_pct=100), dict(bankruptcy="Approved"), dict(extra=1)]:
        reject(validate, dict(CHAMPION, **tweak), LIMITS)
    reject(validate, tight, dict(LIMITS, watch_bad=16))

    delta, grid = compare(base, tight, LIMITS)
    row = delta.loc["LC-03"]
    assert isclose(row.room_old, 300) and isclose(row.room_new, 50)
    assert (row.amount_old, row.amount_new, row.delta_amount) == (8700, 1400, -7300)
    assert row.changed and row.status_old == row.status_new == "Counteroffer"
    assert assess(CASES["LC-03"]) == base["LC-03"]
    assert not compare(base, CHAMPION, LIMITS)[0].changed.any()
    assert best_candidate(grid).surplus == grid.loc[grid.flag != "STOP", "surplus"].max()
    blocked = compare(base, tight, dict(LIMITS, max_loss=0))[1]
    assert best_candidate(blocked) is None
    empty = metrics(replay(base, dict(tight, min_income=1000000)))
    assert empty["principal"] == 0 and isnan(empty["bad"]) and guard(empty, LIMITS)[0] == "STOP"
    test = dict(principal=100, bad=.12, loss=1, offers=.25, raroc=.12, surplus=1)
    assert guard(test, LIMITS)[0] == "WATCH"
    for key, val in [("bad", .16), ("offers", .24), ("raroc", .11), ("surplus", 0)]:
        assert guard(dict(test, **{key: val}), LIMITS)[0] == "STOP"
    m = metrics(replay(base, CHAMPION))
    funded = [c for c in base.values() if c["offer"]]
    assert isclose(m["raroc"], sum(c["economics"]["net"] for c in funded) /
                   sum(.10*c["offer"]["exposure"] for c in funded))
    assert isclose(m["loss"], m["principal"]*m["bad"]*.42)
    assert isclose(m["surplus"], sum(c["economics"]["surplus"] for c in funded))
    assert replay(base, dict(tight, min_score=555)).loc["LC-01", "reason"].startswith("R13")
    assert replay(base, dict(tight, bankruptcy="Manual review")).loc["LC-05", "status"] == "Manual review"
    assert replay(base, dict(tight, inq_from=7)).loc["LC-04", "status"] == "Approved"
    assert replay(base, dict(tight, min_raroc_pct=100)).loc["LC-01", "reason"].startswith("R10")

    raw = pd.DataFrame(CASES.values(), columns=COLUMNS).astype({"inq":"Int64"}).to_csv(index=False).encode()
    batch = score_batch(read_cases(raw))
    pd.testing.assert_frame_equal(replay(base, CHAMPION), replay(batch, CHAMPION))
    for old, new in [(b"LC-01", b"LC-02"), (b"LC-01", b"=unsafe"), (b"68000", b"inf"),
                     (b"False", b"maybe"), (b"id,", b"score,")]:
        reject(read_cases, raw.replace(old, new))
    stress = score_batch(scenarios())
    assert len(stress) == 486
    changes, tested = compare(stress, tight, LIMITS)
    assert len(changes) == 486 and len(tested) >= 10
    for term in (36, 60):
        for rate in range(1, 41):
            steps = payment_steps(rate, term)
            assert all(b > a for a, b in zip(steps, steps[1:]))
    q = schedule(10000, 10, 36)
    q["dsr"] = 1
    assert "dsr" not in schedule(10000, 10, 36)
    print("PASS • policy JSON, CSV, 486 stress cases, isolation, economics, stops and grid")
    print("PASS • LC-03 same score, DSR 40% to 35%, USD 8700 to 1400")


if __name__ == "__main__":
    check()
