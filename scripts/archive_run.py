"""Archive case inputs, logs and measured diagnostics from a run directory."""

import argparse
import csv
import json
import tarfile
from pathlib import Path


CASE_DIRS = {"0", "constant", "system", "postProcessing", "validation"}
THERMAL = {"conduction", "interface", "radiation"}


def include_time(name):
    try:
        return float(name) > 0
    except ValueError:
        return False


def archive_run(source, target):
    with (source / "summary.csv").open(encoding="utf-8", newline="") as stream:
        cases = list(csv.DictReader(stream))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as output:
        with tarfile.open(fileobj=output, mode="w:gz", compresslevel=4) as archive:
            for path in sorted(source.iterdir()):
                if path.is_file():
                    archive.add(path, arcname=path.name)
            for case in cases:
                directory = case["directory"]
                if Path(directory).name != directory or directory in {".", ".."}:
                    raise ValueError(f"Invalid case directory in summary: {directory}")
                case_dir = source / directory
                verification = json.loads((case_dir / "verification.json").read_text(encoding="utf-8"))
                provenance = verification.get("provenance", {})
                restart = (provenance.get("pressure_refinement", {}).get("restart_time")
                           or provenance.get("room_continuation", {}).get("restart_time"))
                final_time = verification.get("metrics", {}).get("last_written_time")
                for path in sorted(case_dir.iterdir()):
                    keep = path.is_file() or path.name in CASE_DIRS
                    if include_time(path.name):
                        keep |= case["case"] in THERMAL or float(path.name) == final_time
                    keep |= path.name == restart
                    if keep:
                        archive.add(path, arcname=(Path(directory) / path.name).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New .tar.gz archive")
    args = parser.parse_args()
    archive_run(args.source, args.output)


if __name__ == "__main__":
    main()
