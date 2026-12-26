"""
AxomAI AGI - Commercial Revenue Syndicate (Y1 Annapurna + Z13 Quantum + Z14 Horizon).
End-to-end Farm-to-Export syndicate connecting precision soil/agri science,
wholesale mandi procurement, and global cross-border trade finance & FX hedging.
"""

from typing import Dict, Any, Generator, Optional
import re
from axomai.agents.y1_annapurna.tools.weather_microclimate import weather_microclimate_engine
from axomai.agents.y1_annapurna.tools.soil_chemistry import soil_chemistry_engine
from axomai.agents.y1_annapurna.tools.commodity_futures import commodity_futures_engine
from axomai.agents.z13_quantum.tools.mandi_tracker import mandi_tracker
from axomai.agents.z13_quantum.tools.price_elasticity_engine import price_elasticity_engine
from axomai.agents.z14_horizon.tools.fx_options import fx_options_engine
from axomai.agents.z14_horizon.tools.customs_tariff_engine import customs_tariff_engine
from axomai.agents.z14_horizon.tools.swift_lc_auditor import swift_lc_auditor
from axomai.agents.z14_horizon.tools.cbam_engine import cbam_engine

class CommercialRevenueSyndicate:
    """Coordinates physical crop yield, mandi arbitrage, and international currency hedging."""

    _REGION_KEYWORDS: tuple[str, ...] = (
        "Dibrugarh", "Jorhat", "Guwahati", "Darjeeling", "Siliguri",
        "Nagaon", "Assam", "Munnar", "Nilgiris", "Karnal", "Nashik",
    )

    _CROP_KEYWORDS: Dict[str, tuple[str, str]] = {
        "coffee": ("coffee", "coffee_agri"),
        "rice": ("rice", "rice_agri"),
        "basmati": ("rice", "rice_agri"),
        "wheat": ("wheat", "wheat_agri"),
        "sugar": ("sugar", "sugar_agri"),
        "soybean": ("soybean", "soybean_agri"),
        "spice": ("spices", "spices_agri"),
        "spices": ("spices", "spices_agri"),
        "tea": ("tea", "tea_agri"),
    }

    _CORRIDOR_DESTINATIONS: Dict[str, tuple[str, str, str]] = {
        "rotterdam": ("European Union (Rotterdam)", "European Union", "Kolkata Port"),
        "eu": ("European Union (Rotterdam)", "European Union", "Kolkata Port"),
        "europe": ("European Union (Rotterdam)", "European Union", "Kolkata Port"),
        "dubai": ("UAE (Jebel Ali / Dubai)", "United Arab Emirates", "JNPT Nhava Sheva"),
        "uae": ("UAE (Jebel Ali / Dubai)", "United Arab Emirates", "JNPT Nhava Sheva"),
        "singapore": ("Singapore (PSA Hub)", "Singapore", "Chennai Port"),
        "london": ("United Kingdom (London)", "United Kingdom", "JNPT Nhava Sheva"),
        "uk": ("United Kingdom (London)", "United Kingdom", "JNPT Nhava Sheva"),
        "us": ("United States (New York)", "United States", "JNPT Nhava Sheva"),
        "usa": ("United States (New York)", "United States", "JNPT Nhava Sheva"),
        "japan": ("Japan (Tokyo)", "Japan", "Kolkata Port"),
    }

    def __init__(self) -> None:
        self.name: str = "Commercial Revenue Syndicate"

    def _parse_query_params(self, query: str) -> Dict[str, Any]:
        """Parse region, sector/crop, notional, and corridor parameters from query."""
        text = query or ""
        lower = text.lower()

        # Region / district
        district = "Dibrugarh"
        region_kv = re.search(r"(?:region|district)\s*[:=]\s*([A-Za-z0-9\s\-]{2,35}?)(?=[,;]|$)", text, re.IGNORECASE)
        if region_kv:
            district = region_kv.group(1).strip().title()
        else:
            for reg in self._REGION_KEYWORDS:
                if re.search(rf"\b{re.escape(reg.lower())}\b", lower):
                    district = reg
                    break

        # Sector / crop_type
        crop_type = "tea"
        cbam_sector = "tea_agri"
        sector_kv = re.search(r"(?:sector|crop)\s*[:=]\s*([A-Za-z0-9_\-\s]{2,30}?)(?=[,;]|$)", text, re.IGNORECASE)
        if sector_kv:
            raw_sec = sector_kv.group(1).strip().lower()
            matched = next((v for k, v in self._CROP_KEYWORDS.items() if k in raw_sec), None)
            if matched:
                crop_type, cbam_sector = matched
            else:
                crop_type = raw_sec
                cbam_sector = f"{raw_sec}_agri"
        else:
            for kw, val in self._CROP_KEYWORDS.items():
                if re.search(rf"\b{re.escape(kw)}\b", lower):
                    crop_type, cbam_sector = val
                    break

        # Notional (USD)
        notional_usd = 125000.0
        notional_match = re.search(
            r"(?:notional\s*[:=]?\s*\$?\s*|USD\s*|\$\s*)(\d+(?:,\d{3})*(?:\.\d+)?)\s*(k|m|million)?\b",
            text,
            re.IGNORECASE,
        )
        if notional_match:
            val = float(notional_match.group(1).replace(",", ""))
            suffix = (notional_match.group(2) or "").lower()
            if suffix == "k":
                val *= 1_000.0
            elif suffix in ("m", "million"):
                val *= 1_000_000.0
            if val > 0:
                notional_usd = val

        # Corridor / destination market
        destination_market = "European Union (Rotterdam)"
        trade_partner = "European Union"
        loading_port = "Kolkata Port"
        corridor_kv = re.search(r"corridor\s*[:=]\s*([A-Za-z0-9\s\->/]{2,45}?)(?=[,;]|$)", text, re.IGNORECASE)
        corridor_str = corridor_kv.group(1).strip() if corridor_kv else ""
        corridor_search = (corridor_str or lower).lower()
        matched_dest = next(
            (v for k, v in self._CORRIDOR_DESTINATIONS.items() if re.search(rf"\b{re.escape(k)}\b", corridor_search)),
            None,
        )
        if matched_dest:
            destination_market, trade_partner, loading_port = matched_dest
        elif corridor_str:
            destination_market = corridor_str

        # Export volume in metric tons
        export_volume_mt = 25.0
        vol_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:mt|metric\s*tons?|tonnes?|tons?)\b", lower)
        if vol_match:
            parsed_vol = float(vol_match.group(1))
            if parsed_vol > 0:
                export_volume_mt = parsed_vol

        return {
            "crop_type": crop_type,
            "cbam_sector": cbam_sector,
            "district": district,
            "export_volume_metric_tons": export_volume_mt,
            "destination_market": destination_market,
            "trade_partner": trade_partner,
            "loading_port": loading_port,
            "notional_usd": notional_usd,
        }

    def execute_farm_to_export_pipeline(
        self,
        crop_type: str = "tea",
        district: str = "Dibrugarh",
        export_volume_metric_tons: float = 25.0,
        destination_market: str = "European Union (Rotterdam)",
        notional_usd: float = 125000.0,
        trade_partner: str = "European Union",
        loading_port: str = "Kolkata Port",
        cbam_sector: str = "tea_agri",
    ) -> Dict[str, Any]:
        """
        Executes end-to-end farm-to-shipment margin optimization.
        """
        # Step 1: Y1 Annapurna Agronomic Yield & Weather
        weather = weather_microclimate_engine.forecast_agronomic_weather(district, 7)
        soil = soil_chemistry_engine.prescribe_soil_nutrition(crop_type, soil_ph=4.3)
        futures_name = "assam_orthodox_tea" if crop_type == "tea" else crop_type
        futures = commodity_futures_engine.price_commodity_futures(futures_name, tenor_months=3)

        # Step 2: Z13 Quantum Mandi Surveillance & Margin Optimization
        mandi_benchmarks = mandi_tracker.get_benchmarks()
        matched_lot = next(
            (b for b in mandi_benchmarks if crop_type.lower() in b["commodity"].lower()),
            mandi_benchmarks[-1] if mandi_benchmarks else {"wholesale_price_inr": 420.0},
        )
        procurement_rate_inr = matched_lot["wholesale_price_inr"]
        pricing_strat = price_elasticity_engine.compute_pricing_strategy(
            product_category=crop_type,
            procurement_cost_inr=procurement_rate_inr,
            competitor_price_inr=procurement_rate_inr * 1.35,
            elasticity_type="moderate"
        )

        # Step 3: Z14 Horizon Global Trade Finance & Zero-Cost Collar
        collar = fx_options_engine.calculate_zero_cost_collar(
            spot=86.40, notional=notional_usd, tenor_months=6, pair="USDINR"
        )
        customs = customs_tariff_engine.calculate_landed_import_cost(
            cif_value_inr=notional_usd * 86.40, hs_code="0902", trade_partner=trade_partner
        )
        cbam = cbam_engine.calculate_cbam_liability(cbam_sector, export_volume_metric_tons)
        goods_desc = f"{district} Specialty {crop_type.title()} Export Grade"
        lc_audit = swift_lc_auditor.audit_lc_presentation(
            lc_terms={"31D_expiry_date": "2026-12-31", "44C_latest_shipment": "2026-11-30", "45A_goods_description": goods_desc, "32B_amount": notional_usd, "39A_tolerance_pct": 5.0, "44A_loading_port": loading_port},
            commercial_invoice={"goods_description": goods_desc, "total_amount": notional_usd},
            bill_of_lading={"shipped_on_board_date": "2026-11-20", "loading_port": loading_port}
        )

        # Financial Synthesis
        gross_export_proceeds_inr = round(notional_usd * collar["put_floor_strike"], 2)  # Guaranteed floor
        procurement_cost_inr = round(export_volume_metric_tons * 1000.0 * procurement_rate_inr, 2)
        gross_trading_margin_inr = round(gross_export_proceeds_inr - procurement_cost_inr, 2)
        margin_pct = round((gross_trading_margin_inr / gross_export_proceeds_inr) * 100.0, 1) if gross_export_proceeds_inr else 0.0

        return {
            "syndicate": "Commercial Revenue Syndicate (Y1 + Z13 + Z14)",
            "pipeline_status": "EXPORT_CLEARED_AND_HEDGED",
            "commodity": f"{district} Specialty {crop_type.title()} ({export_volume_metric_tons} MT)",
            "origin_district": district,
            "destination": destination_market,
            "notional_usd": notional_usd,
            "put_floor_strike": collar["put_floor_strike"],
            "agronomic_status": {
                "weather_spray_window": weather["crop_spray_suitability"],
                "soil_yield_enhancement": soil["yield_enhancement_potential"],
                "mcx_futures_basis": f"₹{futures['basis_inr_per_kg']}/kg ({futures['market_curve_structure']})"
            },
            "procurement_and_pricing": {
                "direct_mandi_procurement_rate": f"₹{procurement_rate_inr}/kg",
                "recommended_export_markup": f"{pricing_strat['gross_margin_pct']}%",
                "pricing_competitiveness": pricing_strat["strategic_recommendation"]
            },
            "trade_finance_and_hedging": {
                "zero_cost_collar": f"Floor: ₹{collar['put_floor_strike']} / Cap: ₹{collar['call_cap_strike']}",
                "net_hedging_premium": "₹0.00 (Zero-Cost)",
                "letter_of_credit_status": f"{lc_audit['status']} (Compliance: {lc_audit['compliance_score']}/100)",
                "cbam_carbon_duty_eur": f"€{cbam['net_cbam_liability_eur']:,.2f}",
                "effective_landed_tariff_pct": f"{customs['effective_tariff_rate_pct']}%"
            },
            "p_and_l_summary": {
                "gross_export_value_inr": f"₹{gross_export_proceeds_inr:,.2f}",
                "procurement_cost_inr": f"₹{procurement_cost_inr:,.2f}",
                "net_trading_margin_inr": f"₹{gross_trading_margin_inr:,.2f}",
                "gross_margin_percentage": f"{margin_pct}%"
            }
        }

    def syndicate_stream(
        self,
        query: str,
        session_id: Optional[str] = "revenue_syndicate_session"
    ) -> Generator[Dict[str, Any], None, None]:
        """Streams the farm-to-export revenue syndicate pipeline."""
        yield {
            "type": "status",
            "stage": "revenue_syndicate_active",
            "message": "🌾 Commercial Revenue Syndicate: Executing Farm-to-Export Pipeline (Y1 -> Z13 -> Z14)..."
        }

        params = self._parse_query_params(query)
        pipeline = self.execute_farm_to_export_pipeline(
            crop_type=params["crop_type"],
            district=params["district"],
            export_volume_metric_tons=params["export_volume_metric_tons"],
            destination_market=params["destination_market"],
            notional_usd=params["notional_usd"],
            trade_partner=params["trade_partner"],
            loading_port=params["loading_port"],
            cbam_sector=params["cbam_sector"],
        )

        meta_event = {
            "type": "meta",
            "agent": "Commercial Revenue Syndicate",
            "task_type": "FARM_TO_EXPORT_REVENUE_SYNDICATE",
            "pipeline_data": pipeline
        }
        yield meta_event

        pnl = pipeline["p_and_l_summary"]
        h = pipeline["trade_finance_and_hedging"]
        a = pipeline["agronomic_status"]
        m = pipeline["procurement_and_pricing"]

        content = (
            f"### 🌾 Commercial Revenue Syndicate: Farm-to-Export Master Pipeline\n\n"
            f"**Syndicate Units:** `Y1 Annapurna` + `Z13 Quantum` + `Z14 Horizon` | **Status:** `{pipeline['pipeline_status']}`\n"
            f"**Corridor:** `{pipeline['origin_district']}` → `{pipeline['destination']}` | **Commodity:** `{pipeline['commodity']}` | **Notional:** `${pipeline['notional_usd']:,.2f}`\n\n"
            f"#### 📊 Farm-to-Export Financial & Operational Matrix\n\n"
            f"| Pipeline Stage | Operational Agent | Core Parameters & Metrics | Value & Risk Mitigation |\n"
            f"| :--- | :--- | :--- | :--- |\n"
            f"| **1. Precision Agronomy** | **Y1 Annapurna** | Soil NPK Balancing & Weather Radar | {a['soil_yield_enhancement']} ({a['weather_spray_window']}) |\n"
            f"| **2. Mandi Procurement** | **Z13 Quantum** | Mandi Wholesale Price: {m['direct_mandi_procurement_rate']} | Export Markup: {m['recommended_export_markup']} (Elasticity-optimized) |\n"
            f"| **3. Currency Collar Hedge** | **Z14 Horizon** | Garman-Kohlhagen Zero-Cost Collar | Range: {h['zero_cost_collar']} (Upfront Premium: {h['net_hedging_premium']}) |\n"
            f"| **4. UCP 600 LC & Tariffs** | **Z14 Horizon** | Clean Presentation Audit: {h['letter_of_credit_status']} | Landed Tariff: {h['effective_landed_tariff_pct']} | CBAM: {h['cbam_carbon_duty_eur']} |\n\n"
            f"#### 💰 Net Profit & Loss (P&L) Realization\n\n"
            f"- **Guaranteed Hedged Export Turnover:** `{pnl['gross_export_value_inr']}` (Insulated at ₹{pipeline['put_floor_strike']}/$ floor)\n"
            f"- **Mandi Batch Procurement Cost:** `{pnl['procurement_cost_inr']}`\n"
            f"- **Net Commercial Trading Margin:** `{pnl['net_trading_margin_inr']}` (**{pnl['gross_margin_percentage']} Gross Margin**)\n"
        )

        for tok in content.split(" "):
            yield {"type": "token", "content": tok + " "}

        yield {
            "type": "final",
            "content": content,
            "agent": "Commercial Revenue Syndicate",
            "role": "Farm-to-Export Master Commercial Syndicate"
        }

commercial_revenue_syndicate = CommercialRevenueSyndicate()

