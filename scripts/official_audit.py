"""Stage and audit nonintrusive diagnostics for three Foundation v13 tutorials."""

import re
from math import prod
from pathlib import Path

from foam_io import finite


RADIATION_WALLS = ("box", "floor", "ceiling", "fixedWalls")
FLUID_INTERFACE = "fluid_to_solid"
SOLID_INTERFACE = "solid_to_fluid"
ROOM_CELL_SUBDIVISIONS = {5: 2, 10: 2, 15: 3, 40: 8, 80: 16}
ROOM_HEX_SUBDIVISIONS = re.compile(
    r"(?m)^([ \t]*hex[ \t]*\([0-9 \t]+\)[ \t]*\([ \t]*)"
    r"(\d+)([ \t]+)(\d+)([ \t]+)(\d+)([ \t]*\))"
)


def configure_coarse_room(case_dir: Path) -> dict:
    """Coarsen only the stock room mesh and angular quadrature in a working copy."""
    case_dir = Path(case_dir)
    mesh = case_dir / "system/blockMeshDict"
    radiation = case_dir / "constant/radiationProperties"
    mesh_text = mesh.read_text(encoding="ascii")
    radiation_text = radiation.read_text(encoding="ascii")
    blocks = list(ROOM_HEX_SUBDIVISIONS.finditer(mesh_text))
    if len(blocks) != 17:
        raise ValueError(f"Expected 17 stock fvDOM room hex blocks, got {len(blocks)}")
    original = [tuple(int(block[index]) for index in (2, 4, 6)) for block in blocks]
    if {count for block in original for count in block} != set(ROOM_CELL_SUBDIVISIONS):
        raise ValueError("Unexpected stock fvDOM room subdivisions")

    def smaller_block(match):
        a, b, c = [ROOM_CELL_SUBDIVISIONS[int(match[index])] for index in (2, 4, 6)]
        return f"{match[1]}{a}{match[3]}{b}{match[5]}{c}{match[7]}"

    for name, old, new in (("nPhi", 3, 1), ("nTheta", 5, 2)):
        entry = re.compile(rf"(?m)^([ \t]*{name}[ \t]+){old}(?=[ \t]*;)")
        radiation_text, count = entry.subn(lambda match: f"{match[1]}{new}", radiation_text)
        if count != 1:
            raise ValueError(f"Expected one stock room fvDOM {name} entry, got {count}")

    mesh.write_text(ROOM_HEX_SUBDIVISIONS.sub(smaller_block, mesh_text), encoding="ascii", newline="\n")
    radiation.write_text(radiation_text, encoding="ascii", newline="\n")
    return {
        "tutorial_variant": "coarse fvDOM demonstration",
        "block_cell_subdivisions": dict(ROOM_CELL_SUBDIVISIONS),
        "stock_cell_count": sum(prod(block) for block in original),
        "configured_cell_count": sum(prod(ROOM_CELL_SUBDIVISIONS[count] for count in block) for block in original),
        "stock_angular_quadrature": {"nPhi": 3, "nTheta": 5, "directions": 60},
        "configured_angular_quadrature": {"nPhi": 1, "nTheta": 2, "directions": 8},
    }


def function_object(name, kind, settings):
    return (
        f"{name}\n{{\n"
        f"    type {kind};\n"
        '    libs ("libfieldFunctionObjects.so");\n'
        "    executeAtStart false;\n"
        "    writeControl timeStep;\n"
        "    writeInterval 1;\n"
        "    writePrecision 12;\n"
        "    log false;\n"
        + "".join(f"    {key} {value};\n" for key, value in settings.items())
        + "}\n"
    )


def surface(name, patch, operation, field, region=None):
    settings = {
        "patch": patch,
        "operation": operation,
        "fields": f"({field})",
        "writeFields": "false",
    }
    if region:
        settings["region"] = region
    return function_object(name, "surfaceFieldValue", settings)


