"""
Z14 Horizon - Global Cross-Border Trade & FX Intelligence Agent.
Orchestrates multi-currency exchange risk, Garman-Kohlhagen FX options & Zero-Cost Collars,
HS Code customs duties, UCP 600 Letter of Credit audits, EU CBAM carbon tariffs, and freight demurrage.
"""

import re
from typing import Dict, Any, Generator, Optional, List, Tuple

from axomai.core.llm import llm_brain
from axomai.agents.z14_horizon.tools.fx_engine import fx_engine, FX_USD_RATES
from axomai.agents.z14_horizon.tools.customs_tariff_engine import customs_tariff_engine
from axomai.agents.z14_horizon.tools.fx_options import fx_options_engine
from axomai.agents.z14_horizon.tools.swift_lc_auditor import swift_lc_auditor
from axomai.agents.z14_horizon.tools.cbam_engine import cbam_engine
from axomai.agents.z14_horizon.tools.freight_demurrage_engine import freight_demurrage_engine

_CURRENCY_SYMBOLS: Dict[str, str] = {
    "USD": "$",
    "INR": "₹",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "CNY": "¥",
    "AED": "AED ",
    "SGD": "S$",
}

_CURRENCY_ALIASES: Dict[str, str] = {
    "dollar": "USD", "dollars": "USD", "usd": "USD",
    "rupee": "INR", "rupees": "INR", "inr": "INR",
    "euro": "EUR", "euros": "EUR", "eur": "EUR",
    "pound": "GBP", "pounds": "GBP", "gbp": "GBP",
    "dirham": "AED", "dirhams": "AED", "aed": "AED",
    "sgd": "SGD", "yen": "JPY", "jpy": "JPY",
    "yuan": "CNY", "rmb": "CNY", "cny": "CNY",
}

_COUNTRY_ALIASES: Dict[str, str] = {
    "united states": "United States", "usa": "United States", "us": "United States",
    "germany": "Germany", "united kingdom": "United Kingdom", "uk": "United Kingdom",
    "uae": "United Arab Emirates", "dubai": "United Arab Emirates",
    "japan": "Japan", "singapore": "Singapore", "china": "China",
    "australia": "Australia", "netherlands": "Netherlands", "rotterdam": "Netherlands",
    "france": "France", "canada": "Canada", "vietnam": "Vietnam",
    "european union": "European Union", "eu": "European Union",
}


