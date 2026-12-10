import plotly.graph_objects as go
import streamlit as st

from vessel_cad import (
    VesselParams,
    build_ascii_stl,
    build_openfoam_zip,
    build_vessel_assembly,
    generate_block_mesh_dict,
    generate_snappy_snippet,
    generate_surface_feature_extract_dict,
)


def _clamp(val: float, low: float, high: float) -> float:
    return min(max(val, low), high)


st.set_page_config(
    page_title="OpenFOAM Vessel & Impeller CAD",
    layout="wide",
)

st.title("OpenFOAM Stirred Vessel & Impeller STL Generator")
st.caption(
    "Parametric B-Rep CAD (CadQuery) -> Watertight SI-unit ASCII STLs for "
    "`snappyHexMesh`, MRF, and AMI workflows."
)

# ==============================================================================
# SIDEBAR CONTROLS
# ==============================================================================
with st.sidebar:
    st.header("1. Vessel Geometry")
    T_mm = st.number_input("Vessel Diameter, T [mm]", 50.0, 5000.0, 300.0, step=10.0)
    H_mm = st.number_input("Liquid Height, H [mm]", 50.0, 6000.0, 300.0, step=10.0)
    bottom_type = st.selectbox("Bottom Head", ["elliptical", "flat"], index=0)

    st.header("2. Impeller & Shaft")
    impeller_type = st.selectbox("Impeller Type", ["PBT", "Rushton", "FBT"], index=0)

    d_max = max(15.0, T_mm * 0.90)
    D_mm = st.number_input(
        "Impeller Diameter, D [mm]", 10.0, d_max, _clamp(T_mm / 3.0, 10.0, d_max), step=5.0
    )
    c_max = max(15.0, H_mm * 0.85)
    C_mm = st.number_input(
        "Off-Bottom Clearance, C [mm]", 10.0, c_max, _clamp(T_mm / 3.0, 10.0, c_max), step=5.0
    )
    n_blades = st.slider("Number of Blades", 2, 8, 4 if impeller_type != "Rushton" else 6)

    blade_angle = 45.0
    if impeller_type == "PBT":
        blade_angle = st.slider("Blade Pitch Angle [deg]", 15.0, 75.0, 45.0, step=5.0)

    w_max = max(5.0, D_mm * 0.50)
    w_blade_mm = st.number_input(
        "Blade Width, W [mm]", 2.0, w_max, _clamp(D_mm * 0.20, 2.0, w_max), step=1.0
    )
    t_blade_mm = st.number_input("Blade Thickness [mm]", 1.0, 25.0, 3.0, step=0.5)

    dhub_max = max(6.0, D_mm * 0.65)
    d_hub_mm = st.number_input(
        "Hub Diameter [mm]", 5.0, dhub_max, _clamp(D_mm * 0.25, 5.0, dhub_max), step=1.0
    )
    hhub_max = max(6.0, D_mm * 0.65)
    h_hub_mm = st.number_input(
        "Hub Height [mm]", 5.0, hhub_max, _clamp(D_mm * 0.20, 5.0, hhub_max), step=1.0
    )

    shaft_mount = st.selectbox("Shaft Mount", ["top", "bottom", "none"], index=0)
    dshaft_max = max(4.5, d_hub_mm)
    d_shaft_mm = st.number_input(
        "Shaft Diameter [mm]",
        4.0,
        dshaft_max,
        _clamp(min(16.0, d_hub_mm * 0.8), 4.0, dshaft_max),
        step=1.0,
        disabled=(shaft_mount == "none"),
    )

    st.header("3. Baffles")
    use_baffles = st.checkbox("Include Baffles", value=True)
    n_baffles = st.slider("Number of Baffles", 2, 8, 4, disabled=not use_baffles)
    bw_max = max(6.0, T_mm * 0.20)
    baffle_w_mm = st.number_input(
        "Baffle Width [mm]",
        5.0,
        bw_max,
        _clamp(T_mm / 10.0, 5.0, bw_max),
        step=1.0,
        disabled=not use_baffles,
    )
    baffle_t_mm = st.number_input(
        "Baffle Thickness [mm]", 1.0, 30.0, 4.0, step=0.5, disabled=not use_baffles
    )
    bgap_max = max(1.0, T_mm * 0.08)
    baffle_gap_mm = st.number_input(
        "Wall Clearance Gap [mm]",
        0.0,
        bgap_max,
        _clamp(T_mm / 50.0, 0.0, bgap_max),
        step=1.0,
        disabled=not use_baffles,
    )

    st.header("4. Rotating Zone (MRF / AMI)")
    auto_mrf = st.checkbox("Auto-size MRF Cylinder", value=True)
    mrf_r_min = D_mm / 2.0 + 3.0
    mrf_r_max = max(mrf_r_min + 2.0, T_mm / 2.0 - 3.0)
    mrf_r_default = _clamp((D_mm / 2.0 + T_mm * 0.35) / 2.0, mrf_r_min, mrf_r_max)
    mrf_r_mm = st.number_input(
        "MRF Radius [mm]",
        mrf_r_min,
        mrf_r_max,
        mrf_r_default,
        step=1.0,
        disabled=auto_mrf,
    )

    mrf_zmin_hi = max(3.0, C_mm - 2.0)
    mrf_zmin_mm = st.number_input(
        "MRF Z-min [mm]",
        2.0,
        mrf_zmin_hi,
        _clamp(C_mm - w_blade_mm, 2.0, mrf_zmin_hi),
        step=1.0,
        disabled=auto_mrf,
    )

    mrf_zmax_lo = C_mm + 2.0
    mrf_zmax_hi = max(mrf_zmax_lo + 2.0, H_mm - 2.0)
    mrf_zmax_mm = st.number_input(
        "MRF Z-max [mm]",
        mrf_zmax_lo,
        mrf_zmax_hi,
        _clamp(C_mm + w_blade_mm, mrf_zmax_lo, mrf_zmax_hi),
        step=1.0,
        disabled=auto_mrf,
    )

    st.header("5. STL Mesh Resolution")
    lin_tol_mm = st.select_slider(
        "Linear Deflection [mm]", options=[0.05, 0.1, 0.2, 0.5, 1.0], value=0.2
    )
    ang_tol_rad = st.select_slider(
        "Angular Tolerance [rad]", options=[0.05, 0.10, 0.15, 0.20], value=0.10
    )