def volume(name, operation, field, region=None, write_volume=False):
    settings = {
        "cellZone": "all",
        "operation": operation,
        "fields": f"({field})",
        "writeFields": "false",
    }
    if region:
        settings["region"] = region
    if write_volume:
        settings["writeVolume"] = "true"
    return function_object(name, "volFieldValue", settings)


def wall_heat(name, patches, region=None):
    settings = {"patches": f"({' '.join(patches)})", "objects": "()"}
    if region:
        settings["region"] = region
    return function_object(name, "wallHeatFlux", settings)


def stage_diagnostics(case_dir: Path, tutorial: str):
    """Add measurements to a working copy without altering stock numerics."""
    if tutorial == "pitzDailySteady":
        objects = [
            surface("avidInlet", "inlet", "sum", "phi"),
            surface("avidOutlet", "outlet", "sum", "phi"),
            volume("avidVelocityMin", "min", "U"),
        ]
    elif tutorial == "coolingCylinder2D":
        objects = [
            surface("avidInlet", "inlet", "sum", "phi", "fluid"),
            surface("avidOutlet", "outlet", "sum", "phi", "fluid"),
            volume("avidFluidMass", "volIntegrate", "rho", "fluid"),
            surface("avidFluidWallT", FLUID_INTERFACE, "areaAverage", "T", "fluid"),
            surface("avidSolidWallT", SOLID_INTERFACE, "areaAverage", "T", "solid"),
            volume("avidSolidT", "volAverage", "T", "solid", write_volume=True),
            wall_heat("avidFluidHeat", (FLUID_INTERFACE,), "fluid"),
            wall_heat("avidSolidHeat", (SOLID_INTERFACE,), "solid"),
        ]
    elif tutorial == "hotRadiationRoomFvDOM":
        objects = [
            volume("avidTemperatureMin", "min", "T"),
            volume("avidTemperatureMax", "max", "T"),
            wall_heat("avidTotalWallHeat", RADIATION_WALLS),
        ]
        objects.extend(
            surface(f"avidRadiative_{patch}", patch, "areaIntegrate", "qr")
            for patch in RADIATION_WALLS
        )
    else:
        raise ValueError(f"No official diagnostic configuration for {tutorial}")

    system = Path(case_dir) / "system"
    functions = system / "functions"
    include_line = '#include "avidDiagnostics"'
    header = "FoamFile\n{\n    format ascii;\n    class dictionary;\n    object functions;\n}\n"
    current = functions.read_text(encoding="ascii") if functions.exists() else header
    (system / "avidDiagnostics").write_text("\n".join(objects), encoding="ascii", newline="\n")
    if include_line not in current.splitlines():
        functions.write_text(f"{current.rstrip()}\n\n{include_line}\n", encoding="ascii", newline="\n")


def records(case_dir, name, patch=None):
    """Read one native tabular stream, excluding restart-ambiguous outputs."""
    post = case_dir / "postProcessing"
    tables = sorted(path for path in post.rglob("*.dat") if name in path.parts)
    if len(tables) != 1:
        raise ValueError(f"Expected one output table for {name}, found {len(tables)}")
    rows = {}
    for line in tables[0].read_text(encoding="ascii").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        columns = re.findall(r"\([^()]*\)|\S+", line)
        if patch is not None:
            if len(columns) != 6:
                raise ValueError(f"Malformed wallHeatFlux row in {tables[0]}")
            if columns[1] != patch:
                continue
            # time, patch, min local q, max local q, area-integrated Q, mean q
            columns = [columns[0], columns[4]]
        time = finite(columns[0])
        if time in rows or len(columns) < 2:
            raise ValueError(f"Ambiguous or incomplete row in {tables[0]} at {time}")
        rows[time] = tuple(columns[1:])
    if not rows:
        raise ValueError(f"No data for {name}{' on ' + patch if patch else ''}")
    return rows


