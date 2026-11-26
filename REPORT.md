# Verification report

[Project home](README.md) · [Reproduction](docs/reproduce.md) · [Data and provenance](evidence/README.md)

## Question and method

**Can a repeatable OpenFOAM workflow verify basic thermal transport and flag a conservation error when the solver reaches its stopping criteria?** The verification combines finite-volume mesh and residual checks with independent analytical solutions, signed boundary fluxes, and a discrete energy budget. The published runs used OpenFOAM Foundation 13 patch 20260624 in an Ubuntu 24.04 LTS amd64 guest. The official case commit and package digest are in the [environment lock](environment/openfoam-lock.json).

Each case is staged in a fresh directory. The workflow records mesh quality with `checkMesh`, captures the solver residual history and samples native fields and integrated patch fluxes. Analytical comparisons use the actual cell centres. Conservation checks use signed fluxes and the simulated geometry. The [technical primer](docs/verification-primer.md) derives the references and explains the case dictionaries.

## 1. Conduction and surface radiation

The three thermal benchmarks isolate an isotropic slab with prescribed end temperatures, two solids joined at a perfectly bonded interface, and a slab losing heat by grey-surface radiation. The first two compare against Fourier conduction and series thermal resistances. The radiating slab balances conducted power with $\varepsilon\sigma A(T_s^4-T_\infty^4)$.

The study ran 12, 24 and 48 axial cells per solid region, with a fixed 2 × 2 transverse grid, and used emissivities 0, 0.2, 0.5, 0.8 and 1 for the radiating slab. **All 21 cases passed**. The largest absolute cell-temperature error was **2.17 × 10⁻⁸ K**, and the largest absolute net outward power over an individual region was **4.42 × 10⁻¹⁰ W**. The emissivity response and fine-grid agreement checks also passed.

| Case at 24 axial cells per region | OpenFOAM | Independent reference |
| --- | ---: | ---: |
| Homogeneous slab, cold-end power | 0.800000 W | 0.800000 W |
| Two-solid slab, interface temperature | 385.714286 K | 385.714286 K |
| Two-solid slab, cold-end power | 0.285714 W | 0.285714 W |
| Radiating slab at emissivity 0.8, surface temperature | 488.845242 K | 488.845242 K |
| Radiating slab at emissivity 0.8, outward power | 0.889238 W | 0.889238 W |

The steady temperature profiles are linear or piecewise linear on orthogonal meshes. Errors at this scale characterize implementation and solver agreement for these benchmarks. They provide little basis for estimating spatial order. During development, a mesh with one cell in each transverse direction failed an extended determinant check with all three directions active. The published 2 × 2 transverse cases retain the dimensions and adiabatic walls and make transverse uniformity checkable.

[All 21 cases](evidence/data/thermal_sweep.csv) · [Temperature profiles](evidence/data/thermal_profiles.csv)

## 2. Transient conjugate heat transfer

The official cooling-cylinder case was run for **7 s** at its official **0.01 s** time step. The fluid and solid meshes had **2,100** and **945** cells respectively, and both passed the extended mesh checks. The solid budget used the actual mesh volume, integrated heat leaving the solid, and a backward difference for storage consistent with the Euler time discretization.

| Quantity at 7 s | Value |
| --- | ---: |
| Volumetric heat supplied to solid | 19.59909 W |
| Heat leaving solid through interface | 18.51379 W |
| Rate of thermal energy storage in solid | 1.08527 W |
| Heat received by fluid through interface | 18.50662 W |
| Relative solid-energy imbalance | 1.53 × 10⁻⁶ |
| Relative interface heat mismatch | 3.87 × 10⁻⁴ |
| Difference in area-averaged interface temperatures | 3.3 × 10⁻⁵ K |
| Relative fluid mass imbalance | 7.51 × 10⁻⁹ |

The positive storage rate shows the cylinder is still heating at 7 s. The interface mismatch is the residual between the two separately integrated region powers. This check tests the implemented coupling over the observed interval. It leaves the time-step dependence of temperature and heat transfer open.

![Cylinder heat transfer and thermal energy storage rates over the first seven seconds](evidence/figures/cht/coolingCylinder2D-conservation.png)

The interface heat transfer grows as the rate of energy storage in the solid declines. The two separately integrated interface powers track each other throughout the run. [Endpoint](evidence/data/cht_endpoint.csv) · [Power history](evidence/data/cht_energy_history.csv)

## 3. Radiation closure after solver termination

A stock-resolution mesh of **104,000 cells** passed mesh checks and began its **60-direction** fvDOM solve. The end-to-end audit used a separate **1,192-cell, eight-direction** variant with the official geometry, boundary conditions and grey-media model. Both coarse runs use the same grid, directions and energy-imbalance gate.

| Coarse room run | Iteration | Final linear enthalpy residual | Relative wall-energy imbalance | 5% gate |
| --- | ---: | ---: | ---: | --- |
| Initial run, stock residual settings | 638 | 3.26 × 10⁻⁶ | **7.96%** | Fail |
| Continuation, tighter outer enthalpy criterion | 1,389 | 3.29 × 10⁻⁷ | **0.918%** | Pass |

The continuation restarted from iteration 638, reduced the outer enthalpy residual target from $10^{-3}$ to $10^{-4}$ and raised the iteration cap from 1,000 to 1,600. At the accepted endpoint, the box supplied **9.753 kW** and the other walls removed **9.664 kW** in total. The closure metric is the magnitude of the net wall power divided by the sum of positive wall powers. Additional iteration under the tighter stopping criterion improved closure for this coarse configuration. Spatial and angular convergence would require independent refinements.

![Signed wall powers and the decreasing net power during the coarse fvDOM continuation](evidence/figures/fvdom-continuation/hotRadiationRoomFvDOM-conservation.png)

[Room endpoints](evidence/data/radiation_endpoints.csv) · [Wall-power history](evidence/data/radiation_wall_history.csv)

## 4. Flow checks

| Official flow tutorial | Result |
| --- | --- |
| Backward-facing step | The stock run ended at iteration 287 with a relative inlet–outlet volume imbalance of **3.46 × 10⁻⁵**, above the **10⁻⁵** gate. The pressure restart used an absolute tolerance of 10⁻¹⁰ and a relative tolerance of 0. It passed after one further iteration, with equal and opposite flows at recorded precision. |
| Viscoelastic planar Poiseuille | The **3 s** window used the official **0.005 s** step and covers the first velocity overshoot. The maximum probe error over 600 samples was **0.09843 m/s**, and the maximum final profile error was **0.02307 m/s**. Both passed the **0.14752 m/s** gate against the independent transient solution. |

![Viscoelastic Poiseuille velocity profile and startup history compared with the analytical solution](evidence/figures/flow/planarPoiseuille-comparison.png)

[Backward-step endpoints](evidence/data/pitz_endpoints.csv) · [Channel probe series](evidence/data/poiseuille_probe.csv) · [Channel velocity profile](evidence/data/poiseuille_profile.csv)

## What the evidence supports

The slab and channel comparisons establish numerical agreement with analytical models on the tested configurations. The cylinder and room audits check conservation and physical consistency. The two failed initial audits show how an independent balance can identify a problem after solver termination. Predictions for a physical specimen would additionally require measurements and model validation, and discretization uncertainty requires dedicated refinement studies.

The [data index](evidence/README.md) links the numerical values and figure inputs. The [reproduction guide](docs/reproduce.md) identifies the commands and variant settings for each run.
