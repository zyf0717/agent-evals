"""Render the repository charts and export the posts' per-task CSV in manifest order."""

import csv
import json
from collections import defaultdict
from html import escape

from common import HALOGEN, OUT, QWEN4, ROOT, scored_trials, task_scores, write_chart

LABELS = {
    "NodeBB": "NodeBB", "ansible": "Ansible", "element-web": "Element Web", "flipt": "Flipt",
    "vuls": "Vuls", "teleport": "Teleport", "openlibrary": "OpenLibrary", "navidrome": "Navidrome",
    "webclients": "Proton Mail WebClients", "qutebrowser": "qutebrowser", "tutanota": "Tuta Mail",
}


def manifest():
    repositories = defaultdict(list)
    for task in json.loads((ROOT / "tasks/hard51.json").read_bytes()):
        repo, revision = task.split("__", 1)[1].split("-v", 1)[0].rsplit("-", 1)
        repositories[LABELS[repo]].append((task, revision[:7]))
    return repositories


def panel(effort, scores, repositories):
    rows = []
    for repo, tasks in repositories.items():
        outcomes = []
        for task, revision in tasks:
            trials = scores.get(task, [])
            outcomes.append(dict(id=revision, passed=sum(trials), scored=len(trials)))
        passes = sum(task["passed"] for task in outcomes)
        scored = sum(task["scored"] for task in outcomes)
        data = escape(json.dumps(outcomes))
        rows.append(f'<tr data-tasks="{data}"><th scope="row">{escape(repo)}</th>'
                    f'<td>{passes}/{scored}</td></tr>')
    return (f'<table data-effort="{effort}" aria-label="Passing verdicts by repository at {effort}">\n'
            '<thead><tr><th>Repository</th><th>Passed</th></tr></thead>\n'
            '<tbody>\n' + '\n'.join(rows) + '\n</tbody></table>')


def write_panels(repositories, halogen, qwen4):
    for slug, model, groups in [("halogen", "Halogen Flash Next", halogen), ("qwen4", "Qwen4-35B-A3B", qwen4)]:
        efforts = sorted(groups)
        controls = ""
        if len(efforts) > 1:
            controls = '<div class="effort-toggle" role="group" aria-label="Reasoning effort">' + " ".join(
                f'<button type="button" data-effort="{effort}" '
                f'aria-pressed="{str(effort == efforts[0]).lower()}">{effort}</button>'
                for effort in efforts
            ) + '</div>'
        tables = "\n".join(panel(effort, groups[effort], repositories) for effort in efforts)
        write_chart(f"{slug}-repositories.html", "repositories.html", model=model, tables=tables,
                    controls=controls, initial_effort=efforts[0])


def export_csv(repositories, halogen, qwen4):
    # The blog's original qwen4 column is the first xhigh run, predating the pooled columns.
    first_xhigh = {task: int(passed) for _, run, task, passed in scored_trials(QWEN4)
                   if run == "2026-12-06-xhigh"}
    with (OUT / "hard51.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["repository", "task", "qwen4", "halogen", "qwen4_high", "qwen4_xhigh"])
        groups = (halogen["xhigh"], qwen4["high"], qwen4["xhigh"])
        for repo, tasks in repositories.items():
            for task, revision in tasks:
                counts = [sum(group[task]) if task in group else "" for group in groups]
                writer.writerow([repo, revision, first_xhigh.get(task, ""), *counts])


if __name__ == "__main__":
    repositories = manifest()
    halogen, qwen4 = task_scores(HALOGEN), task_scores(QWEN4)
    write_panels(repositories, halogen, qwen4)
    export_csv(repositories, halogen, qwen4)
