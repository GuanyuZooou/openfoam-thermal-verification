"""Generate three steady thermal verification cases for OpenFOAM Foundation 13."""

import argparse
import json
import math
from pathlib import Path


BENCHMARKS = ("conduction", "interface", "radiation")
SOLID_WIDTH_M = 0.02
TRANSVERSE_CELLS = 2
RHO_KG_M3 = 2000
CV_J_KG_K = 800
# Match the default rounded fundamental constants in the 20260624 source tag.
SIGMA_W_M2_K4 = 2 * math.pi**5 * (1.38065e-23)**4 / (
    15 * (6.62607e-34)**3 * (2.99792e8)**2
)


def region(name, left_m, right_m, kappa, nx, left_patch, right_patch):
    """Shared geometry and material metadata for a uniform one-block solid."""
    return {
        "name": name,
        "left_m": left_m,
        "right_m": right_m,
        "conductivity_W_m_K": kappa,
        "density_kg_m3": RHO_KG_M3,
        "cv_J_kg_K": CV_J_KG_K,
        "nx": nx,
        "ny": TRANSVERSE_CELLS,
        "nz": TRANSVERSE_CELLS,
        "left_patch": left_patch,
        "right_patch": right_patch,
    }


def benchmark_metadata(case, nx, emissivity=0.8):
    """Describe the case without creating files or evaluating its reference solution."""
    if case not in BENCHMARKS:
        raise ValueError(f"Unknown benchmark {case!r}")
    if isinstance(nx, bool) or not isinstance(nx, int) or nx < 2:
        raise ValueError("nx must be an integer of at least 2 cells per region")
    if not 0 <= emissivity <= 1:
        raise ValueError("Emissivity must be in [0, 1]")

    if case == "interface":
        regions = [
            region("leftSolid", 0, 0.04, 2, nx, "hot", "rightInterface"),
            region("rightSolid", 0.04, 0.1, 0.5, nx, "leftInterface", "cold"),
        ]
        final_time = 30 * nx
    elif case == "radiation":
        regions = [region(None, 0, 0.1, 2, nx, "hot", "radiating")]
        final_time = 40
    else:
        regions = [region(None, 0, 0.1, 2, nx, "hot", "cold")]
        final_time = 20

    return {
        "case": case,
        "hot_K": 600 if case == "radiation" else 400,
        "cold_K": None if case == "radiation" else 300,
        "ambient_K": 300 if case == "radiation" else None,
        "emissivity": emissivity if case == "radiation" else None,
        "area_m2": SOLID_WIDTH_M**2,
        "sigma_W_m2_K4": SIGMA_W_M2_K4,
        "final_time": final_time,
        "write_interval": final_time // 2,
        "regions": regions,
    }


def write_foam(path, body, field_class="dictionary"):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = f"""FoamFile
{{
    version     2.0;
    format      ascii;
    class       {field_class};
    object      {path.name};
}}

"""
    path.write_text(header + body, encoding="ascii", newline="\n")


def block_mesh(solid):
    left = solid["left_m"]
    right = solid["right_m"]
    width = SOLID_WIDTH_M
    left_type = "wall;"
    right_type = "wall;"
    if solid["name"] == "leftSolid":
        right_type = (
            "mappedWall;\n"
            "        neighbourRegion rightSolid;\n"
            "        neighbourPatch leftInterface;"
        )
    elif solid["name"] == "rightSolid":
        left_type = (
            "mappedWall;\n"
            "        neighbourRegion leftSolid;\n"
            "        neighbourPatch rightInterface;"
        )
    return f"""scale 1;

vertices
(
    ({left} 0 0)
    ({right} 0 0)
    ({right} {width} 0)
    ({left} {width} 0)
    ({left} 0 {width})
    ({right} 0 {width})
    ({right} {width} {width})
    ({left} {width} {width})
);

blocks
(
    hex (0 1 2 3 4 5 6 7) ({solid["nx"]} {solid["ny"]} {solid["nz"]}) simpleGrading (1 1 1)
);

boundary
(
    {solid["left_patch"]}
    {{
        type {left_type}
        faces ((0 4 7 3));
    }}
    {solid["right_patch"]}
    {{
        type {right_type}
        faces ((1 2 6 5));
    }}
    adiabatic
    {{
        type wall;
        faces ((0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7));
    }}
);
"""


def physical_properties(solid):
    return f"""thermoType
{{
    type            heSolidThermo;
    mixture         pureMixture;
    transport       constIsoSolid;
    thermo          eConst;
    equationOfState rhoConst;
    specie          specie;
    energy          sensibleInternalEnergy;
}}

mixture
{{
    specie
    {{
        nMoles      1;
        molWeight   27;
    }}
    transport
    {{
        kappa       {solid["conductivity_W_m_K"]};
    }}
    thermodynamics
    {{
        hf          0;
        Cv          {solid["cv_J_kg_K"]};
    }}
    equationOfState
    {{
        rho         {solid["density_kg_m3"]};
    }}
}}
"""


