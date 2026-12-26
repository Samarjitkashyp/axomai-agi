"""
Z12 Athena - Chief Human Resources Officer & Workforce Strategy Agent.
Orchestrates talent acquisition, regional compensation benchmarking,
Assam statutory labour compliance, and organizational headcount models.
"""

import re
from typing import Dict, Any, Generator, Optional, List, Tuple

from axomai.core.llm import llm_brain
from axomai.agents.z12_athena.tools.salary_benchmark import salary_benchmark
from axomai.agents.z12_athena.tools.payroll_calculator import payroll_calculator


def _parse_hr_parameters(query: str) -> Tuple[List[int], Optional[int], float]:
    """Extracts store sq.ft sizes, requested headcount, and gross salary from the query."""
    # 1. Extract store areas in sq.ft
    sqft_matches = re.findall(
        r"(\d[\d,]*)\s*(?:sq\.?\s*ft|sqft|square\s*feet|sft)\b",
        query,
        flags=re.IGNORECASE,
    )
    sqfts = [int(m.replace(",", "")) for m in sqft_matches if int(m.replace(",", "")) > 0]

    # 2. Extract explicit headcount
    hc_match = re.search(
        r"(\d[\d,]*)\s*(?:employees?|staff|people|headcount|workers?|hires?|associates?|personnel)\b"
        r"|(?:headcount|staff|team\s*of)\s*(?:of|:)?\s*(\d[\d,]*)\b",
        query,
        flags=re.IGNORECASE,
    )
    headcount: Optional[int] = None
    if hc_match:
        raw_hc = hc_match.group(1) or hc_match.group(2)
        parsed_hc = int(raw_hc.replace(",", ""))
        if parsed_hc > 0:
            headcount = parsed_hc

    # 3. Extract gross salary (defaults to 20000.0 only when omitted)
    salary_patterns = [
        r"(?:salary|ctc|gross|wage|pay)\s*(?:of|is|:|at|=)?\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lakhs|l)?\b",
        r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lakhs|l)?\s*(?:salary|ctc|gross|wage|pay|per\s*month|/month|pm)?",
        r"(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lakhs|l)?\s*(?:per\s*month|/month|pm|monthly\s*salary)\b",
    ]
    salary = 20000.0
    for pattern in salary_patterns:
        sal_match = re.search(pattern, query, flags=re.IGNORECASE)
        if sal_match:
            val = float(sal_match.group(1).replace(",", ""))
            unit = (sal_match.group(2) or "").lower()
            if unit == "k":
                val *= 1000.0
            elif unit in ("lakh", "lakhs", "l"):
                val *= 100000.0
            if val > 0:
                salary = val
                break

    return sqfts, headcount, salary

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

