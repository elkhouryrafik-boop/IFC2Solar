"""CLI entry point for IFC2Solar."""

from __future__ import annotations

import logging
import sys
import time

import click

from . import __version__

RESOLUTION_MAP = {
    # name -> (timestep_hours, do_shading)
    "low": (3.0, False),
    "medium": (1.0, True),
    "high": (0.5, True),
}


def _setup_logging(verbose: bool):
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.argument("ifc_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--lat", "latitude", type=float, default=None, help="Site latitude (deg).")
@click.option("--lon", "longitude", type=float, default=None, help="Site longitude (deg).")
@click.option("--timezone", default="UTC", show_default=True, help="IANA timezone, e.g. Europe/Madrid.")
@click.option("--year", type=int, default=2025, show_default=True, help="Analysis year.")
@click.option("--albedo", type=float, default=0.2, show_default=True, help="Ground albedo.")
@click.option("--altitude", type=float, default=0.0, show_default=True, help="Site altitude (m).")
@click.option("--timestep", type=float, default=None,
              help="Hours between calculations. Overrides --resolution timestep.")
@click.option("--resolution", type=click.Choice(["low", "medium", "high"]),
              default="medium", show_default=True,
              help="low=3h/no shading, medium=1h/shading, high=30min/shading.")
@click.option("--skip-shading", is_flag=True, default=False, help="Skip shading calculation.")
@click.option("--output", "-o", default="report.html", show_default=True, help="Output HTML path.")
@click.option("--verbose", "-v", is_flag=True, default=False, help="Verbose logging.")
@click.version_option(__version__, prog_name="ifc2solar")
def main(ifc_file, latitude, longitude, timezone, year, albedo, altitude,
         timestep, resolution, skip_shading, output, verbose):
    """Read an IFC building model and generate a solar analysis HTML report.

    \b
    Example:
      ifc2solar model.ifc --lat 41.3874 --lon 2.1686 \\
        --timezone Europe/Madrid --output report.html
    """
    _setup_logging(verbose)
    t_start = time.time()

    # Lazy imports so --help works without heavy deps installed.
    from .parser import parse_ifc
    from .geometry import all_triangles
    from .solar import build_solar_context, compute_surface_solar
    from .shading import compute_shading_masks
    from .report import build_report

    res_timestep, res_shading = RESOLUTION_MAP[resolution]
    timestep_hours = timestep if timestep is not None else res_timestep
    do_shading = res_shading and not skip_shading

    click.echo(f"Parsing {ifc_file} ...")
    parsed = parse_ifc(ifc_file)

    if not parsed.surfaces:
        click.echo("No solar surfaces found in the IFC model. Nothing to report.", err=True)
        sys.exit(2)

    # Resolve lat/lon: CLI overrides file, else require it.
    lat = latitude if latitude is not None else parsed.site_latitude
    lon = longitude if longitude is not None else parsed.site_longitude
    if lat is None or lon is None:
        click.echo(
            "Latitude/longitude required (model has no IfcSite geo-reference). "
            "Pass --lat and --lon.",
            err=True,
        )
        sys.exit(2)

    click.echo(
        f"Found {len(parsed.surfaces)} surfaces "
        f"({', '.join(f'{k}:{v}' for k, v in parsed.counts.items())})."
    )

    click.echo(
        f"Computing solar context: lat={lat:.4f} lon={lon:.4f} tz={timezone} "
        f"year={year} timestep={timestep_hours}h ..."
    )
    ctx = build_solar_context(
        latitude=lat, longitude=lon, timezone=timezone, year=year,
        timestep_hours=timestep_hours, albedo=albedo, altitude=altitude,
    )

    masks = None
    if do_shading:
        obstacles = all_triangles(parsed.surfaces)
        click.echo(
            f"Shading analysis over {len(ctx.times)} timesteps "
            f"against {len(obstacles)} triangles ..."
        )
        click.echo(
            "  (For ~hourly timesteps on a medium building (~1000 faces), "
            "this takes ~30 seconds.)"
        )
        with click.progressbar(length=len(parsed.surfaces), label="  ray casting") as bar:
            last = {"n": 0}

            def _prog(done, total):
                bar.update(done - last["n"])
                last["n"] = done

            masks = compute_shading_masks(ctx, parsed.surfaces, obstacles, progress=_prog)
    else:
        click.echo("Shading analysis skipped.")

    click.echo("Integrating radiation per surface ...")
    results = []
    for surf in parsed.surfaces:
        mask = masks.get(surf.id) if masks else None
        results.append(compute_surface_solar(ctx, surf, shading_mask=mask))

    meta = {
        "project_name": parsed.project_name,
        "ifc_file": ifc_file,
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "timezone": timezone,
        "year": year,
        "albedo": albedo,
        "timestep_hours": timestep_hours,
        "resolution": resolution,
        "shading": "on" if do_shading else "off",
        "version": __version__,
    }

    out = build_report(results, meta=meta, output_path=output)
    elapsed = time.time() - t_start
    click.echo(f"Done in {elapsed:.1f}s. Report: {out}")


if __name__ == "__main__":
    main()
