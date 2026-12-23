"""Run with python3 checks/rsi_fixture.py. This fixture does not test real agents.

Both scripts initially include the cutoff. The checked script can switch to
strict comparison after one failed example. The synthetic case mix and this
two-choice repair rule determine the effect. No retries or learned behavior.
"""

from collections import Counter
from datetime import date
from itertools import product
from operator import ge, gt, le, lt


# Independent expected row indices for dates before, on and after the cutoff.
EXPECTED = {
    "before": (0,),
    "through": (0, 1),
    "after": (2,),
    "from": (1, 2),
}
OPERATORS = {
    "before": (le, lt),
    "through": (le, lt),
    "after": (ge, gt),
    "from": (ge, gt),
}
PROBE = tuple(map(date.fromisoformat, ("2024-02-28", "2024-02-29", "2024-03-01")))
HELD_OUT = tuple(map(date.fromisoformat, ("2025-12-31", "2026-01-01", "2026-01-02")))


def next_action(rule, example, checked):
    initial, alternate = OPERATORS[rule]
    if checked:
        observed = initial(PROBE[example], PROBE[1])
        if observed != (example in EXPECTED[rule]):
            return alternate, 1
        return initial, 1
    return initial, 0


def main():
    # Exhaust every rule x example position, including uninformative probes.
    pairs = Counter()
    checks = Counter()
    for rule, example in product(EXPECTED, range(3)):
        outcomes = []
        for checked in (False, True):
            action, cost = next_action(rule, example, checked)
            checks[checked] += cost
            selected = tuple(i for i, row in enumerate(HELD_OUT)
                             if action(row, HELD_OUT[1]))
            outcomes.append(selected == EXPECTED[rule])
        pairs[tuple(outcomes)] += 1
        print(rule, PROBE[example], *("pass" if ok else "fail" for ok in outcomes))

    for index, name in enumerate(("baseline", "checked")):
        success = sum(n for pair, n in pairs.items() if pair[index])
        print(name, "success", success, "failure", sum(pairs.values()) - success,
              "extra checks", checks[bool(index)])
    print("gained", pairs[False, True], "lost", pairs[True, False])
    # Pin the complete paired distribution so omissions and regressions fail.
    if pairs != {(True, True): 6, (False, True): 2, (False, False): 4} or (
        checks[False], checks[True]
    ) != (0, 12):
        raise AssertionError((pairs, checks))


if __name__ == "__main__":
    main()
