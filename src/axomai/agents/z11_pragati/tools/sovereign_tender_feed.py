"""
Z11 Pragati - Live Assam, CPPP & GeM Sovereign Tender and Scheme Feed Hooks.
Fetches live procurement tenders and state/central industrial scheme updates from
Assam e-Procurement (assamtenders.gov.in), CPPP (eprocure.gov.in), GeM (gem.gov.in),
and Invest Assam (invest.assam.gov.in), with deterministic baseline fallback and
explicit provenance ('source': 'live_portal' vs 'baseline_fallback') and 'fetched_at'.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional

import requests


PORTAL_ENDPOINTS: Dict[str, Dict[str, str]] = {
    "assam_tenders": {
        "portal_name": "Assam e-Procurement Portal",
        "url": "https://assamtenders.gov.in/nicgep/app",
        "jurisdiction": "Assam State",
    },
    "cppp": {
        "portal_name": "Central Public Procurement Portal (CPPP)",
        "url": "https://eprocure.gov.in/cppp/latestactivetendersnew/cpppdata",
        "jurisdiction": "National / Federal (India)",
    },
    "gem": {
        "portal_name": "Government e-Marketplace (GeM)",
        "url": "https://bidplus.gem.gov.in/all-bids",
        "jurisdiction": "National / GeM",
    },
    "assam_schemes": {
        "portal_name": "Invest Assam & Industrial Policy Portal",
        "url": "https://invest.assam.gov.in/",
        "jurisdiction": "Assam State",
    },
}

BASELINE_RECORDS: Dict[str, List[Dict[str, Any]]] = {
    "assam_tenders": [
        {
            "tender_id": "AS/PWD/NH/2026/0412",
            "title": "Widening & Strengthening of Brahmaputra Flood-Resilient Arterial Corridor (Assam PWD)",
            "department": "Public Works Department (Roads), Govt. of Assam",
            "portal_url": "https://assamtenders.gov.in/nicgep/app",
            "estimated_value_inr_cr": 142.5,
            "category": "Infrastructure & Civil EPC",
            "keywords": ["assam", "road", "bridge", "brahmaputra", "pwd", "infrastructure", "epc", "tender"],
        },
        {
            "tender_id": "AS/AIDC/MSME/2026/0189",
            "title": "Establishment of Agro-Processing & Cold-Chain Logistics Park at Chaygaon, Kamrup",
            "department": "Assam Industrial Development Corporation (AIDC)",
            "portal_url": "https://assamtenders.gov.in/nicgep/app",
            "estimated_value_inr_cr": 48.0,
            "category": "Industrial Park & Cold Chain",
            "keywords": ["assam", "aidc", "agro", "food processing", "cold chain", "industrial", "msme", "tender"],
        },
    ],
    "cppp": [
        {
            "tender_id": "CPPP/MORTH/NE/2026/8831",
            "title": "EPC Turnkey Construction of Multimodal Logistics & Riverine Terminal (NE Corridor)",
            "department": "Ministry of Road Transport & Highways / NHIDCL",
            "portal_url": "https://eprocure.gov.in/cppp/latestactivetendersnew/cpppdata",
            "estimated_value_inr_cr": 310.0,
            "category": "Central Infrastructure & Logistics",
            "keywords": ["cppp", "nhidcl", "logistics", "highway", "bridge", "infrastructure", "central", "tender"],
        },
        {
            "tender_id": "CPPP/MNRE/SOLAR/2026/3319",
            "title": "Grid-Connected Solar Microgrid & Battery Storage Deployment for North-East Clusters",
            "department": "Ministry of New and Renewable Energy (MNRE)",
            "portal_url": "https://eprocure.gov.in/cppp/latestactivetendersnew/cpppdata",
            "estimated_value_inr_cr": 64.0,
            "category": "Clean Energy & Solar",
            "keywords": ["cppp", "solar", "renewable", "green", "energy", "battery", "tender"],
        },
    ],
    "gem": [
        {
            "tender_id": "GEM/2026/B/5109421",
            "title": "Supply & Commissioning of Sovereign AI Compute & Edge Telemetry Servers",
            "department": "MeitY / NICSI Procurement Cell",
            "portal_url": "https://bidplus.gem.gov.in/all-bids",
            "estimated_value_inr_cr": 18.75,
            "category": "IT Hardware & Sovereign AI Compute",
            "keywords": ["gem", "ai", "compute", "server", "gpu", "it", "hardware", "procurement"],
        },
        {
            "tender_id": "GEM/2026/B/5112084",
            "title": "Procurement of Automated Hydrological Telemetry & Flood Early Warning Sensors",
            "department": "ASDMA / Central Water Commission Field Division",
            "portal_url": "https://bidplus.gem.gov.in/all-bids",
            "estimated_value_inr_cr": 9.4,
            "category": "Disaster Telemetry & IoT",
            "keywords": ["gem", "flood", "telemetry", "sensor", "brahmaputra", "asdma", "cwc", "procurement"],
        },
    ],
    "assam_schemes": [
        {
            "tender_id": "AS/IIPA/2023-2028",
            "title": "Industrial and Investment Policy of Assam (IIPA) — Capital Subsidy & SGST Reimbursement",
            "department": "Industries, Commerce & Public Enterprise Dept., Govt. of Assam",
            "portal_url": "https://invest.assam.gov.in/",
            "estimated_value_inr_cr": 25.0,
            "category": "State Industrial Incentive Scheme",
            "keywords": ["assam", "scheme", "subsidy", "iipa", "sgst", "industrial", "manufacturing", "msme"],
        },
        {
            "tender_id": "AS/UNNATI/2024-2034",
            "title": "UNNATI (Uttar Poorva Transformative Industrialization Scheme) — NE Capital & Interest Subvention",
            "department": "DPIIT & Govt. of Assam Single Window (Ease of Doing Business)",
            "portal_url": "https://invest.assam.gov.in/",
            "estimated_value_inr_cr": 250.0,
            "category": "North-East Transformative Industrial Scheme",
            "keywords": ["unnati", "assam", "north east", "scheme", "subsidy", "capital", "manufacturing", "incentive"],
        },
    ],
}


class SovereignTenderFeed:
    """Live portal hook for Assam Tenders, CPPP, GeM, and Assam Industrial Schemes."""

    def __init__(self, timeout_seconds: float = 4.0) -> None:
        self.timeout_seconds: float = timeout_seconds

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _extract_titles_from_html(html_text: str, limit: int = 3) -> List[str]:
        """Extracts clean headline/tender titles from portal HTML without external parsers."""
        candidates = re.findall(r"<(?:a|td|h2|h3|title)[^>]*>([^<]{15,160})</(?:a|td|h2|h3|title)>", html_text, re.IGNORECASE)
        cleaned: List[str] = []
        for raw in candidates:
            text = re.sub(r"\s+", " ", raw).strip()
            if text and not any(skip in text.lower() for skip in ["javascript", "cookie", "login", "skip to main"]):
                if text not in cleaned:
                    cleaned.append(text)
            if len(cleaned) >= limit:
                break
        return cleaned

    def fetch_portal_feed(self, portal_key: str, query: str = "") -> Dict[str, Any]:
        """Fetches a single portal feed with live HTTP attempt and deterministic baseline fallback."""
        meta = PORTAL_ENDPOINTS[portal_key]
        fetched_at = self._utc_now_iso()
        headers = {"User-Agent": "AxomAI-SovereignFeed/1.0 (+https://axomai.in)"}

        try:
            resp = requests.get(meta["url"], headers=headers, timeout=self.timeout_seconds)
            if resp.status_code == 200 and resp.text and len(resp.text.strip()) > 15:
                live_items: List[Dict[str, Any]] = []
                content_type = (resp.headers.get("Content-Type") or "").lower()
                if "json" in content_type:
                    payload = resp.json()
                    raw_list = payload if isinstance(payload, list) else payload.get("data", payload.get("tenders", []))
                    for idx, item in enumerate(raw_list[:3]):
                        if isinstance(item, dict):
                            live_items.append({
                                "tender_id": str(item.get("tender_id") or item.get("bid_number") or f"{portal_key.upper()}-LIVE-{idx + 1}"),
                                "title": str(item.get("title") or item.get("name") or meta["portal_name"]),
                                "department": str(item.get("department") or meta["portal_name"]),
                                "portal_url": str(item.get("url") or meta["url"]),
                                "category": str(item.get("category") or "Live Portal Tender/Scheme"),
                                "source": "live_portal",
                                "fetched_at": fetched_at,
                            })
                if not live_items:
                    titles = self._extract_titles_from_html(resp.text, limit=3)
                    for idx, title in enumerate(titles):
                        live_items.append({
                            "tender_id": f"{portal_key.upper()}-LIVE-{idx + 1}",
                            "title": title,
                            "department": meta["portal_name"],
                            "portal_url": meta["url"],
                            "category": "Live Portal Notice",
                            "source": "live_portal",
                            "fetched_at": fetched_at,
                        })

                if live_items:
                    return {
                        "portal_key": portal_key,
                        "portal_name": meta["portal_name"],
                        "portal_url": meta["url"],
                        "jurisdiction": meta["jurisdiction"],
                        "source": "live_portal",
                        "fetched_at": fetched_at,
                        "http_status": resp.status_code,
                        "items": live_items,
                    }
        except Exception as exc:
            error_detail = str(exc)
        else:
            error_detail = "Empty or unparseable live portal response"

        baseline = self._filter_baseline(portal_key, query, fetched_at)
        return {
            "portal_key": portal_key,
            "portal_name": meta["portal_name"],
            "portal_url": meta["url"],
            "jurisdiction": meta["jurisdiction"],
            "source": "baseline_fallback",
            "fetched_at": fetched_at,
            "fallback_reason": error_detail,
            "items": baseline,
        }

    def _filter_baseline(self, portal_key: str, query: str, fetched_at: str) -> List[Dict[str, Any]]:
        q_lower = (query or "").lower()
        records = BASELINE_RECORDS.get(portal_key, [])
        scored: List[tuple[int, Dict[str, Any]]] = []
        for rec in records:
            hits = sum(1 for kw in rec.get("keywords", []) if kw in q_lower)
            enriched = {
                **rec,
                "source": "baseline_fallback",
                "fetched_at": fetched_at,
            }
            scored.append((hits, enriched))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored]

    def fetch_feeds(self, query: str = "", portals: Optional[List[str]] = None) -> Dict[str, Any]:
        """Fetches Assam, CPPP, GeM, and Assam Scheme feeds with unified provenance."""
        selected = portals or ["assam_tenders", "cppp", "gem", "assam_schemes"]
        fetched_at = self._utc_now_iso()
        portal_results: Dict[str, Dict[str, Any]] = {}
        all_items: List[Dict[str, Any]] = []

        for key in selected:
            if key not in PORTAL_ENDPOINTS:
                continue
            res = self.fetch_portal_feed(key, query=query)
            portal_results[key] = res
            all_items.extend(res.get("items", []))

        any_live = any(r.get("source") == "live_portal" for r in portal_results.values())
        overall_source = "live_portal" if any_live else "baseline_fallback"

        return {
            "source": overall_source,
            "fetched_at": fetched_at,
            "portals_queried": list(portal_results.keys()),
            "portals": portal_results,
            "items": all_items,
            "citation_urls": [portal_results[k]["portal_url"] for k in portal_results],
        }


sovereign_tender_feed = SovereignTenderFeed()
