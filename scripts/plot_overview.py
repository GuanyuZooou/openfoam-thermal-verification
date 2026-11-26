"""Render the report overview from the published evidence tables."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
BLUE = "#185878"
NAVY = "#24364d"
CLAY = "#a14527"
SLATE = "#516176"
PALE = "#d7e2ec"


def read_table(directory, name):
    with (directory / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def radiation_slab(ax, rows):
    radiation = [row for row in rows if row["model"] == "radiation"]
    finest = max(int(row["axial_cells"]) for row in radiation)
    records = sorted(
        (row for row in radiation if int(row["axial_cells"]) == finest),
        key=lambda row: float(row["emissivity"]),
    )
    emissivity = [float(row["emissivity"]) for row in records]
    reference = [float(row["reference_power_W"]) for row in records]
    measured = [float(row["measured_power_W"]) for row in records]
    ax.plot(emissivity, reference, color=NAVY, lw=1.7, label="Analytical")
    ax.scatter(emissivity, measured, edgecolors=BLUE, facecolors="white", s=40,
               linewidths=1.35, zorder=3, label="OpenFOAM")
    ax.set(title="Radiating slab", xlabel="Surface emissivity", ylabel="Outward power (W)",
           xlim=(-0.04, 1.04), ylim=(-0.04, 1.08))
    ax.set_xticks(emissivity, [f"{value:g}" for value in emissivity])
    ax.legend(loc="lower right", frameon=False)
    ax.grid(axis="y")


def cylinder(ax, record):
    power_in = float(record["solid_volumetric_heat_input_W"])
    transferred = -float(record["heat_into_solid_W"])
    stored = float(record["solid_thermal_storage_W"])
    ax.barh([1], [power_in], color=PALE, height=0.43)
    ax.barh([0], [transferred], color=BLUE, height=0.43)
    ax.barh([0], [stored], left=[transferred], color=CLAY, height=0.43)
    ax.text(power_in - 0.6, 1, f"{power_in:.2f} W", color=NAVY, va="center", ha="right")
    ax.text(0.7, 0, f"{transferred:.2f} W leaving solid", color="white", va="center")
    ax.annotate(f"Storage rate  {stored:.2f} W", xy=(transferred + stored / 2, 0.21),
                xytext=(9.7, 0.52), ha="left", va="center", color=CLAY,
                arrowprops={"arrowstyle": "-", "color": CLAY, "lw": 1})
    ax.set(title="Cylinder solid at 7 s", xlabel="Thermal power (W)", xlim=(0, 21), ylim=(-0.45, 1.5))
    ax.set_yticks([0, 1], ["Accounted", "Source"])
    ax.set_xticks([0, 5, 10, 15, 20])
    ax.grid(axis="x")


def room(ax, rows):
    by_variant = {row["variant"]: row for row in rows}
    records = [by_variant[key] for key in ("coarse_initial", "coarse_continued")]
    values = [100 * float(row["relative_energy_imbalance"]) for row in records]
    limit = 100 * float(records[0]["relative_energy_imbalance_limit"])
    ax.axhline(limit, color=SLATE, linestyle="--", lw=1.25)
    ax.bar([0, 1], values, width=0.53, color=[CLAY, BLUE], zorder=2)
    ax.text(0, values[0] + 0.25, f"{values[0]:.2f}%", ha="center", weight="bold")
    ax.text(1, values[1] + 0.25, f"{values[1]:.3f}%", ha="center", weight="bold")
    ax.text(1.42, limit + 0.18, f"{limit:g}% gate", color=SLATE, ha="right", va="bottom", fontsize=10)
    ax.set(title="Coarse fvDOM room", ylabel="Wall-energy imbalance (%)", ylim=(0, 9.5), xlim=(-0.5, 1.5))
    ax.set_xticks([0, 1], ["Initial stop", "Continuation"])
    ax.set_yticks([0, 2, 4, 6, 8])
    ax.grid(axis="y")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "evidence" / "figures")
    args = parser.parse_args()
    data = ROOT / "evidence" / "data"
    thermal = read_table(data, "thermal_sweep.csv")
    cylinder_records = read_table(data, "cht_endpoint.csv")
    if len(cylinder_records) != 1:
        raise ValueError("Expected one published cylinder endpoint.")
    enclosure = read_table(data, "radiation_endpoints.csv")

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10.5, "axes.titleweight": "bold",
        "axes.titlesize": 13, "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": SLATE, "axes.labelcolor": NAVY, "text.color": NAVY,
        "xtick.color": NAVY, "ytick.color": NAVY, "grid.color": "#e2e9f0",
        "grid.linewidth": 0.7, "axes.axisbelow": True, "svg.fonttype": "none",
        "svg.hashsalt": "openfoam-thermal-verification",
    })
    figure, axes = plt.subplots(1, 3, figsize=(12.2, 3.45), layout="constrained")
    radiation_slab(axes[0], thermal)
    cylinder(axes[1], cylinder_records[0])
    room(axes[2], enclosure)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    figure.savefig(args.output_dir / "verification-overview.png", dpi=215, facecolor="white")
    figure.savefig(args.output_dir / "verification-overview.svg", facecolor="white", metadata={"Date": None})


if __name__ == "__main__":
    main()
