# GAIA — Geotechnical Analysis for Informed Applications

GAIA is a free, open-source Windows desktop app for soil and geotechnical
laboratories. It guides data entry for common lab tests, runs the
calculations, keeps an audit trail of every edit, and produces a PDF report
for each test and a combined project report.

Everything runs on **one computer**: no account, no license key, no internet
connection. Your data stays in `Documents\GAIA\` as plain JSON files you can
back up or copy like any other folder.

## Download (Windows)

1. Go to [Releases](https://github.com/andodesignslab-ship-it/gaia-releases/releases/latest)
   and download `GAIA-v0.2.1-win64.zip`.
2. Unzip it anywhere (for example `C:\Programs\GAIA`).
3. Run `GAIA\GAIA.exe`.

Windows SmartScreen may warn that the app is from an unknown publisher,
because the build is not code-signed. Choose **More info → Run anyway**.

## Tests supported

| Test | Standard |
|---|---|
| Moisture content | ASTM D2216 |
| Density — wet, dry, min, max, theoretical max | ASTM D7263 / D4253 / D4254 |
| Specific gravity (pycnometer) | ASTM D854 Method B |
| pH (water and 0.01 M CaCl₂) | ASTM D4972 |
| Particle size — hydrometer | ASTM D7928 |
| Particle size — sieve analysis | ASTM D422 |
| Particle size — laser diffraction | Instrument CSV import |
| Loss on ignition | ASTM D2974 |
| Water holding capacity | Lab procedure |
| Permeability — constant head | ASTM D2434 |
| Permeability — falling head | ASTM D5084 |

Derived estimates, calculated from the tests above:

- **Density from Moisture Content**: when the MC test measured the specimen
  volume, Density can take ρ_wet and ρ_d from the MC record. Marking the wet
  specimen as 100 % saturated gives porosity n = (ρ_wet − ρd)/ρw.
- **Kozeny–Carman hydraulic conductivity** from the particle-size D10 and
  porosity: measured porosity (saturated Density specimen) when available,
  otherwise from dry density (Density or MC) and Gs (measured or assumed).
- **Kozeny–Carman, organic-corrected**: when LOI is recorded, dry density and
  porosity can be estimated from organic content (Adams 1973 mixing model and
  a SOM–WHC saturating fit). The fit parameters are editable under
  *Reference relations…* and can be replaced with your own lab's calibration.

These are screening estimates, not a substitute for measured permeability.
GAIA implements the calculations of the listed standards; it does not include
the standards themselves, which you should obtain from ASTM.

## Run from source

Requires Python 3.12+ on Windows (Linux and macOS should work for running
from source but are untested).

```
git clone https://github.com/andodesignslab-ship-it/gaia-releases.git
cd gaia-releases
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run_gaia.py
```

Check the calculations with the verify scripts, for example:

```
python verify_kc.py
```

## Build the Windows executable

```
build_GAIA.bat
```

The build lands in `dist\GAIA\`. Zip that whole folder to share it.

## Project layout

```
gaia/
  main.py              app entry point
  config.py            workspace location and app constants
  storage.py           project registry and workspace folders
  tests/<test>/        one package per test:
      protocol.py        metadata and constants (no Qt, no I/O)
      calc.py            equations (pure functions)
      storage.py         JSON record I/O
      data_entry.py      Qt data-entry dialog
      report.py          PDF report (ReportLab)
  tests/kozeny_carman/ derived KC estimate (calc, sources, reference, report)
  ui/                  main window, project views, sample data hub
  reports/             project-wide PDF and CSV
```

## Contributing

Issues and pull requests are welcome. Please keep equations in `calc.py`
traceable to their standard or published source, and add or extend a verify
script when you change a calculation.

## How to Cite

If you use GAIA in your research, please cite it as:

**APA:**
> Ospina Parra, A. (2026). *GAIA: Geotechnical Analysis & Intelligence Assistant* (Version 0.2.1) [Software]. GitHub. https://github.com/andodesignslab-ship-it/gaia-releases

**BibTeX:**
```bibtex
@software{ospina_parra_2026_gaia,
  author    = {Ospina Parra, Andres},
  title     = {{GAIA}: Geotechnical Analysis \& Intelligence Assistant},
  year      = {2026},
  version   = {0.2.1},
  license   = {MIT},
  url       = {https://github.com/andodesignslab-ship-it/gaia-releases},
}
```

**Developed by:** Andres Ospina Parra  
**License:** MIT — free to use, modify, and redistribute with attribution.

## Author and license

GAIA is written and maintained by **Andres Ospina Parra**.
Released under the [MIT License](LICENSE).
