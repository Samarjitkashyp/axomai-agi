"""
Z6 Hermes - Voice & Multilingual Regional Speech Synthesizer Tool.
Formats clean voice scripts and SSML cues for browser SpeechSynthesis
and multilingual voice playback across Assamese, Bengali, Hindi, and English.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import logging
import re
from pathlib import Path
from typing import Dict, Any, Optional

from axomai.config import settings

logger = logging.getLogger(__name__)

AUDIO_OUTPUT_DIR = settings.STORAGE_DIR / "audio"
AUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class VoiceProcessor:
    """Prepares natural spoken voice scripts, W3C SSML cues, and optional MP3 audio synthesis."""

    EDGE_VOICE_MAP = {
        "en-IN": "en-IN-NeerjaNeural",
        "hi-IN": "hi-IN-SwaraNeural",
        "bn-IN": "bn-IN-TanishaaNeural",
        "as-IN": "bn-IN-TanishaaNeural",
    }

    def synthesize_audio_file(self, spoken_text: str, speech_lang: str) -> Optional[str]:
        """Synthesizes an MP3 audio file via edge-tts when available and returns the filename."""
        if not spoken_text.strip():
            return None
        digest = hashlib.sha256(f"{speech_lang}:{spoken_text}".encode("utf-8")).hexdigest()[:12]
        filename = f"hermes_{digest}.mp3"
        out_path = AUDIO_OUTPUT_DIR / filename
        if out_path.exists() and out_path.stat().st_size > 0:
            return filename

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
                return filename
        except Exception as exc:
            logger.warning("Audio synthesis failed for language %s: %s", speech_lang, exc)
        return None

    def prepare_speech_script(
        self,
        text: str,
        language: str = "en",
        synthesize_audio: bool = False,
    ) -> Dict[str, Any]:
        """
        Cleans markdown, tables, and code blocks to produce a natural voice script, SSML payload,
        and optionally a server-side MP3 file when synthesize_audio=True.
        """
        clean = re.sub(r'```.*?```', '[Code snippet omitted in speech]', text, flags=re.DOTALL)
        clean = re.sub(r'[#*`_~]', '', clean)
        clean = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', clean)
        clean = re.sub(r'\s+', ' ', clean).strip()

        lang_code_map = {
            "en": "en-IN",
            "hi": "hi-IN",
            "as": "as-IN",
            "bn": "bn-IN"
        }
        speech_lang = lang_code_map.get(language.lower(), "en-IN")
        spoken_excerpt = clean[:800]
        escaped_ssml = html.escape(spoken_excerpt)
        ssml_script = f'<speak xml:lang="{speech_lang}"><prosody rate="medium">{escaped_ssml}</prosody></speak>'

        audio_filename = self.synthesize_audio_file(spoken_excerpt, speech_lang) if synthesize_audio else None

        return {
            "speech_text": spoken_excerpt,
            "ssml_script": ssml_script,
            "language_code": speech_lang,
            "estimated_duration_sec": max(5, round(len(clean.split()) / 2.5)),
            "audio_url": f"/api/voice/audio/{audio_filename}" if audio_filename else None,
            "audio_status": "AUDIO_MP3_READY" if audio_filename else "TEXT_SSML_ONLY",
            "voice_ready": True
        }

voice_processor = VoiceProcessor()

