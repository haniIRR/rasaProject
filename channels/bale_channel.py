
from rasa.core.channels.channel import InputChannel, OutputChannel, UserMessage
from typing import Text, Dict, Callable, Awaitable, Any, Optional
from sanic import Blueprint, response
import aiohttp
import logging
# 🔐 توکن ربات بله (جایگزین کن با توکن واقعی خودت)
BALE_BOT_TOKEN = "1945216455:"
BALE_API_URL = f"https://tapi.bale.ai/bot{BALE_BOT_TOKEN}/sendMessage"
logger = logging.getLogger(__name__)
class BaleInput(InputChannel):
    @classmethod
    def name(cls) -> Text:
        return "bale"
    def blueprint(self, on_new_message: Callable[[UserMessage], Awaitable[Any]]) -> Blueprint:
        bp = Blueprint("bale_webhook", __name__)

        @bp.route("/", methods=["POST"])
        async def receive(request):
            payload = request.json

            sender_id = payload.get("user_id") or payload.get("chat_id") or "anonymous"
            text = payload.get("message")

            if text:
                await on_new_message(UserMessage(text, BaleOutput(sender_id), sender_id))

            return response.text("ok")
        return bp
class BaleOutput(OutputChannel):
    def __init__(self, recipient_id: Text):
        self.recipient_id = recipient_id

    async def send_text_message(self, recipient_id: Text, message: Text, **kwargs: Any) -> None:
        payload = {
            "chat_id": self.recipient_id,
            "text": message
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(BALE_API_URL, json=payload) as resp:
                if resp.status != 200:
                    logger.error(f"❌ خطا در ارسال پیام به بله. کد: {resp.status}")
                else:
                    logger.info(f"✅ پیام با موفقیت برای {self.recipient_id} ارسال شد.")
