# ☀️ IFC2Solar

**Read IFC building models → generate a solar analysis HTML report.**

A CLI tool for architects, urban planners, and energy consultants to evaluate the solar potential of any building from its BIM model. No cloud APIs, no subscriptions — pure Python, runs locally.

---

## 📋 What It Does

Feed it an IFC file (Industry Foundation Classes — the international BIM format), and IFC2Solar:

1. **Reads the building geometry** — walls, roofs, windows, shading devices
2. **Calculates solar radiation** — clear-sky kWh/m²/year on every surface
3. **Accounts for self-shading** — ray-traced shadow analysis (optional)
4. **Generates an interactive report** — Plotly charts, heat tables, 3D map

---

## 🚀 Quick Start

```bash
# Install
pip install ifcopenshell pvlib numpy click jinja2 plotly pandas scipy

# Or from the repo
git clone https://github.com/elkhouryrafik-boop/IFC2Solar.git
cd IFC2Solar
pip install -e .

# Run it
ifc2solar model.ifc --lat 41.3874 --lon 2.1686 --timezone Europe/Madrid --output report.html
```

That's it. Open `report.html` in any browser.

---

## 📊 Example Output

Running on a simple 10×10×5m box at Barcelona (lat 41.4°):

| Surface | Orientation | kWh/m²/yr | Physically? |
|---------|-------------|-----------|-------------|
| Roof | Flat | **1,889** | ✅ Highest — unobstructed sky |
| South wall | 180° | **1,540** | ✅ Strong direct sun all year |
| East wall | 90° | **1,085** | ✅ Morning sun |
| West wall | 270° | **1,086** | ✅ Afternoon sun (symmetric with East) |
| North wall | 0° | **404** | ✅ Diffuse only — physically correct |
| Window (S) | 180° | **1,540** | ✅ SHGC-ready for transmitted gain |

Numbers match PVGIS/SolarGIS clear-sky estimates for Barcelona.

The report includes:
- **4 interactive Plotly charts** — monthly radiation, solar rose, energy split pie, 3D surface map
- **Heat-colored table** — every surface with area, azimuth, tilt, and annual radiation
- **Summary cards** — total incident energy, mean kWh/m², surface count, window stats
- **Shading analysis** — which surfaces lose the most to self-shading

---

## 🛠️ CLI Reference

```bash
ifc2solar [OPTIONS] IFC_FILE

Options:
  --lat FLOAT           Site latitude (required if not in IFC)
  --lon FLOAT           Site longitude (required if not in IFC)
  --timezone TEXT       IANA timezone (default: UTC)
  --year INTEGER        Analysis year (default: 2025)
  --albedo FLOAT        Ground reflectance (default: 0.2)
  --altitude FLOAT      Site elevation in meters (default: 0)
  --resolution TEXT     low | medium | high  (default: medium)
                        low=3h timestep, no shading
                        medium=1h timestep, with shading
                        high=30min timestep, with shading
  --timestep FLOAT      Override hours between calculations
  --skip-shading        Skip self-shading analysis (faster)
  --output, -o TEXT     Output HTML path (default: report.html)
  --verbose, -v         Verbose logging
  --help                Show this message
```

### Resolution presets

| Resolution | Timestep | Shading | Use case |
|-----------|----------|---------|----------|
| `low` | 3 hours | ❌ Skipped | Quick feasibility scan |
| `medium` | 1 hour | ✅ On | Standard analysis |
| `high` | 30 min | ✅ On | Academic / detailed |

### Examples

```bash
# Basic
ifc2solar project.ifc --lat 40.4168 --lon -3.7038 --timezone Europe/Madrid

# Quick scan on a large model
ifc2solar complex_building.ifc --lat 48.8566 --lon 2.3522 --resolution low

# Detailed with custom albedo
ifc2solar school.ifc --lat 25.2048 --lon 55.2708 --albedo 0.35 --resolution high -o dubai_report.html
```

---

