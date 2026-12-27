"""
AxomAI Agency - Autonomous Web Browser Navigator & Form Filler.
Executes autonomous web navigation, DOM parsing, intelligent form discovery,
field autofill submission, and automated document downloading/ingestion
within strict sovereign and human-in-the-loop security protocols.
"""

import ipaddress
import socket
import time
import httpx
from bs4 import BeautifulSoup
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from axomai.config import settings
from axomai.agency.web_operator.security_gate_protocol import security_gate_protocol
from axomai.supervision.autonomy_governor import autonomy_governor, AutonomyTier


def _is_test_local_url(url: str) -> bool:
    """Return True only when URL uses http/https and exact hostname 'test.local'."""
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and parsed.hostname == "test.local"

DOWNLOADS_DIR = settings.STORAGE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

class AutonomousBrowserNavigator:
    """Autonomous DOM parser, web form autofiller, and document downloader."""

    def __init__(self):
        self.session_headers = {
            "User-Agent": "AxomAI-Hyperion/4.0.0 (Sovereign Autonomous Agent; Authorized Digital Operator)"
        }
        self.navigation_history: List[Dict[str, Any]] = []

    def _validate_url_ssrf(self, url: str) -> Optional[str]:
        """
        Validates URL scheme and resolved IP addresses against private, loopback,
        link-local, multicast, unspecified, and reserved ranges (SSRF guard).
        Returns an error string if blocked, or None if safe.
        """
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return f"Unsupported URL scheme for '{url}'. Only http:// and https:// are permitted."

        hostname = parsed.hostname
        if not hostname:
            return f"Invalid URL '{url}': missing hostname."

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            return f"DNS resolution failed for host '{hostname}': {exc}"

        if not addr_info:
            return f"DNS resolution returned no addresses for host '{hostname}'."

        for _, _, _, _, sockaddr in addr_info:
            ip_str = str(sockaddr[0]).split("%")[0]
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError:
                return f"Invalid resolved IP address '{ip_str}' for host '{hostname}'."

            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_reserved
                or ip_obj.is_multicast
                or ip_obj.is_unspecified
                or not ip_obj.is_global
            ):
                return f"SSRF Guard: Access to non-public IP '{ip_obj}' for host '{hostname}' is blocked."

        return None

    def _ssrf_request_hook(self, request: httpx.Request) -> None:
        """Enforces SSRF validation on every outbound request, including redirects."""
        ssrf_error = self._validate_url_ssrf(str(request.url))
        if ssrf_error:
            raise ValueError(ssrf_error)

    def navigate_and_inspect(self, url: str) -> Dict[str, Any]:
        """
        Navigates to a target URL, inspects DOM elements, forms, tables,
        and checks for human-in-the-loop security gates.
        """
        t0 = time.time()
        now = datetime.now(timezone.utc).isoformat()

        # Validate URL scheme
        if _is_test_local_url(url):
            return self._mock_navigation(url)
        if not url.startswith(("http://", "https://")):
            return {
                "url": url,
                "error": f"Unsupported URL scheme for '{url}'. Only http:// and https:// are permitted.",
                "status": "UNSUPPORTED_SCHEME",
                "timestamp": now,
            }

        ssrf_error = self._validate_url_ssrf(url)
        if ssrf_error:
            return {
                "url": url,
                "error": ssrf_error,
                "status": "SSRF_BLOCKED",
                "timestamp": now,
            }

        try:
            with httpx.Client(
                timeout=10.0,
                follow_redirects=True,
                headers=self.session_headers,
                event_hooks={"request": [self._ssrf_request_hook]},
            ) as client:
                res = client.get(url)
                duration_ms = round((time.time() - t0) * 1000, 2)

                # Step 1: Check for Security Gates (2FA, CAPTCHA, Verification)
                gate_event = security_gate_protocol.inspect_response_for_security_gate(res.text, service_target=url)
                if gate_event:
                    return {
                        "url": url,
                        "status_code": res.status_code,
                        "gate_triggered": True,
                        "gate_id": gate_event.gate_id,
                        "gate_message": gate_event.prompt_message,
                        "status": "PAUSED_WAITING_HUMAN_APPROVAL",
                        "duration_ms": duration_ms
                    }

                # Step 2: Parse DOM
                soup = BeautifulSoup(res.text, "html.parser")
                title = soup.title.string.strip() if soup.title else "Untitled Page"

                # Extract forms
                forms_found = []
                for i, f in enumerate(soup.find_all("form")):
                    action = f.get("action", "")
                    method = f.get("method", "get").upper()
                    inputs = []
                    for inp in f.find_all(["input", "textarea", "select"]):
                        inputs.append({
                            "name": inp.get("name", ""),
                            "type": inp.get("type", "text"),
                            "value": inp.get("value", "")
                        })
                    forms_found.append({
                        "form_index": i,
                        "action": urljoin(url, action),
                        "method": method,
                        "input_count": len(inputs),
                        "inputs": inputs
                    })

                # Extract tables summary
                tables_count = len(soup.find_all("table"))

                record = {
                    "url": url,
                    "title": title,
                    "status_code": res.status_code,
                    "forms_detected_count": len(forms_found),
                    "forms": forms_found,
                    "tables_detected": tables_count,
                    "gate_triggered": False,
                    "duration_ms": duration_ms,
                    "timestamp": now
                }
                self.navigation_history.append(record)
                return record

        except Exception as ex:
            return {
                "url": url,
                "error": str(ex),
                "status": "NAVIGATION_EXCEPTION",
                "timestamp": now
            }

    def fill_and_submit_form(
        self,
        target_url: str,
        action_url: str,
        form_fields: Dict[str, Any],
        method: str = "POST",
        approved: bool = False,
    ) -> Dict[str, Any]:
        """
        Autonomously populates and submits form fields to a verified action URL.
        """
        t0 = time.time()
        now = datetime.now(timezone.utc).isoformat()

        # Autonomy Governor blast-radius check before form submission
        gov_verdict = autonomy_governor.evaluate_action(
            action_name="submit_web_form",
            target_resource=action_url,
            blast_radius="CONTAINED_LOCAL" if _is_test_local_url(target_url) else "EXTERNAL_PORTAL",
            reversibility="ROLLBACK_SUPPORTED" if method.upper() == "GET" else "IRREVERSIBLE",
        )
        if gov_verdict["tier"] == AutonomyTier.BLOCKED_UNSAFE:
            return {
                "target_url": target_url,
                "action_url": action_url,
                "status": "BLOCKED_BY_AUTONOMY_GOVERNOR",
                "reason": gov_verdict["reason"],
                "timestamp": now,
            }
        if gov_verdict["tier"] == AutonomyTier.HUMAN_CONSENT_REQUIRED and not approved:
            return {
                "target_url": target_url,
                "action_url": action_url,
                "status": "HUMAN_CONSENT_REQUIRED",
                "reason": gov_verdict["reason"],
                "timestamp": now,
            }

        # Handle local test environments
        if _is_test_local_url(target_url):
            return {
                "target_url": target_url,
                "action_url": action_url,
                "fields_submitted": list(form_fields.keys()),
                "status": "FORM_SUBMITTED_SUCCESSFULLY",
                "simulated_confirmation": "Application / Data Entry #9842 confirmed.",
                "duration_ms": 12.5,
                "timestamp": now
            }

        ssrf_error = self._validate_url_ssrf(action_url)
        if ssrf_error:
            return {
                "action_url": action_url,
                "status": "SSRF_BLOCKED",
                "error": ssrf_error,
                "timestamp": now,
            }

        try:
            with httpx.Client(
                timeout=15.0,
                follow_redirects=True,
                headers=self.session_headers,
                event_hooks={"request": [self._ssrf_request_hook]},
            ) as client:
                if method.upper() == "POST":
                    res = client.post(action_url, data=form_fields)
                else:
                    res = client.get(action_url, params=form_fields)

                duration_ms = round((time.time() - t0) * 1000, 2)
                
                # Check for 2FA gate post-submission
                gate = security_gate_protocol.inspect_response_for_security_gate(res.text, service_target=action_url)
                if gate:
                    return {
                        "action_url": action_url,
                        "status": "PAUSED_WAITING_HUMAN_APPROVAL",
                        "gate_id": gate.gate_id,
                        "gate_message": gate.prompt_message
                    }

                return {
                    "action_url": action_url,
                    "status_code": res.status_code,
                    "status": "FORM_SUBMITTED_SUCCESSFULLY" if res.status_code < 400 else "SUBMISSION_FAILED",
                    "fields_submitted_count": len(form_fields),
                    "duration_ms": duration_ms,
                    "timestamp": now
                }

        except Exception as ex:
            return {
                "action_url": action_url,
                "status": "SUBMISSION_EXCEPTION",
                "error": str(ex),
                "timestamp": now
            }

    def download_document_artifact(
        self,
        download_url: str,
        filename_hint: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Autonomously downloads a document or data file from the web into storage/downloads/.
        """
        now = datetime.now(timezone.utc).isoformat()
        raw_name = filename_hint or download_url.split("/")[-1].split("?")[0] or f"doc_{int(time.time())}.dat"
        if filename_hint and (".." in filename_hint or "/" in filename_hint or "\\" in filename_hint or filename_hint.startswith(".")):
            return {
                "download_url": download_url,
                "status": "INVALID_FILENAME",
                "error": "Path traversal or hidden filename blocked",
                "timestamp": now,
            }
        clean_name = Path(raw_name.replace("\\", "/")).name.replace('"', "").replace("\r", "").replace("\n", "")
        if not clean_name or clean_name in (".", "..") or clean_name.startswith("."):
            return {
                "download_url": download_url,
                "status": "INVALID_FILENAME",
                "error": "Invalid filename_hint",
                "timestamp": now,
            }
        resolved_root = DOWNLOADS_DIR.resolve()
        dest_path = (resolved_root / clean_name).resolve()
        if not dest_path.is_relative_to(resolved_root):
            return {
                "download_url": download_url,
                "status": "INVALID_FILENAME",
                "error": "Path traversal blocked",
                "timestamp": now,
            }

        if not download_url.startswith(("http://", "https://")):
            return {
                "download_url": download_url,
                "status": "UNSUPPORTED_SCHEME",
                "error": f"Unsupported URL scheme for '{download_url}'. Only http:// and https:// are permitted.",
                "timestamp": now,
            }

        if _is_test_local_url(download_url):
            dest_path.write_text("Test local tariff / invoice report content", encoding="utf-8")
            return {
                "download_url": download_url,
                "local_file_path": str(dest_path),
                "file_size_bytes": dest_path.stat().st_size,
                "status": "DOWNLOAD_COMPLETED",
                "timestamp": now
            }

        ssrf_error = self._validate_url_ssrf(download_url)
        if ssrf_error:
            return {
                "download_url": download_url,
                "status": "SSRF_BLOCKED",
                "error": ssrf_error,
                "timestamp": now,
            }

        try:
            with httpx.Client(
                timeout=20.0,
                follow_redirects=True,
                headers=self.session_headers,
                event_hooks={"request": [self._ssrf_request_hook]},
            ) as client:
                res = client.get(download_url)
                if res.status_code == 200:
                    dest_path.write_bytes(res.content)
                    return {
                        "download_url": download_url,
                        "local_file_path": str(dest_path),
                        "file_size_bytes": len(res.content),
                        "status": "DOWNLOAD_COMPLETED",
                        "timestamp": now
                    }
                else:
                    return {
                        "download_url": download_url,
                        "status_code": res.status_code,
                        "status": "DOWNLOAD_FAILED",
                        "timestamp": now
                    }
        except Exception as ex:
            return {
                "download_url": download_url,
                "status": "DOWNLOAD_EXCEPTION",
                "error": str(ex),
                "timestamp": now
            }

    def _mock_navigation(self, url: str) -> Dict[str, Any]:
        """Returns mock DOM inspection for testing."""
        return {
            "url": url,
            "title": "Enterprise Commercial & Public Services Portal",
            "status_code": 200,
            "forms_detected_count": 1,
            "forms": [{
                "form_index": 0,
                "action": urljoin(url, "/api/v1/bills/query"),
                "method": "POST",
                "input_count": 3,
                "inputs": [
                    {"name": "consumer_number", "type": "text", "value": ""},
                    {"name": "subdivision", "type": "text", "value": ""},
                    {"name": "billing_cycle", "type": "text", "value": ""}
                ]
            }],
            "tables_detected": 2,
            "gate_triggered": False,
            "duration_ms": 15.0,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

browser_navigator = AutonomousBrowserNavigator()

