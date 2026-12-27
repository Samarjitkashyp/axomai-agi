"""
Z13 Quantum - Global & Sovereign Commodity Market Surveillance Tool.
Tracks wholesale commodity rates, national mandi benchmarks, and global futures.
"""

import logging
import re
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

COMMODITY_BENCHMARKS = [
    {
        "commodity": "High-Grade Basmati Rice (Pusa 1121)",
        "market": "National Agriculture Market (e-NAM) / Karnal Hub",
        "wholesale_price_inr": 82.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹120 – ₹155",
        "retail_margin_pct": 35.0,
        "trend": "STRONG (+6.5% Gulf export demand)"
    },
    {
        "commodity": "Milling Wheat (FAQ Grade)",
        "market": "Indore / Khanna Central Mandi",
        "wholesale_price_inr": 26.5,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹34 – ₹40",
        "retail_margin_pct": 24.0,
        "trend": "STABLE (+1.5% buffer replenishment)"
    },
    {
        "commodity": "Raw Sugar (VHP Grade)",
        "market": "Kolhapur Wholesale Yard / ICE Global Sugar",
        "wholesale_price_inr": 38.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹46 – ₹52",
        "retail_margin_pct": 20.0,
        "trend": "MODERATE (+2.8% ethanol parity)"
    },
    {
        "commodity": "Soybean (Yellow Non-GMO)",
        "market": "Dewas / Latur Central Grain Terminal",
        "wholesale_price_inr": 44.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹58 – ₹66",
        "retail_margin_pct": 26.0,
        "trend": "BULLISH (+4.2% oilmeal demand)"
    },
    {
        "commodity": "Arabica Coffee (Plantation A)",
        "market": "Kushalnagar / ICE Arabica Futures",
        "wholesale_price_inr": 380.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹650 – ₹850",
        "retail_margin_pct": 45.0,
        "trend": "BULLISH (+14.0% global supply tightness)"
    },
    {
        "commodity": "Premium Black CTC & Orthodox Tea",
        "market": "National Tea Auction Centers / Colombo & Mombasa parity",
        "wholesale_price_inr": 240.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹350 – ₹480",
        "retail_margin_pct": 32.0,
        "trend": "STABLE (+3.2% export demand)"
    },
    {
        "commodity": "Assam GTAC CTC & Orthodox Tea",
        "market": "Guwahati Tea Auction Centre (GTAC) / Upper Assam",
        "wholesale_price_inr": 255.0,
        "unit": "per kg",
        "retail_mrp_range_inr": "₹380 – ₹540",
        "retail_margin_pct": 34.0,
        "trend": "STRONG (+4.8% second-flush export demand)"
    }
]

# Comprehensive Commodity Sector Heuristics for Dynamic Price Synthesis
DYNAMIC_COMMODITY_CATEGORIES = {
    "grains": {"mustard": (58.0, 78.0, 34.0, "Alwar / Bharatpur Mandi", "BULLISH (+3.8% winter demand)"),
               "maize": (21.5, 30.0, 39.5, "Davangere / Nizamabad Yard", "STABLE (+1.2% poultry feed)"),
               "barley": (22.0, 32.0, 45.0, "Jaipur / Sriganganagar Mandi", "MODERATE (+2.0% malt demand)"),
               "cotton": (68.0, 110.0, 61.7, "Rajkot / Akola Cotton Yard", "BULLISH (+5.1% textile export)")},
    "spices": {"turmeric": (145.0, 240.0, 65.5, "Nizamabad / Erode Spices Yard", "BULLISH (+8.2% export demand)"),
               "black pepper": (620.0, 950.0, 53.2, "Kochi / Wayanad Spices Board", "STRONG (+7.4% global tightness)"),
               "cardamom": (2100.0, 3200.0, 52.3, "Bodinayakanur / Spices Park", "VOLATILE (+11.5% festival rush)"),
               "ginger": (120.0, 220.0, 83.3, "Cochin / Karbi Anglong Hub", "FIRM (+6.0% fresh demand)")},
    "plantation": {"rubber": (185.0, 260.0, 40.5, "Kottayam Rubber Board Auction", "STABLE (+2.5% auto tyre demand)"),
                   "arecanut": (480.0, 650.0, 35.4, "Shivamogga / Mangaluru Yard", "BULLISH (+4.0% pan parity)")},
    "energy_metals": {"crude oil": (5900.0, 7200.0, 22.0, "MCX / NYMEX WTI Brent Parity", "MODERATE (-1.2% OPEC buffer)"),
                      "copper": (785.0, 950.0, 21.0, "MCX / LME Grade A Copper", "BULLISH (+4.5% EV demand)"),
                      "gold": (7850.0, 8600.0, 9.5, "IBJA / Bullion Spot Terminal", "STRONG (+6.8% central bank reserve)"),
                      "silver": (92.0, 115.0, 25.0, "MCX Silver 1kg Bar Benchmark", "BULLISH (+9.1% solar PV demand)")}
}