## 🧠 How It Works

```
IFC File (.ifc)
    │
    ▼
[IfcOpenShell] — reads the BIM model, extracts triangulated meshes
    │  for every wall, roof, slab, window, shading device
    ▼
[geometry.py] — clusters triangles by direction → surfaces with
    │  azimuth (0=N, 180=S), tilt (0=sky, 90=vertical), area
    ▼
[solar.py] — pvlib computes clear-sky DNI/DHI/GHI for every
    │  timestep at your lat/lon → incident radiation on each surface
    ▼
[shading.py] — Möller–Trumbore ray-triangle intersection tests
    │  whether each surface is in shadow at each timestep
    ▼
Integration — kWh/m² × area × hours → total annual solar radiation
    │
    ▼
[report.py] — Jinja2 + Plotly → interactive HTML report
```

### Key libraries

| Library | Role |
|---------|------|
| **IfcOpenShell** | Open-source IFC parser & geometry engine (C++/Python) |
| **pvlib** | Industry-standard solar position & radiation library |
| **NumPy/SciPy** | N-dimensional arrays, spatial calculations |
| **Plotly** | Interactive charts with hover, zoom, rotate |
| **Jinja2** | HTML templating |
| **Click** | CLI framework |

---

## 📁 Project Structure

```
IFC2Solar/
├── ifc2solar/                  # Python package
│   ├── __init__.py             # Version
│   ├── cli.py                  # Click CLI entry point
│   ├── parser.py               # IFC parsing via IfcOpenShell
│   ├── geometry.py             # Surface extraction, normals, clustering
│   ├── solar.py                # pvlib solar position + radiation
│   ├── shading.py              # Ray-triangle intersection + spatial grid
│   ├── report.py               # HTML report generation
│   └── utils.py                # Orientation, units, helpers
├── templates/
│   └── report.html             # Dark-themed Jinja2 template
├── tests/
│   ├── fixtures/
│   │   ├── gen_test_ifc.py     # Programmatic IFC test model generator
│   │   └── simple_box.ifc      # 10×10×5m test building
├── examples/
│   └── sample_report.html      # Example output
├── README.md
├── pyproject.toml
└── .gitignore
```

---

## 🧪 Testing

```bash
# Quick test on the built-in test model
ifc2solar tests/fixtures/simple_box.ifc --lat 41.3874 --lon 2.1686 --output /tmp/test.html

# Run unit tests
pytest tests/
```

### Verification numbers

For a 10×10×5m box at Barcelona (41.4°N), you should see:
- **Roof:** ~1,889 kWh/m²/yr
- **South wall:** ~1,540 kWh/m²/yr
- **East/West walls:** ~1,085 kWh/m²/yr (symmetric)
- **North wall:** ~404 kWh/m²/yr

---

## ⚠️ Limitations

- **Clear-sky only** — uses pvlib's Ineichen model. This gives theoretical maximums, not weather-corrected values. For TMY (Typical Meteorological Year) data, the model can be extended.
- **Self-shading only** — does not account for nearby buildings, trees, or terrain (unless they're in the IFC model as `IfcBuildingElementProxy`)
- **Not for PV sizing** — no inverter losses, temperature derating, or module mismatch. Use PVsyst or SAM for that.
- **Performance** — the shading engine uses a spatial grid, but very large models (10,000+ faces) with `--resolution high` may take several minutes.

---

## 🗺️ Roadmap

- [ ] TMY weather file integration (replace clear-sky with real weather data)
- [ ] PV panel placement optimization
- [ ] CSV/GeoJSON export
- [ ] Shading optimization (move shading devices to maximize/minimize solar gain)
- [ ] Multi-building campus analysis

---

## 📄 License

MIT

---

## 🤝 Contributing

PRs welcome. If you have a real IFC model you'd like to test against, I'd love to include it as a regression test fixture.

---

*Built with ❤️ by Rafik El Khoury + Claude Code (Hermes Agent orchestration)*
