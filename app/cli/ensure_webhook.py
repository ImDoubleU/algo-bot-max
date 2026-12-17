"""Restore a missing MAX subscription without restarting the app or changing its DB."""

import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from uuid import uuid4

from app.bot.max_client import UPDATE_TYPES, MaxApiClient
from app.core.config import get_settings, is_placeholder

logger = logging.getLogger(__name__)


def subscription_urls(client):
    rows = client.get_subscriptions().get("subscriptions")
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("url"), str) or not row["url"]
        for row in rows
    ):
        raise RuntimeError("MAX returned an invalid subscription list")
    return {row["url"] for row in rows}


def ensure_subscription(client, *, url, secret, ready, report=None):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("A public HTTPS webhook URL is required")
    if is_placeholder(secret):
        raise ValueError("Webhook secret is required")
    urls = subscription_urls(client)
    if urls == {url}:
        return "present"
    if report:
        report(urls)
    if urls:
        raise RuntimeError("A different webhook subscription exists; manual review is required")
    if not ready():
        raise RuntimeError("Application readiness check failed; subscription was not changed")
    response = client.create_subscription(
        url=url, secret=secret, update_types=UPDATE_TYPES.split(",")
    )
    if response.get("success") is not True:
        raise RuntimeError("MAX did not confirm webhook registration")
    urls = subscription_urls(client)
    if urls != {url}:
        if report:
            report(urls)
        if urls - {url}:
            raise RuntimeError("A different webhook subscription exists; manual review is required")
        raise RuntimeError("Webhook registration is not visible in MAX")
    return "restored"


def describe_endpoint(url):
    try:
        host = urlsplit(url).hostname
    except ValueError:
        host = None
    return {
        "host": host if host and re.fullmatch(r"[a-z0-9.:-]{1,253}", host) else None,
        "reference": hashlib.sha256(url.encode()).hexdigest()[:12],
    }


def save_subscription_observation(path, *, expected, urls):
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        state = {"active": None, "events": []}
    missing = expected not in urls
    foreign = sorted(urls - {expected})
    active = (
        hashlib.sha256(json.dumps([missing, foreign]).encode()).hexdigest()
        if missing or foreign else None
    )
    if state["active"] == active:
        return
    state["active"] = active
    if active:
        state["events"].append({
            "id": uuid4().hex,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "missing": missing,
            "expected_host": describe_endpoint(expected)["host"],
            "foreign": [describe_endpoint(url) for url in foreign],
        })
        state["events"] = state["events"][-64:]
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream)
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def public_health(url):
    parsed = urlsplit(url)
    health_url = f"{parsed.scheme}://{parsed.netloc}/api/v1/health"
    with urlopen(health_url, timeout=10) as response:
        return response.status == 200 and json.load(response).get("status") == "ok"


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if settings.bot_mode.strip().lower() != "webhook":
        return 0
    if any(
        is_placeholder(value)
        for value in (
            settings.max_bot_token,
            settings.max_webhook_url,
            settings.max_webhook_secret,
        )
    ):
        logger.error("MAX webhook configuration is incomplete")
        return 1
    client = MaxApiClient(
        str(settings.max_bot_token).strip(), api_base=settings.max_api_base, timeout_seconds=10
    )
    expected = str(settings.max_webhook_url)
    state_directory = os.environ.get("STATE_DIRECTORY")

    def report(urls):
        foreign = urls - {expected}
        if foreign or expected not in urls:
            logger.warning(
                "MAX webhook subscription anomaly expected_missing=%s unexpected_count=%s",
                expected not in urls, len(foreign),
            )
        if state_directory:
            try:
                save_subscription_observation(
                    Path(state_directory) / "subscriptions.json", expected=expected, urls=urls,
                )
            except Exception as error:
                logger.error("Could not save MAX webhook subscription observation: %s",
                             type(error).__name__)

    try:
        status = ensure_subscription(
            client,
            url=expected,
            secret=str(settings.max_webhook_secret),
            ready=lambda: public_health(expected),
            report=report,
        )
    except Exception as error:
        # Never include API responses, environment values or credentials in the journal.
        logger.error("MAX webhook check failed error_type=%s", type(error).__name__)
        return 1
    report({expected})
    if status == "restored":
        logger.warning("MAX webhook subscription was missing and has been restored")
    else:
        logger.info("MAX webhook subscription is present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
