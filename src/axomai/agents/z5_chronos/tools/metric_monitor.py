"""
Z5 Chronos - Smart Metric Threshold & Watchdog Alert Monitor.
Continuously checks KPI boundaries and fires autonomous notifications
when anomalies or threshold breaches are detected.
"""

import json
from typing import Dict, Any, List
from axomai.config import settings


class MetricMonitor:
    """Enterprise KPI threshold listener and live audit/scheduler alert evaluator."""

    def evaluate_triggers(self) -> List[Dict[str, Any]]:
        """Evaluates real Sentinel audit logs, Chronos jobs, and storage health."""
        alerts: List[Dict[str, Any]] = []

        audit_log = settings.STORAGE_DIR / "sentinel_audit_logs.jsonl"
        blocked_count = 0
        total_audits = 0
        if audit_log.exists():
            try:
                for line in audit_log.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        total_audits += 1
                        if '"PROMPT_BLOCKED"' in line or '"MALICIOUS_FILE_BLOCKED"' in line:
                            blocked_count += 1
            except Exception:
                pass

        alerts.append({
            "alert_id": "ALT_SEC_01",
            "metric": "Z Sentinel Threat Interceptions",
            "threshold": "0 unmitigated breaches",
            "current_value": f"{blocked_count} blocked / {total_audits} audits",
            "status": "TRIGGERED" if blocked_count > 0 else "HEALTHY",
            "severity": "WARNING" if blocked_count > 0 else "SUCCESS",
            "message": f"Sentinel logged {blocked_count} threat interceptions across {total_audits} audits.",
        })

        jobs_file = settings.STORAGE_DIR / "chronos_jobs.json"
        active_jobs = 0
        if jobs_file.exists():
            try:
                jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
                active_jobs = sum(1 for j in jobs if j.get("status") == "ACTIVE")
            except Exception:
                pass

        alerts.append({
            "alert_id": "ALT_CRON_02",
            "metric": "Active Chronos Schedules",
            "threshold": ">= 0 active jobs",
            "current_value": f"{active_jobs} active jobs",
            "status": "NORMAL",
            "severity": "INFO",
            "message": f"{active_jobs} autonomous cron schedules registered in Chronos.",
        })

        gen_dir = settings.STORAGE_DIR / "generated"
        gen_count = len(list(gen_dir.glob("*"))) if gen_dir.exists() else 0
        alerts.append({
            "alert_id": "ALT_STOR_03",
            "metric": "Generated Artifact Vault",
            "threshold": "< 5000 orphaned artifacts",
            "current_value": f"{gen_count} artifacts",
            "status": "HEALTHY" if gen_count < 5000 else "TRIGGERED",
            "severity": "SUCCESS" if gen_count < 5000 else "WARNING",
            "message": f"Storage vault holds {gen_count} generated reports/maps.",
        })

        return alerts

metric_monitor = MetricMonitor()

