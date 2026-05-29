# IFC2Solar — IFC to Solar Analysis Report Generator

## Project Overview

A CLI tool that reads Industry Foundation Classes (IFC) building models and generates a comprehensive solar analysis report. The tool parses building geometry from IFC files, calculates solar radiation on building surfaces (walls, roofs, windows), accounts for self-shading, and outputs an HTML report with charts, tables, and visualizations.

**Target audience:** Architects, urban planners, energy consultants evaluating solar potential of existing buildings or designs.

## Architecture & Tech Stack

- **Language:** Python 3.10+
- **IFC Parsing:** IfcOpenShell (pip: ifcopenshell)
- **Solar calculations:** pvlib (for solar position, clear-sky radiation models)
- **Numeric:** NumPy, SciPy (spatial calculations, ray-triangle intersection for shading)
- **Report output:** Jinja2 + Plotly (interactive HTML) OR matplotlib (static)
- **Geometry:** trimesh or numpy-stl for mesh operations (optional, IfcOpenShell has geometry utils)
- **CLI:** Click or argparse

## Key Dependencies

```txt
ifcopenshell>=0.8.0
pvlib>=0.10.0
numpy>=1.24
scipy>=1.10
click>=8.0
jinja2>=3.0
plotly>=5.15
pandas>=2.0
```

## Project Structure

```
IFC2Solar/
├── ifc2solar/
│   ├── __init__.py
│   ├── cli.py                # CLI entry point (click)
│   ├── parser.py             # IFC parsing & geometry extraction
│   ├── geometry.py           # Surface extraction, normals, orientation
│   ├── solar.py              # Solar position & radiation calculations
│   ├── shading.py            # Self-shading & shadow analysis
│   ├── report.py             # HTML report generation
│   └── utils.py              # Helpers (coordinate transforms, units)
├── templates/
│   └── report.html           # Jinja2 HTML report template
├── tests/
│   ├── test_parser.py
│   ├── test_solar.py
│   └── fixtures/             # Small test IFC files
├── examples/
│   └── sample_report.html    # Example output
├── CLAUDE.md                 # This file
├── README.md
├── pyproject.toml
└── requirements.txt
```

## Implementation Plan

### Phase 1: IFC Parsing & Geometry Extraction
1. Use IfcOpenShell to open `.ifc` files
2. Extract building elements by type: IfcWall, IfcRoof, IfcSlab (roof only), IfcWindow, IfcShadingDevice, IfcBuildingElementProxy (for complex shading)
3. For each element, extract:
   - **Geometry:** vertices and faces (triangulated mesh for each element)
   - **Placement:** local placement -> world coordinate transform
   - **Material/Properties:** if available (colour, transmittance for windows)
   - **Type/Function:** what kind of element it is
4. Use `ifcopenshell.geometry` for shape extraction with `apply_openings=True` to handle openings (windows/doors cut out from walls)

### Phase 2: Surface Orientation & Solar Geometry
1. For each extracted face, compute:
   - **Face normal** (outward-facing direction)
   - **Surface azimuth** (0° = North, 180° = South — architectural convention)
   - **Surface tilt** (0° = horizontal up, 90° = vertical, 180° = overhang)
   - **Surface area**
2. Use pvlib to calculate:
   - **Solar position** (sun altitude, azimuth) for given latitude/longitude
   - **Clear-sky GHI, DNI, DHI** (global, direct normal, diffuse horizontal)
   - **Solar time** corrections
3. Surface incident radiation:
   - Direct component: DNI × cos(incidence angle on surface)
   - Diffuse component: view-factor model (isotropic sky or Perez)
   - Reflected component: ground albedo (default 0.2, configurable)

### Phase 3: Self-Shading Analysis
1. For each surface point/time, determine if it's in shadow from:
   - Other building elements (windows, walls, roofs, shading devices)
   - The surface itself (curved/stepped geometries)
2. Implement ray-triangle intersection using Möller–Trumbore algorithm
3. Represent sun direction as ray, test intersection with all building triangles
4. Optimization: spatial partitioning (grid) or bounding box hierarchy to avoid O(n²)

### Phase 4: Report Generation
1. HTML report with:
   - **Summary table:** per-surface (wall/roof) solar radiation (kWh/m²/year)
   - **Best/worst surfaces:** Top 10 highest solar gain surfaces
   - **Shading analysis:** which elements cast the most shade
   - **Timeline:** monthly/annual solar radiation per orientation
   - **Total building solar score** (kWh/year)
2. Interactive Plotly charts:
   - Sun path diagram
   - Radiation heatmap on building surfaces
   - Monthly radiation bar chart per orientation
   - Shading loss breakdown
3. 3D viewer snapshot or embedded Plotly 3D scene showing the model colored by solar radiation

## Data Flow

