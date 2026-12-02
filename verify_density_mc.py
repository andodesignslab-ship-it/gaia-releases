"""
Verify (v0.2.1): Density ρ_wet/ρ_d from the MC record, saturated-specimen
porosity, and Kozeny–Carman picking up ρd / n from Density or MC.

Run from GAIA-base:   python verify_density_mc.py
Expected last line:   ALL CHECKS PASSED
"""

from __future__ import annotations

import math

from gaia.tests.density import calc as dcalc
from gaia.tests.density.protocol import RHO_WATER_20C
from gaia.tests.kozeny_carman import calc as kcalc, sources
from gaia.tests.kozeny_carman.protocol import (
    N_FROM_GS, N_MEASURED, RHO_D_MEASURED, route_key,
)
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


MC_BULK = {"wet_bulk_density_g_cm3": 1.90, "dry_bulk_density_g_cm3": 1.50,
           "volume_cm3": 100.0, "volumetric_water_content_pct": 40.07,
           "gravimetric_water_content_pct": 26.6667}
N_HAND = (1.90 - 1.50) / RHO_WATER_20C          # 0.400717…

# ---- 1. Density from MC record ---------------------------------------------
r = dcalc.compute_density({"wet_bulk": {"source": "mc_record"}}, mc_bulk=MC_BULK)
check("MC route: source", r.bulk_density_source, "mc_record")
check("MC route: ρ_wet", r.wet_bulk_density_g_cm3, 1.90)
check("MC route: ρ_d", r.dry_bulk_density_g_cm3, 1.50)
check("MC route: no porosity unless saturated", r.porosity, None)

r = dcalc.compute_density({"wet_bulk": {"source": "mc_record"}}, mc_bulk=None)
check("MC route without MC volume → warning", len(r.warnings) >= 1, True)
check("MC route without MC volume → no ρ_d", r.dry_bulk_density_g_cm3, None)

# ---- 2. Saturated porosity ---------------------------------------------------
r = dcalc.compute_density({"wet_bulk": {"source": "mc_record", "saturated": True}},
                          mc_bulk=MC_BULK)
check("sat n = (ρwet−ρd)/ρw", r.porosity, N_HAND)
check("sat e = n/(1−n)", r.void_ratio, N_HAND / (1 - N_HAND))
check("sat flag stored", r.to_dict()["specimen_saturated"], True)

ring = {"geometry": {"mode": "known_volume", "known_volume_ml": 100.0},
        "ring_mass_empty_g": 50.0, "ring_plus_wet_soil_g": 240.0, "saturated": True}
r = dcalc.compute_density({"wet_bulk": ring}, w_pct_from_mc=26.666666667)
check("ring route: source", r.bulk_density_source, "ring")
check("ring route: ρ_wet = 190/100", r.wet_bulk_density_g_cm3, 1.90)
check("ring route: sat n", r.porosity, N_HAND, tol=1e-6)

r = dcalc.compute_density({"wet_bulk": dict(ring)})   # saturated, but no w → no ρ_d
check("sat without ρ_d → no n", r.porosity, None)

r = dcalc.compute_density({"wet_bulk": {**ring, "saturated": False}}, w_pct_from_mc=26.67)
check("unsaturated → no n", r.porosity, None)

# old records (no source/saturated keys) keep working as ring
r = dcalc.compute_density({"wet_bulk": {k: v for k, v in ring.items() if k != "saturated"}},
                          w_pct_from_mc=26.666666667)
check("legacy record → ring", r.bulk_density_source, "ring")

# ---- 3. KC sources: ρd from Density, else MC; n from Density ----------------
def fake_records(recs):
    sources._safe_load = lambda pkg, project, label: recs.get(pkg)

fake_records({"density": {"results": {"dry_bulk_density_g_cm3": 1.5,
                                      "bulk_density_source": "mc_record",
                                      "porosity": N_HAND}}})
si = sources.gather(None, "S-1")
check("ρd from Density", si.rho_d, 1.5)
check("ρd source mentions MC", "MC" in (si.rho_d_source or ""), True)
check("n measured from Density", si.n_measured, N_HAND)

fake_records({"moisture_content": {"results": {"dry_bulk_density_g_cm3": 1.42,
                                               "bulk_density_source": "measured"}}})
si = sources.gather(None, "S-1")
check("ρd falls back to MC", si.rho_d, 1.42)
check("ρd source = MC", si.rho_d_source, "Moisture Content (measured specimen volume)")
check("no n without Density", si.n_measured, None)

fake_records({"moisture_content": {"results": {"dry_bulk_density_g_cm3": 1.42,
                                               "bulk_density_source": "from_density_test"}}})
check("MC ρd pulled from Density is not reused", sources.gather(None, "S-1").rho_d, None)

# ---- 4. KC uses measured n ----------------------------------------------------
d10 = 0.1
r = kcalc.compute_kc_psd(d10, "sieve_analysis", 1.5, 2.65, "measured", n_measured=N_HAND)
check("PSD: measured n adopted", r.n_source, N_MEASURED)
check("PSD: k with measured n", r.k20_cm_s, kcalc.k_kozeny_carman(d10, N_HAND))
r = kcalc.compute_kc_psd(d10, "sieve_analysis", 1.5, 2.65, "measured",
                         n_measured=N_HAND, use_measured_n=False)
check("PSD: Gs route when user picks it", r.n_source, N_FROM_GS)
check("PSD: Gs n", r.porosity, 1 - 1.5 / 2.65)
r = kcalc.compute_kc_psd(d10, "sieve_analysis", None, None, "assumed", n_measured=N_HAND)
check("PSD: measured n works without Gs", r.k20_cm_s is not None, True)

o = kcalc.compute_kc_organic(d10, "sieve_analysis", 20.0, 2.65, "measured",
                             1.5, None, DEFAULT_REFERENCE, n_measured=N_HAND)
check("OM: auto adopts measured n", o.adopted_key, route_key(RHO_D_MEASURED, N_MEASURED))
o = kcalc.compute_kc_organic(d10, "sieve_analysis", 20.0, 2.65, "measured",
                             1.5, None, DEFAULT_REFERENCE)
check("OM: no n → measured ρd + Gs", o.adopted_key, route_key(RHO_D_MEASURED, N_FROM_GS))

print()
print("ALL CHECKS PASSED" if fails == 0 else f"{fails} CHECK(S) FAILED")