class Z12AthenaAgent:
    """Enterprise Chief Human Resources Officer & Workforce Planning Specialist."""

    def __init__(self):
        self.name = "Z12 Athena"
        self.role = "Talent Acquisition, Workforce Strategy & HR Payroll Agent"

    def hr_stream(
        self,
        query: str,
        session_id: Optional[str] = "athena_session",
        doc_id: Optional[str] = None
    ) -> Generator[Dict[str, Any], None, None]:
        yield {
            "type": "status",
            "stage": "hr_benchmarking",
            "message": "👥 Z12 Athena: Modeling staffing headcounts, regional compensation bands & EPF/ESIC payroll..."
        }

        # Dynamically determine target commercial hubs
        target_market = "Target Commercial Market"
        for kw in ["mumbai", "delhi", "bengaluru", "kolkata", "hyderabad", "chennai", "pune", "guwahati", "jaipur", "ahmedabad"]:
            if kw in query.lower():
                target_market = kw.title()
                break

        sqfts, requested_headcount, parsed_salary = _parse_hr_parameters(query)

        if len(sqfts) == 1:
            districts = [(f"{target_market} (Target Store)", sqfts[0])]
        elif len(sqfts) > 1:
            districts = [(f"{target_market} (Unit {idx + 1})", s) for idx, s in enumerate(sqfts)]
        else:
            districts = [
                (f"{target_market} (Flagship)", 2500),
                (f"{target_market} (Commercial Center)", 1800),
                (f"{target_market} (Growth Hub)", 1500),
            ]

        models = [salary_benchmark.get_district_staffing_model(d, sqft=s) for d, s in districts]
        modeled_hc = sum(m["total_headcount"] for m in models)
        modeled_wage = sum(m["monthly_payroll_inr"] for m in models)

        if requested_headcount is not None:
            total_hc = requested_headcount
            avg_wage_per_head = modeled_wage / max(modeled_hc, 1)
            total_monthly_wage = round(avg_wage_per_head * total_hc, 2)
        else:
            total_hc = modeled_hc
            total_monthly_wage = modeled_wage

        sample_payroll = payroll_calculator.compute_employee_payroll(parsed_salary)

        meta_event = {
            "type": "meta",
            "agent": self.name,
            "task_type": "HUMAN_RESOURCES_WORKFORCE_STRATEGY",
            "total_headcount": total_hc,
            "requested_headcount": requested_headcount,
            "parsed_sqfts": sqfts,
            "parsed_salary_inr": parsed_salary,
            "total_monthly_payroll_inr": total_monthly_wage,
            "districts_modeled": [d[0] for d in districts],
            "staffing_models": models,
            "sample_payroll_breakdown": sample_payroll,
            "tools_used": ["salary_benchmark", "payroll_calculator"]
        }
        yield meta_event

        prompt = (
            f"You are Z12 Athena, Chief Human Resources Officer & Workforce Strategist for Northeast India.\n"
            f"User Goal / Inquiry: '{query}'\n\n"
            f"District Staffing Models:\n{str(models)}\n\n"
            f"Statutory Payroll Structure (EPF/ESIC/PT):\n{str(sample_payroll)}\n\n"
            "Formulate an authoritative, boardroom-grade Workforce Strategy & Staffing Dossier in clean GitHub Markdown.\n\n"
            "CRITICAL FORMATTING INSTRUCTIONS:\n"
            "- Always place a blank line (\\n\\n) before every heading (##, ###).\n"
            "- Present District Staffing Breakdown as a clean GitHub Markdown Table with blank lines before and after:\n"
            "| District | Store Area (sq.ft) | Total Headcount | Monthly Wage Budget (₹) | Key Roles Hired |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n"
            "- Outline statutory compliance (Statutory Minimum Wages, EPF 12%, ESIC 0.75%, Professional Tax) and customer service training protocols.\n"
            "- Ensure every table row ends with a newline."
        )

        full_answer = ""
        if llm_brain.is_available:
            for chunk in llm_brain.stream_generate("You are Z12 Athena, Chief HR Officer.", prompt):
                full_answer += chunk
                yield {"type": "token", "content": chunk}
        else:
            full_answer = (
                f"### 👥 Z12 Athena: Workforce Planning & Regional Payroll Dossier\n\n"
                f"**Total Headcount Across Network:** `{total_hc} Employees` | **Monthly Wage Outlay:** `₹{total_monthly_wage:,.2f}`\n\n"
                f"#### 👔 District Staffing & Compensation Matrix\n\n"
                f"| District | Store Area (sq.ft) | Total Headcount | Monthly Wage Budget (₹) | Key Roles Hired |\n"
                f"| :--- | :--- | :--- | :--- | :--- |\n"
            )
            for m in models:
                full_answer += (
                    f"| **{m['district']}** | {m['sqft']} sq.ft | {m['total_headcount']} Staff | "
                    f"₹{m['monthly_payroll_inr']:,.2f} | Store Manager, Cashiers, Associates |\n"
                )
            employer_contrib = round(sample_payroll["employer_epf"] + sample_payroll["employer_esic"], 2)
            full_answer += (
                f"\n#### 📑 Statutory Deductions & Take-Home (Sample ₹{sample_payroll['gross_salary']:,.2f} Gross Salary):\n\n"
                f"- **Employee EPF (12% of Basic):** ₹{sample_payroll['employee_epf']:,.2f}\n"
                f"- **Employee ESIC (0.75%):** ₹{sample_payroll['employee_esic']:,.2f}\n"
                f"- **Professional Tax (PT):** ₹{sample_payroll['professional_tax']:,.2f}\n"
                f"- **Net Take-Home Salary:** `₹{sample_payroll['net_in_hand_salary']:,.2f} / month`\n"
                f"- **Employer Contribution (EPF 12% + ESIC 3.25%):** ₹{employer_contrib:,.2f} (Total CTC: ₹{sample_payroll['total_monthly_ctc']:,.2f})\n\n"
                f"#### 🎯 Workforce Onboarding Protocol:\n"
                f"1. **Language Fluency Mandate:** 100% customer-facing staff trained in local regional languages and English/Hindi.\n"
                f"2. **POS & DPDP Training:** 3-day intensive workshop on digital billing, inventory barcode scanning, and customer data consent.\n"
            )
            for tok in full_answer.split(" "):
                yield {"type": "token", "content": tok + " "}

        yield {"type": "done", "answer": normalize_markdown(full_answer)}

z12_athena_agent = Z12AthenaAgent()

