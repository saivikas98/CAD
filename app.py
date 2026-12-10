import math
import plotly.graph_objects as go
import streamlit as st

from vessel_cad import (
    IKA_UTE_PRESETS,
    NOVASEPTIC_GMP_PRESETS,
    BottomMixerVesselParams,
    build_ascii_stl,
    build_bottom_mixer_assembly,
    build_openfoam_zip,
    generate_block_mesh_dict,
    generate_mrf_properties,
    generate_snappy_snippet,
    get_hs_preset,
    get_mag_preset,
)

st.set_page_config(page_title="OpenFOAM NovAseptic GMP & IKA UTE CAD", layout="wide")
st.title("OpenFOAM NovAseptic® GMP & IKA ULTRA-TURRAX® UTE CAD")
st.caption(
    "Opposite-side off-center bottom-mount NovAseptic® GMP magnetic mixer (`-X`) + "
    "`IKA UTE 115` high-shear rotor-stator (`+X`) with signed (`+/-`) Polar or Cartesian positioning."
)


def _apply_mag_preset(preset_name: str, sync_vessel: bool = False) -> None:
    pre = get_mag_preset(preset_name)
    st.session_state["mag_D_mm"] = pre["mag_D_mm"]
    st.session_state["mag_h_head_mm"] = pre["mag_h_head_mm"]
    st.session_state["mag_d_hub_mm"] = pre["mag_d_hub_mm"]
    st.session_state["mag_base_d_mm"] = pre["mag_base_d_mm"]
    st.session_state["mag_base_h_mm"] = pre["mag_base_h_mm"]
    st.session_state["mag_clearance_mm"] = pre["mag_clearance_mm"]
    st.session_state["mag_n_blades"] = pre["mag_n_blades"]
    st.session_state["mag_pitch_deg"] = pre["mag_blade_angle_deg"]
    st.session_state["mag_t_blade_mm"] = pre["mag_t_blade_mm"]
    st.session_state["mag_rpm"] = pre["default_rpm"]
    if sync_vessel:
        hs_pre = get_hs_preset(st.session_state.get("hs_preset_name", "IKA UTE 115"))
        T_rec = max(pre["recommended_T_mm"], hs_pre["min_vessel_T_mm"])
        H_rec = max(pre["recommended_H_mm"], round(T_rec * 1.3, 0))
        st.session_state["T_mm"] = T_rec
        st.session_state["H_mm"] = H_rec
        # Place magnetic mixer on -X side and high-shear on +X side (opposite sides, off-center)
        st.session_state["mag_offset_mm"] = pre["recommended_mag_offset_mm"]
        st.session_state["mag_angle_deg"] = 0.0
        st.session_state["mag_x_mm"] = pre["recommended_mag_offset_mm"]
        st.session_state["mag_y_mm"] = 0.0

        st.session_state["hs_offset_mm"] = pre["recommended_hs_offset_mm"]
        st.session_state["hs_angle_deg"] = 0.0
        st.session_state["hs_x_mm"] = pre["recommended_hs_offset_mm"]
        st.session_state["hs_y_mm"] = 0.0


def _apply_hs_preset(preset_name: str) -> None:
    pre = get_hs_preset(preset_name)
    st.session_state["hs_d_rot_mm"] = pre["hs_d_rotor_mm"]
    st.session_state["hs_h_rot_mm"] = pre["hs_h_rotor_mm"]
    st.session_state["hs_n_rot_blades"] = pre["hs_n_rotor_blades"]
    st.session_state["hs_t_rot_blade_mm"] = pre["hs_t_rotor_blade_mm"]
    st.session_state["hs_gap_mm"] = pre["hs_gap_mm"]
    st.session_state["hs_stator_thick_mm"] = pre["hs_stator_thick_mm"]
    st.session_state["hs_n_slots"] = pre["hs_n_stator_slots"]
    st.session_state["hs_clearance_mm"] = pre["hs_clearance_mm"]
    st.session_state["hs_base_d_mm"] = pre["hs_base_d_mm"]
    st.session_state["hs_base_h_mm"] = pre["hs_base_h_mm"]
    st.session_state["hs_rpm"] = pre["default_rpm"]


if "initialized" not in st.session_state:
    st.session_state["initialized"] = True
    st.session_state["mag_preset_name"] = "GMP 500 (GM5)"
    st.session_state["hs_preset_name"] = "IKA UTE 115"
    _apply_mag_preset("GMP 500 (GM5)", sync_vessel=True)
    _apply_hs_preset("IKA UTE 115")