def last_snapshot(streams):
    end_times = {max(rows) for rows in streams.values()}
    if len(end_times) != 1:
        raise ValueError(f"Diagnostic streams ended at differing times {sorted(end_times)}")
    time = end_times.pop()
    if time <= 0:
        raise ValueError("Diagnostic streams are missing a post-initialization sample")
    return time, {key: rows[time] for key, rows in streams.items()}


def rate(rows, time, column):
    earlier = [value for value in rows if value < time]
    if not earlier:
        raise ValueError("A transient storage term requires two steps")
    previous = max(earlier)
    return (finite(rows[time][column]) - finite(rows[previous][column])) / (time - previous)


def audit_pitz(case_dir):
    time, fields = last_snapshot({
        "inlet": records(case_dir, "avidInlet"),
        "outlet": records(case_dir, "avidOutlet"),
        "velocity": records(case_dir, "avidVelocityMin"),
    })
    inlet = finite(fields["inlet"][0])
    outlet = finite(fields["outlet"][0])
    ux_min = finite(fields["velocity"][0].strip("()").split()[0])
    expected = 10.0 * 0.0254 * 0.001
    imbalance = abs(inlet + outlet) / expected
    metrics = {
        "sample_time": time,
        "inlet_m3_s": inlet,
        "outlet_m3_s": outlet,
        "prescribed_inlet_m3_s": expected,
        "net_flux_relative": imbalance,
        "minimum_ux_m_s": ux_min,
    }
    checks = {
        "prescribed_inlet_flux": abs(inlet + expected) / expected <= 1e-4,
        "inlet_outlet_volume_balance": outlet > 0 and imbalance <= 1e-5,
        "reverse_axial_flow_present": ux_min < -0.05,
    }
    return checks, metrics, [
        "Signed flux uses patch-outward normals. The inlet reference is 10 m/s times the mesh inlet area.",
        "Reverse flow is a qualitative backward-step check. Reattachment length and turbulence-model accuracy require reference data.",
    ]


def audit_cht(case_dir):
    streams = {
        "inlet": records(case_dir, "avidInlet"),
        "outlet": records(case_dir, "avidOutlet"),
        "mass": records(case_dir, "avidFluidMass"),
        "fluid_wall": records(case_dir, "avidFluidWallT"),
        "solid_wall": records(case_dir, "avidSolidWallT"),
        "solid": records(case_dir, "avidSolidT"),
        "fluid_heat": records(case_dir, "avidFluidHeat", FLUID_INTERFACE),
        "solid_heat": records(case_dir, "avidSolidHeat", SOLID_INTERFACE),
    }
    time, values = last_snapshot(streams)
    final = {key: finite(row[0]) for key, row in values.items()}
    solid_volume = final["solid"]
    if solid_volume <= 0:
        raise ValueError(f"Expected positive solid mesh volume, got {solid_volume}")
    solid_temperature = finite(values["solid"][1])
    # The stock constant-property solid uses an Euler time derivative and
    # a uniform 5e7 W/m³ source. Use actual cell volume, not ideal cylinder volume.
    source = 5e7 * solid_volume
    storage = 8940 * 385 * solid_volume * rate(streams["solid"], time, 1)
    mass_storage = rate(streams["mass"], time, 0)
    solid_error = abs(source + final["solid_heat"] - storage) / source
    interface_error = abs(final["fluid_heat"] + final["solid_heat"]) / max(
        abs(final["fluid_heat"]), abs(final["solid_heat"]), 1e-15
    )
    mass_error = abs(final["inlet"] + final["outlet"] + mass_storage) / max(
        abs(final["inlet"]), abs(final["outlet"]), 1e-15
    )
    wall_t_jump = abs(final["fluid_wall"] - final["solid_wall"])
    metrics = {
        "sample_time_s": time,
        "fluid_inlet_kg_s": final["inlet"],
        "fluid_outlet_kg_s": final["outlet"],
        "fluid_mass_storage_kg_s": mass_storage,
        "fluid_mass_closure_relative": mass_error,
        "solid_volume_m3": solid_volume,
        "solid_mean_temperature_K": solid_temperature,
        "fluid_interface_average_K": final["fluid_wall"],
        "solid_interface_average_K": final["solid_wall"],
        "interface_average_difference_K": wall_t_jump,
        "heat_into_fluid_W": final["fluid_heat"],
        "heat_into_solid_W": final["solid_heat"],
        "interface_heat_closure_relative": interface_error,
        "solid_volumetric_heat_input_W": source,
        "solid_thermal_storage_W": storage,
        "solid_energy_closure_relative": solid_error,
    }
    checks = {
        "transient_fluid_mass_balance": final["inlet"] < 0 < final["outlet"] and mass_error <= 0.01,
        "positive_solid_heating": solid_temperature > 297.0 and final["solid_heat"] < 0,
        "solid_energy_balance": solid_error <= 0.02,
        "interface_heat_continuity": final["fluid_heat"] > 0 and interface_error <= 0.02,
        "interface_mean_temperature_continuity": wall_t_jump <= 0.1,
    }
    return checks, metrics, [
        "wallHeatFlux is positive into the named region. Fluid mass closure includes transient density storage.",
        "Solid energy closure uses the observed solid volume and final Euler storage increment. Interface temperatures are area averages.",
        "These budgets verify the coupled tutorial. They do not supply an experimental heat-transfer coefficient.",
    ]


