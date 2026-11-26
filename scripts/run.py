"""Stage, execute and audit the pinned OpenFOAM curriculum."""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from foam_io import latest_time, mesh_metrics, residual_rows
from thermal_audit import analytical, audit_thermal, reference_profile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cases.thermal.generate import benchmark_metadata, generate


LOCK_PATH = ROOT / "environment" / "openfoam-lock.json"
OFFICIAL = {
    "pitzDailySteady": ("incompressibleFluid/pitzDailySteady", "foamRun", (None,)),
    "planarPoiseuille": ("incompressibleFluid/planarPoiseuille", "foamRun", (None,)),
    "coolingCylinder2D": ("multiRegion/CHT/coolingCylinder2D", "foamMultiRun", ("fluid", "solid")),
    "hotRadiationRoomFvDOM": ("fluid/hotRadiationRoomFvDOM", "foamRun", (None,)),
}
THERMAL = ("conduction", "interface", "radiation")
CURRICULUM = ("pitzDailySteady", "planarPoiseuille", "conduction", "interface", "coolingCylinder2D",
              "radiation", "hotRadiationRoomFvDOM")
RESIDUAL_COLUMNS = ("time", "region", "field", "initial", "final", "iterations")
PROFILE_COLUMNS = ("region", "x_m", "temperature_K", "reference_K", "error_K")
REFERENCE_COLUMNS = ("case", "emissivity", "region", "x_m", "reference_K")
RADIATION_COLUMNS = ("emissivity", "reference_surface_K", "reference_heat_flux_W_m2", "reference_power_W")
SUMMARY_COLUMNS = ("case", "directory", "nx", "emissivity", "status", "max_abs_error_K",
                   "reference_power_W", "surface_K", "wall_power_W", "interface_K", "interface_jump_K")


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, columns)
        writer.writeheader()
        writer.writerows(rows)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hash_tree(path):
    return {
        entry.relative_to(path).as_posix(): file_hash(entry)
        for entry in sorted(path.rglob("*")) if entry.is_file()
    }


def create_output(path):
    path = path.expanduser().resolve()
    path.mkdir(parents=True, exist_ok=False)
    return path


def environment():
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    if platform.system() != "Linux" or os.environ.get("WM_PROJECT_VERSION") != lock["foam_version"]:
        raise RuntimeError("Activate the pinned Ubuntu OpenFOAM environment (source /opt/openfoam13/etc/bashrc).")
    linux = platform.freedesktop_os_release()
    if (linux.get("ID"), linux.get("VERSION_ID"), linux.get("VERSION_CODENAME")) != (
        "ubuntu", lock["ubuntu_version"], lock["ubuntu_codename"]
    ):
        raise RuntimeError("The execution lock requires Ubuntu 24.04 LTS (noble).")
    fields = "${Status}\t${Version}\t${Architecture}\n"
    installed = subprocess.run(
        ["dpkg-query", "-W", f"-f={fields}", lock["debian_package"]],
        capture_output=True, text=True, check=True,
    ).stdout.strip().split("\t")
    if installed != ["install ok installed", lock["package_version"], lock["architecture"]]:
        raise RuntimeError(f"OpenFOAM package version/architecture differs from {LOCK_PATH}.")
    project_dir = Path(os.environ["WM_PROJECT_DIR"]).resolve(strict=True)
    if project_dir != Path("/opt/openfoam13").resolve(strict=True):
        raise RuntimeError(f"Unexpected OpenFOAM project path: {project_dir}")
    tutorials = Path(os.environ["FOAM_TUTORIALS"]).resolve(strict=True)
    if not tutorials.is_relative_to(project_dir):
        raise RuntimeError("FOAM_TUTORIALS must resolve under the pinned installation.")
    executables = {}
    for tool in ("blockMesh", "checkMesh", "splitMeshRegions", "foamRun", "foamMultiRun"):
        executable = Path(shutil.which(tool) or ".").resolve()
        if not executable.is_file() or not executable.is_relative_to(project_dir):
            raise RuntimeError(f"{tool} does not resolve under the pinned installation.")
        executables[tool] = {"path": str(executable), "sha256": file_hash(executable)}
    return {
        "lock": lock,
        "system": {
            "ubuntu": linux["VERSION_ID"], "kernel": platform.release(),
            "architecture": platform.machine(), "python": platform.python_version(),
            "wsl": "microsoft" in platform.release().lower(),
        },
        "tutorials": str(tutorials),
        "executables": executables,
    }


