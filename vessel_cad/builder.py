from dataclasses import dataclass
import math
from typing import Any

import cadquery as cq
import numpy as np

from .params import BottomMixerVesselParams


@dataclass
class BuildResult:
    params: BottomMixerVesselParams
    shapes: dict[str, Any]
    stl_parts: dict[str, list[tuple[str, np.ndarray, np.ndarray]]]
    metadata: dict[str, Any]


def _tessellate_np(shape_obj: Any, lin_tol: float, ang_tol: float) -> tuple[np.ndarray, np.ndarray]:
    shape = shape_obj.val() if hasattr(shape_obj, "val") else shape_obj
    verts, tris = shape.tessellate(lin_tol, ang_tol)
    v_arr = np.array([(v.x, v.y, v.z) for v in verts], dtype=np.float64)
    t_arr = np.array(tris, dtype=np.int32)
    return v_arr, t_arr


def _split_vessel_patches(
    verts: np.ndarray, tris: np.ndarray, liquid_height: float
) -> tuple[np.ndarray, np.ndarray]:
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    z_avg = (v0[:, 2] + v1[:, 2] + v2[:, 2]) / 3.0
    normals = np.cross(v1 - v0, v2 - v0)
    mags = np.linalg.norm(normals, axis=1)
    valid = mags > 1e-18
    nz = np.zeros_like(mags)
    nz[valid] = normals[valid, 2] / mags[valid]
    is_top = valid & (z_avg > liquid_height - 1e-5) & (nz > 0.9)
    return tris[valid & ~is_top], tris[is_top]


def _build_magnetic_mixer(p: BottomMixerVesselParams):
    """Builds bottom-mount magnetic impeller, stationary weld-plate/post, and MRF cylinder."""
    cx = p.mag_radial_offset * math.cos(math.radians(p.mag_angle_deg))
    cy = p.mag_radial_offset * math.sin(math.radians(p.mag_angle_deg))
    z_local = p.z_dish_at_r(p.mag_radial_offset)
    z_imp_center = z_local + p.mag_clearance + p.mag_h_hub / 2.0

    # Stationary bottom weld-plate + short bearing post (protrudes slightly below dish)
    z_base_bot = z_local - 0.02 * p.T
    z_base_top = z_local + p.mag_base_h
    base_plate = (
        cq.Workplane("XY")
        .circle(p.mag_base_d / 2.0)
        .extrude(z_base_top - z_base_bot)
        .translate((cx, cy, z_base_bot))
    )
    post = (
        cq.Workplane("XY")
        .circle(p.mag_d_hub * 0.22)
        .extrude(z_imp_center - z_base_bot)
        .translate((cx, cy, z_base_bot))
    )
    mag_base = base_plate.union(post)

    # Rotating magnetic impeller (closed hub + radial/pitched blades)
    hub = (
        cq.Workplane("XY")
        .circle(p.mag_d_hub / 2.0)
        .extrude(p.mag_h_hub)
        .translate((0, 0, -p.mag_h_hub / 2.0))
    )
    imp = hub
    r_start = 0.85 * (p.mag_d_hub / 2.0)
    blade_len = (p.mag_D / 2.0) - r_start
    base_blade = (
        cq.Workplane("XY")
        .box(blade_len, p.mag_t_blade, p.mag_w_blade, centered=(False, True, True))
        .rotate((0, 0, 0), (1, 0, 0), p.mag_blade_angle_deg)
        .translate((r_start, 0, 0))
    )
    for i in range(p.mag_n_blades):
        imp = imp.union(base_blade.rotate((0, 0, 0), (0, 0, 1), i * (360.0 / p.mag_n_blades)))
    imp = imp.translate((cx, cy, z_imp_center))

    # MRF / AMI rotating zone enclosing magnetic impeller cleanly above weld plate
    r_mrf = (p.mag_D / 2.0) + max(0.008, 0.08 * p.mag_D)
    w_eff = (
        p.mag_w_blade * math.cos(math.radians(p.mag_blade_angle_deg))
        + p.mag_t_blade * math.sin(math.radians(p.mag_blade_angle_deg))
    )
    half_h = max(0.5 * p.mag_h_hub, 0.5 * w_eff) + 0.006
    z_mrf_bot = max(z_base_top + 0.002, z_imp_center - half_h)
    z_mrf_top = z_imp_center + half_h
    if z_mrf_bot >= z_imp_center - 0.5 * p.mag_h_hub:
        z_mrf_bot = z_base_top + 0.001

    mrf = (
        cq.Workplane("XY")
        .circle(r_mrf)
        .extrude(z_mrf_top - z_mrf_bot)
        .translate((cx, cy, z_mrf_bot))
    )

    info = {
        "origin": (cx, cy, z_imp_center),
        "axis": (0.0, 0.0, 1.0),
        "omega": p.mag_rpm * 2.0 * math.pi / 60.0,
        "rpm": p.mag_rpm,
        "r_mrf": r_mrf,
        "z_mrf": (z_mrf_bot, z_mrf_top),
    }
    return imp, mag_base, mrf, info