# Convert UI mm -> OpenFOAM SI meters
params = VesselParams(
    T=T_mm / 1000.0,
    H=H_mm / 1000.0,
    bottom_type=bottom_type,
    impeller_type=impeller_type,
    D=D_mm / 1000.0,
    C=C_mm / 1000.0,
    n_blades=n_blades,
    blade_angle_deg=blade_angle,
    w_blade=w_blade_mm / 1000.0,
    t_blade=t_blade_mm / 1000.0,
    d_hub=d_hub_mm / 1000.0,
    h_hub=h_hub_mm / 1000.0,
    shaft_mount=shaft_mount,
    d_shaft=d_shaft_mm / 1000.0,
    use_baffles=use_baffles,
    n_baffles=n_baffles,
    baffle_width=baffle_w_mm / 1000.0,
    baffle_thick=baffle_t_mm / 1000.0,
    baffle_wall_gap=baffle_gap_mm / 1000.0,
    auto_mrf=auto_mrf,
    mrf_radius=mrf_r_mm / 1000.0,
    mrf_z_min=mrf_zmin_mm / 1000.0,
    mrf_z_max=mrf_zmax_mm / 1000.0,
    lin_tol=lin_tol_mm / 1000.0,
    ang_tol=ang_tol_rad,
)

# ==============================================================================
# BUILD CAD (SESSION-CACHED BY PARAMETER KEY)
# ==============================================================================
cache_key = params.cache_key()
if st.session_state.get("cad_key") != cache_key:
    try:
        with st.spinner("Building B-Rep geometry and tessellating STL surfaces..."):
            st.session_state["cad_result"] = build_vessel_assembly(params)
            st.session_state["cad_key"] = cache_key
            st.session_state["cad_error"] = None
    except Exception as exc:
        st.session_state["cad_error"] = str(exc)