def command(case_dir, env, trace, name, tool, *args):
    executable = env["executables"][tool]["path"]
    argv = [executable, *args]
    log = case_dir / f"log.{name}"
    record = {"argv": argv, "log": log.name}
    trace.append(record)
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(argv, cwd=case_dir, stdout=stream, stderr=subprocess.STDOUT, check=False)
    record["returncode"] = result.returncode
    if result.returncode:
        raise RuntimeError(f"{tool} exited with code {result.returncode}; inspect {log}.")
    return log


def stage_case(name, case_dir, env, nx, emissivity):
    if name in OFFICIAL:
        relative, solver, regions = OFFICIAL[name]
        original = Path(env["tutorials"]) / relative
        shutil.copytree(original, case_dir)
        return solver, regions, {
            "tutorial": relative, "upstream_files_sha256": hash_tree(case_dir),
        }
    generate(name, case_dir, nx, emissivity)
    model = json.loads((case_dir / "benchmark.json").read_text(encoding="utf-8"))
    regions = tuple(region["name"] for region in model["regions"])
    solver = "foamMultiRun" if len(regions) > 1 else "foamRun"
    return solver, regions, {"benchmark": model}


def prepare_mesh(name, case_dir, env, record, regions):
    trace = record["commands"]
    if name == "interface":
        for region in regions:
            command(case_dir, env, trace, f"blockMesh.{region}", "blockMesh", "-region", region)
    else:
        command(case_dir, env, trace, "blockMesh", "blockMesh")
    if name == "coolingCylinder2D":
        command(case_dir, env, trace, "splitMeshRegions", "splitMeshRegions", "-cellZones")
    for region in regions:
        options = ("-region", region) if region else ()
        label = f"checkMesh.{region}" if region else "checkMesh"
        log = command(case_dir, env, trace, label, "checkMesh", *options, "-allGeometry", "-allTopology")
        result = mesh_metrics(log)
        record["mesh"][region or "defaultRegion"] = result
    for region, result in record["mesh"].items():
        minimum_volume = result["minimum_cell_volume_m3"]
        record["checks"][f"{region}.mesh_quality"] = (
            result["mesh_ok"] and minimum_volume is not None and minimum_volume > 0
        )
    if not all(record["checks"].values()):
        raise ValueError("At least one mesh did not pass checkMesh with a positive minimum volume.")


def stage_restart(case_dir, restart, expected_case):
    restart_record_path = restart / "verification.json"
    restart_record = json.loads(restart_record_path.read_text(encoding="utf-8"))
    if restart_record["case"] != expected_case or not restart_record["checks"]["solver_end_marker"]:
        raise ValueError(f"Restart input must be a completed {expected_case} solve.")
    if hash_tree(restart / "constant" / "polyMesh") != hash_tree(case_dir / "constant" / "polyMesh"):
        raise ValueError("Restart mesh differs from the staged mesh.")
    checkpoint = latest_time(restart)
    shutil.copytree(checkpoint, case_dir / checkpoint.name)
    control = case_dir / "system" / "controlDict"
    parameters, count = re.subn(r"(?m)^([ \t]*startFrom\s+)(?:startTime|latestTime)\s*;", r"\g<1>latestTime;",
                                control.read_text(encoding="ascii"))
    if count > 1:
        raise ValueError("Found several startFrom entries.")
    if count == 0:
        if re.search(r"(?m)^[ \t]*startFrom\b", parameters):
            raise ValueError("Unexpected existing startFrom entry.")
        parameters, count = re.subn(r"(?m)^([ \t]*stopAt\b)", r"startFrom latestTime;\n\n\1", parameters)
        if count != 1:
            raise ValueError("Expected one stopAt entry in the pinned control dictionary.")
    control.write_text(parameters, encoding="ascii")
    return {
        "restart_time": checkpoint.name,
        "restart_files_sha256": hash_tree(checkpoint),
        "source_verification_sha256": file_hash(restart_record_path),
    }