def _build_high_shear_mixer(p: BottomMixerVesselParams):
    """Builds bottom-mount rotor-stator high-shear mixer with MRF zone inside the stator gap."""
    cx = p.hs_radial_offset * math.cos(math.radians(p.hs_angle_deg))
    cy = p.hs_radial_offset * math.sin(math.radians(p.hs_angle_deg))
    z_local = p.z_dish_at_r(p.hs_radial_offset)
    z_rot_bot = z_local + p.hs_clearance
    z_rot_top = z_rot_bot + p.hs_h_rotor
    z_rot_center = 0.5 * (z_rot_bot + z_rot_top)

    r_rot = p.hs_d_rotor / 2.0
    r_stat_in = r_rot + p.hs_gap
    r_stat_out = r_stat_in + p.hs_stator_thick

    # 1. Rotating inner rotor (central hub + radial high-shear blades)
    r_hub = 0.35 * r_rot
    rotor = (
        cq.Workplane("XY")
        .circle(r_hub)
        .extrude(p.hs_h_rotor)
        .translate((0, 0, -p.hs_h_rotor / 2.0))
    )
    r_start = 0.8 * r_hub
    blade_len = r_rot - r_start
    base_blade = (
        cq.Workplane("XY")
        .box(blade_len, p.hs_t_rotor_blade, p.hs_h_rotor, centered=(False, True, True))
        .translate((r_start, 0, 0))
    )
    for i in range(p.hs_n_rotor_blades):
        rotor = rotor.union(
            base_blade.rotate((0, 0, 0), (0, 0, 1), i * (360.0 / p.hs_n_rotor_blades))
        )
    rotor = rotor.translate((cx, cy, z_rot_center))

    # 2. Stationary slotted stator cage + bottom mounting flange
    z_base_bot = z_local - 0.02 * p.T
    z_base_top = z_local + p.hs_base_h
    flange = (
        cq.Workplane("XY")
        .circle(max(p.hs_base_d / 2.0, r_stat_out))
        .extrude(z_base_top - z_base_bot)
        .translate((cx, cy, z_base_bot))
    )

    h_stator_total = (z_rot_top + 0.006) - z_base_top
    stator_ring = (
        cq.Workplane("XY")
        .circle(r_stat_out)
        .circle(r_stat_in)
        .extrude(h_stator_total)
        .translate((0, 0, z_base_top))
    )

    slot_h = max(0.006, p.hs_h_rotor * 0.85)
    slot_z_bot = z_rot_center - slot_h / 2.0
    circ_in = 2.0 * math.pi * r_stat_in
    slot_w = (circ_in / p.hs_n_stator_slots) * p.hs_slot_ratio
    cut_radial = p.hs_stator_thick + 0.010

    slot_cutter = (
        cq.Workplane("XY")
        .box(cut_radial, slot_w, slot_h, centered=(False, True, False))
        .translate((r_stat_in - 0.005, 0, slot_z_bot))
    )
    for i in range(p.hs_n_stator_slots):
        ang = i * (360.0 / p.hs_n_stator_slots)
        stator_ring = stator_ring.cut(slot_cutter.rotate((0, 0, 0), (0, 0, 1), ang))

    top_shroud = (
        cq.Workplane("XY")
        .circle(r_stat_out)
        .circle(r_rot * 0.72)
        .extrude(0.004)
        .translate((0, 0, z_base_top + h_stator_total))
    )
    stator = flange.union(stator_ring.union(top_shroud).translate((cx, cy, 0)))

    # 3. Precision MRF / AMI rotating zone placed strictly in the rotor-stator gap
    r_mrf = r_rot + 0.5 * p.hs_gap
    z_mrf_bot = max(z_base_top + 0.001, z_rot_bot - 0.002)
    z_mrf_top = z_rot_top + 0.002

    mrf = (
        cq.Workplane("XY")
        .circle(r_mrf)
        .extrude(z_mrf_top - z_mrf_bot)
        .translate((cx, cy, z_mrf_bot))
    )

    info = {
        "origin": (cx, cy, z_rot_center),
        "axis": (0.0, 0.0, 1.0),
        "omega": p.hs_rpm * 2.0 * math.pi / 60.0,
        "rpm": p.hs_rpm,
        "r_mrf": r_mrf,
        "z_mrf": (z_mrf_bot, z_mrf_top),
        "stator_od": 2.0 * r_stat_out,
    }
    return rotor, stator, mrf, info


