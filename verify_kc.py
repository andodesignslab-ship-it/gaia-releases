"""
Verify: hh:mm:ss duration formatting + Kozeny–Carman calc (PSD and organic).

Run from GAIA-base:   python verify_kc.py
Expected last line:   ALL CHECKS PASSED
"""

from __future__ import annotations

import math

from gaia.timefmt import format_hms, format_seconds_with_hms
from gaia.tests.kozeny_carman import calc
from gaia.tests.kozeny_carman.protocol import RHO_D_MEASURED, N_FROM_GS, route_key
from gaia.tests.kozeny_carman.reference import DEFAULT_REFERENCE

fails = 0


def check(name: str, got, want, tol: float = 1e-6) -> None:
    global fails
    if isinstance(want, float):
        ok = got is not None and math.isclose(got, want, rel_tol=tol)
    else:
        ok = got == want
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: got {got!r}, want {want!r}")
    if not ok:
        fails += 1


# ---- 1. Duration formatting -------------------------------------------------
check("hms 59.9 s",        format_hms(59.9),    "0:00:59.9")
check("hms 3725.5 s",      format_hms(3725.5),  "1:02:05.5")
check("hms 100000 s",      format_hms(100000),  "27:46:40")
check("hms 359999.96",     format_hms(359999.96), "100:00:00")
check("short stays sec",   format_seconds_with_hms(725), "725.0")
check("long adds hms",     format_seconds_with_hms(7265), "7265.0 (2:01:05)")

# ---- 2. Kozeny–Carman core (hand calc) --------------------------------------
# D10 = 0.1 mm, ρd = 1.60, Gs = 2.65
n = 1 - 1.60 / 2.65
k_hand = (0.998 * 980.665 / 0.01002) * n**3 / (1 - n) ** 2 * (0.01**2 / 180)
r = calc.compute_kc_psd(0.1, "sieve_analysis", 1.60, 2.65, "measured")
check("porosity n",  r.porosity, n)
check("void ratio",  r.void_ratio, n / (1 - n))
check("k20 cm/s",    r.k20_cm_s, k_hand)
check("k20 ≈ 9.26e-3", round(r.k20_cm_s, 5), 0.00926)
r = calc.compute_kc_psd(0.1, "sieve_analysis", None, 2.65, "measured")
check("pending without density", r.k20_cm_s, None)

# ---- 3. D10 interpolation -------------------------------------------------
# log-linear: 10 % between (0.05 mm, 5 %) and (0.2 mm, 15 %) → sqrt(0.05*0.2)=0.1
check("D10 interp", calc.interpolate_d_at_pct([0.2, 0.05], [15, 5], 10.0), 0.1)
check("D10 out of range", calc.interpolate_d_at_pct([0.2, 0.05], [30, 20], 10.0), None)
check("laser µm→mm", calc.d10_from_laser({"results": {"d_values": {"10": 12.5}}}), 0.0125)
hyd = {"results": {"readings": [{"Dm_mm": 0.05, "Nm_pct": 5}, {"Dm_mm": 0.2, "Nm_pct": 15}]}}
check("hydrometer D10", calc.d10_from_hydrometer(hyd), 0.1)

# ---- 4. Organic relations (default lab fits) ------------------------------------
rel = DEFAULT_REFERENCE["rho_d_relation"]
# SOC 10 % → LOI 17.24 % → graph shows ρd ≈ 0.44
check("Adams SOC10 ≈ 0.437", round(calc.rho_d_adams(17.24, rel["rho_om"], rel["rho_min"]), 3), 0.437)
check("Adams LOI0 = ρ_min", calc.rho_d_adams(0.0, rel["rho_om"], rel["rho_min"]), 2.53)
whc = DEFAULT_REFERENCE["whc_relation"]
w = calc.whc_from_loi(50.0, whc["a"], whc["b"])
check("WHC inverse LOI 50", round(w, 2), 215.48)
check("WHC round-trip SOM", 176 * w / (543 + w), 50.0)

# ---- 5. Organic route selection --------------------------------------------
o = calc.compute_kc_organic(0.1, "sieve_analysis", 20.0, 2.65, "assumed",
                            rho_d_measured=1.10, whc_measured_pct=None,
                            reference=DEFAULT_REFERENCE)
check("adopts measured ρd + Gs", o.adopted_key, route_key(RHO_D_MEASURED, N_FROM_GS))
check("measured route = PSD k", o.adopted.k20_cm_s,
      calc.compute_kc_psd(0.1, "x", 1.10, 2.65, "assumed").k20_cm_s)
o2 = calc.compute_kc_organic(0.1, "sieve_analysis", 20.0, 2.65, "assumed",
                             rho_d_measured=None, whc_measured_pct=None,
                             reference=DEFAULT_REFERENCE)
check("falls back to Adams + Gs", o2.adopted_key, "adams+gs")
rho_est = calc.rho_d_adams(20.0, rel["rho_om"], rel["rho_min"])
check("Adams route n", o2.adopted.porosity, 1 - rho_est / 2.65)
whc_route = next(r for r in o2.routes if r.key == "adams+whc")
check("WHC route n", whc_route.porosity,
      calc.whc_from_loi(20.0, 176, 543) / 100 * rho_est)
o3 = calc.compute_kc_organic(0.1, "s", 20.0, 2.65, "assumed", None, None,
                             DEFAULT_REFERENCE, preferred_route="adams+whc")
check("user-preferred route honoured", o3.adopted_key, "adams+whc")
o4 = calc.compute_kc_organic(0.1, "s", 1.0, 2.65, "assumed", None, None, DEFAULT_REFERENCE)
check("out-of-range LOI warns", any("outside" in w for w in o4.warnings), True)

print()
print("ALL CHECKS PASSED" if fails == 0 else f"{fails} CHECK(S) FAILED")
