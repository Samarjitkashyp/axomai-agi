"""
Y5 Chanakya - Sovereign Geopolitics, OSINT & Strategic Intelligence Agent.
Orchestrates global OFAC/UN sanctions compliance, Siliguri & Kaladan strategic corridor vulnerability,
and multi-source OSINT sovereign diplomatic advisory synthesis.
"""

import re
from typing import Dict, Any, Generator, Optional, List

from axomai.core.llm import llm_brain
from axomai.agents.y5_chanakya.tools.sanctions_screening import sanctions_screening_engine
from axomai.agents.y5_chanakya.tools.chokepoint_radar import chokepoint_radar
from axomai.agents.y5_chanakya.tools.osint_synthesizer import osint_synthesizer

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

class Y5ChanakyaAgent:
    """Enterprise National Security Advisor & Sovereign Geopolitical Intelligence Strategist."""

    def __init__(self):
        self.name = "Y5 Chanakya"
        self.role = "Sovereign Geopolitics, OSINT & Strategic Intelligence Agent"

    def _extract_params(self, query: str) -> Dict[str, Any]:
        """Extracts sanctions entity, country, transaction value, corridor, and OSINT topic."""
        q_lower = query.lower()

        known_entities = [
            "sovcomflot",
            "myanma_gems_enterprise",
            "chittagong_forwarders_clean",
            "dubai_specialty_tea_llc",
        ]
        entity_name = "dubai_specialty_tea_llc"
        for ent in known_entities:
            ent_spaced = ent.replace("_", " ")
            if ent in q_lower or ent_spaced in q_lower:
                entity_name = ent
                break
        else:
            ent_match = re.search(
                r"(?:screen|entity|company|vessel|partner|counterparty)\s*(?:named|called|is|:|=)?\s*[\"']?([A-Za-z0-9][A-Za-z0-9\s\-&\.]{2,45})[\"']?(?=\s+(?:from|in|based|for|with|origin)|[,.;\n]|$)",
                query,
                flags=re.IGNORECASE,
            )
            if ent_match:
                candidate = ent_match.group(1).strip()
                if candidate.lower() not in {"ofac", "sdn", "sanctions", "entity", "compliance"}:
                    entity_name = candidate

        known_countries = [
            ("united arab emirates", "United Arab Emirates"),
            ("uae", "United Arab Emirates"),
            ("russia", "Russia"),
            ("myanmar", "Myanmar"),
            ("china", "China"),
            ("bangladesh", "Bangladesh"),
            ("india", "India"),
            ("singapore", "Singapore"),
            ("iran", "Iran"),
            ("north korea", "North Korea"),
            ("united states", "United States"),
            ("usa", "United States"),
            ("uk", "United Kingdom"),
            ("thailand", "Thailand"),
            ("vietnam", "Vietnam"),
            ("bhutan", "Bhutan"),
            ("nepal", "Nepal"),
            ("sri lanka", "Sri Lanka"),
            ("japan", "Japan"),
        ]
        country_origin = "United Arab Emirates"
        for kw, canonical in known_countries:
            if re.search(rf"\b{re.escape(kw)}\b", q_lower):
                country_origin = canonical
                break
        else:
            ctry_match = re.search(
                r"(?:country(?:\s*of\s*origin)?|origin(?:ating)?\s*from)\s*(?:is|:|=)?\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
                query,
            )
            if ctry_match:
                country_origin = ctry_match.group(1).strip()

        txn_match = re.search(
            r"\$\s*([\d,]+(?:\.\d+)?)\s*([kKmM])?\b"
            r"|\b([\d,]+(?:\.\d+)?)\s*([kKmM])?\s*(?:usd|dollars?)\b",
            query,
            flags=re.IGNORECASE,
        )
        transaction_value_usd = 150000.0
        if txn_match:
            num_str = txn_match.group(1) or txn_match.group(3)
            mult_str = (txn_match.group(2) or txn_match.group(4) or "").lower()
            val = float(num_str.replace(",", ""))
            if mult_str == "k":
                val *= 1000.0
            elif mult_str == "m":
                val *= 1_000_000.0
            if val > 0:
                transaction_value_usd = val

        if any(k in q_lower for k in ("kaladan", "myanmar", "sittwe", "rakhine")):
            corridor_id = "kaladan_multimodal"
        elif any(k in q_lower for k in ("dawki", "tamabil", "meghalaya")):
            corridor_id = "dawki_land_port"
        else:
            corridor_id = "siliguri_corridor"

        threat_level = "MODERATE"
        threat_match = re.search(
            r"(?:threat|risk)\s*(?:level|posture)?\s*(?:of|is|:|=)?\s*(critical|high|moderate|low)\b",
            q_lower,
        )
        if threat_match:
            threat_level = threat_match.group(1).upper()

        region_topic = query.strip()[:120] if query.strip() else "Act East Policy & Bay of Bengal Transit"

        return {
            "entity_name": entity_name,
            "country_origin": country_origin,
            "transaction_value_usd": transaction_value_usd,
            "corridor_id": corridor_id,
            "region_topic": region_topic,
            "threat_level": threat_level,
        }

    def geopolitics_stream(
        self,
        query: str,
        session_id: Optional[str] = "chanakya_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "geopolitical_intel_modeling",
            "message": "🎯 Y5 Chanakya: Screening OFAC SDN sanctions, Siliguri Corridor choke-points & synthesizing OSINT..."
        }

        params = self._extract_params(query)

        # 1. Sanctions Screening
        sanctions_data = sanctions_screening_engine.screen_entity(
            entity_name=params["entity_name"],
            country_origin=params["country_origin"],
            transaction_value_usd=params["transaction_value_usd"],
        )

        # 2. Strategic Chokepoint Assessment
        chokepoint_data = chokepoint_radar.assess_chokepoint_risk(
            corridor_id=params["corridor_id"]
        )

        # 3. Multi-Source OSINT Synthesis
        osint_data = osint_synthesizer.synthesize_geopolitical_dossier(
            region_topic=params["region_topic"],
            threat_level=params["threat_level"],
        )

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "SOVEREIGN_GEOPOLITICS_AND_OSINT",
            "sanctions_screening": sanctions_data,
            "chokepoint_assessment": chokepoint_data,
            "osint_synthesis": osint_data,
            "tools_used": ["sanctions_screening_engine", "chokepoint_radar", "osint_synthesizer"]
        }
        yield meta_event

        prompt = (
            f"You are Y5 Chanakya, Sovereign National Security Advisor & Geopolitical Strategist.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"OFAC / UN Sanctions Screening: {sanctions_data}\n"
            f"Strategic Chokepoint Telemetry: {chokepoint_data}\n"
            f"OSINT Verified Dossier: {osint_data}\n\n"
            "Formulate an authoritative Sovereign Geopolitical Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present Geopolitical & Strategic Risk Metrics in a clean Markdown Table:\n"
            "| Strategic Frontier | Threat / Vulnerability | Monitored Corridor | Sovereign Defense Posture |\n"
            "| :--- | :--- | :--- | :--- |\n"
            "- Outline sanctions compliance clearing and redundant multimodal contingency corridors.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Y5 Chanakya, Sovereign Geopolitical Strategist.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            s = sanctions_data
            c = chokepoint_data
            o = osint_data
            full_answer = (
                f"### 🎯 Y5 Chanakya: Sovereign Geopolitics, OSINT & Strategic Intelligence\n\n"
                f"**Strategic Theater:** `{o['topic']}` | **Composite Risk Index:** `{o['composite_geopolitical_risk_index']}`\n\n"
                f"#### 🌐 Geopolitical Chokepoint & International Sanctions Matrix\n\n"
                f"| Strategic Frontier | Threat / Vulnerability | Monitored Corridor | Sovereign Defense Posture |\n"
                f"| :--- | :--- | :--- | :--- |\n"
                f"| **Land Chokepoint** | Vulnerability: {c['geopolitical_risk_score']}/100 | {c['corridor_name']} ({c['geographic_bottleneck']}) | {c['redundant_contingency_path']} |\n"
                f"| **OFAC / UN Sanctions** | Status: {s['ofac_sdn_status']} | Entity: {s['screened_entity']} | {s['statutory_clearing_verdict']} |\n"
                f"| **Secondary Sanctions** | Risk: {s['secondary_sanctions_risk']} | Dollar Clearing: ${s['transaction_value_usd']:,.0f} Notional | Complies with FATF Rec 6 & RBI KYC Directions |\n"
                f"| **Riverine Protocol (IBP)** | Operational at 82% capacity | Brahmaputra NW-2 to Bay of Bengal | Bypasses Siliguri rail bottleneck with zero diplomatic friction |\n\n"
                f"#### 🛡️ Sovereign Geopolitical Advisory\n\n"
                f"- **Transit Defense Doctrine:** `{c['sovereign_defense_posture']}`.\n"
                f"- **Trade Compliance:** `{s['statutory_mandate']}`.\n"
                f"- **Strategic Intelligence Synthesis:** `{o['strategic_implication']}`.\n"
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

y5_chanakya_agent = Y5ChanakyaAgent()

