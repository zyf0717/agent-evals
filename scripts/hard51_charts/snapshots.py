"""Stage the original cumulative report and its local assets for each release."""

from pathlib import Path
from subprocess import check_output

FIRST_REPORT = "7aca8bb12d7b185470f908cd4189f9976849ec79"
CHARTS = Path("benchmarks/swe-bench-pro-v2-hard51/charts")
FILES = (CHARTS / "cumulative.html", CHARTS / "cumulative.csv", CHARTS / "cumulative-runs.csv",
         Path("scripts/hard51_charts/frame.js"))
MINI_CHARTS = Path("benchmarks/deepswe-mini/charts")


def stage_snapshots(destination, first=FIRST_REPORT):
    tags = check_output(["git", "tag", "--list", "hard51-*", "deepswe-mini-*", "--contains", first,
                         "--merged", "HEAD"], text=True)
    for tag in tags.splitlines():
        folder = destination / tag
        folder.mkdir(parents=True, exist_ok=True)
        for path in FILES:
            content = check_output(["git", "cat-file", "blob", f"refs/tags/{tag}:{path.as_posix()}"])
            (folder / path.name).write_bytes(content)
        if check_output(["git", "ls-tree", f"refs/tags/{tag}", str(MINI_CHARTS)]):
            mini = folder / "deepswe-mini"
            mini.mkdir(exist_ok=True)
            for name in ("cumulative.csv", "cumulative-runs.csv"):
                blob = f"refs/tags/{tag}:{MINI_CHARTS}/{name}"
                (mini / name).write_bytes(check_output(["git", "cat-file", "blob", blob]))


if __name__ == "__main__":
    stage_snapshots(Path("build/hard51-chart-site/snapshots"))
