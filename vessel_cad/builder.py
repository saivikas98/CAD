from dataclasses import dataclass
import math
from typing import Any

import cadquery as cq
import numpy as np

from .params import VesselParams


@dataclass
class BuildResult:
    params: VesselParams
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
    """Splits a single conformal vessel tessellation into vesselWall and liquidSurface."""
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
    top_tris = tris[is_top]
    wall_tris = tris[valid & ~is_top]
    return wall_tris, top_tris


def build_vessel_assembly(p: VesselParams) -> BuildResult:
    p.validate()

    R = p.R
    dish_depth = p.dish_depth
    w_eff = p.effective_blade_height()

    # 1. Vessel fluid volume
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

    # 2. Impeller
    hub = (
        cq.Workplane("XY")
        .circle(p.d_hub / 2.0)
        .extrude(p.h_hub)
        .translate((0, 0, p.C - p.h_hub / 2.0))
    )
    impeller = hub

    if p.impeller_type in ("PBT", "FBT"):
        r_start = 0.8 * (p.d_hub / 2.0)
        blade_len = (p.D / 2.0) - r_start
        pitch = p.blade_angle_deg if p.impeller_type == "PBT" else 0.0
        base_blade = (
            cq.Workplane("XY")
            .box(blade_len, p.t_blade, p.w_blade, centered=(False, True, True))
            .rotate((0, 0, 0), (1, 0, 0), pitch)
            .translate((r_start, 0, p.C))
        )
    elif p.impeller_type == "Rushton":
        d_disc = 0.75 * p.D
        t_disc = max(p.t_blade, 0.02 * p.D)
        disc = (
            cq.Workplane("XY")
            .circle(d_disc / 2.0)
            .extrude(t_disc)
            .translate((0, 0, p.C - t_disc / 2.0))
        )
        impeller = impeller.union(disc)

        r_start = 0.25 * p.D
        blade_len = 0.25 * p.D
        base_blade = (
            cq.Workplane("XY")
            .box(blade_len, p.t_blade, p.w_blade, centered=(False, True, True))
            .translate((r_start, 0, p.C))
        )
    else:
        raise ValueError(f"Unsupported impeller type: {p.impeller_type}")

    for i in range(p.n_blades):
        angle = i * (360.0 / p.n_blades)
        impeller = impeller.union(base_blade.rotate((0, 0, 0), (0, 0, 1), angle))

    # 3. Shaft (protrudes slightly outside vessel boundary to avoid coplanar snapping)
    shaft = None
    if p.shaft_mount == "top":
        z_bot, z_top = p.C, p.H + 0.05 * p.T
        shaft = (
            cq.Workplane("XY")
            .circle(p.d_shaft / 2.0)
            .extrude(z_top - z_bot)
            .translate((0, 0, z_bot))
        )
    elif p.shaft_mount == "bottom":
        z_bot, z_top = -0.05 * p.T, p.C
        shaft = (
            cq.Workplane("XY")
            .circle(p.d_shaft / 2.0)
            .extrude(z_top - z_bot)
            .translate((0, 0, z_bot))
        )

    # 4. Baffles
    baffles = None
    if p.use_baffles:
        r_baffle_in = R - p.baffle_wall_gap - p.baffle_width
        r_baffle_out = (R - p.baffle_wall_gap) if p.baffle_wall_gap > 0 else (R + 0.015 * p.T)
        z_baffle_bot = dish_depth if p.bottom_type == "elliptical" else (0.05 * p.T)
        z_baffle_top = p.H + 0.05 * p.T

        single_baffle = (
            cq.Workplane("XY")
            .box(
                r_baffle_out - r_baffle_in,
                p.baffle_thick,
                z_baffle_top - z_baffle_bot,
                centered=(False, True, False),
            )
            .translate((r_baffle_in, 0, z_baffle_bot))
        )
        baffle_solids = [
            single_baffle.rotate((0, 0, 0), (0, 0, 1), i * (360.0 / p.n_baffles)).val()
            for i in range(p.n_baffles)
        ]
        baffles = cq.Compound.makeCompound(baffle_solids)

    # 5. Rotating Zone (MRF / AMI)
    r_limit = (R - p.baffle_wall_gap - p.baffle_width) if p.use_baffles else R
    if p.auto_mrf:
        r_mrf = 0.5 * ((p.D / 2.0) + r_limit)
        z_wall_at_mrf = (
            dish_depth * (1.0 - math.sqrt(max(0.0, 1.0 - (r_mrf / R) ** 2)))
            if p.bottom_type == "elliptical"
            else 0.0
        )
        half_h_mrf = max(0.75 * w_eff, 0.65 * p.h_hub)
        z_mrf_bot = max(z_wall_at_mrf + 0.015 * p.T, p.C - half_h_mrf)
        z_mrf_top = min(p.H - 0.02 * p.T, p.C + half_h_mrf)
    else:
        r_mrf = p.mrf_radius
        z_mrf_bot = p.mrf_z_min
        z_mrf_top = p.mrf_z_max

    if r_mrf <= (p.D / 2.0 + 0.002) or r_mrf >= (r_limit - 0.002):
        raise ValueError(
            f"Rotating zone radius ({r_mrf:.4f} m) must sit cleanly between impeller tip "
            f"({p.D / 2.0:.4f} m) and baffle/wall limit ({r_limit:.4f} m)."
        )
    z_wall_check = (
        dish_depth * (1.0 - math.sqrt(max(0.0, 1.0 - (r_mrf / R) ** 2)))
        if p.bottom_type == "elliptical"
        else 0.0
    )
    if z_mrf_bot <= z_wall_check + 0.002:
        raise ValueError(
            "Rotating zone clips or is too close to the vessel bottom. "
            "Increase clearance C or adjust MRF Z-min."
        )
    if z_mrf_bot >= (p.C - 0.5 * w_eff) or z_mrf_top <= (p.C + 0.5 * w_eff):
        raise ValueError(
            "Rotating zone does not fully enclose the impeller blades. "
            "Increase C, H, or MRF axial bounds."
        )
    if z_mrf_top >= p.H - 0.002:
        raise ValueError("Rotating zone reaches or exceeds the liquid surface H.")

    rotating_zone = (
        cq.Workplane("XY")
        .circle(r_mrf)
        .extrude(z_mrf_top - z_mrf_bot)
        .translate((0, 0, z_mrf_bot))
    )

    # 6. Tessellate all parts once
    shapes: dict[str, Any] = {
        "vessel": vessel,
        "impeller": impeller,
        "rotatingZone": rotating_zone,
    }
    stl_parts: dict[str, list[tuple[str, np.ndarray, np.ndarray]]] = {}

    v_ves, t_ves = _tessellate_np(vessel, p.lin_tol, p.ang_tol)
    wall_tris, top_tris = _split_vessel_patches(v_ves, t_ves, p.H)
    stl_parts["vessel.stl"] = [
        ("vesselWall", v_ves, wall_tris),
        ("liquidSurface", v_ves, top_tris),
    ]

    v_imp, t_imp = _tessellate_np(impeller, p.lin_tol, p.ang_tol)
    stl_parts["impeller.stl"] = [("impeller", v_imp, t_imp)]

    v_mrf, t_mrf = _tessellate_np(rotating_zone, p.lin_tol, p.ang_tol)
    stl_parts["rotatingZone.stl"] = [("rotatingZone", v_mrf, t_mrf)]

    if shaft is not None:
        shapes["shaft"] = shaft
        v_sh, t_sh = _tessellate_np(shaft, p.lin_tol, p.ang_tol)
        stl_parts["shaft.stl"] = [("shaft", v_sh, t_sh)]

    if baffles is not None:
        shapes["baffles"] = baffles
        v_baf, t_baf = _tessellate_np(baffles, p.lin_tol, p.ang_tol)
        stl_parts["baffles.stl"] = [("baffles", v_baf, t_baf)]

    # 7. Safe locationInMesh (midway between baffles, outside MRF, above dish)
    ang_loc = math.pi / max(p.n_baffles if p.use_baffles else 4, 4)
    r_loc = 0.5 * (r_mrf + R)
    z_loc = 0.5 * (max(dish_depth, z_mrf_bot) + p.H)
    location_in_mesh = (
        r_loc * math.cos(ang_loc),
        r_loc * math.sin(ang_loc),
        z_loc,
    )

    tri_counts = {
        fname: sum(len(tris) for _, _, tris in regions)
        for fname, regions in stl_parts.items()
    }

    metadata = {
        "volume_m3": p.liquid_volume_m3(),
        "volume_L": p.liquid_volume_m3() * 1000.0,
        "ratios": p.dimensionless_ratios(),
        "mrf_r": r_mrf,
        "mrf_z_min": z_mrf_bot,
        "mrf_z_max": z_mrf_top,
        "location_in_mesh": location_in_mesh,
        "block_bounds": {
            "xmin": -R * 1.15,
            "xmax": R * 1.15,
            "ymin": -R * 1.15,
            "ymax": R * 1.15,
            "zmin": -0.05 * p.T,
            "zmax": p.H * 1.15,
        },
        "triangle_counts": tri_counts,
        "has_baffles": baffles is not None,
        "has_shaft": shaft is not None,
    }

    return BuildResult(params=p, shapes=shapes, stl_parts=stl_parts, metadata=metadata)
