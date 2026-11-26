"""Audit the Foundation 13 planarPoiseuille startup flow."""

import csv
import math
import re
from pathlib import Path

from foam_io import NUMBER, clean_ascii, finite, latest_time, scalar_values


HALF_GAP_M = 1.0
SOLVENT_NU_M2_S = 0.1
POLYMER_NU_M2_S = 1.0
RELAXATION_TIME_S = 5.0
ACCELERATION_M_S2 = 5.0
CELLS = 40
DT_S = 0.005
END_S = 25.0
PROBE_Y_M = 0.99
RELATIVE_VELOCITY_TOLERANCE = 0.02
PATCHES = ("left", "right", "walls", "centreline")
VECTOR = rf"\(\s*({NUMBER})\s+({NUMBER})\s+({NUMBER})\s*\)"


def stage(case_dir: Path):
    """Stage observations in a working copy of the upstream case."""
    from official_audit import surface

    case_dir = Path(case_dir)
    system = case_dir / "system"
    diagnostics = system / "avidPoiseuilleDiagnostics"
    if diagnostics.exists():
        raise FileExistsError(f"Poiseuille diagnostics already staged in {case_dir}")

    cells = """avidPoiseuilleCellCentres
{
    type writeCellCentres;
    libs ("libfieldFunctionObjects.so");
    executeAtStart false;
    writeControl writeTime;
    log false;
}
"""
    probe = f"""avidPoiseuilleProbe
{{
    type probes;
    libs ("libsampling.so");
    executeAtStart false;
    writeControl timeStep;
    writeInterval 1;
    interpolationScheme cell;
    probeLocations ((0 {PROBE_Y_M:g} 0));
    fields (U);
}}
"""
    parts = [cells, probe]
    parts.extend(surface(f"avidPoiseuille_{patch}", patch, "sum", "phi") for patch in PATCHES)
    diagnostics.write_text("\n".join(parts), encoding="ascii", newline="\n")

    functions = system / "functions"
    current = functions.read_text(encoding="ascii")
    functions.write_text(
        f'{current.rstrip()}\n\n#include "{diagnostics.name}"\n', encoding="ascii", newline="\n"
    )


def reference_modes(y_m, count=128):
    """Modes of the suddenly forced Oldroyd-B shear equation on the half-gap."""
    total_nu = SOLVENT_NU_M2_S + POLYMER_NU_M2_S
    for index in range(count):
        alpha = (index + 0.5) * math.pi / HALF_GAP_M
        steady_rate = total_nu * alpha**2
        omega_squared = steady_rate / RELAXATION_TIME_S
        decay = 0.5 * (1 / RELAXATION_TIME_S + SOLVENT_NU_M2_S * alpha**2)
        discriminant = decay**2 - omega_squared
        mode_steady_velocity = (
            2 * ACCELERATION_M_S2 * math.sin(alpha * y_m)
            / (HALF_GAP_M * alpha * steady_rate)
        )
        if abs(discriminant) <= 1e-14:
            yield mode_steady_velocity, decay, 0.0, decay - steady_rate, 0
        elif discriminant < 0:
            frequency = math.sqrt(-discriminant)
            yield mode_steady_velocity, decay, frequency, (decay - steady_rate) / frequency, -1
        else:
            root = math.sqrt(discriminant)
            fast_decay = decay + root
            slow_decay = omega_squared / fast_decay
            yield mode_steady_velocity, slow_decay, fast_decay, 0.5 * (1 + (decay - steady_rate) / root), 1


def reference_velocity(y_m, times_s):
    """Evaluate the sine-series transient correction to the exact steady parabola."""
    modes = tuple(reference_modes(y_m))
    steady = ACCELERATION_M_S2 * y_m * (2 * HALF_GAP_M - y_m) / (
        2 * (SOLVENT_NU_M2_S + POLYMER_NU_M2_S)
    )
    for time_s in times_s:
        if time_s == 0:
            yield 0.0
            continue
        terms = []
        for amplitude, rate, frequency, coefficient, branch in modes:
            if branch == 1:
                decay = coefficient * math.exp(-rate * time_s) + (
                    1 - coefficient
                ) * math.exp(-frequency * time_s)
            elif branch == -1:
                angle = frequency * time_s
                decay = math.exp(-rate * time_s) * (
                    math.cos(angle) + coefficient * math.sin(angle)
                )
            else:
                decay = math.exp(-rate * time_s) * (1 + coefficient * time_s)
            terms.append(amplitude * decay)
        yield steady - math.fsum(terms)


