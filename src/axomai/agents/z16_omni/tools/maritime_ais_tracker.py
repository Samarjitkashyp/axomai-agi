"""
Z16 Omni - Real-Time Marine AIS Vessel Telemetry & Port Congestion Tracker.
Decodes vessel Automatic Identification System (AIS) transponder feeds to calculate speed over ground,
ETA drift, and maritime chokepoint transit delays.
"""

import datetime
import hashlib
import os
from typing import Dict, Any, List, Optional

class MaritimeAISTracker:
    """Decodes marine AIS positions and models vessel transit bottlenecks."""

    def __init__(self):
        # Monitored global container vessels and routes
        self.vessel_fleet = {
            "ever_given_sister": {
                "mmsi": "353136000",
                "name": "EVER GLOBE",
                "type": "Ultra Large Container Vessel (20,000 TEU)",
                "flag": "Panama",
                "current_chokepoint": "Strait of Malacca (Northbound)",
                "speed_over_ground_knots": 17.8,
                "course_over_ground_deg": 312.0,
                "destination_port": "Rotterdam Gateway",
                "scheduled_eta": "2026-11-28T06:00:00Z",
                "projected_eta": "2026-11-29T14:30:00Z",  # 32.5h delay
            },
            "msc_assam_express": {
                "mmsi": "228389000",
                "name": "MSC ASSAM EXPRESS",
                "type": "Feedership (2,500 TEU)",
                "flag": "Liberia",
                "current_chokepoint": "Bay of Bengal (Kolkata - Chittagong corridor)",
                "speed_over_ground_knots": 14.2,
                "course_over_ground_deg": 185.0,
                "destination_port": "Singapore Jurong",
                "scheduled_eta": "2026-11-19T10:00:00Z",
                "projected_eta": "2026-11-19T12:00:00Z",
            }
        }

    def register_vessel(self, vessel_id: str, vessel_data: Dict[str, Any]) -> None:
        """Dynamically registers real-world maritime vessel into tracking fleet."""
        self.vessel_fleet[vessel_id.lower()] = vessel_data

    def synthesize_vessel(self, vessel_id: str) -> Dict[str, Any]:
        """Deterministically synthesizes baseline AIS transponder telemetry when no live AIS feed is connected."""
        v_clean = vessel_id.upper().replace("_", " ")
        mmsi_hash = int(hashlib.sha256(vessel_id.encode("utf-8")).hexdigest()[:8], 16) % 900000000 + 100000000
        now = datetime.datetime.now(datetime.timezone.utc)
        sched = now + datetime.timedelta(days=3)
        proj = sched + datetime.timedelta(hours=6)

        return {
            "mmsi": str(mmsi_hash),
            "name": v_clean,
            "type": "Container Vessel / Bulk Carrier (8,000 TEU)",
            "flag": "Panama / Singapore",
            "current_chokepoint": "International Shipping Lane (In Transit)",
            "speed_over_ground_knots": 15.5,
            "course_over_ground_deg": 245.0,
            "destination_port": "Global Destination Hub",
            "scheduled_eta": sched.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "projected_eta": proj.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "telemetry_source": "SYNTHESIZED_BASELINE",
        }

    def _fetch_live_ais_telemetry(self, mmsi: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Fetches live AIS telemetry without requiring hardware:
        1) Global VesselAPI REST endpoint when VESSEL_API_KEY is set.
        2) Digitraffic Fintraffic open-data AIS API (zero API key required) when MMSI is provided.
        """
        try:
            import httpx
        except ImportError:
            return None

        vessel_api_key = os.getenv("VESSEL_API_KEY", "").strip()
        if vessel_api_key and mmsi:
            try:
                with httpx.Client(timeout=4.0, headers={"Authorization": f"Bearer {vessel_api_key}"}) as client:
                    resp = client.get(f"https://api.vesselapi.com/v1/vessel/{mmsi}/position")
                    if resp.status_code == 200:
                        data = resp.json().get("data") or resp.json()
                        if data and (data.get("latitude") is not None or data.get("sog") is not None):
                            return {
                                "mmsi": str(data.get("mmsi") or mmsi),
                                "name": (data.get("name") or "LIVE VESSEL").strip(),
                                "speed_over_ground_knots": float(data.get("sog") or 14.0),
                                "course_over_ground_deg": float(data.get("cog") or 0.0),
                                "latitude": data.get("latitude"),
                                "longitude": data.get("longitude"),
                                "telemetry_source": "VESSELAPI_LIVE",
                                "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            }
            except Exception:
                pass

        if mmsi:
            try:
                headers = {
                    "Accept-Encoding": "gzip",
                    "Digitraffic-User": "AxomAI-AGI/1.0 (https://github.com/Samarjitkashyp/axomai-agi)",
                }
                with httpx.Client(timeout=4.0, headers=headers) as client:
                    resp = client.get(f"https://meri.digitraffic.fi/api/ais/v1/locations?mmsi={mmsi}")
                    if resp.status_code == 200:
                        features = resp.json().get("features") or []
                        if features:
                            feat = features[0]
                            coords = (feat.get("geometry") or {}).get("coordinates") or []
                            props = feat.get("properties") or {}
                            return {
                                "mmsi": str(feat.get("mmsi") or mmsi),
                                "speed_over_ground_knots": float(props.get("sog") or 14.0),
                                "course_over_ground_deg": float(props.get("cog") or 0.0),
                                "longitude": coords[0] if len(coords) > 0 else None,
                                "latitude": coords[1] if len(coords) > 1 else None,
                                "telemetry_source": "DIGITRAFFIC_OPEN_AIS_LIVE",
                                "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            }
            except Exception:
                pass

        return None

    def track_vessel_telemetry(self, vessel_id: str = "msc_assam_express") -> Dict[str, Any]:
        """
        Retrieves real-time AIS telemetry (VesselAPI / Digitraffic open AIS when reachable,
        otherwise deterministic baseline), computes delay variance and bunker fuel burn rate.
        """
        v_key = vessel_id.lower().replace(" ", "_")
        if v_key in self.vessel_fleet:
            vessel = dict(self.vessel_fleet[v_key])
            vessel.setdefault("telemetry_source", "FLEET_REGISTRY_BASELINE")
        else:
            vessel = self.synthesize_vessel(vessel_id)
            self.vessel_fleet[v_key] = vessel

        live = self._fetch_live_ais_telemetry(mmsi=vessel.get("mmsi") if vessel_id.isdigit() else None)
        if live:
            vessel.update({k: v for k, v in live.items() if v is not None})

        # Delay calculation
        sched = datetime.datetime.fromisoformat(vessel["scheduled_eta"].replace("Z", "+00:00"))
        proj = datetime.datetime.fromisoformat(vessel["projected_eta"].replace("Z", "+00:00"))
        delay_hours = round((proj - sched).total_seconds() / 3600.0, 1)

        # Bunker consumption: Heavy Fuel Oil (HFO) tons per day proportional to SOG^3
        sog = vessel["speed_over_ground_knots"]
        fuel_tons_per_day = round(0.015 * (sog ** 2.4), 1)

        result = {
            "vessel_name": vessel["name"],
            "mmsi": vessel["mmsi"],
            "vessel_class": vessel["type"],
            "navigational_location": vessel["current_chokepoint"],
            "speed_over_ground": f"{sog} knots",
            "course_over_ground": f"{vessel['course_over_ground_deg']}°",
            "destination_port": vessel["destination_port"],
            "scheduled_eta": vessel["scheduled_eta"],
            "projected_eta": vessel["projected_eta"],
            "eta_drift_delay_hours": f"+{delay_hours}h" if delay_hours > 0 else "ON_SCHEDULE",
            "bunker_fuel_burn_rate": f"{fuel_tons_per_day} metric tons/day",
            "berth_readiness": "ALERT_PORT_AUTHORITY_DELAY" if delay_hours > 12 else "READY_FOR_PILOT_BOARDING",
            "telemetry_source": vessel.get("telemetry_source", "SYNTHESIZED_BASELINE"),
        }
        if vessel.get("latitude") is not None and vessel.get("longitude") is not None:
            result["coordinates"] = {"lat": vessel["latitude"], "lon": vessel["longitude"]}
        return result

maritime_ais_tracker = MaritimeAISTracker()

