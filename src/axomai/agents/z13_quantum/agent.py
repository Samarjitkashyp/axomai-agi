"""
Z13 Quantum - Competitive Market Surveillance & Dynamic Pricing Agent.
Monitors commodity auction rates, competitor pricing tactics, and computes
profit-maximizing pricing elasticity models.
"""

import re
from typing import Dict, Any, Generator, Optional, List, Tuple

from axomai.core.llm import llm_brain
from axomai.agents.z13_quantum.tools.mandi_tracker import mandi_tracker
from axomai.agents.z13_quantum.tools.price_elasticity_engine import price_elasticity_engine


def _parse_pricing_inputs(query: str) -> Tuple[Optional[float], Optional[float], str]:
    """Extracts procurement cost, competitor price, and elasticity profile from query."""
    q_lower = query.lower()

    proc_match = re.search(
        r"(?:procurement|cost|wholesale|buy|buying|purchase)\s*(?:price|cost|rate)?\s*(?:of|is|:|at|=)?\s*(?:₹|rs\.?|inr|\$)?\s*(\d[\d,]*(?:\.\d+)?)",
        q_lower,
    )
    comp_match = re.search(
        r"(?:competitor|comp|rival|market|retail|mrp|selling)\s*(?:price|rate)?\s*(?:of|is|:|at|=)?\s*(?:₹|rs\.?|inr|\$)?\s*(\d[\d,]*(?:\.\d+)?)",
        q_lower,
    )

    procurement_cost = float(proc_match.group(1).replace(",", "")) if proc_match else None
    competitor_price = float(comp_match.group(1).replace(",", "")) if comp_match else None

    # Fallback: extract currency-prefixed numbers if explicit labels were omitted
    if procurement_cost is None and competitor_price is None:
        raw_nums = re.findall(r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)", q_lower)
        nums = [float(n.replace(",", "")) for n in raw_nums if float(n.replace(",", "")) > 0]
        if len(nums) >= 2:
            procurement_cost, competitor_price = nums[0], nums[1]
        elif len(nums) == 1:
            procurement_cost = nums[0]

    if any(k in q_lower for k in ["staple", "staples", "essential", "rice", "wheat", "sugar", "grain"]):
        elasticity_type = "staples"
    elif any(k in q_lower for k in ["luxury", "premium", "lifestyle", "coffee", "cardamom", "gold", "silver"]):
        elasticity_type = "lifestyle"
    else:
        elasticity_type = "moderate"

    return procurement_cost, competitor_price, elasticity_type