def vector_values(content, key, size):
    uniform = re.search(rf"\b{key}\s+uniform\s+{VECTOR}\s*;", content)
    if uniform:
        return [tuple(finite(component) for component in uniform.groups())] * size
    nonuniform = re.search(
        rf"\b{key}\s+nonuniform\s+List<vector>\s+(\d+)\s*\((.*?)\)\s*;",
        content,
        flags=re.DOTALL,
    )
    if not nonuniform:
        raise ValueError(f"Missing vector field entry {key}")
    payload = nonuniform[2]
    entries = re.findall(VECTOR, payload)
    if int(nonuniform[1]) != size or len(entries) != size or re.sub(VECTOR, "", payload).strip():
        raise ValueError(f"Unexpected vector count or data in {key}")
    return [tuple(finite(component) for component in entry) for entry in entries]


def probe_values(case_dir):
    tables = sorted((case_dir / "postProcessing" / "avidPoiseuilleProbe").glob("*/U"))
    if len(tables) != 1:
        raise ValueError(f"Expected one probe stream, found {len(tables)}")
    rows = []
    for line in tables[0].read_text(encoding="ascii").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(rf"\s*({NUMBER})\s+{VECTOR}\s*", line)
        if not match:
            raise ValueError(f"Malformed probe line in {tables[0]}: {line}")
        time, ux, uy, uz = (finite(value) for value in match.groups())
        if rows and time <= rows[-1][0]:
            raise ValueError(f"Unexpected time order in {tables[0]}")
        rows.append((time, ux, uy, uz))
    if not rows:
        raise ValueError(f"No probe samples in {tables[0]}")
    return rows