def tighten_pitz_pressure(case_dir, restart):
    solution = case_dir / "system" / "fvSolution"
    source = solution.read_text(encoding="ascii")
    pressure = re.search(r"(?ms)^    p\s*\{(.*?)^    \}", source)
    if not pressure:
        raise ValueError("Expected the pinned pitzDailySteady pressure solver block.")
    inner, absolute = re.subn(r"(\btolerance\s+)1e-06\s*;", r"\g<1>1e-10;", pressure[1])
    inner, relative = re.subn(r"(\brelTol\s+)0\.1\s*;", r"\g<1>0;", inner)
    if (absolute, relative) != (1, 1):
        raise ValueError("Unexpected stock pressure tolerance values.")
    solution.write_text(source[:pressure.start(1)] + inner + source[pressure.end(1):], encoding="ascii")
    refinement = {"p_tolerance": 1e-10, "p_relative_tolerance": 0, "restart_time": None}
    if restart is not None:
        refinement.update(stage_restart(case_dir, restart, "pitzDailySteady"))
    return refinement


def continue_coarse_room(case_dir, restart):
    record = stage_restart(case_dir, restart, "hotRadiationRoomFvDOM")
    solution = case_dir / "system" / "fvSolution"
    text, count = re.subn(r"(?m)^([ \t]*h[ \t]+)1e-3\s*;", r"\g<1>1e-4;",
                          solution.read_text(encoding="ascii"))
    if count != 1:
        raise ValueError("Expected the pinned room outer h residual criterion.")
    solution.write_text(text, encoding="ascii")
    control = case_dir / "system" / "controlDict"
    parameters, count = re.subn(r"(?m)^(\s*endTime\s+)1000\s*;", r"\g<1>1600;",
                                control.read_text(encoding="ascii"))
    if count != 1:
        raise ValueError("Expected the pinned room endTime.")
    control.write_text(parameters, encoding="ascii")
    record.update({"h_outer_residual_target": 1e-4, "iteration_limit": 1600})
    return record


def apply_official_horizon(case_dir, seconds, official_seconds):
    if seconds == official_seconds:
        return
    control = case_dir / "system" / "controlDict"
    text, count = re.subn(rf"(?m)^(\s*endTime\s+){official_seconds}\s*;", rf"\g<1>{seconds};",
                          control.read_text(encoding="ascii"))
    if count != 1:
        raise ValueError(f"Expected the pinned endTime {official_seconds} in {control}.")
    control.write_text(text, encoding="ascii")


def audit_solver(name, case_dir, log, record, regions):
    with log.open("r", encoding="utf-8", errors="replace") as stream:
        ended = any(line.strip() == "End" for line in stream)
    record["checks"]["solver_end_marker"] = ended
    rows = residual_rows(log, regions)
    write_csv(case_dir / "residuals.csv", rows, RESIDUAL_COLUMNS)
    record["checks"]["residual_history"] = bool(rows)
    record["metrics"]["last_written_time"] = float(latest_time(case_dir).name)
    if not rows:
        return
    last_time = rows[-1]["time"]
    last_rows = [row for row in rows if row["time"] == last_time]
    fields = {}
    for row in last_rows:
        fields[(row["region"], row["field"])] = row
    record["metrics"]["last_solve"] = list(fields.values())
    if name in THERMAL:
        energy = [row for row in fields.values() if row["field"] in {"T", "h", "e"}]
        energy_regions = {row["region"] for row in energy}
        record["checks"]["energy_solver_final_residual"] = energy_regions == {region or "" for region in regions} and all(
            row["final"] <= 1e-8 for row in energy
        )
    if name == "pitzDailySteady":
        official_initial = {"p": 1e-2, "Ux": 1e-3, "Uy": 1e-3, "Uz": 1e-3,
                            "k": 1e-3, "epsilon": 1e-3, "omega": 1e-3, "f": 1e-3, "v2": 1e-3}
        active = [row for row in fields.values() if row["field"] in official_initial]
        record["checks"]["steady_algebraic_residuals"] = (
            {"p", "Ux", "Uy"}.issubset(row["field"] for row in active)
            and all(row["initial"] <= official_initial[row["field"]] for row in active)
        )


