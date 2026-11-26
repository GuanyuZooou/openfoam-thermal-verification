"""Independent steady-state references and thermal acceptance checks."""

import math

from foam_io import clean_ascii, finite, latest_time, patch_values, scalar_values, wall_flux


def analytical(model):
    """Return heat flux in +x and the temperatures at the two slab ends."""
    resistance = sum(
        (region["right_m"] - region["left_m"]) / region["conductivity_W_m_K"]
        for region in model["regions"]
    )
    hot = model["hot_K"]
    cold = model["cold_K"]
    if model["case"] == "radiation":
        ambient = model["ambient_K"]
        emissivity = model["emissivity"]
        sigma = model["sigma_W_m2_K4"]
        # Conducted minus emitted flux decreases strictly with surface temperature.
        low, high = ambient, hot
        for _ in range(70):
            mid = (low + high) / 2
            if (hot - mid) / resistance > emissivity * sigma * (mid**4 - ambient**4):
                low = mid
            else:
                high = mid
        cold = (low + high) / 2
    return {
        "q_W_m2": (hot - cold) / resistance,
        "hot_K": hot,
        "end_K": cold,
        "resistance_m2_K_W": resistance,
    }


def reference_regions(model, reference):
    temperature_left = reference["hot_K"]
    for region in model["regions"]:
        gradient = -reference["q_W_m2"] / region["conductivity_W_m_K"]
        temperature_right = temperature_left + gradient * (region["right_m"] - region["left_m"])
        yield region, temperature_left, temperature_right, gradient
        temperature_left = temperature_right


def reference_profile(model):
    reference = analytical(model)
    for region, left_K, right_K, _ in reference_regions(model, reference):
        name = region["name"] or "slab"
        yield {"region": name, "x_m": region["left_m"], "reference_K": left_K}
        yield {"region": name, "x_m": region["right_m"], "reference_K": right_K}