def write_samples(path, location, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow((location, "ux_m_s", "reference_ux_m_s", "error_m_s"))
        writer.writerows(rows)


def audit(case_dir: Path, end_time=END_S):
    """Compare the numerical profile and startup history with the modal solution."""
    from official_audit import records

    if not math.isfinite(end_time) or not 1 <= end_time <= END_S or end_time % 1 != 0:
        raise ValueError(f"Poiseuille end time must be a whole second in [1, {END_S:g}].")
    case_dir = Path(case_dir)
    output = latest_time(case_dir)
    time_s = finite(output.name)
    field = clean_ascii(output / "U")
    y_values = scalar_values(clean_ascii(output / "Ccy"), "internalField", CELLS)
    velocities = vector_values(field, "internalField", CELLS)
    ordered = sorted(zip(y_values, velocities))
    wall = re.search(r"(?m)^\s*walls\s*\{([^{}]*)\}", field)
    if wall is None:
        raise ValueError(f"Missing walls velocity patch in {output / 'U'}")
    wall_velocity = vector_values(wall[1], "value", 1)[0]

    profile = []
    for y, (ux, _, _) in ordered:
        expected = next(reference_velocity(y, (time_s,)))
        profile.append((y, ux, expected, ux - expected))
    probe_y = ordered[-1][0]
    probes = probe_values(case_dir)
    sample_times = [row[0] for row in probes]
    reference = list(reference_velocity(probe_y, sample_times))
    trajectory = [
        (sample, ux, expected, ux - expected)
        for (sample, ux, _, _), expected in zip(probes, reference, strict=True)
    ]
    write_samples(case_dir / "poiseuille_profile.csv", "y_m", profile)
    write_samples(case_dir / "poiseuille_probe.csv", "time_s", trajectory)

    peak_index = max(range(len(reference)), key=lambda index: abs(reference[index]))
    peak = abs(reference[peak_index])
    profile_error = max(abs(row[3]) for row in profile)
    probe_error = max(abs(row[3]) for row in trajectory)
    transverse = max(
        max(math.hypot(uy, uz) for _, uy, uz in velocities),
        max(math.hypot(uy, uz) for _, _, uy, uz in probes),
    )

    fluxes = {patch: records(case_dir, f"avidPoiseuille_{patch}") for patch in PATCHES}
    flux_times = set(fluxes["left"])
    aligned = all(set(rows) == flux_times for rows in fluxes.values())
    if not aligned or max(flux_times) != time_s:
        raise ValueError("Poiseuille flux streams must align and end with the final field.")
    left, right, walls, centre = (
        {time: finite(row[0]) for time, row in fluxes[patch].items()} for patch in PATCHES
    )
    throughput = max(abs(value) for value in right.values())
    imbalance = max(abs(left[time] + right[time]) for time in flux_times)
    leakage = max(abs(walls[time]) + abs(centre[time]) for time in flux_times)
    flux_scale = max(throughput, 1e-15)
    velocity_tolerance = RELATIVE_VELOCITY_TOLERANCE * peak
    positive_times = [time for time in sample_times if time > 0]
    expected_steps = round(end_time / DT_S)
    complete_history = len(positive_times) == expected_steps and all(
        math.isclose(time, index * DT_S, abs_tol=1e-8, rel_tol=0)
        for index, time in enumerate(positive_times, start=1)
    )
    checks = {
        "poiseuille_final_time": math.isclose(time_s, end_time, abs_tol=1e-8, rel_tol=0),
        "poiseuille_complete_probe_history": complete_history,
        "poiseuille_profile_coordinates": (
            all(0 < y < HALF_GAP_M for y in y_values)
            and len(set(y_values)) == CELLS
            and 2 * probe_y - HALF_GAP_M < PROBE_Y_M < HALF_GAP_M
        ),
        "poiseuille_analytical_final_profile": profile_error <= velocity_tolerance,
        "poiseuille_analytical_probe_trajectory": probe_error <= velocity_tolerance,
        "poiseuille_flow_direction": left[time_s] < 0 < right[time_s],
        "poiseuille_cyclic_volume_balance": imbalance / flux_scale <= 1e-8,
        "poiseuille_impermeable_boundaries": leakage / flux_scale <= 1e-8,
        "poiseuille_no_slip_and_no_transverse_flow": (
            math.hypot(*wall_velocity) <= 1e-10 and transverse <= 1e-6
        ),
    }
    metrics = {
        "sample_time_s": time_s,
        "planned_end_time_s": end_time,
        "probe_requested_y_m": PROBE_Y_M,
        "probe_cell_centre_y_m": probe_y,
        "positive_probe_sample_count": len(positive_times),
        "expected_positive_probe_sample_count": expected_steps,
        "probe_reference_peak_m_s": peak,
        "probe_reference_peak_time_s": sample_times[peak_index],
        "probe_max_error_m_s": probe_error,
        "probe_rmse_m_s": math.sqrt(math.fsum(row[3]**2 for row in trajectory) / len(trajectory)),
        "profile_max_error_m_s": profile_error,
        "velocity_error_tolerance_m_s": velocity_tolerance,
        "maximum_transverse_speed_m_s": transverse,
        "final_left_volume_flux_m3_s": left[time_s],
        "final_right_volume_flux_m3_s": right[time_s],
        "peak_throughput_m3_s": throughput,
        "maximum_cyclic_imbalance_m3_s": imbalance,
        "maximum_wall_or_symmetry_leakage_m3_s": leakage,
    }
    notes = [
        "The stock U boundary uses the automatic wall group to apply no slip to the walls patch.",
        "The upstream case uses an Oldroyd-B shear response with a Maxwell polymer contribution and a Newtonian solvent.",
        "The independent sine-series reference solves the half-gap startup equation. Compare the cell-sampled probe against the actual cell centre.",
        "Cyclic end fluxes check signed volume conservation. The wall and symmetry sums check the impermeable boundaries.",
    ]
    if end_time < END_S:
        notes.append(f"This run covers the first {end_time:g} s of the official {END_S:g} s startup.")
    return {"checks": checks, "metrics": metrics, "notes": notes}
