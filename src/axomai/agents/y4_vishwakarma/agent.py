"""
Y4 Vishwakarma - Mega Infrastructure, EPC & Civil Digital Twin Agent.
Orchestrates Primavera 4D Earned Value Management (SPI/CPI), contractual Liquidated Damages,
FIDIC Clause 8.4 / 20.1 engineering dispute arbitration, and Zone-V seismic slope stability.
"""

import re
from typing import Dict, Any, Generator, Optional, List

from axomai.core.llm import llm_brain
from axomai.agents.y4_vishwakarma.tools.primavera_delay_engine import primavera_delay_engine
from axomai.agents.y4_vishwakarma.tools.fidic_contract_auditor import fidic_contract_auditor
from axomai.agents.y4_vishwakarma.tools.seismic_embankment_safety import seismic_embankment_engine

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

class Y4VishwakarmaAgent:
    """Enterprise Chief Infrastructure Officer & Sovereign EPC Civil Engineering Specialist."""

    def __init__(self):
        self.name = "Y4 Vishwakarma"
        self.role = "Mega Infrastructure, EPC & Civil Digital Twin Agent"

    def _extract_params(self, query: str) -> Dict[str, Any]:
        """Extracts EPC project, budget, EVM (SPI/CPI/PV/EV/AC), FIDIC claim, and seismic parameters."""
        q_lower = query.lower()

        project_name = "Brahmaputra Multimodal Bridge & Highway Link"
        proj_match = re.search(
            r"(?:project|bridge|highway|tunnel|corridor|dam|plant)\s*(?:name|called|titled|:|=)?\s*[\"']([^\"']{3,70})[\"']"
            r"|(?:project\s*(?:name|called|:|=)\s*)([A-Z][A-Za-z0-9\s\-&]{3,60})(?=[,.;\n]|$)",
            query,
        )
        if proj_match:
            project_name = (proj_match.group(1) or proj_match.group(2)).strip()

        bac = 850.0
        bac_match = re.search(
            r"(?:budget(?:\s*at\s*completion)?|bac|contract\s*value)\s*(?:of|is|=|:)?\s*(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)\s*(?:Cr|Crore)?",
            query,
            flags=re.IGNORECASE,
        )
        if bac_match:
            raw_bac = float(bac_match.group(1).replace(",", ""))
            if raw_bac > 0:
                bac = raw_bac

        dur_match = re.search(
            r"\b(\d+)\s*[- ]?(?:month|months)\s*(?:contract|duration|completion|schedule)?\b"
            r"|(?:duration|completion)\s*(?:of|is|=|:)?\s*(\d+)\s*(?:month|months)?\b",
            q_lower,
        )
        contractual_completion_months = 36
        if dur_match:
            raw_dur = int(dur_match.group(1) or dur_match.group(2))
            if 1 <= raw_dur <= 240:
                contractual_completion_months = raw_dur

        scale = bac / 850.0
        pv = round(480.0 * scale, 2)
        ev = round(408.0 * scale, 2)
        ac = round(445.0 * scale, 2)

        pv_match = re.search(
            r"(?:planned\s*value|\bpv\b)\s*(?:of|is|=|:)?\s*(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)",
            query,
            flags=re.IGNORECASE,
        )
        if pv_match:
            raw_pv = float(pv_match.group(1).replace(",", ""))
            if raw_pv > 0:
                pv = raw_pv

        ev_match = re.search(
            r"(?:earned\s*value|\bev\b)\s*(?:of|is|=|:)?\s*(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)",
            query,
            flags=re.IGNORECASE,
        )
        if ev_match:
            raw_ev = float(ev_match.group(1).replace(",", ""))
            if raw_ev > 0:
                ev = raw_ev
        else:
            spi_match = re.search(r"\bspi\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)\b", q_lower)
            if spi_match:
                spi_val = float(spi_match.group(1))
                if 0.1 <= spi_val <= 3.0:
                    ev = round(pv * spi_val, 2)

        ac_match = re.search(
            r"(?:actual\s*cost|\bac\b)\s*(?:of|is|=|:)?\s*(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)",
            query,
            flags=re.IGNORECASE,
        )
        if ac_match:
            raw_ac = float(ac_match.group(1).replace(",", ""))
            if raw_ac > 0:
                ac = raw_ac
        else:
            cpi_match = re.search(r"\bcpi\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)\b", q_lower)
            if cpi_match:
                cpi_val = float(cpi_match.group(1))
                if 0.1 <= cpi_val <= 3.0:
                    ac = round(ev / cpi_val, 2)

        notice_match = re.search(
            r"notice\s*(?:served|given|filed|submitted)?\s*(?:after|at|in|within)?\s*(\d+)\s*days?"
            r"|(\d+)\s*days?\s*(?:after\s*(?:the\s*)?event|post[- ]?event|notice\s*latency)",
            q_lower,
        )
        notice_days = 18
        if notice_match:
            notice_days = int(notice_match.group(1) or notice_match.group(2))

        eot_match = re.search(
            r"(\d+)\s*[- ]?days?\s*(?:eot|extension\s*of\s*time|claim)\b"
            r"|(?:eot|extension\s*of\s*time)\s*(?:claim|of|is|=|:)?\s*(\d+)\s*days?",
            q_lower,
        )
        eot_days = 75
        if eot_match:
            eot_days = int(eot_match.group(1) or eot_match.group(2))

        cost_match = re.search(
            r"(?:prolongation\s*(?:cost|claim)|claimed\s*cost)\s*(?:of|is|=|:)?\s*(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)\s*(?:Cr|Crore)?",
            query,
            flags=re.IGNORECASE,
        )
        prolongation_cost = 14.50
        if cost_match:
            prolongation_cost = float(cost_match.group(1).replace(",", ""))

        claim_type = "variation_claim" if ("variation" in q_lower or "clause 13" in q_lower) else "extension_of_time_eot"

        delay_event = "Brahmaputra high-flood water levels exceeding 100-year return period"
        delay_match = re.search(
            r"(?:delay\s*(?:event|due\s*to|caused\s*by))\s*[:\-]?\s*([^.;\n]{5,90})",
            query,
            flags=re.IGNORECASE,
        )
        if delay_match:
            delay_event = delay_match.group(1).strip()

        seismic_zone = "Zone V"
        zone_match = re.search(r"\bzone\s*[- ]?(ii|iii|iv|v|2|3|4|5)\b", q_lower)
        if zone_match:
            z_map = {"2": "Zone II", "ii": "Zone II", "3": "Zone III", "iii": "Zone III", "4": "Zone IV", "iv": "Zone IV", "5": "Zone V", "v": "Zone V"}
            seismic_zone = z_map.get(zone_match.group(1), "Zone V")

        height_match = re.search(
            r"(\d+(?:\.\d+)?)\s*m(?:eters?)?\s*(?:high|tall|embankment|height)\b"
            r"|embankment\s*height\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)",
            q_lower,
        )
        embankment_height = 8.5
        if height_match:
            embankment_height = float(height_match.group(1) or height_match.group(2))

        return {
            "project_name": project_name,
            "bac": bac,
            "pv": pv,
            "ev": ev,
            "ac": ac,
            "contractual_completion_months": contractual_completion_months,
            "claim_type": claim_type,
            "delay_event": delay_event,
            "notice_days": notice_days,
            "eot_days": eot_days,
            "prolongation_cost": prolongation_cost,
            "seismic_zone": seismic_zone,
            "embankment_height": embankment_height,
        }

    def infra_stream(
        self,
        query: str,
        session_id: Optional[str] = "vishwakarma_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "civil_infra_modeling",
            "message": "🏗️ Y4 Vishwakarma: Analyzing Primavera 4D EVM delay, FIDIC Clause 8.4 EoT & Zone-V seismic slope..."
        }

        params = self._extract_params(query)

        # 1. Primavera 4D EVM Schedule Delay
        evm_data = primavera_delay_engine.evaluate_epc_schedule_evm(
            project_name=params["project_name"],
            budget_at_completion_cr_inr=params["bac"],
            planned_value_pv_cr_inr=params["pv"],
            earned_value_ev_cr_inr=params["ev"],
            actual_cost_ac_cr_inr=params["ac"],
            contractual_completion_months=params["contractual_completion_months"],
        )

        # 2. FIDIC Engineering Dispute Claim Audit
        fidic_data = fidic_contract_auditor.audit_contractor_claim(
            claim_type=params["claim_type"],
            delay_event=params["delay_event"],
            notice_served_days_after_event=params["notice_days"],
            quantified_eot_claim_days=params["eot_days"],
            claimed_prolongation_cost_cr_inr=params["prolongation_cost"],
        )

        # 3. Seismic Zone-V Slope Stability
        seismic_data = seismic_embankment_engine.evaluate_embankment_stability(
            embankment_height_meters=params["embankment_height"],
            seismic_zone=params["seismic_zone"],
        )

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "MEGA_INFRASTRUCTURE_AND_EPC_CIVIL",
            "evm_schedule_delay": evm_data,
            "fidic_contract_audit": fidic_data,
            "seismic_slope_safety": seismic_data,
            "tools_used": ["primavera_delay_engine", "fidic_contract_auditor", "seismic_embankment_engine"]
        }
        yield meta_event

        prompt = (
            f"You are Y4 Vishwakarma, Chief Infrastructure Officer & Sovereign Civil Engineering Strategist.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"Primavera 4D EVM Schedule Performance: {evm_data}\n"
            f"FIDIC Contract Claim Admissibility: {fidic_data}\n"
            f"IS 1893:2016 Zone-V Seismic Stability: {seismic_data}\n\n"
            "Formulate an authoritative Mega Infrastructure & EPC Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present Engineering & Contractual Metrics in a clean Markdown Table:\n"
            "| Project Engineering Parameter | Monitored Metric | Target Milestone | Legal / Structural Consequence |\n"
            "| :--- | :--- | :--- | :--- |\n"
            "- Outline critical path schedule recovery and seismic slope reinforcement.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Y4 Vishwakarma, Sovereign EPC Civil Engineer.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            p = evm_data
            f = fidic_data
            s = seismic_data
            full_answer = (
                f"### 🏗️ Y4 Vishwakarma: Mega Infrastructure, EPC & Civil Digital Twin\n\n"
                f"**Project Target:** `{p['project_name']}` | **Budget at Completion:** `{p['budget_at_completion_bac_cr']}`\n\n"
                f"#### 📊 Earned Value Schedule, FIDIC Claims & Seismic Safety Matrix\n\n"
                f"| Project Engineering Parameter | Monitored Metric | Target Milestone | Legal / Structural Consequence |\n"
                f"| :--- | :--- | :--- | :--- |\n"
                f"| **Schedule Performance (SPI)** | {p['schedule_performance_index_spi']} ({p['schedule_variance_sv_cr']}) | SPI $\\ge 1.00$ | Delayed +{p['projected_completion_duration_months']} |\n"
                f"| **Cost Performance (CPI)** | {p['cost_performance_index_cpi']} ({p['cost_variance_cv_cr']}) | CPI $\\ge 1.00$ | Estimate at Completion: {p['estimate_at_completion_eac_cr']} |\n"
                f"| **Contractual Delay Penalties** | {p['liquidated_damages_exposure_cr']} | Enforceable under Clause 8.7 | Liquidated damages exposure capped at 10% |\n"
                f"| **FIDIC Claim Admissibility** | {f['statutory_time_bar_status']} | 28-Day Bar Rule (Clause 20.1) | {int(f['dab_adjudication_success_probability']*100)}% DAB Settlement Probability; Rec: {f['recommended_settlement_eot_days']} Days EoT |\n"
                f"| **Zone-V Seismic Factor of Safety** | FoS: {s['seismic_zone_v_factor_of_safety']} (Seismic) | Threshold: {s['statutory_safety_threshold']} | {s['structural_integrity_verdict']} |\n\n"
                f"#### 🌉 Civil Engineering Remediation & Risk Mitigation\n\n"
                f"- **EoT Claim Protocol:** `{p['critical_path_action']}`.\n"
                f"- **Commercial Dispute Strategy:** `{f['legal_engineering_verdict']}`.\n"
                f"- **Seismic Slope Armor:** `{s['engineering_recommendation']}`.\n"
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

y4_vishwakarma_agent = Y4VishwakarmaAgent()

