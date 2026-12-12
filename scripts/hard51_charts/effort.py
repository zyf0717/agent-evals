"""Render the pooled high-to-xhigh chart for the Qwen4 article."""

from collections import Counter

from common import QWEN4, task_scores, write_chart


def main():
    scores = task_scores(QWEN4)
    metrics = {}
    rates = {}
    for effort in ("high", "xhigh"):
        trials = [passed for task in scores[effort].values() for passed in task]
        passes = sum(trials)
        rates[effort] = 100 * passes / len(trials)
        metrics[f"{effort}_rate"] = f"{rates[effort]:.2f}%"
        metrics[f"{effort}_trials"] = f"{passes}/{len(trials)}"

    shared = scores["high"].keys() & scores["xhigh"].keys()
    outcomes = Counter((any(scores["high"][task]), any(scores["xhigh"][task])) for task in shared)
    write_chart("qwen4-pooled-effort.html", "effort.html", **metrics,
                difference=f"{rates['xhigh'] - rates['high']:+.2f} pp", tasks=len(shared),
                both=outcomes[True, True], xhigh_only=outcomes[False, True],
                high_only=outcomes[True, False], neither=outcomes[False, False])


if __name__ == "__main__":
    main()