def execute_case(name, case_dir, env, nx, emissivity, tight_pressure=False, restart=None,
                 poiseuille_seconds=25, cht_seconds=20, coarse_room=False, room_restart=None):
    record = {
        "case": name, "directory": case_dir.name, "nx": nx if name in THERMAL else None,
        "emissivity": emissivity if name == "radiation" else None, "status": "incomplete",
        "commands": [], "mesh": {}, "checks": {}, "metrics": {},
    }
    try:
        solver, regions, provenance = stage_case(name, case_dir, env, nx, emissivity)
        record["provenance"] = provenance
        if name == "hotRadiationRoomFvDOM" and coarse_room:
            from official_audit import configure_coarse_room
            provenance["radiation_resolution"] = configure_coarse_room(case_dir)
        prepare_mesh(name, case_dir, env, record, regions)
        if tight_pressure:
            provenance["pressure_refinement"] = tighten_pitz_pressure(case_dir, restart)
        if room_restart:
            provenance["room_continuation"] = continue_coarse_room(case_dir, room_restart)
        if name == "planarPoiseuille":
            from poiseuille import audit, stage
            stage(case_dir)
            apply_official_horizon(case_dir, poiseuille_seconds, 25)
            provenance["planned_end_time_s"] = poiseuille_seconds
        elif name in OFFICIAL:
            from official_audit import audit_official, stage_diagnostics
            stage_diagnostics(case_dir, name)
            if name == "coolingCylinder2D":
                apply_official_horizon(case_dir, cht_seconds, 20)
                provenance["planned_end_time_s"] = cht_seconds
        record["input_files_sha256"] = {
            folder: hash_tree(case_dir / folder) for folder in ("0", "constant", "system")
        }
        log = command(case_dir, env, record["commands"], solver, solver)
        audit_solver(name, case_dir, log, record, regions)
        if name in THERMAL:
            physical = audit_thermal(case_dir, provenance["benchmark"])
            write_csv(case_dir / "profile.csv", physical.pop("profiles"), PROFILE_COLUMNS)
        elif name == "planarPoiseuille":
            physical = audit(case_dir, end_time=poiseuille_seconds)
        else:
            physical = audit_official(case_dir, name)
            if name == "coolingCylinder2D":
                physical["checks"]["planned_cht_output_time"] = math.isclose(
                    physical["metrics"].get("sample_time_s", 0), cht_seconds, abs_tol=1e-9,
                )
        record["checks"].update(physical["checks"])
        record["metrics"].update(physical["metrics"])
        if "notes" in physical:
            record["notes"] = physical["notes"]
        record["status"] = "pass" if all(record["checks"].values()) else "failed_checks"
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        record["error"] = str(error)
    case_dir.mkdir(exist_ok=True)
    write_json(case_dir / "verification.json", record)
    failures = [key for key, passed in record["checks"].items() if not passed]
    detail = record.get("error") or ", ".join(failures)
    print(f"{case_dir.name}: {record['status']}" + (f" ({detail})" if detail else ""), flush=True)
    return record


def radiation_reference_rows(emissivities):
    for epsilon in emissivities:
        model = benchmark_metadata("radiation", 24, epsilon)
        solution = analytical(model)
        yield {
            "emissivity": epsilon, "reference_surface_K": solution["end_K"],
            "reference_heat_flux_W_m2": solution["q_W_m2"],
            "reference_power_W": model["area_m2"] * solution["q_W_m2"],
        }


