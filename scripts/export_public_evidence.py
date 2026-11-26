"""Export selected numerical evidence from the original private run archives."""

import argparse
import csv
import hashlib
import io
import json
import math
import tarfile
from contextlib import ExitStack
from pathlib import Path


ARCHIVE_NAMES = (
    "thermal-sweep", "flow-tutorials", "pitz-pressure", "cooling-cylinder",
    "fvdom-stock-startup", "fvdom-coarse", "fvdom-continuation",
)
WALLS = ("box", "floor", "ceiling", "fixedWalls")


class Archive:
    def __init__(self, source, archive):
        self.source = source
        self.archive = archive
        self.members = set()

    def text(self, member):
        with self.archive.extractfile(self.archive.getmember(member)) as stream:
            payload = stream.read().decode("utf-8")
        self.members.add(member)
        return payload

    def json(self, member):
        return json.loads(self.text(member))

    def csv(self, member):
        return list(csv.DictReader(io.StringIO(self.text(member))))

    def native_table(self, case_id, stream):
        prefix = f"{case_id}/postProcessing/"
        matches = [
            member.name for member in self.archive.getmembers()
            if member.isfile() and member.name.startswith(prefix)
            and stream in member.name.split("/") and member.name.endswith(".dat")
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one native table for {case_id}/{stream} in {self.source.name}.")
        return [
            line.split() for line in self.text(matches[0]).splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]

    def provenance(self):
        with self.source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return {"archive": self.source.name, "sha256": digest, "members": sorted(self.members)}


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite source value encountered: {value}")
    return number


def numeric_rows(rows, fields):
    return [{key: finite(row[key]) for key in fields} for row in rows]


def write_csv(output, name, rows):
    with (output / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def check_rows(stage, report):
    return [
        {"case_id": stage, "check": name, "passed": str(result).lower()}
        for name, result in report["checks"].items()
    ]


def final_residual(record, field):
    values = [entry["final"] for entry in record["metrics"]["last_solve"] if entry["field"] == field]
    if len(values) != 1:
        raise ValueError(f"Expected one final residual for {record['case']}/{field}.")
    return values[0]


def export_thermal(source, output):
    sweep, profiles, checks = [], [], []
    for row in source.csv("summary.csv"):
        case_id = row["directory"]
        verification = source.json(f"{case_id}/verification.json")
        benchmark = source.json(f"{case_id}/benchmark.json")
        metrics = verification["metrics"]
        case_type = verification["case"]
        regions = benchmark["regions"]
        reference_temperature = metrics["reference"]["end_K"]
        if case_type == "interface":
            left = regions[0]
            first_resistance = (left["right_m"] - left["left_m"]) / left["conductivity_W_m_K"]
            reference_temperature = metrics["reference"]["hot_K"] - metrics["reference"]["q_W_m2"] * first_resistance
        temperature_quantity = {
            "conduction": "cold_face", "interface": "material_interface", "radiation": "radiating_surface",
        }[case_type]
        sweep.append({
            "case_id": case_id,
            "model": case_type,
            "axial_cells": verification["nx"],
            "transverse_cells_per_direction": regions[0]["ny"],
            "emissivity": verification["emissivity"],
            "cells": sum(mesh["cells"] for mesh in verification["mesh"].values()),
            "reference_power_W": metrics["reference_power_W"],
            "measured_power_W": metrics["cold_side_outward_W"],
            "temperature_quantity": temperature_quantity,
            "reference_temperature_K": reference_temperature,
            "measured_temperature_K": finite(row["interface_K"] if case_type == "interface" else row["surface_K"]),
            "max_abs_temperature_error_K": finite(row["max_abs_error_K"]),
            "max_abs_region_power_imbalance_W": max(
                abs(region["region_power_imbalance_W"]) for region in metrics["regions"].values()
            ),
            "status": verification["status"],
        })
        for sample in source.csv(f"{case_id}/profile.csv"):
            profiles.append({
                "case_id": case_id, "region": sample["region"],
                **{key: finite(sample[key]) for key in ("x_m", "temperature_K", "reference_K", "error_K")},
            })
        checks.extend(check_rows(case_id, verification))
    study = source.json("study_verification.json")
    checks.extend(check_rows("thermal_sweep", study))
    write_csv(output, "thermal_sweep.csv", sweep)
    write_csv(output, "thermal_profiles.csv", profiles)
    write_csv(output, "thermal_fine_mesh_comparisons.csv", study["fine_mesh_comparisons"])
    return checks


def export_pitz(sources, output):
    case_id = "pitzDailySteady"
    endpoints, history, checks = [], [], []
    for variant, source_name in (("stock", "flow-tutorials"), ("tight_pressure", "pitz-pressure")):
        source = sources[source_name]
        verification = source.json(f"{case_id}/verification.json")
        metrics = verification["metrics"]
        reference = metrics["prescribed_inlet_m3_s"]
        refinement = verification["provenance"].get("pressure_refinement", {})
        endpoints.append({
            "variant": variant,
            "iteration": int(metrics["sample_time"]),
            "cells": verification["mesh"]["defaultRegion"]["cells"],
            "pressure_absolute_tolerance": refinement.get("p_tolerance"),
            "pressure_relative_tolerance": refinement.get("p_relative_tolerance"),
            "pressure_linear_final_residual": final_residual(verification, "p"),
            "inlet_m3_s": metrics["inlet_m3_s"],
            "outlet_m3_s": metrics["outlet_m3_s"],
            "prescribed_inlet_m3_s": reference,
            "relative_volume_imbalance": metrics["net_flux_relative"],
            "relative_volume_imbalance_limit": 1e-5,
            "minimum_ux_m_s": metrics["minimum_ux_m_s"],
            "status": verification["status"],
        })
        inlet = {int(finite(t)): finite(value) for t, value in source.native_table(case_id, "avidInlet")}
        outlet = {int(finite(t)): finite(value) for t, value in source.native_table(case_id, "avidOutlet")}
        for t in sorted(inlet.keys() & outlet.keys()):
            history.append({
                "variant": variant, "iteration": t, "inlet_m3_s": inlet[t], "outlet_m3_s": outlet[t],
                "relative_volume_imbalance": abs(inlet[t] + outlet[t]) / reference,
            })
        checks.extend(check_rows(f"{case_id}_{variant}", verification))
    write_csv(output, "pitz_endpoints.csv", endpoints)
    write_csv(output, "pitz_flux_history.csv", history)
    return checks


def export_poiseuille(source, output):
    case_id = "planarPoiseuille"
    verification = source.json(f"{case_id}/verification.json")
    for variable, filename in (("time_s", "poiseuille_probe.csv"), ("y_m", "poiseuille_profile.csv")):
        values = source.csv(f"{case_id}/{filename}")
        write_csv(output, filename, numeric_rows(values, (variable, "ux_m_s", "reference_ux_m_s", "error_m_s")))
    names = ("sample_time_s", "planned_end_time_s", "probe_cell_centre_y_m", "positive_probe_sample_count",
             "probe_reference_peak_time_s", "probe_max_error_m_s", "probe_rmse_m_s", "profile_max_error_m_s",
             "velocity_error_tolerance_m_s", "maximum_cyclic_imbalance_m3_s")
    write_csv(output, "poiseuille_endpoint.csv", [{
        "status": verification["status"], "cells": verification["mesh"]["defaultRegion"]["cells"],
        **{key: verification["metrics"][key] for key in names},
    }])
    return check_rows(case_id, verification)


def export_cht(source, output):
    case_id = "coolingCylinder2D"
    verification = source.json(f"{case_id}/verification.json")
    metrics = verification["metrics"]
    names = (
        "sample_time_s", "fluid_mass_closure_relative", "solid_volume_m3", "solid_mean_temperature_K",
        "fluid_interface_average_K", "solid_interface_average_K", "interface_average_difference_K",
        "heat_into_fluid_W", "heat_into_solid_W", "interface_heat_closure_relative",
        "solid_volumetric_heat_input_W", "solid_thermal_storage_W", "solid_energy_closure_relative",
    )
    write_csv(output, "cht_endpoint.csv", [{
        "status": verification["status"],
        "fluid_cells": verification["mesh"]["fluid"]["cells"],
        "solid_cells": verification["mesh"]["solid"]["cells"],
        **{key: metrics[key] for key in names},
    }])
    transfers = []
    for stream in ("avidFluidHeat", "avidSolidHeat"):
        transfers.append({finite(row[0]): finite(row[4]) for row in source.native_table(case_id, stream)})
    fluid, solid = transfers
    temperatures = {
        finite(row[0]): (finite(row[1]), finite(row[2])) for row in source.native_table(case_id, "avidSolidT")
    }
    source_power = metrics["solid_volumetric_heat_input_W"]
    history, previous = [], None
    for t in sorted(fluid.keys() & solid.keys() & temperatures.keys()):
        volume, temperature = temperatures[t]
        storage = None
        if previous is not None:
            storage = 8940 * 385 * volume * (temperature - temperatures[previous][1]) / (t - previous)
        history.append({
            "time_s": t, "solid_mean_temperature_K": temperature, "solid_volume_m3": volume,
            "solid_volumetric_heat_input_W": source_power, "solid_outward_interface_power_W": -solid[t],
            "fluid_inward_interface_power_W": fluid[t], "solid_thermal_storage_W": storage,
            "solid_energy_closure_relative": None if storage is None else abs(source_power + solid[t] - storage) / source_power,
        })
        previous = t
    write_csv(output, "cht_energy_history.csv", history)
    return check_rows(case_id, verification)


def export_radiation(sources, output):
    case_id = "hotRadiationRoomFvDOM"
    original = sources["fvdom-stock-startup"].json("verification.json")
    records = [("stock_startup", original)]
    checks, history = [], []
    variants = (("coarse_initial", "fvdom-coarse"), ("coarse_continued", "fvdom-continuation"))
    for variant, source_name in variants:
        source = sources[source_name]
        verification = source.json(f"{case_id}/verification.json")
        records.append((variant, verification))
        by_iteration = {}
        for row in source.native_table(case_id, "avidTotalWallHeat"):
            iteration, patch, power = int(finite(row[0])), row[1], finite(row[4])
            group = by_iteration.setdefault(iteration, {})
            if patch in group:
                raise ValueError(f"Duplicated radiation patch at {iteration} for {source_name}.")
            group[patch] = power
        for iteration, powers in sorted(by_iteration.items()):
            net = sum(powers[patch] for patch in WALLS)
            positive = sum(value for value in powers.values() if value > 0)
            history.append({
                "variant": variant, "iteration": iteration,
                **{f"{patch}_power_into_gas_W": powers[patch] for patch in WALLS},
                "net_wall_power_into_gas_W": net,
                "relative_energy_imbalance": abs(net) / positive,
            })
    endpoints = []
    for variant, verification in records:
        metrics = verification["metrics"]
        powers = metrics.get("wall_total_heat_into_region_W", {})
        resolution = verification["provenance"].get("radiation_resolution")
        directions = resolution["configured_angular_quadrature"]["directions"] if resolution else 60
        endpoints.append({
            "variant": variant,
            "iteration": int(metrics["sample_iteration"]) if metrics else None,
            "cells": verification["mesh"]["defaultRegion"]["cells"],
            "angular_directions": directions,
            "minimum_gas_temperature_K": metrics.get("temperature_min_K"),
            "maximum_gas_temperature_K": metrics.get("temperature_max_K"),
            "box_power_into_gas_W": powers.get("box"),
            "other_walls_power_into_gas_W": sum(powers[patch] for patch in WALLS if patch != "box") if powers else None,
            "relative_energy_imbalance": metrics.get("steady_wall_energy_closure_relative"),
            "relative_energy_imbalance_limit": 0.05,
            "enthalpy_linear_final_residual": final_residual(verification, "h") if metrics else None,
            "status": verification["status"],
        })
        checks.extend(check_rows(f"{case_id}_{variant}", verification))
    write_csv(output, "radiation_endpoints.csv", endpoints)
    write_csv(output, "radiation_wall_history.csv", history)
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, help="Directory containing the original seven private archives")
    parser.add_argument("--output", type=Path, required=True, help="Fresh output directory for the public tables")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output / "data"
    output.mkdir(exist_ok=False)
    with ExitStack() as stack:
        sources = {}
        for name in ARCHIVE_NAMES:
            path = args.archives / f"{name}.tar.gz"
            archive = stack.enter_context(tarfile.open(path, "r:gz"))
            sources[name] = Archive(path, archive)
        checks = export_thermal(sources["thermal-sweep"], output)
        checks.extend(export_pitz(sources, output))
        checks.extend(export_poiseuille(sources["flow-tutorials"], output))
        checks.extend(export_cht(sources["cooling-cylinder"], output))
        checks.extend(export_radiation(sources, output))
        write_csv(output, "checks.csv", checks)
        provenance = {"schema_version": 1, "local_source_archives": [item.provenance() for item in sources.values()]}
        with (args.output / "provenance.json").open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(provenance, stream, indent=2)
            stream.write("\n")


if __name__ == "__main__":
    main()
