"""
Standalone CLI STL Generator for NovAseptic® GMP Magnetic & IKA ULTRA-TURRAX® UTE Mixers.
Places the magnetic mixer and high-shear mixer off-center on opposite sides by default,
and supports negative (-) offsets or angles.
"""

import argparse
import os

from vessel_cad import (
    IKA_UTE_PRESETS,
    NOVASEPTIC_GMP_PRESETS,
    BottomMixerVesselParams,
    build_ascii_stl,
    build_bottom_mixer_assembly,
    generate_block_mesh_dict,
    generate_mrf_properties,
    generate_surface_feature_extract_dict,
    get_hs_preset,
    get_mag_preset,
)


def main():
    parser = argparse.ArgumentParser(
        description="Generate NovAseptic GMP + IKA UTE High-Shear OpenFOAM STLs"
    )
    parser.add_argument(
        "--mag-model",
        default="GMP 500 (GM5)",
        choices=list(NOVASEPTIC_GMP_PRESETS.keys()),
        help="NovAseptic GMP magnetic mixer preset",
    )
    parser.add_argument(
        "--hs-model",
        default="IKA UTE 115",
        choices=list(IKA_UTE_PRESETS.keys()),
        help="IKA ULTRA-TURRAX UTE high-shear mixer preset",
    )
    parser.add_argument("--vessel-T", type=float, default=None, help="Vessel diameter T [m]")
    parser.add_argument("--vessel-H", type=float, default=None, help="Liquid height H [m]")
    parser.add_argument("--mag-offset", type=float, default=None, help="Signed magnetic radial offset [m] (e.g. -0.14)")
    parser.add_argument("--mag-angle", type=float, default=0.0, help="Signed magnetic angle [deg] (-360 to +360)")
    parser.add_argument("--hs-offset", type=float, default=None, help="Signed high-shear radial offset [m] (e.g. +0.185)")
    parser.add_argument("--hs-angle", type=float, default=0.0, help="Signed high-shear angle [deg] (-360 to +360)")
    parser.add_argument("--no-hs", action="store_true", help="Disable bottom-mount high-shear mixer")
    parser.add_argument("--out", default=".", help="OpenFOAM case root directory")
    args = parser.parse_args()

    mag_pre = get_mag_preset(args.mag_model)
    hs_pre = get_hs_preset(args.hs_model)

    min_T_mm = hs_pre["min_vessel_T_mm"] if not args.no_hs else 0.0
    T_m = (
        args.vessel_T
        if args.vessel_T is not None
        else max(mag_pre["recommended_T_mm"], min_T_mm) / 1000.0
    )
    H_m = (
        args.vessel_H
        if args.vessel_H is not None
        else max(mag_pre["recommended_H_mm"], T_m * 1300.0) / 1000.0
    )

    mag_offset_m = (
        args.mag_offset
        if args.mag_offset is not None
        else mag_pre["recommended_mag_offset_mm"] / 1000.0
    )
    hs_offset_m = (
        args.hs_offset
        if args.hs_offset is not None
        else mag_pre["recommended_hs_offset_mm"] / 1000.0
    )

    params = BottomMixerVesselParams(
        T=T_m,
        H=H_m,
        bottom_type="elliptical",
        enable_mag=True,
        mag_model_name=args.mag_model,
        mag_blade_style="swept_hydrofoil",
        mag_radial_offset=mag_offset_m,
        mag_angle_deg=args.mag_angle,
        mag_D=mag_pre["mag_D_mm"] / 1000.0,
        mag_h_head=mag_pre["mag_h_head_mm"] / 1000.0,
        mag_d_hub=mag_pre["mag_d_hub_mm"] / 1000.0,
        mag_n_blades=mag_pre["mag_n_blades"],
        mag_blade_angle_deg=mag_pre["mag_blade_angle_deg"],
        mag_t_blade=mag_pre["mag_t_blade_mm"] / 1000.0,
        mag_clearance=mag_pre["mag_clearance_mm"] / 1000.0,
        mag_base_d=mag_pre["mag_base_d_mm"] / 1000.0,
        mag_base_h=mag_pre["mag_base_h_mm"] / 1000.0,
        mag_rpm=mag_pre["default_rpm"],
        enable_hs=(not args.no_hs),
        hs_model_name=args.hs_model,
        hs_radial_offset=hs_offset_m,
        hs_angle_deg=args.hs_angle,
        hs_d_rotor=hs_pre["hs_d_rotor_mm"] / 1000.0,
        hs_h_rotor=hs_pre["hs_h_rotor_mm"] / 1000.0,
        hs_n_rotor_blades=hs_pre["hs_n_rotor_blades"],
        hs_t_rotor_blade=hs_pre["hs_t_rotor_blade_mm"] / 1000.0,
        hs_gap=hs_pre["hs_gap_mm"] / 1000.0,
        hs_stator_thick=hs_pre["hs_stator_thick_mm"] / 1000.0,
        hs_n_stator_slots=hs_pre["hs_n_stator_slots"],
        hs_slot_ratio=hs_pre["hs_slot_ratio"],
        hs_clearance=hs_pre["hs_clearance_mm"] / 1000.0,
        hs_base_d=hs_pre["hs_base_d_mm"] / 1000.0,
        hs_base_h=hs_pre["hs_base_h_mm"] / 1000.0,
        hs_rpm=hs_pre["default_rpm"],
    )

    result = build_bottom_mixer_assembly(params)
    tri_dir = os.path.join(args.out, "constant", "triSurface")
    sys_dir = os.path.join(args.out, "system")
    os.makedirs(tri_dir, exist_ok=True)
    os.makedirs(sys_dir, exist_ok=True)

    for fname, regions in result.stl_parts.items():
        path = os.path.join(tri_dir, fname)
        with open(path, "wb") as fh:
            fh.write(build_ascii_stl(regions))
        print(f"Saved {path:<45} ({result.metadata['triangle_counts'][fname]:>6,} tris)")

    with open(os.path.join(args.out, "constant", "MRFProperties"), "w", encoding="ascii") as fh:
        fh.write(generate_mrf_properties(result.metadata))
    with open(os.path.join(sys_dir, "blockMeshDict"), "w", encoding="ascii") as fh:
        fh.write(generate_block_mesh_dict(result.metadata))
    with open(os.path.join(sys_dir, "surfaceFeatureExtractDict"), "w", encoding="ascii") as fh:
        fh.write(generate_surface_feature_extract_dict(result.metadata))

    print(f"\nMag XY [mm]: {result.metadata['mag_xy_mm']} | HS XY [mm]: {result.metadata['hs_xy_mm']}")
    print(f"Center-to-Center Distance: {result.metadata['center_distance_mm']:.1f} mm")
    print(f"locationInMesh: {result.metadata['location_in_mesh']}")


if __name__ == "__main__":
    main()
