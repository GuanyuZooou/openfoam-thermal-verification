# When can I trust a heat-transfer simulation?

English · [简体中文](README.zh-CN.md)

My research background is in finite-element modelling of heat transfer in materials. I wanted to bring the same habit of checking models against independent evidence to OpenFOAM and cell-centred finite volumes, where heat and mass fluxes can be tracked across cell faces. I set out to check whether a computed result agreed with an analytical solution and whether a coupled system accounted for the heat or mass it received.

The solver stopped in a coarse radiating room with **7.96%** wall-energy imbalance, above the **5%** acceptance limit. Continuing from the saved state with a tighter enthalpy stopping criterion reduced it to **0.918%** on the same grid and angular quadrature. [Inspect the two runs](#room) · [Open the illustrated case study](https://guanyuzooou.github.io/openfoam-thermal-verification/)

<a id="room"></a>

## Why did the radiating room fail after the solver stopped?

The coarse room model uses the finite-volume discrete ordinates method (fvDOM) for radiation through a participating medium. With the stock stopping settings, it stopped at iteration 638. The audit summed the signed wall powers and divided the magnitude of the net power by the sum of positive wall powers. The resulting **7.96%** exceeded the **5%** limit even though the stopping criterion had been met. Equation residuals track the numerical solve, while the wall budget independently checks the power entering and leaving the enclosure.

The follow-up restarted from iteration 638 with the outer enthalpy residual target tightened from **10⁻³ to 10⁻⁴** and the iteration cap raised from **1,000 to 1,600**. At iteration **1,389**, the wall imbalance was **0.918%**. Both runs used **1,192 cells and eight radiation directions**. [Endpoint data](evidence/data/radiation_endpoints.csv) · [Signed wall-power history](evidence/data/radiation_wall_history.csv) · [Continuation plot](evidence/figures/fvdom-continuation/hotRadiationRoomFvDOM-conservation.png)

## How did the backward-facing step expose a second conservation issue?

At iteration 287 the stock case left a relative inlet–outlet volume imbalance of **3.46 × 10⁻⁵**, above the **10⁻⁵** limit. The audit summed the two signed patch flows and normalized the magnitude by the prescribed inlet flow. Restarting with a pressure solver absolute tolerance of **10⁻¹⁰** and relative tolerance of **0** passed the same check after one further iteration. The flows were equal and opposite at the recorded precision. [Endpoints](evidence/data/pitz_endpoints.csv) · [Flow history](evidence/data/pitz_flux_history.csv)

## How do I check conduction and surface radiation?

Three steady slab models isolate homogeneous conduction, conduction across a perfectly bonded two-solid interface, and conduction with heat loss from a grey radiating surface. The independent references use Fourier’s law, thermal resistances in series, and a balance between conducted power and Stefan–Boltzmann surface power, respectively. **All 21** runs in the mesh and emissivity sweep passed. The largest absolute cell-temperature error was **2.17 × 10⁻⁸ K** for these idealized slabs with linear or piecewise-linear profiles on orthogonal grids. [Sweep data](evidence/data/thermal_sweep.csv) · [Emissivity response](evidence/figures/thermal-sweep/radiation-emissivity-sweep.png) · [Reference derivations](docs/verification-primer.md)

## Where does the heat go in a transient fluid–solid model?

At **7 s** in the conjugate heat transfer case, the heat source supplied **19.60 W** to the solid cylinder. **18.51 W** left the solid through the fluid–solid interface and the solid was still storing thermal energy at **1.09 W**. The storage rate used the simulated solid volume and a backward temperature difference consistent with the Euler time discretization. The relative solid-energy imbalance was **1.53 × 10⁻⁶**. The heat received by the fluid was integrated separately to check the interface. [Endpoint](evidence/data/cht_endpoint.csv) · [Power history](evidence/data/cht_energy_history.csv) · [Heat-budget plot](evidence/figures/cht/coolingCylinder2D-conservation.png)

## A workflow I can reuse

**Define the physical problem → derive an independent reference or budget → set acceptance criteria → run and record → check mesh, residuals, fields and balances → diagnose a failed check → adjust and recheck → archive the evidence.**

The version lock identifies the OpenFOAM package and upstream tutorial revision. The Python runner stages each case, captures solver diagnostics and records the acceptance checks in `verification.json`. The public CSVs come from the archived runs identified by SHA-256 and member path in the source manifest. The initial run and each follow-up have separate records, so a reader can trace the settings and apply the same checks. [Environment lock](environment/openfoam-lock.json) · [Python runner](scripts/run.py) · [Evidence and provenance](evidence/README.md)

## What the evidence supports

- **Numerical verification.** The slabs and the [first 3 s of viscoelastic Poiseuille flow](evidence/data/poiseuille_endpoint.csv) check agreement with independent solutions for specified mathematical models. The very small slab errors apply to these idealized tests. Predictive accuracy for more complex models requires separate evidence.
- **Physical consistency.** The cylinder, step and room audits check the balances for the recorded conditions. The cylinder used the official **0.01 s** time step. The **104,000-cell, 60-direction** room was checked through mesh generation and solver startup. Spatial mesh convergence and angular convergence for the room, and time-step sensitivity for the transient cases, remain open.
- **Experimental validation.** Comparison with physical measurements remains outstanding.

## My role and how I used AI

I initiated and scoped the study from my finite-element background. I specified the progression from official CFD cases to heat transfer, the need for a pinned and reproducible environment, and the requirement to check analytical agreement and conservation before accepting a result. I directed the public release and asked that readers be able to inspect the engineering decisions and evidence.

I used Codex as a technical assistant. It proposed and implemented case variants and solver changes, wrote the Python runner, diagnostics and plotting code, ran the cases in the pinned Ubuntu guest, and carried out the documented numerical and publication checks. The official flow, cylinder and room cases and the solver come from the OpenFOAM Foundation. [Third-party attribution](THIRD_PARTY.md)

## Inspect or reproduce

[Technical report](REPORT.md) · [Reproduction guide](docs/reproduce.md) · [Data, figures and provenance](evidence/README.md)

To run one analytical benchmark, use the pinned **OpenFOAM Foundation 13 patch 20260624** environment on Ubuntu 24.04 LTS amd64.

```bash
source /opt/openfoam13/etc/bashrc
python3 scripts/run.py preflight
python3 scripts/run.py run conduction --output runs/conduction
```

The reproduction guide covers the full sweep, the scoped tutorial runs and both restarts. The figure sources and CSVs can also be inspected directly on GitHub.
