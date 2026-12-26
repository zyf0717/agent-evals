"""Stage the original cumulative report and its local assets for each release."""

from pathlib import Path
from subprocess import check_output

FIRST_REPORT = "7aca8bb12d7b185470f908cd4189f9976849ec79"
CHARTS = Path("benchmarks/swe-bench-pro-v2-hard51/charts")
FILES = (CHARTS / "cumulative.html", CHARTS / "cumulative.csv", CHARTS / "cumulative-runs.csv",
         Path("scripts/hard51_charts/frame.js"))


def stage_snapshots(destination, first=FIRST_REPORT):
    tags = check_output(["git", "tag", "--list", "hard51-*", "--contains", first,
                         "--merged", "HEAD"], text=True)
    for tag in tags.splitlines():
        folder = destination / tag
        folder.mkdir(parents=True, exist_ok=True)
        for path in FILES:
            content = check_output(["git", "cat-file", "blob", f"refs/tags/{tag}:{path.as_posix()}"])
            (folder / path.name).write_bytes(content)


if __name__ == "__main__":
    stage_snapshots(Path("build/hard51-chart-site/snapshots"))
