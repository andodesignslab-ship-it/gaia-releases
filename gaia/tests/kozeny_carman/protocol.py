"""
Kozeny–Carman hydraulic-conductivity estimate — metadata and constants.

This is a DERIVED calculation: it has no data entry of its own. It reads
D10 from a particle-size test (Sieve / Hydrometer / Laser PSA), dry
density from the Density test, Gs from the Specific Gravity test (or an
assumed value), and — for the organic-corrected variant — LOI and WHC.

Pure metadata: no Qt, no I/O.
"""

from __future__ import annotations

# Same physical constants as the Laser PSA KC estimate, so both agree.
from ..laser_psa.protocol import KC_G, KC_MU, KC_RHO_W  # noqa: F401

TEST_CODE_PSD = "K·KC"
TEST_CODE_OM  = "K·KC·OM"
TEST_NAME_PSD = "Hydraulic Conductivity — Kozeny–Carman (PSD)"
TEST_NAME_OM  = "Hydraulic Conductivity — Kozeny–Carman (Organic-corrected)"

# Water density used to turn ρd into porosity (same as Laser PSA).
RHO_W_POROSITY: float = 1.0          # g/cm³

# Kozeny–Carman: k = (ρw·g/μ) · n³/(1−n)² · D10²/180
KC_CONSTANT: float = 180.0

# Assumed specific gravity offered when the user opts for an assumed Gs.
DEFAULT_ASSUMED_GS: float = 2.65

# PSD tests that can supply D10, in default-preference order.
D10_SOURCES: tuple[str, ...] = ("sieve_analysis", "laser_psa", "hydrometer")
D10_SOURCE_LABELS: dict[str, str] = {
    "sieve_analysis": "Sieve analysis (combined curve)",
    "laser_psa":      "Laser PSA",
    "hydrometer":     "Hydrometer",
}

GS_MEASURED = "measured"
GS_ASSUMED  = "assumed"

# ---------------------------------------------------------------------------
# Organic-correction routes
# ---------------------------------------------------------------------------
# ρd source:  measured (Density test) | estimated from LOI (Adams 1973 fit)
# n method:   Gs-based  n = 1 − ρd/(Gs·ρw)
#             WHC-based n = (WHC/100)·ρd/ρw   (saturated pore volume per g solids)
RHO_D_MEASURED  = "measured"
RHO_D_ESTIMATED = "adams"
N_FROM_GS  = "gs"
N_FROM_WHC = "whc"
# Porosity already measured by another test (Density, saturated wet specimen:
# n = (ρ_wet − ρ_d)/ρ_w). Only paired with measured ρd.
N_MEASURED = "measured"

ROUTES: tuple[tuple[str, str], ...] = (
    (RHO_D_MEASURED,  N_MEASURED),
    (RHO_D_MEASURED,  N_FROM_GS),
    (RHO_D_ESTIMATED, N_FROM_GS),
    (RHO_D_MEASURED,  N_FROM_WHC),
    (RHO_D_ESTIMATED, N_FROM_WHC),
)

RHO_D_LABELS = {RHO_D_MEASURED: "ρd measured", RHO_D_ESTIMATED: "ρd from LOI (Adams)"}
N_LABELS     = {N_FROM_GS: "n from Gs", N_FROM_WHC: "n from WHC",
                N_MEASURED: "n measured (saturated ρ_wet/ρ_d)"}


def route_key(rho_src: str, n_src: str) -> str:
    return f"{rho_src}+{n_src}"


def route_label(rho_src: str, n_src: str) -> str:
    return f"{RHO_D_LABELS[rho_src]}  ·  {N_LABELS[n_src]}"


EQUATIONS: dict[str, str] = {
    "kc":      "k20 = (ρw·g/μ) · n³/(1−n)² · D10²/180   [CGS, 20 °C: ρw = 0.998 g/cm³, "
               "g = 980.665 cm/s², μ = 0.01002 g/(cm·s); D10 in cm]",
    "n_gs":    "n = 1 − ρd/(Gs·ρw)   (ρw = 1.0 g/cm³)",
    "n_whc":   "n = (WHC/100)·ρd/ρw   (WHC = water retained at saturation, % of dry mass)",
    "n_sat":   "n = (ρ_wet − ρd)/ρw   (Density test, 100 % saturated wet specimen)",
    "e":       "e = n/(1−n)",
    "adams":   "1/ρd = f_OM/ρ_OM + (1 − f_OM)/ρ_min,  f_OM = LOI/100 = 1.724·SOC/100 "
               "(Adams 1973 mixing model)",
    "whc_som": "SOM = a·WHC/(b + WHC)  ⇒  WHC = b·SOM/(a − SOM),  SOM = LOI (%)",
}