def build_bottom_mixer_assembly(p: BottomMixerVesselParams) -> BuildResult:
    p.validate()
    R = p.R
    dish_depth = p.dish_depth

    if p.bottom_type == "flat":
        vessel = cq.Workplane("XY").circle(R).extrude(p.H)
    else:
        vessel = (
            cq.Workplane("XZ")
            .moveTo(0, 0)
            .ellipseArc(R, dish_depth, angle1=270, angle2=360, startAtCurrent=True)
            .lineTo(R, p.H)
            .lineTo(0, p.H)
            .close()
            .revolve(360, (0, 0), (0, 1))
        )

    shapes: dict[str, Any] = {"vessel": vessel}
    stl_parts: dict[str, list[tuple[str, np.ndarray, np.ndarray]]] = {}

    v_ves, t_ves = _tessellate_np(vessel, p.lin_tol, p.ang_tol)
    wall_tris, top_tris = _split_vessel_patches(v_ves, t_ves, p.H)
    stl_parts["vessel.stl"] = [
        ("vesselWall", v_ves, wall_tris),
        ("liquidSurface", v_ves, top_tris),
    ]

    mrf_zones: dict[str, dict[str, Any]] = {}

    if p.enable_mag:
        mag_imp, mag_base, mag_mrf, mag_info = _build_magnetic_mixer(p)
        shapes["magImpeller"] = mag_imp
        shapes["magBase"] = mag_base
        shapes["rotatingZone_mag"] = mag_mrf

        v_mi, t_mi = _tessellate_np(mag_imp, p.lin_tol, p.ang_tol)
        v_mb, t_mb = _tessellate_np(mag_base, p.lin_tol, p.ang_tol)
        v_mm, t_mm = _tessellate_np(mag_mrf, p.lin_tol, p.ang_tol)
        stl_parts["magImpeller.stl"] = [("magImpeller", v_mi, t_mi)]
        stl_parts["magBase.stl"] = [("magBase", v_mb, t_mb)]
        stl_parts["rotatingZone_mag.stl"] = [("rotatingZone_mag", v_mm, t_mm)]
        mrf_zones["MRFZone_mag"] = mag_info

    if p.enable_hs:
        hs_rotor, hs_stator, hs_mrf, hs_info = _build_high_shear_mixer(p)
        shapes["hsRotor"] = hs_rotor
        shapes["hsStator"] = hs_stator
        shapes["rotatingZone_hs"] = hs_mrf

        v_hr, t_hr = _tessellate_np(hs_rotor, p.lin_tol, p.ang_tol)
        v_hs, t_hs = _tessellate_np(hs_stator, p.lin_tol, p.ang_tol)
        v_hm, t_hm = _tessellate_np(hs_mrf, p.lin_tol, p.ang_tol)
        stl_parts["hsRotor.stl"] = [("hsRotor", v_hr, t_hr)]
        stl_parts["hsStator.stl"] = [("hsStator", v_hs, t_hs)]
        stl_parts["rotatingZone_hs.stl"] = [("rotatingZone_hs", v_hm, t_hm)]
        mrf_zones["MRFZone_hs"] = hs_info

    location_in_mesh = (0.0, 0.0, 0.72 * p.H)
    tri_counts = {
        fname: sum(len(tris) for _, _, tris in regions)
        for fname, regions in stl_parts.items()
    }

    metadata = {
        "volume_m3": p.liquid_volume_m3(),
        "volume_L": p.liquid_volume_m3() * 1000.0,
        "location_in_mesh": location_in_mesh,
        "mrf_zones": mrf_zones,
        "block_bounds": {
            "xmin": -R * 1.15,
            "xmax": R * 1.15,
            "ymin": -R * 1.15,
            "ymax": R * 1.15,
            "zmin": -0.05 * p.T,
            "zmax": p.H * 1.15,
        },
        "triangle_counts": tri_counts,
        "enable_mag": p.enable_mag,
        "enable_hs": p.enable_hs,
    }

    return BuildResult(params=p, shapes=shapes, stl_parts=stl_parts, metadata=metadata)
