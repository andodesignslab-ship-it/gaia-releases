"""Laser PSA — protocol metadata and physical constants."""
from __future__ import annotations

TEST_CODE = "LASER-PSA"
TEST_ID   = "laser_psa"

# Lines before data rows in the instrument CSV export.
CSV_HEADER_LINES: int = 6

# Cumulative-volume percentiles to interpolate.
PERCENTILES: tuple[int, ...] = (3, 10, 16, 25, 30, 50, 60, 75, 84, 90, 97)

# USDA grain-size boundaries (µm).
CLAY_UPPER_UM: float =  2.0    # < 2 µm  → clay
SILT_UPPER_UM: float = 50.0    # 2–50 µm → silt  |  > 50 µm → sand

# Kozeny-Carman physical constants at 20 °C (CGS units).
KC_RHO_W: float = 0.998        # g/cm³  — water density
KC_G:     float = 980.665      # cm/s²  — gravitational acceleration
KC_MU:    float = 0.01002      # g/(cm·s) — dynamic viscosity of water

# Hazen (1892): k [m/s] = C_H × D10[mm]²
# C_H = 1.0e-2 confirmed per lab specification (2026-06-11).
HAZEN_C_H: float = 1.0e-2

# Terzaghi (rounded grains): k [cm/s] = C_S × (e³/(1+e)) × D10[cm]²
# Single fixed value; angularity correction not applied per lab specification (2026-06-11).
TERZAGHI_C_S: float = 200.0