def audit_thermal(case_dir, model):
    output = latest_time(case_dir)
    output_time = finite(output.name)
    checkpoint = case_dir / str(model["write_interval"])
    reference = analytical(model)
    profiles, temperatures, all_fluxes = [], [], []
    area = model["area_m2"]
    power = area * reference["q_W_m2"]
    characteristic_power = area * (reference["hot_K"] - (
        model["ambient_K"] if model["case"] == "radiation" else reference["end_K"]
    )) / reference["resistance_m2_K_W"]
    tolerance_W = max(5e-6, 0.002 * abs(power))
    checks = {
        "planned_output_time": math.isclose(output_time, model["final_time"], rel_tol=1e-9),
    }
    metrics = {
        "final_time": output_time,
        "reference": reference,
        "reference_power_W": power,
        "power_tolerance_W": tolerance_W,
        "regions": {},
    }
    for region, left_K, right_K, gradient in reference_regions(model, reference):
        name = region["name"] or "slab"
        field_dir = output / region["name"] if region["name"] else output
        earlier_dir = checkpoint / region["name"] if region["name"] else checkpoint
        content = clean_ascii(field_dir / "T")
        plane_count = region["ny"] * region["nz"]
        cell_count = region["nx"] * plane_count
        mesh_x = scalar_values(clean_ascii(field_dir / "Ccx"), "internalField", cell_count)
        field_T = scalar_values(content, "internalField", cell_count)
        previous_T = scalar_values(clean_ascii(earlier_dir / "T"), "internalField", cell_count)
        drift = max(abs(new - old) for new, old in zip(field_T, previous_T))
        left, right = region["left_m"], region["right_m"]
        spacing = (right - left) / region["nx"]
        ordered = sorted(zip(mesh_x, field_T))
        checks[f"{name}.uniform_cell_centres"] = all(
            math.isclose(x, left + (index // plane_count + 0.5) * spacing, rel_tol=1e-7, abs_tol=1e-10)
            for index, (x, _) in enumerate(ordered)
        )
        temperature_errors = [observed - (left_K + gradient * (x - left)) for x, observed in ordered]
        plane_temperatures, spreads = [], []
        for start in range(0, cell_count, plane_count):
            xs, values = zip(*ordered[start:start + plane_count])
            x = math.fsum(xs) / plane_count
            observed = math.fsum(values) / plane_count
            expected = left_K + gradient * (x - left)
            plane_temperatures.append(observed)
            spreads.append(max(values) - min(values))
            profiles.append({
                "region": name, "x_m": x, "temperature_K": observed,
                "reference_K": expected, "error_K": observed - expected,
            })
        left_patch, right_patch = region["left_patch"], region["right_patch"]
        left_faces = patch_values(content, left_patch, plane_count)
        right_faces = patch_values(content, right_patch, plane_count)
        measured_left = math.fsum(left_faces) / plane_count
        measured_right = math.fsum(right_faces) / plane_count
        spreads.extend((max(left_faces) - min(left_faces), max(right_faces) - min(right_faces)))
        temperatures.append((measured_left, measured_right))
        fluxes = wall_flux(case_dir, region["name"], output_time)
        all_fluxes.append(fluxes)
        left_power = fluxes[left_patch]["outward_W"]
        right_power = fluxes[right_patch]["outward_W"]
        net_power = sum(entry["outward_W"] for entry in fluxes.values())
        adiabatic_power = fluxes["adiabatic"]["outward_W"]
        max_abs = max(map(abs, temperature_errors))
        metrics["regions"][name] = {
            "maximum_temperature_error_K": max_abs,
            "temperature_rmse_K": math.sqrt(sum(err**2 for err in temperature_errors) / len(temperature_errors)),
            "maximum_transverse_temperature_spread_K": max(spreads),
            "maximum_checkpoint_temperature_change_K": drift,
            "left_face_K": measured_left,
            "right_face_K": measured_right,
            "region_power_imbalance_W": net_power,
            "scaled_power_imbalance": abs(net_power) / characteristic_power,
            "patches": fluxes,
        }
        checks.update({
            f"{name}.temperature_profile": max_abs <= 0.1,
            f"{name}.face_temperatures": max(*(abs(value - left_K) for value in left_faces),
                                              *(abs(value - right_K) for value in right_faces)) <= 0.1,
            f"{name}.transverse_uniformity": max(spreads) <= 0.01,
            f"{name}.settled_temperature_field": drift <= 0.1,
            f"{name}.temperature_bounds": min(field_T) >= reference["end_K"] - 0.1 and max(field_T) <= reference["hot_K"] + 0.1,
            f"{name}.temperature_monotonic": all(a >= b - 1e-7 for a, b in zip(plane_temperatures, plane_temperatures[1:])),
            f"{name}.reference_wall_power": max(abs(left_power + power), abs(right_power - power)) <= tolerance_W,
            f"{name}.energy_balance": abs(net_power) <= tolerance_W,
            f"{name}.adiabatic_wall": abs(adiabatic_power) <= 5e-6,
        })
    if model["case"] == "interface":
        first, second = model["regions"]
        jump = temperatures[0][1] - temperatures[1][0]
        interface_sum = (
            all_fluxes[0][first["right_patch"]]["outward_W"]
            + all_fluxes[1][second["left_patch"]]["outward_W"]
        )
        metrics.update({"interface_temperature_jump_K": jump, "interface_power_sum_W": interface_sum})
        metrics["mean_interface_temperature_K"] = (temperatures[0][1] + temperatures[1][0]) / 2
        checks.update({
            "interface_temperature_continuity": abs(jump) <= 0.1,
            "interface_power_continuity": abs(interface_sum) <= tolerance_W,
        })
    if model["case"] == "radiation":
        surface = temperatures[0][1]
        emitted = area * model["emissivity"] * model["sigma_W_m2_K4"] * (
            surface**4 - model["ambient_K"]**4
        )
        outward = all_fluxes[0][model["regions"][0]["right_patch"]]["outward_W"]
        metrics.update({"radiation_from_measured_surface_W": emitted, "radiating_wall_outward_W": outward})
        checks["nonlinear_surface_balance"] = abs(emitted - outward) <= tolerance_W
    metrics["cold_side_outward_W"] = all_fluxes[-1][model["regions"][-1]["right_patch"]]["outward_W"]
    return {"checks": checks, "metrics": metrics, "profiles": profiles}
