"""
Standalone CLI generator for Bottom-Mount Magnetic & High-Shear Mixers (OpenFOAM STLs).
Exports watertight ASCII STLs in meters to ./constant/triSurface/
"""

import os
from vessel_cad import BottomMixerVesselParams, build_ascii_stl, build_bottom_mixer_assembly

params = BottomMixerVesselParams(
    T=0.60,
    H=0.80,
    bottom_type="elliptical",
    enable_mag=True,
    mag_radial_offset=0.0,
    mag_angle_deg=0.0,
    mag_D=0.14,
    mag_n_blades=6,
    enable_hs=True,
    hs_radial_offset=0.16,
    hs_angle_deg=0.0,
    hs_d_rotor=0.070,
    hs_gap=0.004,
    hs_stator_thick=0.005,
    hs_n_rotor_blades=4,
    hs_n_stator_slots=12,
)

OUT_DIR = "constant/triSurface"
os.makedirs(OUT_DIR, exist_ok=True)

result = build_bottom_mixer_assembly(params)
for fname, regions in result.stl_parts.items():
    out_path = os.path.join(OUT_DIR, fname)
    with open(out_path, "wb") as fh:
        fh.write(build_ascii_stl(regions))
    print(f"Saved {out_path} ({result.metadata['triangle_counts'][fname]:,} triangles)")

lx, ly, lz = result.metadata["location_in_mesh"]
print(f"\nSafe locationInMesh: ({lx:.6f} {ly:.6f} {lz:.6f})")
