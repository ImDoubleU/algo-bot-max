"""Send subscription incidents to the configured private Telegram chat."""

import http.client
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

OBSERVATIONS = Path("/var/lib/algo-max-webhook-check/subscriptions.json")


def alert_text(event):
    observed_at = datetime.fromisoformat(event["at"]).astimezone(ZoneInfo("Europe/Moscow"))
    lines = ["Algo MAX · изменение подписок", observed_at.strftime("%d.%m.%Y %H:%M:%S МСК")]
    if event["missing"]:
        expected = event.get("expected_host")
        lines.append(f"При проверке отсутствовал штатный вебхук ({expected})." if expected
                     else "При проверке отсутствовал штатный вебхук.")
    if event["foreign"]:
        lines.append("Обнаружены посторонние подписки.")
        for endpoint in event["foreign"]:
            host = endpoint["host"] or "Адрес не распознан"
            lines.append(f"• {host} ({endpoint['reference']})")
    return "\n".join(lines)


def send_message(*, token, chat_id, text):
    connection = http.client.HTTPSConnection("api.telegram.org", timeout=10)
    try:
        connection.request(
            "POST",
            f"/bot{token}/sendMessage",
            body=json.dumps({"chat_id": chat_id, "text": text}),
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200 or not json.load(response).get("ok"):
            raise RuntimeError(f"Telegram did not accept the alert (HTTP {response.status})")
    finally:
        connection.close()


def deliver_pending(observations, state_dir, send):
    try:
        events = json.loads(observations.read_text(encoding="utf-8"))["events"]
    except FileNotFoundError:
        return 0
    count = 0
    for event in events:
        event_id = event["id"]
        if not re.fullmatch(r"[a-f0-9]{32}", event_id):
            raise ValueError("Invalid webhook event ID")
        marker = state_dir / event_id
        if marker.is_file():
            continue
        send(alert_text(event))
        marker.touch()
        count += 1
    # Keep delivery markers for the observations still retained by the checker.
    retained = {event["id"] for event in events}
    for marker in state_dir.iterdir():
        if re.fullmatch(r"[a-f0-9]{32}", marker.name) and marker.name not in retained:
            marker.unlink()
    return count


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("ALGO_MAX_WEBHOOK_ALERT_CHAT_ID", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"[1-9][0-9]*", chat_id):
        logging.error("Telegram alert credentials or private destination are missing")
        return 1
    try:
        count = deliver_pending(
            OBSERVATIONS,
            Path(os.environ["STATE_DIRECTORY"]),
            lambda text: send_message(token=token, chat_id=int(chat_id), text=text),
        )
    except Exception as error:
        logging.error("Could not deliver MAX webhook alert: %s", type(error).__name__)
        return 1
    if count:
        logging.warning("Delivered %d MAX webhook alert(s) to the configured chat", count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
