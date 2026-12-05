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

**Found a bug or have a suggestion?**
Open an issue at [github.com/andodesignslab-ship-it/gaia-releases/issues](https://github.com/andodesignslab-ship-it/gaia-releases/issues).
Your feedback helps prioritize future tests, fixes, and improvements.

## Citing GAIA

If you use GAIA in your research or coursework, please cite it as:

**APA:**
> Ospina Parra, A. (2026). *GAIA — Geotechnical Analysis for Informed Applications*
> (v0.2.1) [Software]. Zenodo.
> https://doi.org/10.5281/zenodo.24868628

**BibTeX:**
```bibtex
@software{ospina_parra_gaia_2026,
  author    = {Ospina Parra, Andres},
  title     = {{GAIA} -- {G}eotechnical {A}nalysis for {I}nformed {A}pplications},
  year      = {2026},
  version   = {0.2.1},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.24868628},
  url       = {https://doi.org/10.5281/zenodo.24868628},
  license   = {MIT}
}
```

## AI Assistance Disclosure

GAIA was developed with the assistance of **Claude** (Anthropic), an AI cloud-based
coding assistant. AI assistance was used throughout the software development lifecycle,
including code writing, debugging, UI design, protocol logic implementation, and
documentation drafting.

All AI-generated code and content was reviewed, validated, and approved by the author.
The author remains fully responsible and accountable for the accuracy, design, and
scientific integrity of this application, including all implemented ASTM protocols,
calculation engines, and reported outputs.

This disclosure follows the responsible AI use framework recommended by Springer Nature
for scientific software and publications:

> *"The use of machine learning and any AI tools for data analysis must be disclosed."*
> — Nature Geoscience Editorial, Vol. 19, p. 1257 (2026).
> https://doi.org/10.1038/s41561-026-02149-0

**AI tool used:** Claude (Anthropic) — cloud-based large language model assistant  
**Scope of use:** Software development, code generation, documentation  
**Human oversight:** All outputs reviewed and validated by Andres Ospina Parra  
**Data and protocols:** ASTM standards and constants supplied directly by the author;
AI was not used to infer or generate scientific constants or tolerances

## Author and license

GAIA is written and maintained by **Andres Ospina Parra**.
Released under the [MIT License](LICENSE).
