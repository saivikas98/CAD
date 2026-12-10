import plotly.graph_objects as go
import streamlit as st

from vessel_cad import (
    BottomMixerVesselParams,
    build_ascii_stl,
    build_bottom_mixer_assembly,
    build_openfoam_zip,
    generate_block_mesh_dict,
    generate_mrf_properties,
    generate_snappy_snippet,
)

st.set_page_config(page_title="OpenFOAM Bottom-Mount Mixers CAD", layout="wide")
st.title("OpenFOAM Bottom-Mount Magnetic & High-Shear Mixer CAD")
st.caption(
    "Parametric CadQuery B-Rep generator for bottom-entry magnetic impellers and "
    "rotor-stator high-shear mixers -> Watertight SI-unit ASCII STLs & MRFProperties."
)

with st.sidebar:
    st.header("1. Vessel")
    T_mm = st.number_input("Vessel Diameter, T [mm]", 100.0, 3000.0, 600.0, step=20.0)
    H_mm = st.number_input("Liquid Height, H [mm]", 100.0, 4000.0, 800.0, step=20.0)
    bottom_type = st.selectbox("Bottom Head", ["elliptical", "flat"], index=0)

    st.header("2. Bottom-Mount Magnetic Mixer")
    enable_mag = st.checkbox("Enable Magnetic Mixer", value=True)
    mag_offset_mm = st.number_input("Radial Offset [mm]", 0.0, T_mm * 0.38, 0.0, step=5.0, disabled=not enable_mag)
    mag_angle_deg = st.slider("Angular Position [deg]", 0.0, 360.0, 0.0, step=15.0, disabled=not enable_mag)
    mag_D_mm = st.number_input("Impeller Diameter [mm]", 30.0, T_mm * 0.5, 140.0, step=5.0, disabled=not enable_mag)
    mag_n_blades = st.slider("Magnetic Blades", 3, 8, 6, disabled=not enable_mag)
    mag_pitch_deg = st.slider("Blade Pitch [deg]", 0.0, 60.0, 30.0, step=5.0, disabled=not enable_mag)
    mag_rpm = st.number_input("Magnetic Speed [RPM]", 10.0, 1500.0, 300.0, step=25.0, disabled=not enable_mag)

    st.header("3. Bottom-Mount High-Shear Mixer")
    enable_hs = st.checkbox("Enable High-Shear Rotor-Stator", value=True)
    hs_offset_mm = st.number_input("HS Radial Offset [mm]", 0.0, T_mm * 0.38, 160.0, step=5.0, disabled=not enable_hs)
    hs_angle_deg = st.slider("HS Angular Position [deg]", 0.0, 360.0, 0.0, step=15.0, disabled=not enable_hs)
    hs_d_rot_mm = st.number_input("Rotor Diameter [mm]", 25.0, T_mm * 0.30, 70.0, step=2.0, disabled=not enable_hs)
    hs_h_rot_mm = st.number_input("Rotor Height [mm]", 10.0, 100.0, 32.0, step=2.0, disabled=not enable_hs)
    hs_gap_mm = st.number_input("Rotor-Stator Gap [mm]", 1.5, 15.0, 4.0, step=0.5, disabled=not enable_hs)
    hs_n_slots = st.slider("Stator Slots", 6, 24, 12, disabled=not enable_hs)
    hs_rpm = st.number_input("High-Shear Speed [RPM]", 500.0, 12000.0, 3000.0, step=250.0, disabled=not enable_hs)

    st.header("4. STL Mesh Resolution")
    lin_tol_mm = st.select_slider("Linear Deflection [mm]", [0.1, 0.2, 0.5], value=0.2)

params = BottomMixerVesselParams(
    T=T_mm / 1000.0,
    H=H_mm / 1000.0,
    bottom_type=bottom_type,
    enable_mag=enable_mag,
    mag_radial_offset=mag_offset_mm / 1000.0,
    mag_angle_deg=mag_angle_deg,
    mag_D=mag_D_mm / 1000.0,
    mag_n_blades=mag_n_blades,
    mag_blade_angle_deg=mag_pitch_deg,
    mag_rpm=mag_rpm,
    enable_hs=enable_hs,
    hs_radial_offset=hs_offset_mm / 1000.0,
    hs_angle_deg=hs_angle_deg,
    hs_d_rotor=hs_d_rot_mm / 1000.0,
    hs_h_rotor=hs_h_rot_mm / 1000.0,
    hs_gap=hs_gap_mm / 1000.0,
    hs_n_stator_slots=hs_n_slots,
    hs_rpm=hs_rpm,
    lin_tol=lin_tol_mm / 1000.0,
)

cache_key = params.cache_key()
if st.session_state.get("cad_key") != cache_key:
    try:
        with st.spinner("Generating B-Rep CAD and tessellating OpenFOAM STLs..."):
            st.session_state["cad_result"] = build_bottom_mixer_assembly(params)
            st.session_state["cad_key"] = cache_key
            st.session_state["cad_error"] = None
    except Exception as exc:
        st.session_state["cad_error"] = str(exc)

if st.session_state.get("cad_error"):
    st.error(f"Geometry error: {st.session_state['cad_error']}")
    st.stop()

result = st.session_state["cad_result"]
meta = result.metadata

tab_view, tab_of = st.tabs(["3D Preview & Export", "OpenFOAM Dictionaries"])

with tab_view:
    c1, c2, c3 = st.columns(3)
    c1.metric("Liquid Volume", f"{meta['volume_L']:.1f} L")
    c2.metric("Active MRF Zones", len(meta["mrf_zones"]))
    c3.metric("Total STL Triangles", f"{sum(meta['triangle_counts'].values()):,}")

    col_3d, col_dl = st.columns([2.2, 1.0])
    with col_3d:
        v1, v2 = st.columns(2)
        ves_op = v1.slider("Vessel Opacity", 0.0, 1.0, 0.16, 0.05)
        mrf_op = v2.slider("MRF Zones Opacity", 0.0, 1.0, 0.28, 0.05)

        fig = go.Figure()
        style = {
            "vesselWall": ("#4A90E2", ves_op),
            "liquidSurface": ("#7ED6DF", max(ves_op, 0.25)),
            "magImpeller": ("#E67E22", 1.0),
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
        st.subheader("OpenFOAM Bundle")
        include_step = st.checkbox("Include STEP files", value=False)
        st.download_button(
            "Download OpenFOAM Case Bundle (.zip)",
            data=build_openfoam_zip(result, include_step=include_step),
            file_name=f"openfoam_bottom_mixers_T{int(T_mm)}mm.zip",
            mime="application/zip",
            type="primary",
            use_container_width=True,
        )
        st.divider()
        st.subheader("Individual STLs")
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
