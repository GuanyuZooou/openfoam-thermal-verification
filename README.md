# OpenFOAM Thermal Verification

**Finite-volume benchmarks for heat conduction, fluid–solid heat transfer, and radiation.** This project uses OpenFOAM Foundation 13 and Python to check a simulation against an independent solution or a conservation budget, then records the evidence behind each pass or failure.

[Technical report](REPORT.md) · [Reproduce the runs](docs/reproduce.md) · [Data and provenance](evidence/README.md)

## What the project tests

Can the same workflow check a slab against Fourier’s law, account for energy stored in a transient solid, and detect a radiative enclosure that stops iterating with a heat imbalance? The study progresses from official CFD cases to three analytical thermal benchmarks and two coupled heat-transfer tutorials. The runner checks the mesh, captures solver residuals, and applies the physical checks separately.

![Three panels showing analytical and computed radiating slab power, the solid heat budget at 7 seconds, and the coarse enclosure energy imbalance before and after continuation](evidence/figures/verification-overview.png)

*The left panel compares radiating-slab power at the five tested emissivities on the finest axial grid. The centre panel shows the cylinder’s heat transfer and thermal storage rates at 7 s. The right panel shows wall-energy imbalance on the same coarse enclosure grid before and after continuation.*

| Study | Measured result |
| --- | --- |
| Steady slab benchmarks | **21 of 21** conduction, bonded-interface and surface-radiation runs passed. The largest cell-temperature error was **2.17 × 10⁻⁸ K** within these idealized benchmarks. |
| Transient conjugate heat transfer | At **7 s**, **18.51 W** left the solid and its thermal storage rate was **1.09 W**, against **19.60 W** of volumetric heating. Relative solid-energy imbalance was **1.53 × 10⁻⁶**. |
| Participating-media radiation | The coarse fvDOM run stopped at **7.96%** wall-energy imbalance. Continuing on the same grid and angular quadrature reduced it to **0.918%**, below the **5%** gate. |

The report also records an official backward-step run that missed the volume-balance gate and passed after a tighter pressure solve, plus an analytical comparison for the first 3 s of viscoelastic Poiseuille flow.

## Reproduce a benchmark

The [environment lock](environment/openfoam-lock.json) pins **OpenFOAM Foundation 13 patch 20260624** on Ubuntu 24.04 LTS amd64. After installation, this runs one analytical case and writes a machine-readable verdict.

~~~bash
source /opt/openfoam13/etc/bashrc
python3 scripts/run.py preflight
python3 scripts/run.py run conduction --output runs/conduction
~~~

The [reproduction guide](docs/reproduce.md) covers the full sweep, scoped tutorial runs, and the two restart checks. The [data directory](evidence/) contains the published numerical tables and figures.

## Scope

The thermal slabs are analytical verification problems. The cylinder uses the official time step over a 7 s window, and the accepted enclosure result is for **1,192 cells and eight radiation directions**. The full-resolution enclosure was checked through mesh generation and solver startup. Experimental validation, transient time-step convergence, and enclosure spatial and angular convergence remain open.