class MandiTracker:
    """Monitors national and global wholesale commodity prices and retail markups."""

    def __init__(self):
        self.benchmarks: List[Dict[str, Any]] = list(COMMODITY_BENCHMARKS)

    def register_commodity(self, commodity_data: Dict[str, Any]) -> None:
        """Dynamically registers new commodity telemetry."""
        self.benchmarks.append(commodity_data)

    def synthesize_commodity(self, query: str) -> Optional[Dict[str, Any]]:
        """Synthesizes dynamic commodity benchmark when querying unlisted commodities."""
        q_lower = query.lower()
        for cat, items in DYNAMIC_COMMODITY_CATEGORIES.items():
            for name, (ws, ret, margin, mkt, tr) in items.items():
                if name in q_lower:
                    unit_str = "per gram" if name in ["gold"] else ("per barrel" if name in ["crude oil"] else "per kg")
                    return {
                        "commodity": f"{name.title()} Benchmark",
                        "market": mkt,
                        "wholesale_price_inr": ws,
                        "unit": unit_str,
                        "retail_mrp_range_inr": f"₹{ret} – ₹{round(ret * 1.25, 1)}",
                        "retail_margin_pct": margin,
                        "trend": tr
                    }
        return None

    def fetch_agmarknet_mandi_quote(self, query: str) -> List[Dict[str, Any]]:
        """Fetches live Indian regional mandi prices from data.gov.in Agmarknet when DATA_GOV_IN_API_KEY is set."""
        import os
        api_key = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
        if not api_key or not query:
            return []
        commodity_kw = next((w.title() for w in query.split() if len(w) >= 3 and w.isalpha()), "")
        if not commodity_kw:
            return []
        try:
            import httpx
            url = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
            params = {
                "api-key": api_key,
                "format": "json",
                "limit": 3,
                "filters[commodity]": commodity_kw,
            }
            with httpx.Client(timeout=4.0) as client:
                resp = client.get(url, params=params)
                if resp.status_code == 200:
                    records = resp.json().get("records") or []
                    out: List[Dict[str, Any]] = []
                    for r in records[:3]:
                        modal_q = float(r.get("modal_price") or 0)
                        out.append({
                            "commodity": r.get("commodity", commodity_kw),
                            "market": f"{r.get('market', '')}, {r.get('district', '')}, {r.get('state', '')}".strip(", "),
                            "wholesale_price_inr": round(modal_q / 100.0, 2) if modal_q else None,
                            "unit": "per kg (Agmarknet modal/100)",
                            "arrival_date": r.get("arrival_date", ""),
                            "source": "AGMARKNET_LIVE",
                        })
                    return out
        except Exception:
            pass
        return []

    def fetch_live_commodity_quote(self, query: str) -> Optional[Dict[str, Any]]:
        """Attempts to fetch live global commodity futures quote via Yahoo Finance public endpoint."""
        symbol_map = {
            "gold": ("GC=F", "USD/oz"),
            "silver": ("SI=F", "USD/oz"),
            "crude": ("CL=F", "USD/bbl"),
            "oil": ("CL=F", "USD/bbl"),
            "copper": ("HG=F", "USD/lb"),
            "wheat": ("ZW=F", "USd/bu"),
            "corn": ("ZC=F", "USd/bu"),
            "maize": ("ZC=F", "USd/bu"),
            "soybean": ("ZS=F", "USd/bu"),
            "sugar": ("SB=F", "USd/lb"),
            "coffee": ("KC=F", "USd/lb"),
            "cotton": ("CT=F", "USd/lb"),
        }
        q_lower = query.lower()
        for key, (sym, unit) in symbol_map.items():
            if key in q_lower:
                try:
                    import httpx
                    with httpx.Client(timeout=4.0, headers={"User-Agent": "AxomAI-AGI/1.0"}) as client:
                        resp = client.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1d")
                        if resp.status_code == 200:
                            meta = resp.json()["chart"]["result"][0]["meta"]
                            price = meta.get("regularMarketPrice")
                            if price is not None:
                                return {
                                    "commodity": f"{key.title()} Futures ({sym})",
                                    "market": "Yahoo Finance Live Global Futures",
                                    "live_price": price,
                                    "unit": unit,
                                    "source": "LIVE_API",
                                }
                except Exception:
                    pass
        return None

    def get_benchmarks(self, query: str = "") -> List[Dict[str, Any]]:
        if not query:
            return self.benchmarks
            
        q_lower = query.lower()
        agmarknet_quotes = self.fetch_agmarknet_mandi_quote(query)
        live_quote = self.fetch_live_commodity_quote(query)

        # Check if query requests an unlisted commodity
        synthesized = self.synthesize_commodity(query)
        if synthesized and not any(b["commodity"].lower() == synthesized["commodity"].lower() for b in self.benchmarks):
            self.benchmarks.insert(0, synthesized)

        scored = []
        for b in self.benchmarks:
            match_score = sum(1 for w in q_lower.split() if w in b["commodity"].lower() or w in b["market"].lower())
            scored.append((match_score, b))
        scored.sort(key=lambda x: x[0], reverse=True)
        results = [b for _, b in scored]
        if live_quote:
            results.insert(0, live_quote)
        if agmarknet_quotes:
            results = agmarknet_quotes + results
        return results

    def sync_regional_telemetry_to_world_model(
        self,
        query: str = "assam tea",
        include_live: bool = True,
        target_world_model: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Pushes live and benchmark Assam tea & regional commodity metrics into world_model.record_metric_sample()."""
        wm = target_world_model
        if wm is None:
            from axomai.cognition.world_model import world_model as default_world_model
            wm = default_world_model

        if include_live:
            records = self.get_benchmarks(query)
        else:
            q_lower = query.lower()
            scored = [
                (
                    sum(1 for w in q_lower.split() if w in b["commodity"].lower() or w in b["market"].lower()),
                    b,
                )
                for b in self.benchmarks
            ]
            scored.sort(key=lambda x: x[0], reverse=True)
            records = [b for _, b in scored]

        recorded: List[Dict[str, Any]] = []
        live_count = 0
        benchmark_count = 0

        for rec in records:
            raw_price = rec.get("wholesale_price_inr")
            if raw_price is None:
                raw_price = rec.get("live_price")
            if raw_price is None:
                continue

            try:
                price_val = float(raw_price)
            except (TypeError, ValueError):
                continue

            commodity_name = str(rec.get("commodity", "commodity"))
            slug = re.sub(r"[^a-z0-9]+", "_", commodity_name.lower()).strip("_") or "commodity"
            source_tag = str(rec.get("source") or "Z13_MANDI_BENCHMARK")
            is_live = source_tag in {"AGMARKNET_LIVE", "LIVE_API"}
            metric_name = f"mandi_{slug}_price"
            uncertainty = 0.02 if is_live else 0.05

            try:
                sample_res = wm.record_metric_sample(
                    metric_name=metric_name,
                    value=price_val,
                    source_ref=source_tag,
                    uncertainty=uncertainty,
                )
                if is_live:
                    live_count += 1
                else:
                    benchmark_count += 1
                recorded.append({
                    "metric": metric_name,
                    "commodity": commodity_name,
                    "value": price_val,
                    "source_ref": source_tag,
                    "persisted": bool(sample_res.get("persisted", False)),
                })
            except Exception as exc:
                logger.warning("Failed to sync mandi metric '%s' to world_model: %s", metric_name, exc)

        return {
            "status": "SYNCED",
            "query": query,
            "samples_recorded": len(recorded),
            "live_samples": live_count,
            "benchmark_samples": benchmark_count,
            "metrics": recorded,
        }

mandi_tracker = MandiTracker()


def sync_regional_telemetry_to_world_model(
    query: str = "assam tea",
    include_live: bool = True,
    target_world_model: Optional[Any] = None,
) -> Dict[str, Any]:
    """Module-level helper delegating regional Assam tea & commodity telemetry sync to mandi_tracker."""
    return mandi_tracker.sync_regional_telemetry_to_world_model(
        query=query,
        include_live=include_live,
        target_world_model=target_world_model,
    )