if st.session_state.get("cad_error"):
    st.error(f"Geometry error: {st.session_state['cad_error']}")
    st.stop()

result = st.session_state["cad_result"]
meta = result.metadata

# ==============================================================================
# TABS
# ==============================================================================
tab_view, tab_of, tab_docs = st.tabs(
    ["3D Preview & STL Export", "OpenFOAM Setup Files", "Design Equations & Documentation"]
)

with tab_view:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Liquid Volume", f"{meta['volume_L']:.2f} L")
    m2.metric("D / T", f"{meta['ratios']['D/T']:.3f}")
    m3.metric("H / T", f"{meta['ratios']['H/T']:.3f}")
    m4.metric("Total STL Triangles", f"{sum(meta['triangle_counts'].values()):,}")

    c_vis, c_dl = st.columns([2.2, 1.0])

    with c_vis:
        v1, v2, v3 = st.columns(3)
        vessel_op = v1.slider("Vessel Opacity", 0.0, 1.0, 0.18, 0.05)
        mrf_op = v2.slider("MRF Zone Opacity", 0.0, 1.0, 0.25, 0.05)
        show_loc = v3.checkbox("Show locationInMesh", value=True)

        fig = go.Figure()
        style_map = {
            "vesselWall": ("#4A90E2", vessel_op),
            "liquidSurface": ("#7ED6DF", max(vessel_op, 0.25)),
            "impeller": ("#E67E22", 1.0),
            "shaft": ("#7F8C8D", 1.0),
            "baffles": ("#34495E", 0.90),
            "rotatingZone": ("#E74C3C", mrf_op),
        }

        for fname, regions in result.stl_parts.items():
            for patch_name, verts, tris in regions:
                color, opacity = style_map.get(patch_name, ("#95A5A6", 0.8))
                if opacity <= 0.0 or len(tris) == 0:
                    continue
                fig.add_trace(
                    go.Mesh3d(
                        x=verts[:, 0],
                        y=verts[:, 1],
                        z=verts[:, 2],
                        i=tris[:, 0],
                        j=tris[:, 1],
                        k=tris[:, 2],
                        name=patch_name,
                        color=color,
                        opacity=opacity,
                        flatshading=True,
                        showlegend=True,
                    )
                )

        if show_loc:
            lx, ly, lz = meta["location_in_mesh"]
            fig.add_trace(
                go.Scatter3d(
                    x=[lx],
                    y=[ly],
                    z=[lz],
                    mode="markers",
                    marker=dict(size=6, color="#2ECC71"),
                    name="locationInMesh",
                )
            )

        fig.update_layout(
            height=620,
            margin=dict(l=0, r=0, t=10, b=0),
            scene=dict(
                xaxis_title="X [m]",
                yaxis_title="Y [m]",
                zaxis_title="Z [m]",
                aspectmode="data",
            ),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
        )
        st.plotly_chart(fig, use_container_width=True)

    with c_dl:
        st.subheader("Export to OpenFOAM")
        include_step = st.checkbox("Include STEP CAD backups in ZIP", value=False)
        zip_bytes = build_openfoam_zip(result, include_step=include_step)

        st.download_button(
            label="Download OpenFOAM Case Bundle (.zip)",
            data=zip_bytes,
            file_name=f"openfoam_{params.impeller_type.lower()}_T{int(T_mm)}mm.zip",
            mime="application/zip",
            type="primary",
            use_container_width=True,
        )
        st.caption(
            "Unzip inside your OpenFOAM case root to populate `constant/triSurface/`, "
            "`system/blockMeshDict`, and `system/surfaceFeatureExtractDict`."
        )

        st.divider()
        st.subheader("Individual STL Files")
        for fname, regions in result.stl_parts.items():
            n_tris = meta["triangle_counts"][fname]
            stl_bytes = build_ascii_stl(regions)
            st.download_button(
                label=f"{fname} ({n_tris:,} tris)",
                data=stl_bytes,
                file_name=fname,
                mime="application/sla",
                use_container_width=True,
                key=f"dl_{fname}",
            )