with st.sidebar:
    st.header("1. OEM Mixer Presets")
    mag_list = list(NOVASEPTIC_GMP_PRESETS.keys())
    selected_mag = st.selectbox(
        "NovAseptic® Magnetic Mixer",
        mag_list,
        index=mag_list.index(st.session_state["mag_preset_name"]),
    )
    if selected_mag != st.session_state["mag_preset_name"]:
        st.session_state["mag_preset_name"] = selected_mag
        _apply_mag_preset(selected_mag, sync_vessel=False)

    hs_list = list(IKA_UTE_PRESETS.keys())
    selected_hs = st.selectbox(
        "IKA ULTRA-TURRAX® High-Shear",
        hs_list,
        index=hs_list.index(st.session_state["hs_preset_name"]),
    )
    if selected_hs != st.session_state["hs_preset_name"]:
        st.session_state["hs_preset_name"] = selected_hs
        _apply_hs_preset(selected_hs)

    if st.button("Match Vessel & Opposite Offsets to Models", use_container_width=True):
        _apply_mag_preset(selected_mag, sync_vessel=True)
        st.rerun()

    st.header("2. Vessel Dimensions")
    T_mm = st.number_input("Vessel Diameter, T [mm]", 100.0, 6000.0, key="T_mm", step=20.0)
    H_mm = st.number_input("Liquid Height, H [mm]", 100.0, 8000.0, key="H_mm", step=20.0)
    bottom_type = st.selectbox("Bottom Head", ["elliptical", "flat"], index=0)

    st.header("3. Mixer Positioning Mode (+/- Values)")
    coord_mode = st.radio(
        "Coordinate Input Mode",
        ["Polar (Radius & Angle, +/-)", "Cartesian (X & Y, +/-)"],
        index=0,
        horizontal=True,
    )

    st.header("4. Bottom-Mount Magnetic Mixer")
    enable_mag = st.checkbox("Enable Magnetic Mixer", value=True)
    if coord_mode.startswith("Polar"):
        mag_offset_mm = st.number_input(
            "Mag Radial Offset [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="mag_offset_mm",
            step=5.0,
            disabled=not enable_mag,
            help="Use negative values (e.g. -140 mm) to place opposite a positive high-shear offset.",
        )
        mag_angle_deg = st.number_input(
            "Mag Angle [deg] (-360 to +360)",
            min_value=-360.0,
            max_value=360.0,
            key="mag_angle_deg",
            step=5.0,
            disabled=not enable_mag,
        )
    else:
        mag_x_mm = st.number_input(
            "Mag X Position [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="mag_x_mm",
            step=5.0,
            disabled=not enable_mag,
        )
        mag_y_mm = st.number_input(
            "Mag Y Position [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="mag_y_mm",
            step=5.0,
            disabled=not enable_mag,
        )
        mag_offset_mm = math.hypot(mag_x_mm, mag_y_mm)
        mag_angle_deg = math.degrees(math.atan2(mag_y_mm, mag_x_mm))

    mag_blade_style = st.selectbox(
        "Impeller Blade Style",
        ["swept_hydrofoil", "flat_pitched"],
        index=0,
        disabled=not enable_mag,
    )
    mag_D_mm = st.number_input("Mixing Head OD, A [mm]", 40.0, 800.0, key="mag_D_mm", step=2.0, disabled=not enable_mag)
    mag_h_head_mm = st.number_input("Mixing Head Height, B [mm]", 20.0, 400.0, key="mag_h_head_mm", step=2.0, disabled=not enable_mag)
    mag_d_hub_mm = st.number_input("Magnet Hub OD, C [mm]", 20.0, 400.0, key="mag_d_hub_mm", step=2.0, disabled=not enable_mag)
    mag_base_d_mm = st.number_input("Tank Plate OD [mm]", 40.0, 500.0, key="mag_base_d_mm", step=5.0, disabled=not enable_mag)
    mag_base_h_mm = st.number_input("Tank Plate Height [mm]", 4.0, 60.0, key="mag_base_h_mm", step=1.0, disabled=not enable_mag)
    mag_clearance_mm = st.number_input("Rotor Bottom Clearance [mm]", 3.0, 50.0, key="mag_clearance_mm", step=1.0, disabled=not enable_mag)
    mag_n_blades = st.slider("Magnetic Blades", 3, 6, key="mag_n_blades", disabled=not enable_mag)
    mag_pitch_deg = st.slider("Nominal Blade Pitch [deg]", 15.0, 60.0, key="mag_pitch_deg", step=1.0, disabled=not enable_mag)
    mag_t_blade_mm = st.number_input("Mag Blade Thickness [mm]", 2.0, 20.0, key="mag_t_blade_mm", step=0.5, disabled=not enable_mag)
    mag_rpm = st.number_input("Magnetic Speed [RPM]", 10.0, 1000.0, key="mag_rpm", step=10.0, disabled=not enable_mag)

    st.header("5. IKA UTE High-Shear Rotor-Stator")
    enable_hs = st.checkbox("Enable High-Shear Disperser", value=True)
    if coord_mode.startswith("Polar"):
        hs_offset_mm = st.number_input(
            "HS Radial Offset [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="hs_offset_mm",
            step=5.0,
            disabled=not enable_hs,
        )
        hs_angle_deg = st.number_input(
            "HS Angle [deg] (-360 to +360)",
            min_value=-360.0,
            max_value=360.0,
            key="hs_angle_deg",
            step=5.0,
            disabled=not enable_hs,
        )
    else:
        hs_x_mm = st.number_input(
            "HS X Position [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="hs_x_mm",
            step=5.0,
            disabled=not enable_hs,
        )
        hs_y_mm = st.number_input(
            "HS Y Position [mm] (+/-)",
            min_value=-2500.0,
            max_value=2500.0,
            key="hs_y_mm",
            step=5.0,
            disabled=not enable_hs,
        )
        hs_offset_mm = math.hypot(hs_x_mm, hs_y_mm)
        hs_angle_deg = math.degrees(math.atan2(hs_y_mm, hs_x_mm))

    hs_d_rot_mm = st.number_input("Rotor Diameter [mm]", 25.0, 400.0, key="hs_d_rot_mm", step=1.0, disabled=not enable_hs)
    hs_gap_mm = st.number_input("Rotor-Stator Gap [mm]", 1.2, 15.0, key="hs_gap_mm", step=0.25, disabled=not enable_hs)
    hs_stator_thick_mm = st.number_input("Stator Wall Thickness [mm]", 2.0, 30.0, key="hs_stator_thick_mm", step=0.5, disabled=not enable_hs)
    hs_h_rot_mm = st.number_input("Dispersing Head Height [mm]", 10.0, 150.0, key="hs_h_rot_mm", step=2.0, disabled=not enable_hs)
    hs_n_rot_blades = st.slider("Rotor Teeth / Vanes", 4, 24, key="hs_n_rot_blades", disabled=not enable_hs)
    hs_t_rot_blade_mm = st.number_input("Rotor Tooth Thickness [mm]", 1.5, 15.0, key="hs_t_rot_blade_mm", step=0.5, disabled=not enable_hs)
    hs_n_slots = st.slider("Stator Slots", 6, 30, key="hs_n_slots", disabled=not enable_hs)
    hs_clearance_mm = st.number_input("Rotor Elevation Above Dish [mm]", 15.0, 200.0, key="hs_clearance_mm", step=2.0, disabled=not enable_hs)
    hs_base_d_mm = st.number_input("Mounting Flange OD [mm]", 60.0, 500.0, key="hs_base_d_mm", step=5.0, disabled=not enable_hs)
    hs_base_h_mm = st.number_input("Flange Height [mm]", 6.0, 60.0, key="hs_base_h_mm", step=1.0, disabled=not enable_hs)
    hs_rpm = st.number_input("High-Shear Speed [RPM]", 500.0, 12000.0, key="hs_rpm", step=100.0, disabled=not enable_hs)

    st.header("6. STL Mesh Resolution")
    lin_tol_mm = st.select_slider("Linear Deflection [mm]", [0.1, 0.2, 0.5, 1.0], value=0.2)

