import json
from html import escape

import requests

from ebAlert.core.config import settings
from ebAlert.ebayscrapping.ebayclass import EbayItem
from urllib.parse import urlencode


def block_button(post_id, blocked: bool = False) -> dict:
    if blocked:
        return {"inline_keyboard": [[{"text": "\u2705 Gesperrt - rückgängig", "callback_data": f"u:{post_id}"}]]}
    return {"inline_keyboard": [[{"text": "\U0001F6AB Nicht mehr zeigen", "callback_data": f"b:{post_id}"}]]}


class SendingClass:

    def send_message(self, message, reply_markup: dict = None, image: str = None):
        params = {"text": message}
        if image:
            # Telegram builds the preview by fetching the link, which Vinted's Cloudflare often refuses
            params["link_preview_options"] = json.dumps({"url": image, "prefer_large_media": True})
        if reply_markup:
            params["reply_markup"] = json.dumps(reply_markup)
        message_encoded = urlencode(params)
        sending_url = settings.TELEGRAM_API_URL + message_encoded
        try:
            response = requests.get(sending_url, timeout=15)
        except requests.RequestException as exc:
            print(f"<< telegram message failed to send: {type(exc).__name__}")  # exc text contains the bot token
            return False

        if response.status_code == 200:
            return response.json().get("ok", False)
        print(f"<< telegram message failed to send (status {response.status_code})")
        return False

    def send_formated_message(self, item: EbayItem):
        message = f"{escape(item.title, quote=False)}\n\n{item.price} ({escape(item.city or '', quote=False)})\n\n"
        url = f'<a href="{item.link}">{item.link}</a>'
        self.send_message(message + url, reply_markup=block_button(item.id),
                          image=getattr(item, "image", None))

    def send_price_drop_message(self, item: EbayItem, old_price: float):
        message = f"\U0001F4B6 Preissenkung: {escape(item.title, quote=False)}\n\nNeuer Preis: {item.price} (vorher: {old_price:.2f} €)\n\n"
        url = f'<a href="{item.link}">{item.link}</a>'
        self.send_message(message + url, reply_markup=block_button(item.id),
                          image=getattr(item, "image", None))


telegram = SendingClass()
