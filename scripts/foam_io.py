"""Read the ASCII outputs used by this Foundation v13 workflow."""

import math
import re
from pathlib import Path


NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
RESIDUAL = re.compile(
    r"Solving for ([^,\s]+),\s*Initial residual\s*=\s*(\S+?),"
    r"\s*Final residual\s*=\s*(\S+?),\s*No Iterations\s+(\d+)"
)


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite solver output: {value}")
    return number


def latest_time(case_dir: Path):
    numeric_dirs = [
        path for path in case_dir.iterdir()
        if path.is_dir() and re.fullmatch(NUMBER, path.name) and float(path.name) > 0
    ]
    if not numeric_dirs:
        raise ValueError(f"No positive output time in {case_dir}")
    return max(numeric_dirs, key=lambda path: float(path.name))


def clean_ascii(path: Path):
    content = path.read_text(encoding="ascii")
    if not re.search(r"\bformat\s+ascii\s*;", content):
        raise ValueError(f"Expected an ASCII OpenFOAM field: {path}")
    return re.sub(r"/\*.*?\*/|//[^\r\n]*", "", content, flags=re.DOTALL)


def scalar_values(content, key, size=None):
    uniform = re.search(rf"\b{key}\s+uniform\s+({NUMBER})\s*;", content)
    if uniform:
        return [finite(uniform[1])] * (size if size is not None else 1)
    nonuniform = re.search(
        rf"\b{key}\s+nonuniform\s+List<scalar>\s+(\d+)\s*\(([^()]*)\)\s*;",
        content,
        flags=re.DOTALL,
    )
    if not nonuniform:
        raise ValueError(f"Missing scalar field entry {key}")
    values = [finite(value) for value in nonuniform[2].split()]
    if len(values) != int(nonuniform[1]) or (size is not None and len(values) != size):
        raise ValueError(f"Unexpected scalar count for {key}: {len(values)}")
    return values


def patch_values(content, patch, count):
    match = re.search(rf'(?m)^\s*"?{re.escape(patch)}"?\s*\{{', content)
    if not match:
        raise ValueError(f"Missing patch {patch} in field output")
    depth = 1
    for brace in re.finditer(r"[{}]", content[match.end():]):
        depth += 1 if brace[0] == "{" else -1
        if depth == 0:
            return scalar_values(content[match.end():match.end() + brace.start()], "value", count)
    raise ValueError(f"Unclosed patch dictionary for {patch}")


def wall_flux(case_dir, region, expected_time):
    parent = case_dir / "postProcessing"
    if region:
        parent /= region
    name = f"wallFlux_{region}" if region else "wallFlux"
    candidates = sorted((parent / name).glob("*/wallHeatFlux.dat"))
    if len(candidates) != 1:
        raise ValueError(f"Expected one wallFlux output in {parent}, found {len(candidates)}")
    result = {}
    for line in candidates[0].read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        row = line.split()
        if len(row) != 6:
            raise ValueError(f"Unexpected wallHeatFlux row: {line}")
        time, patch, minimum, maximum, total, mean = row
        if math.isclose(finite(time), expected_time, rel_tol=1e-8, abs_tol=1e-10):
            if patch in result:
                raise ValueError(f"Duplicate wallHeatFlux row for {patch} at t={expected_time}")
            result[patch] = {
                "outward_W": -finite(total),
                "mean_outward_W_m2": -finite(mean),
                "min_outward_W_m2": -finite(maximum),
                "max_outward_W_m2": -finite(minimum),
            }
    if not result:
        raise ValueError(f"No wallHeatFlux rows for t={expected_time} in {candidates[0]}")
    return result


def mesh_metrics(path):
    log = path.read_text(encoding="utf-8", errors="replace")
    metrics = {"mesh_ok": bool(re.search(r"(?m)^\s*Mesh OK\.\s*$", log))
               and not bool(re.search(r"Failed\s+\d+\s+mesh checks", log))}
    patterns = {
        "cells": r"(?m)^\s*cells:\s*(\d+)",
        "minimum_cell_volume_m3": rf"Min(?:imum)? volume\s*=\s*({NUMBER})",
        "maximum_nonorthogonality_deg": rf"Mesh non-orthogonality Max:\s*({NUMBER})",
        "maximum_skewness": rf"Max skewness\s*=\s*({NUMBER})",
        "maximum_aspect_ratio": rf"Max aspect ratio\s*=\s*({NUMBER})",
        "total_volume_m3": rf"Total volume\s*=\s*({NUMBER})",
    }
    for name, pattern in patterns.items():
        match = re.search(pattern, log, re.IGNORECASE)
        value = finite(match[1]) if match else None
        metrics[name] = int(value) if name == "cells" and value is not None else value
    return metrics


def residual_rows(path, regions=()):
    rows = []
    time = None
    region = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        time_match = re.match(rf"\s*Time\s*=\s*({NUMBER})", line)
        if time_match:
            time = finite(time_match[1])
            region = None
        region_match = re.match(r"\s*Solving for (?:fluid |solid )?region\s+(\w+)", line)
        if region_match:
            region = region_match[1]
        match = RESIDUAL.search(line)
        if match and time is not None:
            prefix = line.split(maxsplit=1)[0]
            rows.append({
                "time": time,
                "region": prefix if prefix in regions else region or "",
                "field": match[1],
                "initial": finite(match[2]),
                "final": finite(match[3]),
                "iterations": int(match[4]),
            })
    return rows