def patch_type(patch, meta):
    if patch == "hot":
        return f'type fixedValue;\n        value uniform {meta["hot_K"]};'
    if patch == "cold":
        return f'type fixedValue;\n        value uniform {meta["cold_K"]};'
    if patch == "radiating":
        return (
            f'type externalTemperature;\n        Ta constant {meta["ambient_K"]};\n'
            f'        emissivity {meta["emissivity"]:.17g};\n        value uniform 450;'
        )
    return "type coupledTemperature;\n        value uniform 350;"


def temperature_field(solid, meta):
    left_patch = solid["left_patch"]
    right_patch = solid["right_patch"]
    initial_K = 450 if meta["case"] == "radiation" else 350
    return f"""dimensions      [0 0 0 1 0 0 0];
internalField   uniform {initial_K};

boundaryField
{{
    {left_patch}
    {{
        {patch_type(left_patch, meta)}
    }}
    {right_patch}
    {{
        {patch_type(right_patch, meta)}
    }}
    adiabatic
    {{
        type zeroGradient;
    }}
}}
"""


FV_SCHEMES = """ddtSchemes
{
    default         steadyState;
}
gradSchemes
{
    default         Gauss linear;
}
divSchemes
{
    default         none;
}
laplacianSchemes
{
    default         Gauss linear orthogonal;
}
interpolationSchemes
{
    default         linear;
}
snGradSchemes
{
    default         orthogonal;
}
"""


FV_SOLUTION = """solvers
{
    "(e|eFinal)"
    {
        solver      PCG;
        preconditioner DIC;
        tolerance   1e-11;
        relTol      0;
    }
}
PIMPLE
{
    nOuterCorrectors           1;
    nNonOrthogonalCorrectors   0;
}
"""


def control_dict(meta):
    if meta["case"] == "interface":
        solver = """application     foamMultiRun;
regionSolvers
{
    leftSolid       solid;
    rightSolid      solid;
}"""
    else:
        solver = """application     foamRun;
solver          solid;"""
    return f"""{solver}

startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {meta["final_time"]};
deltaT          1;

writeControl    timeStep;
writeInterval   {meta["write_interval"]};
purgeWrite      0;
writeFormat     ascii;
writePrecision  12;
writeCompression off;
timeFormat      general;
timePrecision   9;
runTimeModifiable false;
"""


def functions_dict(regions):
    blocks = []
    for solid in regions:
        name = solid["name"]
        suffix = f"_{name}" if name else ""
        region_entry = f"\n    region          {name};" if name else ""
        blocks.append(
            f"""wallFlux{suffix}
{{
    type            wallHeatFlux;
    libs            ("libfieldFunctionObjects.so");{region_entry}
    executeAtStart  false;
    executeControl  writeTime;
    writeControl    writeTime;
}}

cellCentres{suffix}
{{
    type            writeCellCentres;
    libs            ("libfieldFunctionObjects.so");{region_entry}
    executeAtStart  false;
    executeControl  writeTime;
    writeControl    writeTime;
}}"""
        )
    return "\n\n".join(blocks) + "\n"


def generate(case, output, nx, emissivity=0.8):
    """Create a fresh standalone case and return its benchmark metadata."""
    meta = benchmark_metadata(case, nx, emissivity)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"Case output must be empty: {output}")

    write_foam(output / "system" / "controlDict", control_dict(meta))
    write_foam(output / "system" / "functions", functions_dict(meta["regions"]))
    if case == "interface":
        write_foam(
            output / "system" / "fvSolution",
            "PIMPLE\n{\n    nOuterCorrectors 1;\n    nEnergyCorrectors 1;\n}\n",
        )

    for solid in meta["regions"]:
        name = solid["name"] or ""
        system = output / "system" / name
        constant = output / "constant" / name
        initial = output / "0" / name
        write_foam(system / "blockMeshDict", block_mesh(solid))
        write_foam(system / "fvSchemes", FV_SCHEMES)
        write_foam(system / "fvSolution", FV_SOLUTION)
        write_foam(constant / "physicalProperties", physical_properties(solid))
        write_foam(initial / "T", temperature_field(solid, meta), "volScalarField")

    (output / "benchmark.json").write_text(
        json.dumps(meta, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=BENCHMARKS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nx", type=int, default=20, help="Axial cells per region")
    parser.add_argument("--emissivity", type=float, default=0.8, help="Radiation case only")
    args = parser.parse_args()
    try:
        generate(args.case, args.output, args.nx, args.emissivity)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
