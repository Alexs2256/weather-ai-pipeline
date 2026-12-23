"""Sends alert messages to a Telegram chat."""

import logging

import requests

from plugins.weather_pipeline.settings import settings

logger = logging.getLogger(__name__)


def send_telegram(text):
    """Returns True if Telegram accepted the message."""
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.error("Telegram token or chat ID is not set")
        return False

    url = "https://api.telegram.org/bot" + settings.telegram_bot_token + "/sendMessage"
    payload = {"chat_id": settings.telegram_chat_id, "text": text}

    try:
        response = requests.post(url, data=payload, timeout=10)
    except requests.RequestException:
        # Don't log the exception: it contains the URL, which has the token.
        logger.error("Could not reach Telegram")
        return False

    if not response.ok:
        logger.error("Telegram rejected the message: %s", response.status_code)
        return False

    return True


if __name__ == "__main__":
    # Manual test. This sends a real message.
    print(send_telegram("Test message from the weather pipeline"))
