"""
Y1 Annapurna - Sovereign Agri-Science & Commodity Futures Agent.
Orchestrates micro-climate IMD radar forecasts, precision soil NPK chemistry,
and MCX / NCDEX agricultural commodity futures pricing and hedging.
"""

import re
from typing import Dict, Any, Generator, Optional, List

from axomai.core.llm import llm_brain
from axomai.agents.y1_annapurna.tools.weather_microclimate import weather_microclimate_engine
from axomai.agents.y1_annapurna.tools.soil_chemistry import soil_chemistry_engine
from axomai.agents.y1_annapurna.tools.commodity_futures import commodity_futures_engine

def normalize_markdown(text: str) -> str:
    """Ensures headings, tables, and lists always have clean double newlines."""
    text = re.sub(r'^[ \t]+(#{1,4}\s+)', r'\1', text, flags=re.MULTILINE)
    text = re.sub(r'\n[ \t]+(#{1,4}\s+)', r'\n\n\1', text)
    text = re.sub(r'([^\n])\s*(#{1,4}\s+)', r'\1\n\n\2', text)
    text = re.sub(r'^([^|\n]+)[ \t]*(\|.+)$', r'\1\n\n\2', text, flags=re.MULTILINE)
    text = re.sub(r'\|\s*\|', '|\n|', text)
    text = re.sub(r'([^\n])\s*(\n?-\s+\*\*)', r'\1\n\n- **', text)
    text = re.sub(r'([^\n])\s*(\n?-\s+)', r'\1\n- ', text)
    return text

