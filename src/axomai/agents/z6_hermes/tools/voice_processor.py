"""
Z6 Hermes - Voice & Multilingual Regional Speech Synthesizer & ASR Tool.
Formats clean voice scripts and SSML cues for browser SpeechSynthesis,
provides Bhashini / AI4Bharat native Assamese (as-IN) and Bodo (brx-IN)
TTS/ASR hooks when BHASHINI_API_KEY and BHASHINI_USER_ID are configured,
and falls back honestly to edge-tts when Bhashini credentials are absent.
"""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib import request as urllib_request
from urllib.error import URLError, HTTPError

from axomai.config import settings

logger = logging.getLogger(__name__)

AUDIO_OUTPUT_DIR = settings.STORAGE_DIR / "audio"
AUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_BHASHINI_INFERENCE_URL = "https://dhruva-api.bhashini.gov.in/services/inference/pipeline"


class VoiceProcessor:
    """Prepares natural spoken voice scripts, W3C SSML cues, Bhashini TTS/ASR hooks, and edge-tts fallback."""

    EDGE_VOICE_MAP: Dict[str, str] = {
        "en-IN": "en-IN-NeerjaNeural",
        "hi-IN": "hi-IN-SwaraNeural",
        "bn-IN": "bn-IN-TanishaaNeural",
        "as-IN": "bn-IN-TanishaaNeural",
        "brx-IN": "hi-IN-SwaraNeural",
    }

    BHASHINI_LANG_MAP: Dict[str, str] = {
        "as-IN": "as",
        "brx-IN": "brx",
        "hi-IN": "hi",
        "bn-IN": "bn",
        "en-IN": "en",
    }

    BHASHINI_NATIVE_LANGS: Tuple[str, ...] = ("as-IN", "brx-IN")

    LANG_CODE_MAP: Dict[str, str] = {
        "en": "en-IN",
        "en-in": "en-IN",
        "english": "en-IN",
        "hi": "hi-IN",
        "hi-in": "hi-IN",
        "hindi": "hi-IN",
        "as": "as-IN",
        "as-in": "as-IN",
        "assamese": "as-IN",
        "bn": "bn-IN",
        "bn-in": "bn-IN",
        "bengali": "bn-IN",
        "brx": "brx-IN",
        "brx-in": "brx-IN",
        "bodo": "brx-IN",
    }

    def __init__(self, bhashini_inference_url: Optional[str] = None, timeout_sec: float = 15.0) -> None:
        self.bhashini_inference_url = (
            bhashini_inference_url
            or os.getenv("BHASHINI_INFERENCE_URL", "").strip()
            or DEFAULT_BHASHINI_INFERENCE_URL
        )
        self.timeout_sec = timeout_sec
        self._last_synth_details: Dict[str, Any] = {}

    @staticmethod
    def _get_bhashini_credentials() -> Tuple[str, str]:
        """Reads Bhashini API key and User ID from environment variables."""
        api_key = os.getenv("BHASHINI_API_KEY", "").strip()
        user_id = os.getenv("BHASHINI_USER_ID", "").strip()
        return api_key, user_id

    @classmethod
    def has_bhashini_credentials(cls) -> bool:
        """Returns True only when both BHASHINI_API_KEY and BHASHINI_USER_ID are set."""
        api_key, user_id = cls._get_bhashini_credentials()
        return bool(api_key and user_id)

    @classmethod
    def normalize_language_code(cls, language: str) -> str:
        """Normalizes short or regional language identifiers to BCP-47 Indian codes."""
        key = (language or "en").strip().lower()
        return cls.LANG_CODE_MAP.get(key, "en-IN")

    def get_capabilities(self) -> Dict[str, Any]:
        """Reports configured speech providers, native Bhashini languages, and fallback status."""
        bhashini_ready = self.has_bhashini_credentials()
        return {
            "bhashini_configured": bhashini_ready,
            "bhashini_native_languages": list(self.BHASHINI_NATIVE_LANGS),
            "supported_languages": sorted(set(self.LANG_CODE_MAP.values())),
            "tts_primary_for_native": "bhashini" if bhashini_ready else "edge-tts",
            "tts_fallback": "edge-tts",
            "asr_available": bhashini_ready,
            "asr_provider": "bhashini_asr" if bhashini_ready else None,
        }

    def _post_bhashini_pipeline(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Executes a synchronous JSON POST to the Bhashini Dhruva inference pipeline."""
        api_key, user_id = self._get_bhashini_credentials()
        if not (api_key and user_id):
            raise RuntimeError("BHASHINI_API_KEY and BHASHINI_USER_ID are required.")

        body = json.dumps(payload).encode("utf-8")
        req = urllib_request.Request(
            self.bhashini_inference_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": api_key,
                "userID": user_id,
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Bhashini pipeline request failed: {exc}") from exc

    def synthesize_bhashini_tts(
        self,
        spoken_text: str,
        speech_lang: str,
        out_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """
        Attempts native Assamese (as-IN) or Bodo (brx-IN) TTS synthesis via Bhashini / AI4Bharat.
        Returns an honest structured status indicating whether fallback to edge-tts is required.
        """
        norm_lang = self.normalize_language_code(speech_lang) if speech_lang not in self.BHASHINI_LANG_MAP else speech_lang
        if not spoken_text.strip():
            return {
                "success": False,
                "provider": "bhashini",
                "language_code": norm_lang,
                "fallback_required": False,
                "reason": "Spoken text is empty.",
            }

        if not self.has_bhashini_credentials():
            return {
                "success": False,
                "provider": "bhashini",
                "language_code": norm_lang,
                "fallback_required": True,
                "reason": "BHASHINI_API_KEY or BHASHINI_USER_ID not configured; falling back to edge-tts.",
            }

        bhashini_lang = self.BHASHINI_LANG_MAP.get(norm_lang, "as")
        digest = hashlib.sha256(f"bhashini:{norm_lang}:{spoken_text}".encode("utf-8")).hexdigest()[:12]
        target_path = out_path or (AUDIO_OUTPUT_DIR / f"hermes_bhashini_{digest}.wav")

        if target_path.exists() and target_path.stat().st_size > 0:
            return {
                "success": True,
                "provider": "bhashini",
                "language_code": norm_lang,
                "bhashini_language": bhashini_lang,
                "filename": target_path.name,
                "audio_path": str(target_path),
                "fallback_required": False,
                "cached": True,
            }

        payload: Dict[str, Any] = {
            "pipelineTasks": [
                {
                    "taskType": "tts",
                    "config": {
                        "language": {"sourceLanguage": bhashini_lang},
                        "gender": "female",
                        "samplingRate": 22050,
                    },
                }
            ],
            "inputData": {"input": [{"source": spoken_text}]},
        }

        try:
            response = self._post_bhashini_pipeline(payload)
            pipeline_resp = response.get("pipelineResponse") or []
            audio_items = pipeline_resp[0].get("audio") if pipeline_resp else None
            audio_b64 = audio_items[0].get("audioContent") if audio_items else None
            if not audio_b64:
                raise ValueError("Bhashini TTS response missing audioContent")

            audio_bytes = base64.b64decode(audio_b64)
            if not audio_bytes:
                raise ValueError("Bhashini TTS decoded audio is empty")

            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(audio_bytes)
            return {
                "success": True,
                "provider": "bhashini",
                "language_code": norm_lang,
                "bhashini_language": bhashini_lang,
                "filename": target_path.name,
                "audio_path": str(target_path),
                "fallback_required": False,
                "cached": False,
            }
        except Exception as exc:
            logger.warning("Bhashini TTS failed for %s (%s), falling back to edge-tts: %s", norm_lang, bhashini_lang, exc)
            return {
                "success": False,
                "provider": "bhashini",
                "language_code": norm_lang,
                "bhashini_language": bhashini_lang,
                "fallback_required": True,
                "reason": str(exc),
            }

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        language: str = "as-IN",
        audio_format: str = "wav",
        sampling_rate: int = 16000,
    ) -> Dict[str, Any]:
        """
        Transcribes audio bytes via Bhashini / AI4Bharat ASR for Assamese (as-IN), Bodo (brx-IN),
        and supported Indian languages. Fails honestly when Bhashini credentials are absent.
        """
        speech_lang = self.normalize_language_code(language)
        bhashini_lang = self.BHASHINI_LANG_MAP.get(speech_lang, "as")

        if not audio_bytes:
            return {
                "success": False,
                "transcript": None,
                "language_code": speech_lang,
                "bhashini_language": bhashini_lang,
                "provider": "bhashini_asr",
                "status": "EMPTY_AUDIO",
                "fallback_used": False,
                "error": "Audio payload is empty.",
            }

        if not self.has_bhashini_credentials():
            return {
                "success": False,
                "transcript": None,
                "language_code": speech_lang,
                "bhashini_language": bhashini_lang,
                "provider": "bhashini_asr",
                "status": "CREDENTIALS_MISSING",
                "fallback_used": False,
                "error": "BHASHINI_API_KEY and BHASHINI_USER_ID are required for native ASR.",
            }

        payload: Dict[str, Any] = {
            "pipelineTasks": [
                {
                    "taskType": "asr",
                    "config": {
                        "language": {"sourceLanguage": bhashini_lang},
                        "audioFormat": audio_format,
                        "samplingRate": sampling_rate,
                    },
                }
            ],
            "inputData": {
                "audio": [{"audioContent": base64.b64encode(audio_bytes).decode("ascii")}]
            },
        }

        try:
            response = self._post_bhashini_pipeline(payload)
            pipeline_resp = response.get("pipelineResponse") or []
            output_items = pipeline_resp[0].get("output") if pipeline_resp else None
            transcript = output_items[0].get("source") if output_items else None
            if transcript is None:
                raise ValueError("Bhashini ASR response missing transcript output")
            return {
                "success": True,
                "transcript": str(transcript).strip(),
                "language_code": speech_lang,
                "bhashini_language": bhashini_lang,
                "provider": "bhashini_asr",
                "status": "TRANSCRIBED",
                "fallback_used": False,
            }
        except Exception as exc:
            logger.warning("Bhashini ASR failed for %s (%s): %s", speech_lang, bhashini_lang, exc)
            return {
                "success": False,
                "transcript": None,
                "language_code": speech_lang,
                "bhashini_language": bhashini_lang,
                "provider": "bhashini_asr",
                "status": "ASR_ERROR",
                "fallback_used": False,
                "error": str(exc),
            }

    def _synthesize_with_details(self, spoken_text: str, speech_lang: str) -> Dict[str, Any]:
        """Synthesizes audio using Bhashini for native as-IN/brx-IN when configured, else edge-tts."""
        if not spoken_text.strip():
            return {
                "filename": None,
                "tts_provider": None,
                "bhashini_configured": self.has_bhashini_credentials(),
                "fallback_used": False,
                "fallback_reason": None,
            }

        bhashini_configured = self.has_bhashini_credentials()
        fallback_reason: Optional[str] = None
        fallback_used = False

        if speech_lang in self.BHASHINI_NATIVE_LANGS:
            if bhashini_configured:
                bhashini_res = self.synthesize_bhashini_tts(spoken_text, speech_lang)
                if bhashini_res.get("success") and bhashini_res.get("filename"):
                    return {
                        "filename": bhashini_res["filename"],
                        "tts_provider": "bhashini",
                        "bhashini_configured": True,
                        "fallback_used": False,
                        "fallback_reason": None,
                    }
                fallback_used = True
                fallback_reason = str(bhashini_res.get("reason") or "Bhashini TTS failed")
            else:
                fallback_used = True
                fallback_reason = "BHASHINI_API_KEY or BHASHINI_USER_ID not configured"

        digest = hashlib.sha256(f"{speech_lang}:{spoken_text}".encode("utf-8")).hexdigest()[:12]
        filename = f"hermes_{digest}.mp3"
        out_path = AUDIO_OUTPUT_DIR / filename
        if out_path.exists() and out_path.stat().st_size > 0:
            return {
                "filename": filename,
                "tts_provider": "edge-tts",
                "bhashini_configured": bhashini_configured,
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
            }

        voice = self.EDGE_VOICE_MAP.get(speech_lang, "en-IN-NeerjaNeural")
        try:
            import edge_tts

            async def _save() -> None:
                communicate = edge_tts.Communicate(spoken_text, voice=voice)
                await communicate.save(str(out_path))

            try:
                asyncio.get_running_loop()
                loop_running = True
            except RuntimeError:
                loop_running = False

            if loop_running:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(asyncio.run, _save()).result()
            else:
                asyncio.run(_save())

            if out_path.exists() and out_path.stat().st_size > 0:
                return {
                    "filename": filename,
                    "tts_provider": "edge-tts",
                    "bhashini_configured": bhashini_configured,
                    "fallback_used": fallback_used,
                    "fallback_reason": fallback_reason,
                }
        except Exception as exc:
            logger.warning("Audio synthesis failed for language %s: %s", speech_lang, exc)

        return {
            "filename": None,
            "tts_provider": None,
            "bhashini_configured": bhashini_configured,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
        }

    def synthesize_audio_file(self, spoken_text: str, speech_lang: str) -> Optional[str]:
        """Synthesizes an audio file via Bhashini (as-IN/brx-IN when configured) or edge-tts fallback."""
        details = self._synthesize_with_details(spoken_text, speech_lang)
        self._last_synth_details = details
        return details.get("filename")

    def prepare_speech_script(
        self,
        text: str,
        language: str = "en",
        synthesize_audio: bool = False,
    ) -> Dict[str, Any]:
        """
        Cleans markdown, tables, and code blocks to produce a natural voice script, SSML payload,
        and optionally a server-side audio file when synthesize_audio=True.
        """
        clean = re.sub(r'```.*?```', '[Code snippet omitted in speech]', text, flags=re.DOTALL)
        clean = re.sub(r'[#*`_~]', '', clean)
        clean = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', clean)
        clean = re.sub(r'\s+', ' ', clean).strip()

        speech_lang = self.normalize_language_code(language)
        spoken_excerpt = clean[:800]
        escaped_ssml = html.escape(spoken_excerpt)
        ssml_script = f'<speak xml:lang="{speech_lang}"><prosody rate="medium">{escaped_ssml}</prosody></speak>'

        bhashini_configured = self.has_bhashini_credentials()
        default_provider = "bhashini" if (speech_lang in self.BHASHINI_NATIVE_LANGS and bhashini_configured) else "edge-tts"
        default_fallback = speech_lang in self.BHASHINI_NATIVE_LANGS and not bhashini_configured
        default_reason = "BHASHINI_API_KEY or BHASHINI_USER_ID not configured" if default_fallback else None

        if synthesize_audio:
            self._last_synth_details = {}
            audio_filename = self.synthesize_audio_file(spoken_excerpt, speech_lang)
            synth = self._last_synth_details or {}
            tts_provider = synth.get("tts_provider", default_provider if audio_filename else None)
            fallback_used = bool(synth.get("fallback_used", default_fallback))
            fallback_reason = synth.get("fallback_reason", default_reason)
        else:
            audio_filename = None
            tts_provider = default_provider
            fallback_used = default_fallback
            fallback_reason = default_reason

        return {
            "speech_text": spoken_excerpt,
            "ssml_script": ssml_script,
            "language_code": speech_lang,
            "estimated_duration_sec": max(5, round(len(clean.split()) / 2.5)),
            "audio_url": f"/api/voice/audio/{audio_filename}" if audio_filename else None,
            "audio_status": "AUDIO_MP3_READY" if audio_filename else "TEXT_SSML_ONLY",
            "voice_ready": True,
            "tts_provider": tts_provider,
            "bhashini_configured": bhashini_configured,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
        }


voice_processor = VoiceProcessor()