def _parse_trade_parameters(query: str) -> Dict[str, Any]:
    """Parses notional, currency pair, hs_code, country, sector, and corridor from query."""
    q_lower = query.lower()

    # 1. Currency pair (defaults to USD -> INR only when omitted)
    base_curr, quote_curr = "USD", "INR"
    pair_match = re.search(
        r"\b(USD|INR|EUR|GBP|AED|SGD|JPY|CNY)\s*(?:/|->|to|-)\s*(USD|INR|EUR|GBP|AED|SGD|JPY|CNY)\b",
        query,
        flags=re.IGNORECASE,
    )
    if pair_match:
        base_curr = pair_match.group(1).upper()
        quote_curr = pair_match.group(2).upper()
    else:
        concat_match = re.search(
            r"\b(USDINR|EURINR|GBPINR|JPYINR|EURUSD|GBPUSD|USDJPY|USDCNY|SGDINR|AEDINR)\b",
            query,
            flags=re.IGNORECASE,
        )
        if concat_match:
            code = concat_match.group(1).upper()
            base_curr, quote_curr = code[:3], code[3:]
        else:
            found_currs: List[str] = []
            for token in re.findall(r"[a-zA-Z]+", q_lower):
                mapped = _CURRENCY_ALIASES.get(token)
                if mapped and mapped in FX_USD_RATES and mapped not in found_currs:
                    found_currs.append(mapped)
            if len(found_currs) >= 2:
                base_curr, quote_curr = found_currs[0], found_currs[1]
            elif len(found_currs) == 1:
                base_curr = found_currs[0]
                quote_curr = "USD" if base_curr == "INR" else "INR"

    # 2. Notional amount (defaults to 100000.0 only when omitted)
    notional = 100000.0
    notional_patterns = [
        r"(?:notional|amount|value|shipment|invoice|exposure)\s*(?:of|is|:|at|=)?\s*(?:\$|usd|€|eur|£|gbp|₹|rs\.?|inr|aed|sgd|jpy|cny)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|lakh|lakhs|cr|crore)?\b",
        r"(?:\$|€|£|₹)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|lakh|lakhs|cr|crore)?\b",
        r"\b(?:usd|eur|gbp|inr|aed|sgd|jpy|cny)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|lakh|lakhs|cr|crore)?\b",
        r"\b(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|lakh|lakhs|cr|crore)?\s*(?:usd|eur|gbp|inr|aed|sgd|jpy|cny|dollars?|euros?|pounds?)\b",
    ]
    multipliers = {
        "k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6,
        "lakh": 1e5, "lakhs": 1e5, "cr": 1e7, "crore": 1e7,
    }
    for pat in notional_patterns:
        n_match = re.search(pat, q_lower)
        if n_match:
            val = float(n_match.group(1).replace(",", ""))
            mult = multipliers.get((n_match.group(2) or "").lower(), 1.0)
            if val > 0:
                notional = val * mult
                break

    # 3. HS Code (defaults to "8471" only when omitted)
    hs_code = "8471"
    hs_match = re.search(r"\bhs\s*(?:code)?\s*[:#-]?\s*(\d{4,8})\b", q_lower)
    if hs_match:
        hs_code = hs_match.group(1)[:4]
    elif any(k in q_lower for k in ["0902", "tea", "ctc", "orthodox"]):
        hs_code = "0902"
    elif any(k in q_lower for k in ["6204", "silk", "handloom", "garment", "apparel", "textile"]):
        hs_code = "6204"

    # 4. Trade partner country (defaults to "United States" only when omitted)
    country = "United States"
    for alias, canonical in _COUNTRY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", q_lower):
            country = canonical
            break

    # 5. CBAM Sector (defaults to "tea_agri" only when omitted)
    sector = "tea_agri"
    if any(k in q_lower for k in ["steel", "iron"]):
        sector = "iron_steel"
    elif any(k in q_lower for k in ["aluminum", "aluminium"]):
        sector = "aluminum"
    elif any(k in q_lower for k in ["fertilizer", "fertiliser", "urea", "ammonia"]):
        sector = "fertilizers"
    elif any(k in q_lower for k in ["cement", "clinker"]):
        sector = "cement"
    elif "hydrogen" in q_lower:
        sector = "hydrogen"

    # 6. Freight corridor (defaults to "kolkata_to_rotterdam" only when omitted)
    corridor = "kolkata_to_rotterdam"
    corridor_match = re.search(r"\b([a-z]+(?:_[a-z]+)*)_to_([a-z]+(?:_[a-z]+)*)\b", q_lower)
    if corridor_match:
        corridor = corridor_match.group(0)
    elif any(k in q_lower for k in ["jebel ali", "dubai", "uae"]):
        corridor = "kolkata_to_jebel_ali"
    elif "singapore" in q_lower:
        corridor = "kolkata_to_singapore"
    elif any(k in q_lower for k in ["los angeles", "united states", "usa"]) and not any(k in q_lower for k in ["rotterdam", "eu", "europe"]):
        corridor = "kolkata_to_los_angeles"
    elif any(k in q_lower for k in ["nhava sheva", "mumbai"]) and any(k in q_lower for k in ["rotterdam", "eu", "europe"]):
        corridor = "nhava_sheva_to_rotterdam"
    else:
        route_phrase = re.search(r"\bfrom\s+([a-zA-Z\s]{3,20}?)\s+to\s+([a-zA-Z\s]{3,20}?)(?:\s+(?:with|for|at|by|on)|[,.?!]|$)", query, flags=re.IGNORECASE)
        if route_phrase:
            orig = re.sub(r"\s+", "_", route_phrase.group(1).strip().lower())
            dest = re.sub(r"\s+", "_", route_phrase.group(2).strip().lower())
            corridor = f"{orig}_to_{dest}"

    return {
        "notional": notional,
        "base_currency": base_curr,
        "quote_currency": quote_curr,
        "pair": f"{base_curr}{quote_curr}",
        "hs_code": hs_code,
        "country": country,
        "sector": sector,
        "corridor": corridor,
    }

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

