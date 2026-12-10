import io
import os
import tempfile
import zipfile

import cadquery as cq
import numpy as np

from .builder import BuildResult


def build_ascii_stl(regions: list[tuple[str, np.ndarray, np.ndarray]]) -> bytes:
    """Writes one or more named OpenFOAM solid patches into a single ASCII STL byte buffer."""
    lines: list[str] = []
    for patch_name, verts, tris in regions:
        v0 = verts[tris[:, 0]]
        v1 = verts[tris[:, 1]]
        v2 = verts[tris[:, 2]]
        normals = np.cross(v1 - v0, v2 - v0)
        mags = np.linalg.norm(normals, axis=1)
        valid = mags > 1e-18

        normals = normals[valid] / mags[valid, None]
        v0, v1, v2 = v0[valid], v1[valid], v2[valid]

        lines.append(f"solid {patch_name}\n")
        for n, p0, p1, p2 in zip(normals, v0, v1, v2):
            lines.append(
                f"  facet normal {n[0]:.7e} {n[1]:.7e} {n[2]:.7e}\n"
                f"    outer loop\n"
                f"      vertex {p0[0]:.7e} {p0[1]:.7e} {p0[2]:.7e}\n"
                f"      vertex {p1[0]:.7e} {p1[1]:.7e} {p1[2]:.7e}\n"
                f"      vertex {p2[0]:.7e} {p2[1]:.7e} {p2[2]:.7e}\n"
                f"    endloop\n"
                f"  endfacet\n"
            )
        lines.append(f"endsolid {patch_name}\n")

    return "".join(lines).encode("ascii")


def generate_block_mesh_dict(meta: dict, cells_per_diameter: int = 24) -> str:
    b = meta["block_bounds"]
    dx = b["xmax"] - b["xmin"]
    dz = b["zmax"] - b["zmin"]
    nx = max(12, int(round(cells_per_diameter * 1.15)))
    nz = max(12, int(round(nx * (dz / dx))))

    return f"""FoamFile
{{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      blockMeshDict;
}}

scale 1;

vertices
(
    ({b['xmin']:.6f} {b['ymin']:.6f} {b['zmin']:.6f})
    ({b['xmax']:.6f} {b['ymin']:.6f} {b['zmin']:.6f})
    ({b['xmax']:.6f} {b['ymax']:.6f} {b['zmin']:.6f})
    ({b['xmin']:.6f} {b['ymax']:.6f} {b['zmin']:.6f})
    ({b['xmin']:.6f} {b['ymin']:.6f} {b['zmax']:.6f})
    ({b['xmax']:.6f} {b['ymin']:.6f} {b['zmax']:.6f})
    ({b['xmax']:.6f} {b['ymax']:.6f} {b['zmax']:.6f})
    ({b['xmin']:.6f} {b['ymax']:.6f} {b['zmax']:.6f})
);

blocks
(
    hex (0 1 2 3 4 5 6 7) ({nx} {nx} {nz}) simpleGrading (1 1 1)
);

edges ();

boundary
(
    backgroundWall
    {{
        type patch;
        faces
        (
            (3 7 6 2)
            (0 4 7 3)
            (2 6 5 1)
            (1 5 4 0)
            (0 3 2 1)
            (4 5 6 7)
        );
    }}
);

mergePatchPairs ();
"""


def generate_surface_feature_extract_dict(has_baffles: bool, has_shaft: bool) -> str:
    stls = ["vessel.stl", "impeller.stl"]
    if has_shaft:
        stls.append("shaft.stl")
    if has_baffles:
        stls.append("baffles.stl")

    entries = []
    for stl in stls:
        entries.append(
            f"""{stl}
{{
    extractionMethod    extractFromSurface;
    extractFromSurfaceCoeffs
    {{
        includedAngle   150;
    }}
    writeObj            no;
}}"""
        )

    body = "\n\n".join(entries)
    return f"""FoamFile
{{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      surfaceFeatureExtractDict;
}}

{body}
"""


def generate_snappy_snippet(meta: dict) -> str:
    lx, ly, lz = meta["location_in_mesh"]
    shaft_geom = (
        "    shaft.stl       { type triSurfaceMesh; name shaft; }\n"
        if meta["has_shaft"]
        else ""
    )
    baffle_geom = (
        "    baffles.stl     { type triSurfaceMesh; name baffles; }\n"
        if meta["has_baffles"]
        else ""
    )
    return f"""// Key geometry & cellZone blocks for system/snappyHexMeshDict
geometry
{{
    vessel.stl
    {{
        type triSurfaceMesh;
        name vessel;
        regions
        {{
            vesselWall    {{ name vesselWall; }}
            liquidSurface {{ name liquidSurface; }}
        }}
    }}
    impeller.stl    {{ type triSurfaceMesh; name impeller; }}
{shaft_geom}{baffle_geom}    rotatingZone.stl {{ type triSurfaceMesh; name rotatingZone; }}
}};

// Inside castellatedMeshControls:
locationInMesh ({lx:.6f} {ly:.6f} {lz:.6f});

// Assign MRF cellZone inside refinementSurfaces:
rotatingZone
{{
    level (2 2);
    cellZone MRFZone;
    faceZone MRFZoneFaces;
    cellZoneInside inside;
}}
"""


def build_openfoam_zip(result: BuildResult, include_step: bool = False) -> bytes:
    """Bundles STLs, OpenFOAM dicts, reference notes, and optional STEP files into a ZIP."""
    meta = result.metadata
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, regions in result.stl_parts.items():
            zf.writestr(f"constant/triSurface/{fname}", build_ascii_stl(regions))

        zf.writestr("system/blockMeshDict", generate_block_mesh_dict(meta))
        zf.writestr(
            "system/surfaceFeatureExtractDict",
            generate_surface_feature_extract_dict(meta["has_baffles"], meta["has_shaft"]),
        )
        zf.writestr("snappyHexMesh_snippet.txt", generate_snappy_snippet(meta))

        lx, ly, lz = meta["location_in_mesh"]
        ref_txt = (
            f"OpenFOAM Vessel & Impeller CAD Reference\n"
            f"========================================\n"
            f"Liquid Volume : {meta['volume_L']:.3f} L ({meta['volume_m3']:.6f} m^3)\n"
            f"MRF Cylinder  : r = {meta['mrf_r']:.5f} m, z in [{meta['mrf_z_min']:.5f}, {meta['mrf_z_max']:.5f}] m\n"
            f"locationInMesh: ({lx:.6f} {ly:.6f} {lz:.6f})\n\n"
            f"Quick Verification Commands:\n"
            f"  surfaceCheck constant/triSurface/vessel.stl\n"
            f"  surfaceCheck constant/triSurface/impeller.stl\n"
            f"  surfaceCheck constant/triSurface/rotatingZone.stl\n"
            f"  blockMesh\n"
            f"  surfaceFeatureExtract\n"
            f"  snappyHexMesh -overwrite\n"
            f"  checkMesh\n"
        )
        zf.writestr("openfoam_mesh_reference.txt", ref_txt)

        if include_step:
            with tempfile.TemporaryDirectory() as tmpdir:
                for name, shape in result.shapes.items():
                    step_path = os.path.join(tmpdir, f"{name}.step")
                    cq.exporters.export(shape, step_path)
                    zf.write(step_path, arcname=f"cad_step/{name}.step")

    return buf.getvalue()
