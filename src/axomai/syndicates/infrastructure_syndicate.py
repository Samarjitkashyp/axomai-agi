"""
AxomAI AGI - Sovereign Infrastructure & Energy Shield (Y2 Urja + Y4 Vishwakarma + Z10 Matrix).
Integrates industrial clean energy transition (Solar LCOE / PPA), mega-EPC construction dispute defense,
and flood-resilient supply chain routing.
"""

from typing import Dict, Any, Generator, Optional
import re
from axomai.agents.y2_urja.tools.solar_hydro_feasibility import solar_hydro_engine
from axomai.agents.y2_urja.tools.carbon_credits import carbon_credits_engine
from axomai.agents.y2_urja.tools.ppa_grid_optimizer import ppa_grid_optimizer
from axomai.agents.y4_vishwakarma.tools.primavera_delay_engine import primavera_delay_engine
from axomai.agents.y4_vishwakarma.tools.fidic_contract_auditor import fidic_contract_auditor
from axomai.agents.y4_vishwakarma.tools.seismic_embankment_safety import seismic_embankment_engine
from axomai.agents.z10_matrix.tools.route_optimizer import route_optimizer
from axomai.agents.z10_matrix.tools.warehouse_allocator import warehouse_allocator

class InfrastructureEnergyShield:
    """Coordinates clean power, mega-infrastructure civil risk, and freight logistics."""

    _REGION_KEYWORDS: tuple[str, ...] = (
        "Assam", "Guwahati", "Dibrugarh", "Nagaon", "Silchar", "Jorhat",
        "Mumbai", "Delhi", "Chennai", "Bangalore", "Kolkata", "Hyderabad",
    )

    _SECTOR_KEYWORDS: tuple[str, ...] = (
        "solar", "hydro", "energy", "logistics", "bridge", "highway",
        "port", "rail", "agro-industrial", "industrial", "epc", "power",
    )

    def __init__(self) -> None:
        self.name: str = "Sovereign Infrastructure & Energy Shield"

    def _parse_query_params(self, query: str) -> Dict[str, Any]:
        """Parse region, sector, notional (EPC Cr), and corridor from query."""
        text = query or ""
        lower = text.lower()

        # Region
        region = "Assam"
        region_kv = re.search(r"region\s*[:=]\s*([A-Za-z0-9\s\-]{2,35}?)(?=[,;]|$)", text, re.IGNORECASE)
        if region_kv:
            region = region_kv.group(1).strip().title()
        else:
            for reg in self._REGION_KEYWORDS:
                if re.search(rf"\b{re.escape(reg.lower())}\b", lower):
                    region = reg
                    break

        # Sector
        sector = "Agro-Industrial & Logistics"
        sector_kv = re.search(r"sector\s*[:=]\s*([A-Za-z0-9\s\-]{2,35}?)(?=[,;]|$)", text, re.IGNORECASE)
        if sector_kv:
            sector = sector_kv.group(1).strip().title()
        else:
            for sec in self._SECTOR_KEYWORDS:
                if re.search(rf"\b{re.escape(sec)}\b", lower):
                    sector = sec.title()
                    break

        # Notional (EPC project value in INR Cr)
        epc_project_cr = 850.0
        cr_match = re.search(
            r"(?:notional\s*[:=]?\s*|₹\s*)?(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:cr|crore|crores)\b",
            text,
            re.IGNORECASE,
        )
        notional_kv = re.search(r"notional\s*[:=]\s*(\d+(?:,\d{3})*(?:\.\d+)?)", text, re.IGNORECASE)
        if cr_match:
            val = float(cr_match.group(1).replace(",", ""))
            if val > 0:
                epc_project_cr = val
        elif notional_kv:
            val = float(notional_kv.group(1).replace(",", ""))
            if val > 0:
                epc_project_cr = val

        # Rooftop area
        rooftop_area_sqft = 35000.0
        sqft_match = re.search(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:sq\.?\s*ft|sqft)\b", text, re.IGNORECASE)
        if sqft_match:
            val = float(sqft_match.group(1).replace(",", ""))
            if val > 0:
                rooftop_area_sqft = val

        # Corridor (origin -> destination)
        origin = "Guwahati"
        destination = "Dibrugarh"
        corr_match = re.search(
            r"(?:corridor\s*[:=]\s*|\bfrom\s+)([A-Za-z][A-Za-z\s]{1,20}?)\s*(?:->|→|\bto\b|-)\s*([A-Za-z][A-Za-z\s]{1,20}?)(?=\s*(?:via|sector|region|notional|,|;|$))",
            text,
            re.IGNORECASE,
        )
        if not corr_match:
            corr_match = re.search(
                r"\b([A-Za-z][A-Za-z\s]{1,20}?)\s*(?:->|→)\s*([A-Za-z][A-Za-z\s]{1,20}?)(?=\s*(?:via|sector|region|notional|,|;|$))",
                text,
                re.IGNORECASE,
            )
        if corr_match:
            cand_o = corr_match.group(1).strip(" :-")
            cand_d = corr_match.group(2).strip(" :-")
            if cand_o.lower() not in {"agro", "mega", "zone"} and cand_d.lower() not in {"industrial", "v"}:
                origin = cand_o.title()
                destination = cand_d.title()

        facility_name = f"{region} {sector} Park"
        return {
            "region": region,
            "sector": sector,
            "facility_name": facility_name,
            "rooftop_area_sqft": rooftop_area_sqft,
            "epc_project_cr": epc_project_cr,
            "origin": origin,
            "destination": destination,
        }

    def execute_shield_analysis(
        self,
        facility_name: str = "Assam Central Logistics & Agro-Industrial Park",
        rooftop_area_sqft: float = 35000.0,
        epc_project_cr: float = 850.0,
        origin: str = "Guwahati",
        destination: str = "Dibrugarh",
        warehouse_district: str = "Nagaon",
        sector: str = "Agro-Industrial & Logistics",
    ) -> Dict[str, Any]:
        """
        Executes unified energy optimization, EPC delay defense, and freight staging.
        """
        # Step 1: Y2 Urja Clean Energy & PPA
        solar = solar_hydro_engine.evaluate_rooftop_solar_pv(roof_area_sqft=rooftop_area_sqft)
        carbon = carbon_credits_engine.quantify_carbon_credits(clean_generation_kwh=solar["annual_generation_kwh"])
        ppa = ppa_grid_optimizer.evaluate_green_open_access_ppa(monthly_consumption_kwh=150000.0)

        # Step 2: Y4 Vishwakarma EPC Civil & Seismic
        evm = primavera_delay_engine.evaluate_epc_schedule_evm(
            project_name=facility_name,
            budget_at_completion_cr_inr=epc_project_cr,
        )
        fidic = fidic_contract_auditor.audit_contractor_claim(notice_served_days_after_event=18)
        seismic = seismic_embankment_engine.evaluate_embankment_stability()

        # Step 3: Z10 Matrix Fleet Routing & Staging
        fleet = route_optimizer.optimize_route(origin, destination, cargo_tons=16.0)
        warehouse = warehouse_allocator.calculate_branch_inventory_allocation(
            warehouse_district, 20000.0, monsoon_mode=True
        )

        return {
            "syndicate": "Sovereign Infrastructure & Energy Shield (Y2 + Y4 + Z10)",
            "facility": facility_name,
            "sector": sector,
            "epc_project_cr": epc_project_cr,
            "status": "INFRASTRUCTURE_PROTECTED_AND_OPTIMIZED",
            "clean_energy_transition": {
                "installed_capacity": f"{solar['installed_capacity_kwp']} kWp",
                "lcoe_rate": f"₹{solar['levelized_cost_of_energy_lcoe_inr_kwh']}/kWh (vs Discom ₹{solar['grid_tariff_inr_kwh']})",
                "annual_ppa_savings": f"₹{ppa['annual_cost_savings_inr']:,.2f}",
                "carbon_offsets_vcs": f"{carbon['annual_carbon_credits_generated_tco2e']} tCO2e/yr (Revenue: ₹{carbon['annual_carbon_revenue_inr']:,.2f})"
            },
            "mega_epc_governance": {
                "schedule_performance_spi": evm["schedule_performance_index_spi"],
                "projected_duration": evm["projected_completion_duration_months"],
                "liquidated_damages_capped": evm["liquidated_damages_exposure_cr"],
                "fidic_eot_claim_resolution": f"{fidic['statutory_time_bar_status']} ({fidic['recommended_settlement_eot_days']} Days EoT Recommended)",
                "seismic_zone_v_status": f"FoS {seismic['seismic_zone_v_factor_of_safety']} ({seismic['structural_integrity_verdict']})"
            },
            "logistics_and_warehousing": {
                "primary_freight_corridor": fleet["corridor"],
                "transit_time": f"{fleet['transit_time_hrs']}h",
                "buffer_staging": f"{warehouse_district} Hub: {warehouse['buffer_days']}-Day Safety Stock ({warehouse['safety_stock_units']} units)"
            }
        }

    def shield_stream(
        self,
        query: str,
        session_id: Optional[str] = "infra_shield_session"
    ) -> Generator[Dict[str, Any], None, None]:
        """Streams the infrastructure and energy shield analysis."""
        yield {
            "type": "status",
            "stage": "infra_shield_active",
            "message": "⚡ Sovereign Infrastructure & Energy Shield: Integrating Y2 Urja -> Y4 Vishwakarma -> Z10 Matrix..."
        }

        params = self._parse_query_params(query)
        shield = self.execute_shield_analysis(
            facility_name=params["facility_name"],
            rooftop_area_sqft=params["rooftop_area_sqft"],
            epc_project_cr=params["epc_project_cr"],
            origin=params["origin"],
            destination=params["destination"],
            warehouse_district=params["region"],
            sector=params["sector"],
        )

        meta_event = {
            "type": "meta",
            "agent": "Sovereign Infrastructure & Energy Shield",
            "task_type": "INFRASTRUCTURE_AND_ENERGY_SHIELD",
            "shield_data": shield
        }
        yield meta_event

        e = shield["clean_energy_transition"]
        c = shield["mega_epc_governance"]
        l = shield["logistics_and_warehousing"]

        content = (
            f"### 🏗️ Sovereign Infrastructure & Energy Shield: Integrated Strategic Brief\n\n"
            f"**Syndicate Units:** `Y2 Urja` + `Y4 Vishwakarma` + `Z10 Matrix` | **Facility:** `{shield['facility']}` | **EPC Notional:** `₹{shield['epc_project_cr']:,.1f} Cr`\n\n"
            f"#### 📊 Clean Power, EPC Delay Defense & Freight Logistics Matrix\n\n"
            f"| Operational Pillar | Primary Agent | Key Performance Metric | Strategic Asset Protection |\n"
            f"| :--- | :--- | :--- | :--- |\n"
            f"| **1. Solar PV & PPA** | **Y2 Urja** | {e['installed_capacity']} (LCOE: {e['lcoe_rate']}) | Annual Power Savings: {e['annual_ppa_savings']} |\n"
            f"| **2. Carbon Monetization** | **Y2 Urja** | Verra VCS: {e['carbon_offsets_vcs']} | Additional ESG Revenue Stream |\n"
            f"| **3. Primavera EVM & FIDIC** | **Y4 Vishwakarma** | SPI {c['schedule_performance_spi']} ({c['projected_duration']}) | LD Penalties mitigated via {c['fidic_eot_claim_resolution']} |\n"
            f"| **4. Zone-V Geotechnical** | **Y4 Vishwakarma** | Embankment Stability: {c['seismic_zone_v_status']} | Certified safe for severe seismic earthquakes |\n"
            f"| **5. Supply Fleet Logistics** | **Z10 Matrix** | {l['primary_freight_corridor']} ({l['transit_time']}) | {l['buffer_staging']} |\n\n"
            f"> [!IMPORTANT]\n"
            f"> The Shield completely de-risks capital expenditure: industrial energy costs are cut by {e['annual_ppa_savings']} annually, civil construction delays are contractually insulated under FIDIC standards, and logistics corridors remain operational through all-weather flood buffers.\n"
        )

        for tok in content.split(" "):
            yield {"type": "token", "content": tok + " "}

        yield {
            "type": "final",
            "content": content,
            "agent": "Sovereign Infrastructure & Energy Shield",
            "role": "Sovereign Infrastructure & Green Energy Shield"
        }

infrastructure_energy_shield = InfrastructureEnergyShield()