with tab_of:
    st.subheader("OpenFOAM Import Workflow")
    st.code(
        """# 1. Unzip downloaded bundle inside your OpenFOAM case directory
unzip openfoam_*.zip -d /path/to/your/case
cd /path/to/your/case

# 2. Verify watertightness and SI meter bounds
surfaceCheck constant/triSurface/vessel.stl
surfaceCheck constant/triSurface/impeller.stl
surfaceCheck constant/triSurface/rotatingZone.stl

# 3. Generate background grid, feature edges, and snapped mesh
blockMesh
surfaceFeatureExtract
snappyHexMesh -overwrite
checkMesh""",
        language="bash",
    )

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**`system/blockMeshDict`**")
        st.code(generate_block_mesh_dict(meta), language="cpp")
    with col_b:
        st.markdown("**`system/snappyHexMeshDict` (Key Blocks)**")
        st.code(generate_snappy_snippet(meta), language="cpp")
        st.markdown("**`system/surfaceFeatureExtractDict`**")
        st.code(
            generate_surface_feature_extract_dict(meta["has_baffles"], meta["has_shaft"]),
            language="cpp",
        )

with tab_docs:
    st.subheader("Governing Equations, Assumptions & Literature Reference")
    st.markdown(
        f"""
**1. Analytical Fluid Volume**
* Flat bottom: $V = \\pi R^2 H$
* 2:1 semi-ellipsoidal head ($d = T/4$):
$$V = \\pi R^2 \\left(H - \\frac{{d}}{{3}}\\right) = {meta['volume_m3']:.6f}\\ \\text{{m}}^3\\ ({meta['volume_L']:.2f}\\ \\text{{L}})$$

**2. Current Dimensionless Geometric Ratios**
| Ratio | Value | Typical Standard Range |
| :--- | :---: | :---: |
| $D / T$ | `{meta['ratios']['D/T']:.3f}` | 0.25 - 0.50 |
| $H / T$ | `{meta['ratios']['H/T']:.3f}` | 0.80 - 1.20 |
| $C / T$ | `{meta['ratios']['C/T']:.3f}` | 0.20 - 0.35 |
| $W / D$ | `{meta['ratios']['W/D']:.3f}` | 0.15 - 0.25 |
| $B / T$ | `{meta['ratios']['B/T']:.3f}` | 0.08 - 0.12 |

**3. Modeling Assumptions & OpenFOAM `snappyHexMesh` Safeguards**
* **Units**: All exported STL coordinates are in SI meters (`scale 1` in `blockMeshDict`).
* **Conformal boundary split**: `vessel.stl` is tessellated once and split into `vesselWall` and `liquidSurface` patches along shared vertices to prevent mesh leakage at the top rim.
* **No coplanar grazing**: Top/bottom shafts and flush wall-mounted baffles (`gap = 0`) protrude slightly outside the fluid envelope so `snappyHexMesh` executes clean surface intersections.
* **MRF/AMI rotating zone**: Auto-sized radially midway between the impeller tip and baffle inner edge (`r = {meta['mrf_r'] * 1000:.1f} mm`, `z = [{meta['mrf_z_min'] * 1000:.1f}, {meta['mrf_z_max'] * 1000:.1f}] mm`) with clearance from both the bottom dish and free surface.
* **Blade thickness**: Finite blade thickness (`t_blade >= 2-3 mm` recommended at lab scale) is enforced so `snappyHexMesh` does not collapse thin blades during castellated refinement.

**4. References**
* Paul, E. L., Atiemo-Obeng, V. A., & Kresta, S. M. (2004). *Handbook of Industrial Mixing: Science and Practice*. Wiley-Interscience.
* OpenFOAM Foundation / ESI-OpenCFD Documentation: `snappyHexMesh`, `surfaceFeatureExtract`, and `MRFProperties`.
"""
    )
