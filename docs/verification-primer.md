# Numerical verification in OpenFOAM Foundation 13

This primer follows the project from a turbulent backward-facing step to thermal resistance networks and surface radiation. The numerical values below are analytical references. The run reports give the measured fields, numerical errors, and check outcomes for each completed case.

## From finite elements to cell-centred finite volumes

The OpenFOAM cases here store primary fields at cell centres. Integrating the conservation law over cell $P$ and applying Gauss's theorem turns transport into a sum of oriented face fluxes. For an isotropic solid with constant properties, the governing equation is

$$
\rho c_p\frac{\partial T}{\partial t} = \nabla\cdot(k\nabla T)+\dot q''' .
$$

An orthogonal internal face shared by cells $P$ and $N$ has an outward conductive power from $P$ of approximately $k_f A_f(T_P-T_N)/d_{PN}$. That same power enters $N$, giving local conservation by assembly. In a Galerkin finite element implementation the analogous conservation statement comes from the weak form and its test functions. In these cases the practical choices are the face interpolation, the face-normal gradient, the boundary face relation, and the linear solver. Non-orthogonal meshes require attention to the gradient correction. [OpenFOAM v13 numerical schemes](https://doc.cfd.direct/openfoam/user-guide-v13/fvschemes)

| Location | Role |
| --- | --- |
| `0/` | Initial or starting values and patch conditions for the solved fields. |
| `constant/` | Model and material dictionaries, and the generated mesh in `polyMesh/`. Multi-region cases hold separate meshes and material data for each region. |
| `system/blockMeshDict` | Coordinates, blocks, subdivision counts, grading, and patch construction for a block mesh. |
| `system/fvSchemes` | Time, divergence, gradient, interpolation, and Laplacian discretisations. |
| `system/fvSolution` | Equation solver, preconditioner, tolerances, relaxation, and pressure–velocity or outer-coupling controls. |
| `system/controlDict` | Solver selection, iteration or time controls, output cadence, and function objects. |
| Numeric time directories, `postProcessing/`, and solver logs | Written fields, derived quantities, and convergence evidence. A steady calculation can use time labels as iteration counters. |

For multiple regions, look for the separate field, model, and numerical dictionaries beneath the corresponding region names. The `solid` module solves an energy equation and converts the solved energy variable to temperature. Follow the energy field used by the case when inspecting the linear-solver log. [OpenFOAM v13 case structure](https://doc.cfd.direct/openfoam/user-guide-v13/case-file-structure) · [OpenFOAM v13 solid module](https://cpp.openfoam.org/v13/classFoam_1_1solvers_1_1solid.html)

## How to read a run

1. Check the geometry, units, patches, and mesh before solving. Retain `checkMesh` for every region and review topology, cell volumes, non-orthogonality, and skewness alongside the intended cell count. Check that the two sides of each interface cover the same physical area.
2. Read initial and final linear residuals, solver iterations, and outer iterations. A small final linear residual measures how closely that linear system was solved. Watch the initial residual and the quantities of interest over successive outer iterations to assess whether the coupled solution has settled. [OpenFOAM v13 solution controls](https://doc.cfd.direct/openfoam/user-guide-v13/fvsolution)
3. Check conservation using signed integrated patch powers or fluxes, with consistent normals and units. For a steady solid, the sum of outward powers equals the integrated volumetric heat source. In a transient balance add the rate of change of stored thermal energy to the outward power sum. The two sides of an internal interface have opposite outward normals, so their powers should sum to zero in source-free contact. The v13 `wallHeatFlux` function object reports integrated power in W and uses an inward-positive convention for conductive transfer. Apply the appropriate sign conversion if using its output as an outward power. If the region registers `qr`, the function object also includes a radiative contribution. [OpenFOAM v13 wallHeatFlux source](https://cpp.openfoam.org/v13/wallHeatFlux_8C_source.html)
4. Compare numerical temperatures at consistent physical locations and inspect flux and temperature errors separately. Use coupled patch values for an interface-temperature comparison and cell values for profiles. Report temperature errors in K or divide by the imposed temperature difference. Report flux errors against the analytical flux or a representative inlet or wall flux. A zero reference calls for an absolute error or a nonzero physical scale.
5. Use systematic refinement to assess sensitivity. Change the cell size while holding geometry, boundary conditions, physics, and convergence controls fixed. Use three grids with a common refinement ratio before estimating an observed order. Repeat time-step refinement independently for transient models. A steady linear temperature profile on an orthogonal mesh is a useful implementation check and may sit at the solver tolerance on every grid. In that regime an estimated convergence order has little meaning.

Analytical comparison verifies a specified mathematical model. Validation against physical measurements additionally requires experimental data, boundary conditions, uncertainties, and an explicit comparison metric. The educational cases here establish verification and physical consistency within their stated assumptions.

## 1. Official backward-facing step

`incompressibleFluid/pitzDailySteady` solves steady incompressible flow through a sudden expansion. In RANS form, mass conservation is $\nabla\cdot\mathbf U=0$, and mean momentum balances convective inertia, the gradient of kinematic pressure, and molecular plus modelled turbulent stress. The official case uses the steady-state time scheme and SIMPLEC pressure–velocity coupling. The mesh resolves the expansion and the near-wall region where the solution separates. [OpenFOAM v13 backward-facing-step guide](https://doc.cfd.direct/openfoam/user-guide-v13/backwardstep) · [OpenFOAM 13.20260624 pitzDailySteady inputs](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/incompressibleFluid/pitzDailySteady)

Inspect the final pressure and velocity solves, signed inlet and outlet volumetric fluxes, and reverse streamwise velocity. The nominal inlet flux magnitude is $10\ \mathrm{m/s}\times(25.4\ \mathrm{mm})(1\ \mathrm{mm})=2.54\times 10^{-4}\ \mathrm{m^3/s}$. In the v13 `surfaceFieldValue` function object, summing the face field `phi` on a boundary patch gives the integrated flux with outward normals. A negative minimum streamwise velocity is a qualitative reverse-flow check. A velocity map can locate the separated region. Quantitative reattachment length depends on the flow model, near-wall resolution, and the extraction method. [OpenFOAM v13 surfaceFieldValue](https://cpp.openfoam.org/v13/classFoam_1_1functionObjects_1_1fieldValues_1_1surfaceFieldValue.html)

### Transient planar Poiseuille flow

The pinned `incompressibleFluid/planarPoiseuille` tutorial accelerates a viscoelastic fluid from rest in a periodic channel. The modeled half-gap runs from the symmetry plane to the no-slip wall. For fully developed shear, the axial momentum and polymer shear-stress equations reduce to

$$
\partial_t u=\nu_s\partial_{yy}u+\partial_y\tau_{xy}+g,\qquad
\tau_{xy}+\lambda\partial_t\tau_{xy}=\nu_p\partial_y u.
$$

Here $\tau_{xy}$ is the kinematic polymer stress, $\nu_s$ and $\nu_p$ are solvent and polymer contributions, and $g$ is the prescribed acceleration. The steady limit has viscosity $\nu_s+\nu_p$, and the transient adds damped modal evolution. Compare velocity at actual mesh cell centres and at an interior probe over time. The periodic patch fluxes should cancel, with zero normal flow through the wall and symmetry plane. The `wall` group in `0/U` supplies the no-slip field condition to the mesh patch named `walls`. [Pinned Poiseuille tutorial and Waters–King validation files](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/incompressibleFluid/planarPoiseuille)

## 2. Homogeneous conduction

The slab length is $L=0.10\ \mathrm{m}$, conductivity is $k=2\ \mathrm{W/(m\,K)}$, and end-face area is $A=(0.02\ \mathrm{m})^2$. The hot end at $x=0$ is held at 400 K, the cold end at $x=L$ at 300 K, and the lateral walls are adiabatic. Under these conditions the steady solution is linear.

$$
T(x)=T_h-(T_h-T_c)\frac{x}{L},\qquad
q''=\frac{k(T_h-T_c)}{L}=2000\ \mathrm{W/m^2},\qquad
Q=Aq''=0.800\ \mathrm{W}.
$$

With outward normals the hot end has $-Q$ and the cold end $+Q$. Check the cell profile, each boundary flux, and total closure. The lateral zero-gradient boundary represents insulation for the isotropic material. These meshes retain three active directions and use two cells in each transverse direction. A test mesh with only one cell in each transverse direction failed the extended cell determinant check. The 2 × 2 mesh supports the explicit insulating walls and lets the code verify transverse uniformity. The audit compares every cell with the reference at its own centre and plots cross-section means. All three slab cases use the steady-state scheme and the orthogonal Gauss Laplacian on a block mesh aligned with the heat flow. Preconditioned conjugate gradients solve the diffusive energy system for each region, and the outer iterations update the mapped interface or radiating-wall condition.

## 3. Conjugate heat transfer

In a fluid with negligible pressure work and viscous heating, constant-property thermal transport takes the form $\rho c_p(\partial_t T+\mathbf U\cdot\nabla T)=\nabla\cdot(k_\mathrm{eff}\nabla T)+\dot q'''$. The fluid module may solve a more complete thermodynamic energy equation. A solid region conducts heat and its fluid neighbour can both conduct and advect it. At a perfect contact the temperature is continuous and the two outward normal heat fluxes cancel. The region solver and `coupledTemperature` conditions exchange thermal data on the mapped patch pair. [OpenFOAM v13 coupledTemperature source](https://cpp.openfoam.org/v13/coupledTemperatureFvPatchScalarField_8H_source.html)

### Official forced fluid–solid tutorial

`multiRegion/CHT/coolingCylinder2D` splits an initially unified mesh into a water-like fluid and a copper-like cylinder. Both start at 297 K. The inlet is fixed at 0.1 m/s and 297 K, and the pressure outlet uses 297 K for possible thermal backflow. The channel sides are slip and adiabatic. The cylinder is no-slip on the fluid side and has `coupledTemperature` on both sides. Its volumetric source is $5\times10^7\ \mathrm{W/m^3}$. The nominal cylinder radius and model thickness are both 5 mm, giving about 19.635 W of input. Use the generated solid mesh volume for the discrete source power. [OpenFOAM 13.20260624 coolingCylinder2D inputs](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/multiRegion/CHT/coolingCylinder2D)

The tutorial uses first-order Euler time integration, a 0.01 s step and a 20 s end time. Check the fluid mass-flow closure and the expected inlet mass flow of approximately $0.03993\ \mathrm{kg/s}$. Inspect the mapped wall temperatures and the opposite signed interface powers. The heat source should raise the cylinder temperature above its initial value and drive heat from solid to fluid. For the solid at step $n$, evaluate outward wall power plus $\rho_s C_v V_s(\bar T_n-\bar T_{n-1})/\Delta t$ and compare with $\dot q'''V_s$. Use consecutive steps for the discrete Euler balance. A difference over the official 0.1 s write interval estimates storage over that interval.

The full fluid balance includes enthalpy transported through the inlet and outlet, conductive boundary flux, and transient storage. If pressure work and kinetic-energy changes are small, $\dot m c_p(T_\mathrm{out}-T_\mathrm{in})$ gives a calorimetric check with mass-flow-weighted bulk temperatures. Check the storage term before comparing the heat removed directly to the heat source. Short runs test coupling and early heating, while time-step and mesh refinement quantify sensitivity of the transient predictions.

### Analytical two-solid interface

The same mapped thermal boundary is isolated in a two-solid slab. From hot to cold the lengths are 0.04 m and 0.06 m, with conductivities of 2 and 0.5 W/(m K). The imposed temperatures and cross-section are those of homogeneous conduction. The areal resistances are $R_1''=L_1/k_1$ and $R_2''=L_2/k_2$.

$$
q''=\frac{T_h-T_c}{R_1''+R_2''}=714.285714\ \mathrm{W/m^2},\qquad
T_i=T_h-q''R_1''=385.714286\ \mathrm{K}.
$$

The reference power is $0.285714\ \mathrm W$. On the hot side $T=T_h-q''x/k_1$. On the cold side $T=T_i-q''(x-L_1)/k_2$. Verify both slopes, both copies of the interface temperature, the signed interface power on each side, and global closure. The two-solid benchmark exercises the mapping and conduction resistance without an advective term. The official forced-flow tutorial extends that check to the coupled fluid and solid equations.

## 4. Conduction with surface radiation

### Analytical radiating slab

In the homogeneous slab set the hot face to 600 K and let the opposite face exchange heat with a large isothermal enclosure at $T_a=300\ \mathrm K$. The outer surface is diffuse grey with prescribed emissivity. The v13 `externalTemperature` condition uses the factorisation $T_s^4-T_a^4=(T_s-T_a)(T_s+T_a)(T_s^2+T_a^2)$ for the radiative term. Temperatures in this law are absolute. [OpenFOAM v13 externalTemperature source](https://cpp.openfoam.org/v13/externalTemperatureFvPatchScalarField_8C_source.html)

$$
\frac{k}{L}(T_h-T_s)=\varepsilon\sigma(T_s^4-T_a^4).
$$

The decreasing conduction term and increasing radiation term give a unique surface-temperature root between 300 K and 600 K for positive emissivity. At $\varepsilon=0.8$ the reference is $T_s\approx 488.845\ \mathrm{K}$, $q''\approx 2223.095\ \mathrm{W/m^2}$, and $Q\approx0.889238\ \mathrm{W}$ using the Stefan–Boltzmann constant from the pinned release. Compare the computed surface temperature to the independent root and the computed conductive power to radiative power evaluated from the computed surface temperature. The first check tests agreement with the reference solution and the second tests the boundary energy balance. The benchmark covers prescribed-enclosure surface exchange. Participating-media transport and general enclosure view factors require their own benchmarks.

### Official participating-media tutorial

`fluid/hotRadiationRoomFvDOM` uses finite-volume discrete ordinates to solve the grey, non-scattering radiative transfer equation along discrete directions $\mathbf s$. Each ray transports intensity $I$ through a medium with absorption coefficient $\kappa$ and local blackbody intensity $I_b=\sigma T^4/\pi$.

$$
\mathbf s\cdot\nabla I=\kappa(I_b-I),\qquad
G=\int_{4\pi}I\,d\Omega,\qquad
S_\mathrm{rad}=\kappa(G-4\sigma T^4).
$$

The 500 K box heats the closed room. The floor and ceiling are held at 300 K and the remaining walls have zero conductive temperature gradient. All walls emit and absorb as black surfaces in the radiation calculation. The default settings give 60 directions for the 3D mesh and update the radiation solve every 10 flow iterations. Inspect the ray and fluid-energy residuals, the hot box's net heat input, and the signed total wall powers at a settled iteration. With the room closed and the steady equations selected, the signed total wall heat powers should sum to zero. Increase angular resolution independently of mesh resolution when examining discretisation sensitivity. [OpenFOAM 13.20260624 hotRadiationRoomFvDOM inputs](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/fluid/hotRadiationRoomFvDOM) · [OpenFOAM v13 fvDOM source](https://cpp.openfoam.org/v13/fvDOM_8C_source.html)

## 5. Parameter studies

Treat each run as one deterministic combination of model inputs, mesh, and solver settings. Keep the exact parameter values and units, case inputs, solver and mesh logs, OpenFOAM version, and extracted metrics associated with the same run. Repeat the physical and numerical checks for every combination before interpreting trends. In the radiation balance, higher emissivity increases heat loss and lowers the free-surface temperature at fixed hot-face and enclosure temperatures. The insulating limit at zero emissivity has $T_s=T_h$ and $Q=0$, so an absolute power tolerance is appropriate there. Plot computed and analytical values at the same design points, and inspect the signed balance and errors alongside the trend.