params = BottomMixerVesselParams(
    T=T_mm / 1000.0,
    H=H_mm / 1000.0,
    bottom_type=bottom_type,
    enable_mag=enable_mag,
    mag_model_name=selected_mag,
    mag_blade_style=mag_blade_style,
    mag_radial_offset=mag_offset_mm / 1000.0,
    mag_angle_deg=mag_angle_deg,
    mag_D=mag_D_mm / 1000.0,
    mag_h_head=mag_h_head_mm / 1000.0,
    mag_d_hub=mag_d_hub_mm / 1000.0,
    mag_n_blades=mag_n_blades,
    mag_blade_angle_deg=mag_pitch_deg,
    mag_t_blade=mag_t_blade_mm / 1000.0,
    mag_clearance=mag_clearance_mm / 1000.0,
    mag_base_d=mag_base_d_mm / 1000.0,
    mag_base_h=mag_base_h_mm / 1000.0,
    mag_rpm=mag_rpm,
    enable_hs=enable_hs,
    hs_model_name=selected_hs,
    hs_radial_offset=hs_offset_mm / 1000.0,
    hs_angle_deg=hs_angle_deg,
    hs_d_rotor=hs_d_rot_mm / 1000.0,
    hs_h_rotor=hs_h_rot_mm / 1000.0,
    hs_n_rotor_blades=hs_n_rot_blades,
    hs_t_rotor_blade=hs_t_rot_blade_mm / 1000.0,
    hs_gap=hs_gap_mm / 1000.0,
    hs_stator_thick=hs_stator_thick_mm / 1000.0,
    hs_n_stator_slots=hs_n_slots,
    hs_clearance=hs_clearance_mm / 1000.0,
    hs_base_d=hs_base_d_mm / 1000.0,
    hs_base_h=hs_base_h_mm / 1000.0,
    hs_rpm=hs_rpm,
    lin_tol=lin_tol_mm / 1000.0,
)