class Z14HorizonAgent:
    """Enterprise Chief International Trade Officer & Global FX Strategist."""

    def __init__(self):
        self.name = "Z14 Horizon"
        self.role = "Global Cross-Border Trade & FX Intelligence Agent"

    def trade_stream(
        self,
        query: str,
        session_id: Optional[str] = "horizon_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "global_trade_modeling",
            "message": "🌐 Z14 Horizon: Computing FX forward/options collars, UCP 600 LC audit, CBAM carbon tax & freight..."
        }

        params = _parse_trade_parameters(query)
        notional = params["notional"]
        base_curr = params["base_currency"]
        quote_curr = params["quote_currency"]
        pair = params["pair"]
        hs_code = params["hs_code"]
        country = params["country"]
        sector = params["sector"]
        corridor = params["corridor"]

        # 1. Spot and Forward hedge calculations
        fx_conv = fx_engine.convert_currency(notional, from_curr=base_curr, to_curr=quote_curr)
        fx_hedge = fx_engine.compute_forward_hedge(
            notional, base_currency=base_curr, quote_currency=quote_curr, tenor_months=6
        )

        # 2. Advanced Garman-Kohlhagen Zero-Cost Collar
        collar = fx_options_engine.calculate_zero_cost_collar(
            spot=fx_conv["effective_exchange_rate"], notional=notional, tenor_months=6, pair=pair
        )

        # 3. Customs tariff & landed cost (convert notional to INR if quote currency is not INR)
        cif_inr = (
            fx_conv["converted_amount"]
            if quote_curr == "INR"
            else fx_engine.convert_currency(notional, from_curr=base_curr, to_curr="INR")["converted_amount"]
        )
        customs_data = customs_tariff_engine.calculate_landed_import_cost(
            cif_value_inr=cif_inr, hs_code=hs_code, trade_partner=country
        )

        # 4. SWIFT MT700 / UCP 600 Compliance Audit
        lc_audit = swift_lc_auditor.audit_lc_presentation(
            lc_terms={
                "31D_expiry_date": "2026-12-31",
                "44C_latest_shipment": "2026-11-30",
                "45A_goods_description": customs_data.get("product_description", "Commercial Merchandise"),
                "32B_amount": notional,
                "39A_tolerance_pct": 5.0,
                "44A_loading_port": "Kolkata Port"
            },
            commercial_invoice={
                "goods_description": customs_data.get("product_description", "Commercial Merchandise"),
                "total_amount": round(notional * 1.025, 2)
            },
            bill_of_lading={
                "shipped_on_board_date": "2026-11-20",
                "loading_port": "Kolkata Port"
            }
        )

        # 5. EU CBAM & Freight Demurrage
        cbam_data = cbam_engine.calculate_cbam_liability(
            sector=sector, shipment_weight_metric_tons=25.0
        )
        freight_data = freight_demurrage_engine.calculate_multimodal_shipping(
            route=corridor, cargo_weight_kg=25000.0, cargo_volume_cbm=65.0, container_count_40ft=2
        )

        notional_usd = (
            notional
            if base_curr == "USD"
            else fx_engine.convert_currency(notional, from_curr=base_curr, to_curr="USD")["converted_amount"]
        )

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "GLOBAL_CROSS_BORDER_TRADE_AND_FX",
            "notional": notional,
            "notional_usd": notional_usd,
            "currency_pair": f"{base_curr}->{quote_curr}",
            "hs_code": hs_code,
            "trade_partner": country,
            "cbam_sector": sector,
            "freight_corridor": corridor,
            "fx_conversion": fx_conv,
            "forward_hedge": fx_hedge,
            "zero_cost_collar": collar,
            "customs_landed_cost": customs_data,
            "swift_lc_audit": lc_audit,
            "cbam_liability": cbam_data,
            "freight_economics": freight_data,
            "tools_used": [
                "fx_engine", "customs_tariff_engine", "fx_options_engine",
                "swift_lc_auditor", "cbam_engine", "freight_demurrage_engine"
            ]
        }
        yield meta_event

        prompt = (
            f"You are Z14 Horizon, Chief International Trade Officer & FX Risk Strategist.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"FX Forward Hedge: {fx_hedge}\n"
            f"Garman-Kohlhagen Zero-Cost Collar: {collar}\n"
            f"SWIFT MT700 / UCP 600 LC Audit: {lc_audit}\n"
            f"EU CBAM Carbon Tax Liability: {cbam_data}\n"
            f"Ocean vs Air Freight: {freight_data}\n\n"
            "Formulate an authoritative, institutional-grade Global Trade & FX Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present Currency Hedging & Options Collar in a clean Markdown Table:\n"
            "| Trade Parameter | Baseline Spot | 6-Month Forward Lock | Zero-Cost Collar Range | Strategic Implication |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n"
            "- Include UCP 600 trade finance compliance and EU CBAM carbon tariff liabilities.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Z14 Horizon, Global Trade Strategist.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            base_sym = _CURRENCY_SYMBOLS.get(base_curr, f"{base_curr} ")
            quote_sym = _CURRENCY_SYMBOLS.get(quote_curr, f"{quote_curr} ")
            full_answer = (
                f"### 🌐 Z14 Horizon: Global Cross-Border Trade & FX Intelligence\n\n"
                f"**Trade Notional Base:** `{base_sym}{notional:,.2f} {base_curr}` | **Spot Rate:** `{quote_sym}{fx_hedge['spot_rate']}/{base_curr}` | **Partner:** `{country}`\n\n"
                f"#### 💱 Foreign Exchange Hedging & Garman-Kohlhagen Options Matrix\n\n"
                f"| Trade Parameter | Baseline Spot | 6-Month Forward Lock | Zero-Cost Collar Range | Strategic Implication |\n"
                f"| :--- | :--- | :--- | :--- | :--- |\n"
                f"| **{base_curr} / {quote_curr} Rate** | {quote_sym}{fx_hedge['spot_rate']:.4f} | {quote_sym}{fx_hedge['forward_rate']:.4f} | Floor: {collar['put_floor_strike']} / Cap: {collar['call_cap_strike']} | Collar completely eliminates net premium cost |\n"
                f"| **Hedged Total ({quote_curr})** | {quote_sym}{fx_hedge['unhedged_spot_total']:,.2f} | {quote_sym}{fx_hedge['hedged_total_quote']:,.2f} | {collar['hedged_value_floor_inr']:,.2f} - {collar['hedged_value_cap_inr']:,.2f} | Downside floor locked at {collar['put_floor_strike']} |\n"
                f"| **Customs Tariff (HS {hs_code})** | Landed: ₹{customs_data['total_landed_cost_inr']:,.2f} | Effective: {customs_data['effective_tariff_rate_pct']}% | Duty: ₹{customs_data['total_customs_duty_inr']:,.2f} | {customs_data['product_description']} |\n\n"
                f"#### 📜 UCP 600 Letter of Credit & Regulatory Compliance\n\n"
                f"- **SWIFT MT700 Audit Status:** `{lc_audit['status']}` (Compliance Score: `{lc_audit['compliance_score']}/100`).\n"
                f"- **Bank Negotiation Acceptance Probability:** `{int(lc_audit['bank_acceptance_probability']*100)}%`.\n"
                f"- **EU CBAM Carbon Border Tax ({sector}):** Embedded emissions `{cbam_data['total_embedded_emissions_tco2e']} tCO2e` with net EU tariff liability of `€{cbam_data['net_cbam_liability_eur']:,.2f}` (`₹{cbam_data['net_cbam_liability_inr']:,.2f}`).\n"
                f"- **Multimodal Shipping ({corridor}):** Ocean freight for 2x40ft containers is `₹{freight_data['ocean_freight']['total_cost_inr']:,.2f}` (Transit: `{freight_data['ocean_freight']['transit_time_days']}`).\n"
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

z14_horizon_agent = Z14HorizonAgent()