class Y1AnnapurnaAgent:
    """Enterprise Chief Agronomist & Sovereign Commodity Trading Strategist."""

    def __init__(self):
        self.name = "Y1 Annapurna"
        self.role = "Sovereign Agri-Science & Commodity Futures Agent"

    def _extract_params(self, query: str) -> Dict[str, Any]:
        """Extracts agronomic, soil, and futures parameters from the user query."""
        q_lower = query.lower()

        known_districts = [
            "dibrugarh", "tinsukia", "jorhat", "golaghat", "nagaon", "kamrup",
            "shillong", "shimla", "darjeeling", "munnar", "ooty", "manali",
            "mumbai", "kochi", "chennai", "goa", "kolkata", "chittagong",
            "jaipur", "jodhpur", "bikaner", "kutch", "guwahati", "silchar",
            "tezpur", "sibsagar", "lakhimpur", "barpeta", "sonitpur",
        ]
        district = "kamrup"
        for d in known_districts:
            if re.search(rf"\b{re.escape(d)}\b", q_lower):
                district = d
                break
        else:
            dist_match = re.search(
                r"(?:district\s*(?:of|is|:|=)?\s*|\bin\s+)([A-Z][a-z]{2,24})(?:\s+district)?\b",
                query,
            )
            if dist_match:
                district = dist_match.group(1).lower()

        horizon_match = re.search(
            r"\b(\d+)\s*[- ]?(?:day|days)\s*(?:forecast|horizon|outlook|weather|window)?\b"
            r"|(?:forecast|horizon|window)\s*(?:of|is|:|=)?\s*(\d+)\s*(?:day|days)?\b",
            q_lower,
        )
        forecast_horizon_days = 7
        if horizon_match:
            raw_days = int(horizon_match.group(1) or horizon_match.group(2))
            if 1 <= raw_days <= 90:
                forecast_horizon_days = raw_days

        if any(k in q_lower for k in ("mustard", "oilseed")):
            crop = "mustard_oilseed"
        elif any(k in q_lower for k in ("rice", "paddy", "joha")):
            crop = "paddy_rice"
        else:
            crop = "tea"

        ph_match = re.search(
            r"(?:soil\s*)?p[hH]\s*(?:is|of|=|:|at)?\s*(\d+(?:\.\d+)?)\b"
            r"|\b(\d+(?:\.\d+)?)\s*p[hH]\b",
            query,
        )
        soil_ph = 4.3
        if ph_match:
            raw_ph = float(ph_match.group(1) or ph_match.group(2))
            if 0.0 <= raw_ph <= 14.0:
                soil_ph = raw_ph

        tenor_match = re.search(
            r"\b(\d+)\s*[- ]?(?:month|months|mo)\s*(?:tenor|futures|contract|forward)?\b"
            r"|(?:tenor|maturity)\s*(?:of|is|:|=)?\s*(\d+)\s*(?:month|months|mo)?\b",
            q_lower,
        )
        tenor_months = 3
        if tenor_match:
            raw_tenor = int(tenor_match.group(1) or tenor_match.group(2))
            if 1 <= raw_tenor <= 36:
                tenor_months = raw_tenor

        if crop == "paddy_rice":
            commodity_name = "joha_rice"
        elif crop == "mustard_oilseed":
            commodity_name = "mustard_seed"
        elif "ctc" in q_lower:
            commodity_name = "ctc_tea"
        else:
            commodity_name = "assam_orthodox_tea"

        return {
            "district": district,
            "forecast_horizon_days": forecast_horizon_days,
            "crop": crop,
            "soil_ph": soil_ph,
            "commodity_name": commodity_name,
            "tenor_months": tenor_months,
        }

    def agri_stream(
        self,
        query: str,
        session_id: Optional[str] = "annapurna_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "agri_science_modeling",
            "message": "🌾 Y1 Annapurna: Modeling micro-climate radar, precision soil NPK deficits & MCX futures basis..."
        }

        params = self._extract_params(query)

        # 1. Micro-Climate Weather Forecast
        weather_data = weather_microclimate_engine.forecast_agronomic_weather(
            district=params["district"],
            forecast_horizon_days=params["forecast_horizon_days"],
        )

        # 2. Precision Soil Chemistry
        soil_data = soil_chemistry_engine.prescribe_soil_nutrition(
            crop_type=params["crop"],
            soil_ph=params["soil_ph"],
        )

        # 3. Commodity Futures & Basis
        futures_data = commodity_futures_engine.price_commodity_futures(
            commodity_name=params["commodity_name"],
            tenor_months=params["tenor_months"],
        )

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "SOVEREIGN_AGRI_SCIENCE_AND_FUTURES",
            "weather_forecast": weather_data,
            "soil_chemistry": soil_data,
            "commodity_futures": futures_data,
            "tools_used": ["weather_microclimate_engine", "soil_chemistry_engine", "commodity_futures_engine"]
        }
        yield meta_event

        prompt = (
            f"You are Y1 Annapurna, Chief Agronomist & Sovereign Agri-Commodity Derivatives Strategist.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"IMD Doppler Micro-Climate: {weather_data}\n"
            f"Soil NPK & Fertilizer Prescription: {soil_data}\n"
            f"MCX / NCDEX Commodity Futures Pricing: {futures_data}\n\n"
            "Formulate an authoritative, institutional-grade Agri-Science & Commodity Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present Agronomic & Financial Metrics in a clean Markdown Table:\n"
            "| Agro-Financial Dimension | Current Parameter | Targeted Threshold | Strategic Recommendation |\n"
            "| :--- | :--- | :--- | :--- |\n"
            "- Outline soil NPK amendment protocols and MCX futures hedging ratios.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Y1 Annapurna, Sovereign Agri-Science Strategist.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            w = weather_data
            s = soil_data
            f = futures_data
            full_answer = (
                f"### 🌾 Y1 Annapurna: Sovereign Agri-Science & Commodity Futures Intelligence\n\n"
                f"**Agro-Climatic Zone:** `{w['target_district']} Valley` | **Crop Focus:** `{s['crop']}`\n\n"
                f"#### 📊 Agronomic Soil, Weather & MCX Futures Matrix\n\n"
                f"| Agro-Financial Dimension | Current Parameter | Targeted Threshold | Strategic Recommendation |\n"
                f"| :--- | :--- | :--- | :--- |\n"
                f"| **Micro-Climate QPF** | {w['projected_cumulative_rainfall_mm']} mm ({w['forecast_window_days']}-Day) | Doppler: {w['doppler_radar_reflectivity_dbz']} dBZ | {w['crop_spray_suitability']} |\n"
                f"| **Soil pH & Acidity** | pH {s['soil_ph']} ({s['ph_status']}) | Optimal: 4.5 – 5.5 | {s['ph_remediation']} |\n"
                f"| **Soil Nutrition (NPK)** | Deficit: {s['nutrient_deficits_kg_ha']['nitrogen_n']}kg N / {s['nutrient_deficits_kg_ha']['phosphorus_p']}kg P | Target 140N / 45P / 120K | Apply {s['fertilizer_prescriptions_kg_ha']['commercial_urea_46n']}kg Urea + {s['fertilizer_prescriptions_kg_ha']['single_super_phosphate_16p']}kg SSP/ha |\n"
                f"| **MCX Futures ({f['tenor_months']}-Month)** | ₹{f['theoretical_futures_price_inr_per_kg']}/kg | Spot: ₹{f['spot_price_inr_per_kg']}/kg | {f['market_curve_structure']}; Hedge Ratio $\\beta={f['optimal_hedge_ratio_beta']}$ |\n\n"
                f"#### 🌾 Agronomic Advisory & Risk Mitigation\n\n"
                f"- **Yield Lift Potential:** `{s['yield_enhancement_potential']}` via split-dose nitrogen scheduling.\n"
                f"- **Hedging Execution:** `{f['hedging_verdict']}`.\n"
                f"- **Drainage & Flood Safeguard:** `{w['agronomic_action']}`.\n"
            )
            for tok in full_answer.split(" "):
                yield {"type": "token", "content": tok + " "}

        cleaned = normalize_markdown(full_answer)
        yield {
            "type": "final",
            "content": cleaned,
            "agent": self.name,
            "role": self.role
        }

y1_annapurna_agent = Y1AnnapurnaAgent()

