"""Measure overlapping worker and inference intervals on the same clock."""

from collections import Counter, defaultdict


def occupancy(bounds, workers, requests, configured_workers):
    """Return wall distributions of workers and requests, including zero activity."""
    start, end = bounds
    changes = defaultdict(lambda: [0, 0])
    changes[start]
    changes[end]
    for column, intervals in enumerate((workers, requests)):
        for lower, upper in intervals:
            lower, upper = max(lower, start), min(upper, end)
            if lower < upper:
                changes[lower][column] += 1
                changes[upper][column] -= 1

    worker_time, request_time, full_worker_time = Counter(), Counter(), Counter()
    active_workers = active_requests = 0
    previous = start
    for point, (worker_change, request_change) in sorted(changes.items()):
        if seconds := point - previous:
            worker_time[active_workers] += seconds
            request_time[active_requests] += seconds
            if active_workers == configured_workers:
                full_worker_time[active_requests] += seconds
        active_workers += worker_change
        active_requests += request_change
        previous = point
    return worker_time, request_time, full_worker_time


def distribution(times):
    seconds = sum(times.values())
    if not seconds:
        return None
    return [
        {"active": count, "seconds": times[count], "percent": 100 * times[count] / seconds}
        for count in range(max(times) + 1)
    ]