cache_key = params.cache_key()
if st.session_state.get("cad_key") != cache_key:
    try:
        with st.spinner("Generating NovAseptic + IKA UTE B-Rep CAD and tessellating STLs..."):
            st.session_state["cad_result"] = build_bottom_mixer_assembly(params)
            st.session_state["cad_key"] = cache_key
            st.session_state["cad_error"] = None
    except Exception as exc:
        st.session_state["cad_error"] = str(exc)

if st.session_state.get("cad_error"):
    st.error(f"Geometry error: {st.session_state['cad_error']}")
    st.info("Tip: Click 'Match Vessel & Opposite Offsets to Models' in the sidebar to auto-space both mixers.")
    st.stop()

result = st.session_state["cad_result"]
meta = result.metadata

tab_view, tab_of, tab_docs = st.tabs(
    ["3D Preview & STL Export", "OpenFOAM Dictionaries", "OEM Datasheets & Equations"]
)

with tab_view:
    mx_mm, my_mm = meta["mag_xy_mm"]
    hx_mm, hy_mm = meta["hs_xy_mm"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Liquid Volume", f"{meta['volume_L']:,.1f} L")
    c2.metric("Mag Center (X, Y)", f"({mx_mm:.0f}, {my_mm:.0f}) mm")
    c3.metric("HS Center (X, Y)", f"({hx_mm:.0f}, {hy_mm:.0f}) mm")
    c4.metric("Center Separation", f"{meta['center_distance_mm']:.0f} mm")

    col_3d, col_dl = st.columns([2.2, 1.0])
    with col_3d:
        v1, v2, v3 = st.columns(3)
        ves_op = v1.slider("Vessel Opacity", 0.0, 1.0, 0.14, 0.05)
        mrf_op = v2.slider("MRF Zones Opacity", 0.0, 1.0, 0.25, 0.05)
        zoom_mag = v3.checkbox("Isolate Mixers Only (Hide Vessel)", value=False)

        fig = go.Figure()
        style = {
            "vesselWall": ("#4A90E2", 0.0 if zoom_mag else ves_op),
            "liquidSurface": ("#7ED6DF", 0.0 if zoom_mag else max(ves_op, 0.22)),
            "magImpeller": ("#C0C6CC", 1.0),
            "magBase": ("#7F8C8D", 1.0),
            "rotatingZone_mag": ("#E74C3C", mrf_op),
            "hsRotor": ("#F1C40F", 1.0),
            "hsStator": ("#2C3E50", 0.85),
            "rotatingZone_hs": ("#9B59B6", mrf_op),
        }

        for fname, regions in result.stl_parts.items():
            for patch_name, verts, tris in regions:
                color, opacity = style.get(patch_name, ("#95A5A6", 0.8))
                if opacity <= 0.0 or len(tris) == 0:
                    continue
                fig.add_trace(
                    go.Mesh3d(
                        x=verts[:, 0], y=verts[:, 1], z=verts[:, 2],
                        i=tris[:, 0], j=tris[:, 1], k=tris[:, 2],
                        name=patch_name, color=color, opacity=opacity,
                        flatshading=True, showlegend=True,
                    )
                )

        fig.update_layout(
            height=620,
            margin=dict(l=0, r=0, t=10, b=0),
            scene=dict(xaxis_title="X [m]", yaxis_title="Y [m]", zaxis_title="Z [m]", aspectmode="data"),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col_dl:
        st.subheader("Export to OpenFOAM")
        include_step = st.checkbox("Include STEP CAD files in ZIP", value=False)
        mag_tag = selected_mag.split("(")[0].strip().lower().replace(" ", "_").replace("/", "_")
        hs_tag = selected_hs.lower().replace(" ", "_")
        st.download_button(
            "Download OpenFOAM Case Bundle (.zip)",
            data=build_openfoam_zip(result, include_step=include_step),
            file_name=f"openfoam_{mag_tag}_{hs_tag}_T{int(T_mm)}mm.zip",
            mime="application/zip",
            type="primary",
            use_container_width=True,
        )
        st.caption(
            "Populates `constant/triSurface/*.stl`, `constant/MRFProperties`, "
            "`system/blockMeshDict`, and `system/surfaceFeatureExtractDict`."
        )
        st.divider()
        st.subheader("Individual STL Files")
        for fname, regions in result.stl_parts.items():
            st.download_button(
                f"{fname} ({meta['triangle_counts'][fname]:,} tris)",
                data=build_ascii_stl(regions),
                file_name=fname,
                mime="application/sla",
                use_container_width=True,
                key=f"dl_{fname}",
            )

with tab_of:
    st.markdown("**`constant/MRFProperties`**")
    st.code(generate_mrf_properties(meta), language="cpp")
    st.markdown("**`system/snappyHexMeshDict` (Key Blocks)**")
    st.code(generate_snappy_snippet(meta), language="cpp")
    st.markdown("**`system/blockMeshDict`**")
    st.code(generate_block_mesh_dict(meta), language="cpp")

with tab_docs:
    st.subheader("1. IKA ULTRA-TURRAX® UTE Bottom-Entry Disperser Presets")
    hs_rows = []
    for name, pre in IKA_UTE_PRESETS.items():
        hs_rows.append(
            f"| {name} | `{pre['generator_code']}` | {pre['hs_stator_od_mm']:.0f} | "
            f"{pre['hs_d_rotor_mm']:.0f} | {pre['default_rpm']:.0f} | {pre['motor_kw']:.2f} | {pre['batch_range_L']} |"
        )
    st.markdown(
        "| IKA Model | Generator | Stator OD [mm] | Rotor OD [mm] | Speed (50 Hz) [RPM] | Motor [kW] | Batch Range (H2O) |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
        + "\n".join(hs_rows)
    )

    st.subheader("2. NovAseptic® GMP Magnetic Mixer Presets")
    mag_rows = []
    for name, pre in NOVASEPTIC_GMP_PRESETS.items():
        mag_rows.append(
            f"| {name} | `{pre['code']}` | {pre['mag_D_mm']:.0f} | {pre['mag_h_head_mm']:.0f} | "
            f"{pre['mag_base_d_mm']:.0f} | {pre['recommended_mag_offset_mm']:.0f} | {pre['recommended_hs_offset_mm']:.0f} |"
        )
    st.markdown(
        "| Model Preset | Head Code | Head OD A [mm] | Head Height B [mm] | Tank Plate OD [mm] | Default Mag Offset [mm] | Default HS Offset [mm] |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
        + "\n".join(mag_rows)
    )

    st.markdown(
        """
**3. Key Equations & CFD Setup Notes**
* **Opposite-Side Off-Center Placement**: By default, the NovAseptic® magnetic mixer sits at negative offset (`X = -140 mm, Y = 0`) and the IKA UTE 115 high-shear mixer sits at positive offset (`X = +185 mm, Y = 0`). Both **Polar (`Radius`, `Angle`)** and **Cartesian (`X`, `Y`)** modes accept negative (`-`) values.
* **Rotor Tip Speed**: $v_{\\text{tip}} = \\pi D_{\\text{rotor}} N / 60$ (for **IKA UTE 115** with $D_{\\text{rotor}} = 96\\ \\text{mm}$ and $115\\ \\text{mm}$ stator OD: $v_{\\text{tip}} = 15.1\\ \\text{m/s}$ at $3,000\\ \\text{RPM}$ [50 Hz] and $18.1\\ \\text{m/s}$ at $3,600\\ \\text{RPM}$ [60 Hz]).
* **MRF Shear-Gap Isolation**: `rotatingZone_hs.stl` sits at $r_{\\text{MRF}} = r_{\\text{rotor}} + 0.5\\,\\delta_{\\text{gap}}$, enclosing the rotating rotor teeth while keeping `hsStator` strictly stationary.
"""
    )
