# Verification evidence

These tables record the numerical results behind the [technical report](../REPORT.md). The simulations ran with OpenFOAM Foundation v13, package build 20260624, on Ubuntu 24.04 LTS. The public tables contain numerical values, case labels, and verification outcomes. The [source manifest](provenance.json) records each local run archive's SHA-256 and the exact member names read by the [evidence exporter](../scripts/export_public_evidence.py).

The [overview figure](figures/verification-overview.png) is generated directly from the slab sweep, cylinder endpoint, and room endpoints by [the plotting script](../scripts/plot_overview.py).

| Numerical question | Data and figures |
| --- | --- |
| Did the slabs match independent references? | [All 21 benchmark runs](data/thermal_sweep.csv), [axial profiles](data/thermal_profiles.csv), [fine-grid comparisons](data/thermal_fine_mesh_comparisons.csv), [mesh study](figures/thermal-sweep/thermal-mesh-study.png), and [emissivity sweep](figures/thermal-sweep/radiation-emissivity-sweep.png). |
| Did the backward-facing step balance volume flow? | [Original and tighter-pressure endpoints](data/pitz_endpoints.csv), [inlet and outlet histories](data/pitz_flux_history.csv), and [stock conservation plot](figures/flow/pitzDailySteady-conservation.png). |
| Did viscoelastic Poiseuille flow reproduce the early transient? | [Probe history](data/poiseuille_probe.csv), [final velocity profile](data/poiseuille_profile.csv), [endpoint summary](data/poiseuille_endpoint.csv), and [modal comparison](figures/flow/planarPoiseuille-comparison.png). |
| Where did the cylinder's heat go? | [Transient power budget](data/cht_energy_history.csv), [7 s endpoint](data/cht_endpoint.csv), and [power curves](figures/cht/coolingCylinder2D-conservation.png). |
| Did the radiation room close its steady energy budget? | [Startup and coarse-run endpoints](data/radiation_endpoints.csv), [signed wall-power histories](data/radiation_wall_history.csv), and the [initial](figures/fvdom/hotRadiationRoomFvDOM-conservation.png) and [continued](figures/fvdom-continuation/hotRadiationRoomFvDOM-conservation.png) wall-power plots. |

The [pass and fail flags](data/checks.csv) preserve every archived verification gate for the selected runs. The stock full-resolution radiation case has a mesh result and the status `incomplete`. Empty fields indicate unavailable or inapplicable measurements. A reported zero records equality at the precision written by the corresponding native table.

## Reading the numbers

- The slab sweep comprises 3 conduction runs, 3 interface runs, and 15 radiating slab runs. `axial_cells` is the axial count per region. The 24-to-48 cell comparisons hold the physics and transverse subdivision fixed. Slab power is positive out of the cold or radiating face.
- Step fluxes use patch-outward signs. Relative imbalance is the absolute sum of inlet and outlet volume fluxes divided by the prescribed inlet magnitude. The acceptance value is $10^{-5}$.
- The Poiseuille probe history has 600 saved updates and an initial reference row. The row-wise velocity error is the measured value minus the modal reference.
- In the cylinder history, the two plotted interface powers are positive out of the solid and into the fluid, respectively. Thermal storage is the archived solid density, heat capacity, and region volume multiplied by the backward difference of the volume-averaged temperature. The first row has no previous saved temperature, so its storage and closure fields are empty.
- In the radiation wall history, positive powers enter the gas. Relative imbalance is the absolute sum of the wall powers divided by the sum of positive powers. The same 5% gate applies to the initial and continued coarse runs.

The independent [analytical profiles](analytical/analytical_profiles.csv) and [analytical radiation sweep](analytical/analytical_radiation.csv) were generated with the runner's `references` command. See the [reproduction guide](../docs/reproduce.md) for the pinned package and run commands.

To regenerate the public tables from the original named archives in a fresh directory, run the evidence exporter.

```bash
python3 scripts/export_public_evidence.py /path/to/local/run-archives --output rebuilt-evidence
```
