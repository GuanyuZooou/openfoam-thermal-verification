# Third-party sources

## OpenFOAM Foundation

The workflow uses OpenFOAM Foundation 13 as an external runtime. The tested Debian package is `openfoam13=20260624` on Ubuntu 24.04 LTS (`noble`, `amd64`). The version, source commit and package SHA-256 are pinned in [`environment/openfoam-lock.json`](environment/openfoam-lock.json). OpenFOAM and its upstream sources are distributed under the terms documented by the Foundation. [OpenFOAM license](https://openfoam.org/licence/) · [Pinned source and license](https://github.com/OpenFOAM/OpenFOAM-13/blob/18870c24d21c6b982e2cdec27b2f59738cca5f90/COPYING) · [Foundation installation instructions](https://openfoam.org/download/13-ubuntu/)

The official tutorial inputs are supplied by the installed OpenFOAM package. The runner reads them from `$FOAM_TUTORIALS` and stages working copies under the requested local output directory. The public repository contains the project scripts, reference calculations and selected run-derived evidence. The upstream solver binaries and tutorial case trees are external dependencies.

| Upstream tutorial | Use in this workflow |
| --- | --- |
| [`pitzDailySteady`](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/incompressibleFluid/pitzDailySteady) | Inlet and outlet flow balance, with a follow-up using a tighter pressure tolerance. |
| [`planarPoiseuille`](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/incompressibleFluid/planarPoiseuille) | Startup velocity compared with an independent solution of the viscoelastic half-gap problem. |
| [`coolingCylinder2D`](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/multiRegion/CHT/coolingCylinder2D) | Multi-region mass, interface and transient solid-energy checks. |
| [`hotRadiationRoomFvDOM`](https://github.com/OpenFOAM/OpenFOAM-13/tree/18870c24d21c6b982e2cdec27b2f59738cca5f90/tutorials/fluid/hotRadiationRoomFvDOM) | Enclosure power checks and a deliberately coarse study with a continued solve. |

Generated working cases and raw archives may contain upstream files. If you distribute those files, follow the applicable upstream license, retain copyright notices and identify any changes. [Pinned upstream license text](https://github.com/OpenFOAM/OpenFOAM-13/blob/18870c24d21c6b982e2cdec27b2f59738cca5f90/COPYING)

## Python plotting dependency

Figure generation uses the separately installed Matplotlib dependency pinned in [`requirements-plot.txt`](requirements-plot.txt). [Matplotlib license](https://matplotlib.org/stable/project/license.html)

## Project material

This page attributes dependencies. Licensing for original repository material is a separate decision for its publisher.
