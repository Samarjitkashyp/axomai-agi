"""
Z6 Hermes - Voice & Multilingual Regional Speech Synthesizer Tool.
Formats clean voice scripts and SSML cues for browser SpeechSynthesis
and multilingual voice playback across Assamese, Bengali, Hindi, and English.
"""

import re
from typing import Dict, Any

import html
import re
from typing import Dict, Any

class VoiceProcessor:
    """Prepares natural spoken voice scripts and W3C SSML cues from text."""

    def prepare_speech_script(self, text: str, language: str = "en") -> Dict[str, Any]:
        """
        Cleans markdown, tables, and code blocks to produce a natural voice script and SSML payload.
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

        return {
            "speech_text": spoken_excerpt,
            "ssml_script": ssml_script,
            "language_code": speech_lang,
            "estimated_duration_sec": max(5, round(len(clean.split()) / 2.5)),
            "voice_ready": True
        }

voice_processor = VoiceProcessor()

