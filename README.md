# OpenFOAM Stirred Vessel & Impeller CAD Generator

A parametric Streamlit + CadQuery package (plus standalone CLI script) that builds watertight, SI-unit (meter) ASCII STL files and matching OpenFOAM meshing dictionaries for stirred-tank CFD simulations (`snappyHexMesh`, MRF, and AMI).

## Included Files
- `app.py` — Streamlit web application with 3D preview and OpenFOAM ZIP/STL download.
- `vessel_cad/` — Core parametric CadQuery builder, validator, and OpenFOAM exporter package.
- `generate_vessel_stl.py` — Standalone CLI script to generate STLs directly inside an OpenFOAM case folder without launching Streamlit.
- `pyproject.toml`, `requirements.txt`, `packages.txt` — Installation and Streamlit Cloud deployment files.

## Quick Start (Streamlit App)
```bash
conda create -n of-vessel python=3.11 -y
conda activate of-vessel
conda install -c conda-forge cadquery -y
pip install -e .
streamlit run app.py
```

## Quick Start (Standalone CLI Script)
```bash
python generate_vessel_stl.py
```