```
IFC File → IfcOpenShell → Mesh Elements (vertices, faces)
                          ↓
              Surface Analysis (normals, orientation, area)
                          ↓
              Solar Position (pvlib: lat/lon, time range)
                          ↓
              Incident Radiation (direct + diffuse on each face)
                          ↓
              Shading Check (ray-triangle intersection, per face per time step)
                          ↓
              Accumulated Radiation (hourly → daily → monthly → yearly)
                          ↓
              Report Generation (HTML + Plotly charts)
```

## CLI Interface

```bash
# Basic usage
ifc2solar input.ifc --lat 41.3874 --lon 2.1686 --output report.html

# With options
ifc2solar input.ifc \
  --lat 41.3874 --lon 2.1686 \
  --timezone "Europe/Madrid" \
  --year 2025 \
  --albedo 0.2 \
  --timestep 1  # hours between calculations (default: 1) \
  --skip-shading  # skip expensive shading calculation \
  --resolution low|medium|high  # controls timestep + shading ray density \
  --output report.html
```

## Edge Cases & Constraints

1. **No IfcSite for location:** Model may lack geo-referencing (lat/lon). Make lat/lon required CLI args.
2. **Non-triangulated geometry:** IfcOpenShell can tessellate on-the-fly via `ifcopenshell.geometry`
3. **Very large models:** Large buildings = thousands of faces. O(n²) shading is expensive. Implement spatial indexing.
4. **Curtain walls:** Often expressed as IfcCurtainWall, should be treated as transparent or semi-transparent
5. **Complex roofs:** Multi-pitch, valleys, dormers — each roof face needs individual treatment
6. **Internal walls:** Filter by IfcWall type (not all walls are external). Use property sets or IfcRelSpaceBoundary
7. **Units:** IFC uses meters. All calculations in SI (m², kWh).
8. **Nearby buildings (context shading):** In IFC, nearby buildings are also IfcBuilding elements or IfcBuildingElementProxy — optionally include them as shading geometry but don't report on them.

## Verification

Run the tool against a simple box-building IFC (e.g., a 10×10×5 m box) at a known location:
- South-facing wall at latitude 41° (Barcelona) should get ~1,500-1,800 kWh/m²/year
- North-facing wall should get significantly less
- Roof should get the most (flat roof ≈ horizontal surface: ~1,800-2,200 kWh/m²/year)
- Window areas should be reported separately as "solar gain potential through glazing"

Compare results against known PVGIS/SolarGIS data for sanity checking.

## Testing

- Unit test geometry extraction on a simple IFC file
- Unit test normal/orientation calculation
- Unit test solar position matches pvlib known values
- Integration test: parse a simple IFC, run analysis, verify report is generated
- Edge cases: empty model, no walls, missing placement, non-geometric IFC

## Key Python APIs to Know

### IfcOpenShell Geometry
```python
import ifcopenshell
import ifcopenshell.geom as geom

model = ifcopenshell.open("model.ifc")
settings = geom.settings()
settings.set(settings.USE_WORLD_COORDS, True)

# Extract shapes with openings applied
iterator = geom.iterator(settings, model, include=("IfcWall", "IfcRoof", "IfcSlab", "IfcWindow", "IfcShadingDevice", "IfcBuildingElementProxy"))
while iterator.next():
    shape = iterator.get()
    element = shape.element  # the IFC element
    verts = shape.geometry.verts  # flat array [x,y,z, x,y,z, ...] in world coords
    faces = shape.geometry.faces   # flat array of triangle indices
```

### pvlib Solar Geometry
```python
import pvlib
from pvlib import location, irradiance, atmosphere

loc = location.Location(latitude, longitude, tz=timezone)
times = pd.date_range("2025-01-01", "2025-12-31", freq="h", tz=timezone)
solar_pos = loc.get_solarposition(times)

# Clear sky radiation
cs = loc.get_clearsky(times, model="ineichen")

# Incident radiation on tilted surface
total_irrad = irradiance.get_total_irradiance(
    surface_tilt=tilt,
    surface_azimuth=azimuth,  # 0=North, 180=South
    dni=cs["dni"],
    dhi=cs["dhi"],
    dni_extra=irradiance.get_extra_radiation(times),
    solar_zenith=solar_pos["apparent_zenith"],
    solar_azimuth=solar_pos["azimuth"],
    model="isotropic"  # or "perez" for better diffuse model
)
```

## Success Criteria

1. `pip install -e .` installs without errors
2. `ifc2solar model.ifc --lat 41.3874 --lon 2.1686` runs end-to-end
3. Output HTML report opens in browser, contains:
   - Per-surface solar radiation table
   - Monthly radiation chart
   - Summary statistics
   - Shading loss analysis (if not skipped)
4. Results are physically plausible (south > north, roof > walls, no negative radiation)

## Don't Forget

- IfcOpenShell uses `ifcopenshell.geom.settings()` not raw ifcopenshell functions for geometry
- pvlib expects pandas Timestamps in the correct timezone
- Surface azimuth in architecture: 0=North, 90=East, 180=South, 270=West
- Solar azimuth in pvlib: 0=South, positive=West (solar convention) — CONVERT
- Test IFC files can be generated programmatically for testing
- ray-triangle intersection efficiency matters for large models