def audit_radiation(case_dir):
    streams = {
        "min": records(case_dir, "avidTemperatureMin"),
        "max": records(case_dir, "avidTemperatureMax"),
    }
    for patch in RADIATION_WALLS:
        streams[f"total_{patch}"] = records(case_dir, "avidTotalWallHeat", patch)
        streams[f"qr_{patch}"] = records(case_dir, f"avidRadiative_{patch}")
    time, values = last_snapshot(streams)
    final = {key: finite(row[0]) for key, row in values.items()}
    total = {patch: final[f"total_{patch}"] for patch in RADIATION_WALLS}
    radiative = {patch: final[f"qr_{patch}"] for patch in RADIATION_WALLS}
    cold = total["floor"] + total["ceiling"]
    closure = abs(sum(total.values())) / max(sum(v for v in total.values() if v > 0), 1e-15)
    metrics = {
        "sample_iteration": time,
        "temperature_min_K": final["min"],
        "temperature_max_K": final["max"],
        "wall_total_heat_into_region_W": total,
        "wall_native_qr_area_integral_W": radiative,
        "steady_wall_energy_closure_relative": closure,
    }
    checks = {
        "temperature_bounds": 299.75 <= final["min"] <= final["max"] <= 500.25,
        "hot_box_and_cold_walls_exchange_heat": total["box"] > 0 > cold,
        "participating_radiation_active": radiative["box"] < -1e-6,
        "steady_total_energy_balance": closure <= 0.05,
    }
    return checks, metrics, [
        "The stock case uses steadyState schemes. wallHeatFlux includes radiation and thermal transport with positive net input to the gas.",
        "Positive qr is outward from the gas. The gas absorbs and emits, so the sum of qr need not vanish. The total wall power provides the enclosure balance.",
        "The run provenance records the spatial and angular discretization. Convergence in either discretization requires independent refinement.",
    ]


def audit_official(case_dir: Path, tutorial: str) -> dict:
    auditors = {
        "pitzDailySteady": audit_pitz,
        "coolingCylinder2D": audit_cht,
        "hotRadiationRoomFvDOM": audit_radiation,
    }
    try:
        checks, metrics, notes = auditors[tutorial](Path(case_dir))
    except (OSError, ValueError, IndexError) as error:
        return {"checks": {"required_diagnostic_tables": False}, "metrics": {}, "notes": [str(error)]}
    return {"checks": {"required_diagnostic_tables": True, **checks}, "metrics": metrics, "notes": notes}