def generate_references(output):
    output = create_output(output)
    profiles = []
    for name in THERMAL:
        model = benchmark_metadata(name, 24, 0.8)
        for row in reference_profile(model):
            profiles.append({"case": name, "emissivity": model["emissivity"], **row})
    write_csv(output / "analytical_profiles.csv", profiles, REFERENCE_COLUMNS)
    write_csv(output / "analytical_radiation.csv", radiation_reference_rows(i / 100 for i in range(101)), RADIATION_COLUMNS)
    print(f"Analytical references written to {output}")


def study_summary(records):
    for record in records:
        metrics = record["metrics"]
        errors = [entry["maximum_temperature_error_K"] for entry in metrics.get("regions", {}).values()
                  if "maximum_temperature_error_K" in entry]
        yield {
            "case": record["case"], "directory": record["directory"],
            "nx": record["nx"], "emissivity": record["emissivity"], "status": record["status"],
            "max_abs_error_K": max(errors, default=None),
            "reference_power_W": metrics.get("reference_power_W"),
            "surface_K": metrics.get("regions", {}).get("slab", {}).get("right_face_K"),
            "wall_power_W": metrics.get("cold_side_outward_W"),
            "interface_K": metrics.get("mean_interface_temperature_K"),
            "interface_jump_K": metrics.get("interface_temperature_jump_K"),
        }


def verify_study(rows):
    if not rows or any(row["status"] != "pass" for row in rows):
        return {"all_cases_pass": False}, []
    checks = {"all_cases_pass": True}
    mesh_pairs = []
    groups = sorted({(row["case"], row["emissivity"]) for row in rows})
    for name, emissivity in groups:
        group = sorted((row for row in rows if (row["case"], row["emissivity"]) == (name, emissivity)),
                       key=lambda row: row["nx"])
        coarse, fine = group[-2:]
        power_change = abs(fine["wall_power_W"] - coarse["wall_power_W"])
        thermal_quantity = "interface_K" if name == "interface" else "surface_K"
        temperature_change = abs(fine[thermal_quantity] - coarse[thermal_quantity])
        key = name if emissivity is None else f"{name}.epsilon_{emissivity:g}"
        checks[f"{key}.fine_mesh_agreement"] = (
            temperature_change <= 0.1
            and power_change <= max(5e-6, 0.002 * abs(fine["reference_power_W"]))
        )
        mesh_pairs.append({
            "case": name, "emissivity": emissivity, "coarse_nx": coarse["nx"], "fine_nx": fine["nx"],
            "temperature_quantity": thermal_quantity, "absolute_temperature_change_K": temperature_change,
            "absolute_wall_power_change_W": power_change, "fine_max_error_K": fine["max_abs_error_K"],
        })
    for nx in sorted({row["nx"] for row in rows}):
        radiation = sorted((row for row in rows if row["case"] == "radiation" and row["nx"] == nx),
                           key=lambda row: row["emissivity"])
        checks[f"radiation.nx_{nx}.emissivity_response"] = all(
            a["surface_K"] >= b["surface_K"] - 0.1 and a["wall_power_W"] <= b["wall_power_W"] + 5e-6
            for a, b in zip(radiation, radiation[1:])
        )
    return checks, mesh_pairs


def default_output():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return ROOT / "runs" / stamp


def nx_value(arg):
    value = int(arg)
    if value < 4:
        raise argparse.ArgumentTypeError("nx must be at least 4")
    return value


def emissivity_value(arg):
    value = float(arg)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("emissivity must be in [0, 1]")
    return value


