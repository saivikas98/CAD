"""
Standalone Parametric Stirred Vessel & Impeller Generator for OpenFOAM (CadQuery 2.x)
Exports watertight ASCII STLs in meters to ./constant/triSurface/
"""

import os
from vessel_cad import VesselParams, build_ascii_stl, build_vessel_assembly

# Edit parameters below (all lengths in meters)
params = VesselParams(
    T=0.30,
    H=0.30,
    bottom_type="elliptical",   # "elliptical" or "flat"
    impeller_type="PBT",        # "PBT", "Rushton", or "FBT"
    D=0.10,
    C=0.10,
    n_blades=4,
    blade_angle_deg=45.0,
    w_blade=0.020,
    t_blade=0.003,
    d_hub=0.025,
    h_hub=0.020,
    shaft_mount="top",          # "top", "bottom", or "none"
    d_shaft=0.016,
    use_baffles=True,
    n_baffles=4,
    baffle_width=0.030,
    baffle_thick=0.004,
    baffle_wall_gap=0.006,
    auto_mrf=True,
)

OUT_DIR = "constant/triSurface"
os.makedirs(OUT_DIR, exist_ok=True)

result = build_vessel_assembly(params)
for fname, regions in result.stl_parts.items():
    out_path = os.path.join(OUT_DIR, fname)
    with open(out_path, "wb") as fh:
        fh.write(build_ascii_stl(regions))
    print(f"Saved {out_path} ({result.metadata['triangle_counts'][fname]:,} triangles)")

lx, ly, lz = result.metadata["location_in_mesh"]
print(f"\nSafe locationInMesh: ({lx:.6f} {ly:.6f} {lz:.6f})")
print(
    f"MRF Zone: r = {result.metadata['mrf_r']:.4f} m, "
    f"z in [{result.metadata['mrf_z_min']:.4f}, {result.metadata['mrf_z_max']:.4f}] m"
)
