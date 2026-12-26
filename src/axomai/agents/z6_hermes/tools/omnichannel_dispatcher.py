"""
Z6 Hermes - Omnichannel Notification & Messaging Dispatcher Tool.
Formats notifications for WhatsApp, Telegram, Slack, and REST Webhooks.
"""

import os
import requests
from typing import Dict, Any, List


class OmnichannelDispatcher:
    """Prepares structured payloads and dispatches via Slack/Telegram webhooks when configured."""

    def format_whatsapp(self, title: str, summary: str, action_url: str = "") -> str:
        url_part = f"\n\n🔗 *Action Link:* {action_url}" if action_url else ""
        return f"🔔 *[AxomAI AGI Notification]*\n\n📌 *{title}*\n{summary}{url_part}\n\n_Sent autonomously via Z6 Hermes_"

    def format_telegram(self, title: str, summary: str, action_url: str = "") -> str:
        url_part = f"\n\n👉 [Open Workspace]({action_url})" if action_url else ""
        return f"🚀 **{title}**\n\n{summary}{url_part}\n\n*AxomAI AGI • Z6 Hermes*"

    def prepare_dispatch(self, title: str, summary: str, action_url: str = "") -> Dict[str, Any]:
        wa_msg = self.format_whatsapp(title, summary, action_url)
        tg_msg = self.format_telegram(title, summary, action_url)
        delivered: List[str] = []

        slack_url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
        if slack_url:
            try:
                r = requests.post(slack_url, json={"text": f"*{title}*\n{summary}"}, timeout=4.0)
                if r.status_code < 300:
                    delivered.append("Slack")
            except Exception:
                pass

        tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if tg_token and tg_chat:
            try:
                r = requests.post(
                    f"https://api.telegram.org/bot{tg_token}/sendMessage",
                    json={"chat_id": tg_chat, "text": tg_msg, "parse_mode": "Markdown"},
                    timeout=4.0,
                )
                if r.status_code < 300:
                    delivered.append("Telegram")
            except Exception:
                pass

        return {
            "whatsapp_message": wa_msg,
            "telegram_message": tg_msg,
            "dispatch_status": "DELIVERED_LIVE" if delivered else "READY_FOR_BROADCAST",
            "delivered_live_channels": delivered,
            "channels": ["WhatsApp", "Telegram", "Slack", "Email Webhook"],
        }

omnichannel_dispatcher = OmnichannelDispatcher()