def poiseuille_end_time(arg):
    value = int(arg)
    if not 1 <= value <= 25:
        raise argparse.ArgumentTypeError("use a whole number of seconds from 1 to 25")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight", help="print the verified Linux and OpenFOAM package identity")
    references = sub.add_parser("references", help="generate the independent analytical inputs for plots")
    references.add_argument("--output", required=True, type=Path)
    run = sub.add_parser("run", help="execute and audit one case or the full curriculum")
    run.add_argument("case", choices=("all",) + CURRICULUM)
    run.add_argument("--nx", type=nx_value, default=24)
    run.add_argument("--emissivity", type=emissivity_value, default=0.8)
    run.add_argument("--tight-pressure", action="store_true", help="pitzDailySteady follow-up with tighter p solve")
    run.add_argument("--restart-from", type=Path, help="completed pitzDailySteady case for the pressure follow-up")
    run.add_argument("--poiseuille-end-time", type=poiseuille_end_time, default=25,
                     help="Poiseuille audit horizon in whole seconds, default is the official 25 s")
    run.add_argument("--cht-end-time", type=int, choices=range(1, 21), default=20,
                     metavar="SECONDS", help="Cylinder horizon from 1 to 20 s, default is the official 20 s")
    run.add_argument("--coarse-room", action="store_true",
                     help="Use the documented lower mesh and angular resolution for the fvDOM room")
    run.add_argument("--room-restart-from", type=Path, help="completed coarse room case for a tighter h outer stop")
    run.add_argument("--output", type=Path)
    sweep = sub.add_parser("sweep", help="execute thermal mesh and emissivity studies")
    sweep.add_argument("--nx", type=nx_value, nargs="+", default=[12, 24, 48])
    sweep.add_argument("--emissivity", type=emissivity_value, nargs="+", default=[0, 0.2, 0.5, 0.8, 1])
    sweep.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "references":
        generate_references(args.output)
        return 0
    if args.action == "sweep" and (len(set(args.nx)) < 3 or len(set(args.emissivity)) < 2):
        parser.error("A sweep requires at least three distinct mesh resolutions and two emissivities.")
    if args.action == "run":
        if args.tight_pressure and args.case != "pitzDailySteady":
            parser.error("--tight-pressure applies only to pitzDailySteady.")
        if args.restart_from and not args.tight_pressure:
            parser.error("--restart-from requires --tight-pressure.")
        if args.poiseuille_end_time != 25 and args.case not in {"all", "planarPoiseuille"}:
            parser.error("--poiseuille-end-time applies to planarPoiseuille.")
        if args.cht_end_time != 20 and args.case not in {"all", "coolingCylinder2D"}:
            parser.error("--cht-end-time applies to coolingCylinder2D.")
        if args.coarse_room and args.case not in {"all", "hotRadiationRoomFvDOM"}:
            parser.error("--coarse-room applies to hotRadiationRoomFvDOM.")
        if args.room_restart_from and (args.case != "hotRadiationRoomFvDOM" or not args.coarse_room):
            parser.error("--room-restart-from requires a single hotRadiationRoomFvDOM case and --coarse-room.")
    env = environment()
    if args.action == "preflight":
        print(json.dumps(env, indent=2))
        return 0
    output = create_output(args.output or default_output())
    print(f"Run directory: {output}", flush=True)
    write_json(output / "environment.json", env)
    records = []
    if args.action == "run":
        names = CURRICULUM if args.case == "all" else (args.case,)
        for name in names:
            records.append(execute_case(name, output / name, env, args.nx, args.emissivity,
                                        tight_pressure=args.tight_pressure, restart=args.restart_from,
                                        poiseuille_seconds=args.poiseuille_end_time, cht_seconds=args.cht_end_time,
                                        coarse_room=args.coarse_room, room_restart=args.room_restart_from))
    else:
        for nx in sorted(set(args.nx)):
            for name in ("conduction", "interface"):
                records.append(execute_case(name, output / f"{name}_n{nx}", env, nx, 0.8))
            for index, epsilon in enumerate(sorted(set(args.emissivity))):
                records.append(execute_case("radiation", output / f"radiation_n{nx}_e{index:02d}", env, nx, epsilon))
    rows = list(study_summary(records))
    write_csv(output / "summary.csv", rows, SUMMARY_COLUMNS)
    if args.action == "sweep":
        checks, mesh_pairs = verify_study(rows)
        write_json(output / "study_verification.json", {"checks": checks, "fine_mesh_comparisons": mesh_pairs})
        return 0 if all(checks.values()) else 1
    return 0 if all(row["status"] == "pass" for row in rows) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from error
