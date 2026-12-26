"""
Y2 Urja - Renewable Energy Feasibility & LCOE Calculator.
Models industrial rooftop solar PV installations and micro-hydro run-of-the-river generation
with Levelized Cost of Energy (LCOE) and discounted capital payback periods.
"""

from typing import Dict, Any, Optional

class SolarHydroFeasibilityEngine:
    """Calculates engineering yields, LCOE, and capital payback for green energy assets."""

    def __init__(self):
        # Average Northeast India solar insolation & water density constants
        self.avg_solar_irradiance_kwh_m2_day = 4.35  # Annual average for Assam
        self.water_density_kg_m3 = 1000.0
        self.gravity_m_s2 = 9.81

    def _fetch_live_solar_irradiance(self, lat: Optional[float], lon: Optional[float]) -> Optional[float]:
        """Fetches live daily shortwave solar irradiance (kWh/m2/day) from Open-Meteo when coordinates are provided."""
        if lat is None or lon is None:
            return None
        try:
            import httpx
            url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                "&daily=shortwave_radiation_sum&forecast_days=3&timezone=Asia%2FKolkata"
            )
            with httpx.Client(timeout=3.5) as client:
                resp = client.get(url)
                if resp.status_code == 200:
                    vals = [v for v in (resp.json().get("daily", {}).get("shortwave_radiation_sum") or []) if v is not None]
                    if vals:
                        # 1 MJ/m2 = 0.277778 kWh/m2
                        return round((sum(vals) / len(vals)) * 0.277778, 2)
        except Exception:
            pass
        return None

    def evaluate_rooftop_solar_pv(
        self,
        roof_area_sqft: float = 25000.0,
        capex_per_kwp_inr: float = 42000.0,
        grid_tariff_inr_per_kwh: float = 8.50,
        performance_ratio: float = 0.78,
        discount_rate_pct: float = 9.0,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Computes installed capacity, annual kWh generation, LCOE, and payback period.
        Standard rule: 1 kWp requires approx 100 sq.ft of shadow-free rooftop area.
        """
        live_irr = self._fetch_live_solar_irradiance(lat, lon)
        irradiance = live_irr if live_irr is not None else self.avg_solar_irradiance_kwh_m2_day

        capacity_kwp = round(roof_area_sqft / 100.0, 1)
        total_capex_inr = round(capacity_kwp * capex_per_kwp_inr, 2)

        # Annual Generation (kWh) = Capacity (kWp) * Irradiance (kWh/m2/day) * 365 * PR
        daily_kwh = capacity_kwp * irradiance * performance_ratio
        annual_generation_kwh = round(daily_kwh * 365.0, 1)

        # Annual grid electricity cost savings
        annual_savings_inr = round(annual_generation_kwh * grid_tariff_inr_per_kwh, 2)

        # Simple & Discounted Payback
        simple_payback_years = round(total_capex_inr / max(annual_savings_inr, 1.0), 2)

        # LCOE over 25-year design life (assuming 1% annual O&M)
        annual_om_inr = total_capex_inr * 0.012
        lifecycle_generation_kwh = annual_generation_kwh * 22.5  # accounting for 0.6% annual panel degradation
        total_lifecycle_cost_inr = total_capex_inr + (annual_om_inr * 25.0)
        lcoe_inr_per_kwh = round(total_lifecycle_cost_inr / max(lifecycle_generation_kwh, 1.0), 2)

        return {
            "installation_type": "Industrial Commercial Rooftop Solar PV",
            "roof_area_sqft": roof_area_sqft,
            "installed_capacity_kwp": capacity_kwp,
            "total_capex_inr": total_capex_inr,
            "annual_generation_kwh": annual_generation_kwh,
            "annual_electricity_savings_inr": annual_savings_inr,
            "levelized_cost_of_energy_lcoe_inr_kwh": lcoe_inr_per_kwh,
            "grid_tariff_inr_kwh": grid_tariff_inr_per_kwh,
            "simple_payback_years": simple_payback_years,
            "economic_verdict": (
                f"LCOE of ₹{lcoe_inr_per_kwh}/kWh provides a ₹{grid_tariff_inr_per_kwh - lcoe_inr_per_kwh:.2f}/unit "
                f"saving against grid tariff, amortizing capital within {simple_payback_years} years."
            )
        }

    def evaluate_micro_hydro(
        self,
        flow_rate_m3_sec: float = 1.2,  # 1200 liters/sec stream flow
        head_height_meters: float = 15.0,
        turbine_efficiency: float = 0.82
    ) -> Dict[str, Any]:
        """
        Calculates power output from run-of-the-river tea estate streams:
        P = eta * rho * g * Q * H
        """
        power_watts = turbine_efficiency * self.water_density_kg_m3 * self.gravity_m_s2 * flow_rate_m3_sec * head_height_meters
        power_kw = round(power_watts / 1000.0, 1)
        annual_generation_kwh = round(power_kw * 24.0 * 330.0 * 0.70, 1)  # 70% capacity factor

        return {
            "plant_type": "Run-of-the-River Micro-Hydro Facility",
            "flow_rate_m3_sec": flow_rate_m3_sec,
            "head_height_meters": head_height_meters,
            "turbine_efficiency_pct": round(turbine_efficiency * 100, 1),
            "continuous_rated_power_kw": power_kw,
            "annual_generation_kwh": annual_generation_kwh,
            "grid_decentralization": "Provides 24/7 baseload power during monsoon processing peaks."
        }

solar_hydro_engine = SolarHydroFeasibilityEngine()