def _select_target_commodities(
    query: str,
    benchmarks: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Selects commodities matching the query, or synthesizes a custom entry if unlisted."""
    q_words = {w.strip(",.?!:;()") for w in query.lower().split() if len(w.strip(",.?!:;()")) > 2}
    matched = [
        b for b in benchmarks
        if any(w in b["commodity"].lower() or w in b["market"].lower() for w in q_words)
    ]
    if matched:
        return matched[:2]

    # Check if user explicitly asked about an unlisted commodity
    custom_match = re.search(
        r"(?:price|pricing|surveillance|benchmark|margin|cost)\s+(?:for|of|on)\s+([a-zA-Z][a-zA-Z\s]{2,30}?)(?:\s+(?:at|in|vs|with|cost|price|₹|rs)|[,.?!]|$)",
        query,
        flags=re.IGNORECASE,
    )
    if custom_match:
        commodity_name = custom_match.group(1).strip().title()
        return [{
            "commodity": commodity_name,
            "market": "Regional & National Commodity Exchange",
            "wholesale_price_inr": 100.0,
            "unit": "per kg",
            "retail_mrp_range_inr": "₹125 – ₹150",
            "retail_margin_pct": 30.0,
            "trend": "DYNAMIC QUERY TARGET",
        }]

    return benchmarks[:2]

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

class Z13QuantumAgent:
    """Enterprise Chief Commercial Officer & Market Pricing Surveillance Specialist."""

    def __init__(self):
        self.name = "Z13 Quantum"
        self.role = "Competitive Market Surveillance & Dynamic Pricing Agent"

    def market_surveillance_stream(
        self,
        query: str,
        session_id: Optional[str] = "quantum_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "price_surveillance",
            "message": "📈 Z13 Quantum: Scanning GTAC auction rates, wholesale mandis & elasticity curves..."
        }

        benchmarks = mandi_tracker.get_benchmarks(query)
        parsed_proc_cost, parsed_comp_price, elasticity_type = _parse_pricing_inputs(query)
        target_commodities = _select_target_commodities(query, benchmarks)

        strategies: List[Dict[str, Any]] = []
        for idx, b in enumerate(target_commodities):
            ws_price = float(b.get("wholesale_price_inr", 100.0))
            margin_pct = float(b.get("retail_margin_pct", 30.0))
            proc_cost = parsed_proc_cost if (idx == 0 and parsed_proc_cost is not None) else ws_price
            comp_price = (
                parsed_comp_price
                if (idx == 0 and parsed_comp_price is not None)
                else round(proc_cost * (1.0 + margin_pct / 100.0), 2)
            )
            strategies.append(
                price_elasticity_engine.compute_pricing_strategy(
                    b["commodity"],
                    procurement_cost_inr=proc_cost,
                    competitor_price_inr=comp_price,
                    elasticity_type=elasticity_type,
                )
            )

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "MARKET_SURVEILLANCE_AND_DYNAMIC_PRICING",
            "benchmarks_monitored": len(benchmarks),
            "target_commodities": [b["commodity"] for b in target_commodities],
            "primary_market": target_commodities[0]["market"] if target_commodities else "National & Regional Wholesale Mandis",
            "strategies": strategies,
            "tools_used": ["mandi_tracker", "price_elasticity_engine"]
        }
        yield meta_event

        prompt = (
            f"You are Z13 Quantum, Chief Commercial Officer & Market Surveillance Strategist.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"Regional Wholesale & GTAC Benchmarks:\n{str(benchmarks)}\n\n"
            f"Dynamic Pricing Elasticity Models:\n{str(strategies)}\n\n"
            "Formulate an authoritative, boardroom-ready Market Surveillance & Pricing Strategy Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present Commodity Price Benchmarks as a clean GitHub Markdown Table with blank lines before and after:\n"
            "| Commodity | Wholesale Market | Auction Rate (₹) | Retail MRP Range (₹) | Target Margin % | Trend Outlook |\n"
            "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
            "- Present Dynamic Pricing Strategies in a structured table or bold bullets with clear competitor defense tactics.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Z13 Quantum, Commercial Pricing Officer.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            primary_idx_label = target_commodities[0]["market"] if target_commodities else "National & Regional Wholesale Mandis"
            full_answer = (
                f"### 📈 Z13 Quantum: Market Surveillance & Dynamic Pricing Dossier\n\n"
                f"**Primary Benchmark Index:** `{primary_idx_label}`\n\n"
                f"#### 📊 Wholesale Mandi & Auction Benchmark Matrix\n\n"
                f"| Commodity | Wholesale Market | Auction Rate (₹) | Retail MRP Range (₹) | Target Margin % | Trend Outlook |\n"
                f"| :--- | :--- | :--- | :--- | :--- | :--- |\n"
            )
            for b in benchmarks:
                full_answer += (
                    f"| **{b['commodity']}** | {b['market']} | ₹{b['wholesale_price_inr']:.2f} {b['unit']} | "
                    f"{b['retail_mrp_range_inr']} | {b['retail_margin_pct']}% | {b['trend']} |\n"
                )
            full_answer += "\n#### 🎯 Dynamic Pricing Recommendations & Margin Defense:\n\n"
            for idx, strat in enumerate(strategies, 1):
                full_answer += (
                    f"{idx}. **{strat['category']}:** Optimal retail price **₹{strat['optimal_retail_price_inr']:.2f}** "
                    f"(Margin: `{strat['gross_margin_pct']}%`). *Recommendation:* {strat['strategic_recommendation']}\n"
                )
            full_answer += (
                f"\n#### 🛡️ Anti-Predatory Counter Strategy:\n"
                f"- If quick-commerce players discount staples below cost, counter by highlighting **Authentic Regional Origin** and direct procurement stamps on store shelves.\n"
            )
            for tok in full_answer.split(" "):
                yield {"type": "token", "content": tok + " "}

        yield {"type": "done", "answer": normalize_markdown(full_answer)}

z13_quantum_agent = Z13QuantumAgent()

