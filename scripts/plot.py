"""Render analytical references or archived run evidence to PNG and SVG."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

from official_audit import FLUID_INTERFACE, RADIATION_WALLS, SOLID_INTERFACE, rate, records


COLORS = {"conduction": "#126185", "interface": "#9A4326", "radiation": "#5A4998"}
LABELS = {"conduction": "Homogeneous slab", "interface": "Two-solid slab", "radiation": "Radiating slab"}


def rows(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def numbers(records, key):
    return [float(row[key]) for row in records]


def save(figure, output, name):
    for suffix in ("png", "svg"):
        figure.savefig(output / f"{name}.{suffix}", dpi=200, bbox_inches="tight")
    plt.close(figure)


def grid(ax, x, y):
    ax.set(xlabel=x, ylabel=y)
    ax.grid(axis="y", linewidth=0.55, color="#dbe1e8")
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)


def analytical_plots(source, output):
    profiles = rows(source / "analytical_profiles.csv")
    fig, axs = plt.subplots(1, 3, figsize=(10.0, 3.35), layout="constrained")
    for ax, (case, label) in zip(axs, LABELS.items()):
        data = [row for row in profiles if row["case"] == case]
        x = [1000 * value for value in numbers(data, "x_m")]
        ax.plot(x, numbers(data, "reference_K"), color=COLORS[case], lw=2.15)
        if case == "interface":
            ax.axvline(x[1], color="#7E8795", linestyle=":", lw=0.9)
        ax.set_title(label, loc="left", fontsize=10)
        grid(ax, "Axial position (mm)", "Temperature (K)")
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    fig.suptitle("Analytical steady-state temperature profiles", x=0.02, ha="left",
                 fontsize=13, fontweight="bold")
    save(fig, output, "analytical-profiles")

    data = rows(source / "analytical_radiation.csv")
    fig, axs = plt.subplots(1, 2, figsize=(7.35, 3.35), layout="constrained")
    for ax, key, label, color in zip(
        axs, ("reference_surface_K", "reference_power_W"),
        ("Radiating surface temperature (K)", "Outward radiative power (W)"),
        (COLORS["radiation"], COLORS["conduction"]),
    ):
        ax.plot(numbers(data, "emissivity"), numbers(data, key), color=color, lw=2.15)
        grid(ax, "Surface emissivity", label)
        ax.set_xlim(0, 1)
    fig.suptitle("Analytical radiating surface response", x=0.02, ha="left",
                 fontsize=13, fontweight="bold")
    save(fig, output, "analytical-radiation")


def residual_plot(case_dir, case, status, output):
    residual_data = rows(case_dir / "residuals.csv")
    traces = defaultdict(dict)
    for row in residual_data:
        # Multiple correctors can solve the same variable during one step.
        key = (row["region"], row["field"])
        time, value = float(row["time"]), float(row["initial"])
        traces[key][time] = max(traces[key].get(time, 0), value)
    figure, ax = plt.subplots(figsize=(7.0, 3.9), layout="constrained")
    plotted = 0
    preferred = {"Ux", "Uy", "p", "p_rgh", "h", "e", "T", "sigmaxx", "sigmaxy"}
    for (region, field), by_time in sorted(traces.items()):
        if field not in preferred:
            continue
        history = [(time, value) for time, value in sorted(by_time.items()) if value > 0]
        if history:
            ax.semilogy(*zip(*history), lw=1.1, label=f"{region} {field}".strip())
            plotted += 1
    if not plotted:
        plt.close(figure)
        return
    grid(ax, "Case time or steady iteration", "Maximum initial residual per step")
    ax.set_title(f"{case} · {status.replace('_', ' ')}", loc="left", fontweight="bold")
    ax.legend(frameon=False, ncols=2, fontsize=8)
    save(figure, output, f"{case_dir.name}-residuals")


def profile_plot(case_dir, record, output):
    figure, ax = plt.subplots(figsize=(6.1, 3.7), layout="constrained")
    profile = rows(case_dir / "profile.csv")
    color = COLORS[record["case"]]
    for index, region in enumerate(dict.fromkeys(row["region"] for row in profile)):
        data = [row for row in profile if row["region"] == region]
        abscissa = [1000 * value for value in numbers(data, "x_m")]
        ax.plot(abscissa, numbers(data, "reference_K"), lw=1.15, color="#39495e",
                label="Analytical at cell centres" if index == 0 else None)
        ax.scatter(abscissa, numbers(data, "temperature_K"), s=14, facecolors="none",
                   linewidth=0.8, edgecolors=color,
                   label="OpenFOAM cross-section mean" if index == 0 else None, zorder=3)
    grid(ax, "Axial position (mm)", "Temperature (K)")
    ax.legend(frameon=False)
    ax.set_title(f"{LABELS[record['case']]} · {record['status'].replace('_', ' ')}",
                 loc="left", fontweight="bold")
    save(figure, output, f"{case_dir.name}-temperature")


def official_plot(case_dir, record, output):
    name = record["case"]
    figure, ax = plt.subplots(figsize=(6.5, 3.7), layout="constrained")
    if name == "pitzDailySteady":
        inlet = records(case_dir, "avidInlet")
        outlet = records(case_dir, "avidOutlet")
        steps = sorted(inlet.keys() & outlet.keys())
        error = [abs(float(inlet[step][0]) + float(outlet[step][0])) / 2.54e-4 for step in steps]
        ax.plot(steps, error, lw=1.2, color=COLORS["conduction"])
        grid(ax, "Steady iteration", "Absolute flux imbalance / inlet reference")
    elif name == "coolingCylinder2D":
        fluid = records(case_dir, "avidFluidHeat", FLUID_INTERFACE)
        solid = records(case_dir, "avidSolidHeat", SOLID_INTERFACE)
        temperatures = records(case_dir, "avidSolidT")
        steps = sorted(fluid.keys() & solid.keys() & temperatures.keys())
        volume = record["metrics"]["solid_volume_m3"]
        ax.axhline(5e7 * volume, label="Volumetric heat input", lw=1.05, color="#516275", ls="--")
        ax.plot(steps, [-float(solid[step][0]) for step in steps],
                label="Outward from solid", lw=1.3, color=COLORS["interface"])
        ax.plot(steps, [float(fluid[step][0]) for step in steps],
                label="Inward to fluid", lw=1.15, ls=":", color=COLORS["conduction"])
        storage = [8940 * 385 * volume * rate(temperatures, step, 1) for step in steps[1:]]
        ax.plot(steps[1:], storage, label="Solid storage rate", lw=1.1, color=COLORS["radiation"])
        grid(ax, "Time (s)", "Thermal power (W)")
        ax.legend(frameon=False, fontsize=8)
    else:
        walls = {patch: records(case_dir, "avidTotalWallHeat", patch) for patch in RADIATION_WALLS}
        steps = sorted(set.intersection(*(set(values) for values in walls.values())))
        colors = ("#9A4326", "#126185", "#5A4998", "#4c6b59")
        for (patch, values), color in zip(walls.items(), colors):
            ax.plot(steps, [float(values[step][0]) for step in steps], label=patch, lw=1.15, color=color)
        net = [sum(float(values[step][0]) for values in walls.values()) for step in steps]
        ax.plot(steps, net, label="Net", lw=1.05, ls="--", color="#1b2330")
        grid(ax, "Steady iteration", "Signed thermal power into fluid (W)")
        ax.legend(frameon=False, ncols=2, fontsize=8)
    ax.set_title(f"{name} · {record['status'].replace('_', ' ')}", loc="left", fontweight="bold")
    save(figure, output, f"{name}-conservation")


def poiseuille_plot(case_dir, record, output):
    figure, axs = plt.subplots(1, 2, figsize=(8.2, 3.65), layout="constrained")
    status = record["status"].replace("_", " ")
    final_time = record["metrics"]["sample_time_s"]
    specifications = (
        ("poiseuille_profile.csv", "y_m", "Position from wall (m)", f"Velocity profile at {final_time:g} s", 1),
        ("poiseuille_probe.csv", "time_s", "Time (s)", "Start-up velocity at interior probe", 50),
    )
    for ax, (table, key, axis_label, panel_title, stride) in zip(axs, specifications):
        data = rows(case_dir / table)
        ax.plot(numbers(data, key), numbers(data, "reference_ux_m_s"), color="#39495e",
                lw=1.4, label="Modal solution")
        ax.scatter(numbers(data[::stride], key), numbers(data[::stride], "ux_m_s"),
                   s=13, facecolors="none", linewidth=0.7, edgecolors="#126185", label="OpenFOAM")
        grid(ax, axis_label, "Axial velocity (m/s)")
        ax.set_title(panel_title, loc="left", fontsize=10)
    axs[0].legend(frameon=False, fontsize=8)
    figure.suptitle(f"Viscoelastic channel · {status}", x=0.02, ha="left",
                    fontsize=13, fontweight="bold")
    save(figure, output, "planarPoiseuille-comparison")


def sweep_plots(summary, output):
    accepted = [row for row in summary if row["status"] == "pass"]
    excluded = len(summary) - len(accepted)
    figure, ax = plt.subplots(figsize=(6.4, 3.8), layout="constrained")
    for case, color in COLORS.items():
        group = [row for row in accepted if row["case"] == case and row["max_abs_error_K"]]
        if not group:
            continue
        by_nx = defaultdict(list)
        for row in group:
            by_nx[int(row["nx"])].append(float(row["max_abs_error_K"]))
        nx = sorted(by_nx)
        ax.plot(nx, [max(by_nx[n]) for n in nx], marker="o", markersize=4,
                color=color, label=LABELS[case])
    if ax.has_data():
        grid(ax, "Axial cells per region", "Maximum absolute temperature error (K)")
        ax.legend(frameon=False, fontsize=8)
        ax.set_title("Thermal mesh study" + (f" · {excluded} excluded" if excluded else ""),
                     loc="left", fontweight="bold")
        save(figure, output, "thermal-mesh-study")
    else:
        plt.close(figure)

    radiation = [row for row in accepted if row["case"] == "radiation"]
    if not radiation:
        return
    finest = max(int(row["nx"]) for row in radiation)
    data = sorted((row for row in radiation if int(row["nx"]) == finest),
                  key=lambda row: float(row["emissivity"]))
    figure, ax = plt.subplots(figsize=(6.5, 3.8), layout="constrained")
    x = numbers(data, "emissivity")
    ax.plot(x, numbers(data, "reference_power_W"), color="#39495e", lw=1.2,
            label="Analytical at sampled emissivities")
    ax.scatter(x, numbers(data, "wall_power_W"), color=COLORS["radiation"], s=21,
               label=f"OpenFOAM, {finest} axial cells", zorder=3)
    grid(ax, "Surface emissivity", "Outward heat transfer (W)")
    ax.legend(frameon=False, fontsize=8)
    ax.set(xlim=(-0.025, 1.025), title="Radiating slab sweep")
    save(figure, output, "radiation-emissivity-sweep")


def run_plots(source, output):
    summary = rows(source / "summary.csv")
    if (source / "study_verification.json").is_file():
        sweep_plots(summary, output)
        for case in LABELS:
            candidates = [row for row in summary if row["case"] == case and row["status"] == "pass"]
            if not candidates:
                continue
            grids = sorted({int(row["nx"]) for row in candidates})
            representative = min((row for row in candidates if int(row["nx"]) == grids[len(grids) // 2]),
                                 key=lambda row: abs(float(row["emissivity"] or 0.8) - 0.8))
            case_dir = source / representative["directory"]
            profile_plot(case_dir, representative, output)
        return
    for row in summary:
        case_dir = source / row["directory"]
        record = json.loads((case_dir / "verification.json").read_text(encoding="utf-8"))
        if (case_dir / "residuals.csv").is_file():
            residual_plot(case_dir, record["case"], record["status"], output)
        if (case_dir / "profile.csv").is_file():
            profile_plot(case_dir, record, output)
        if record["case"] == "planarPoiseuille":
            if (case_dir / "poiseuille_profile.csv").is_file() and (case_dir / "poiseuille_probe.csv").is_file():
                poiseuille_plot(case_dir, record, output)
        elif record["checks"].get("required_diagnostic_tables"):
            official_plot(case_dir, record, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["references", "run"])
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "svg.fonttype": "none",
                         "text.color": "#29384c", "axes.labelcolor": "#29384c"})
    args.output.mkdir(parents=True, exist_ok=False)
    if args.kind == "references":
        analytical_plots(args.source, args.output)
    else:
        run_plots(args.source, args.output)


if __name__ == "__main__":
    main()
