from __future__ import annotations

import os
from typing import Any

from app.core.config import get_settings, is_placeholder


def link_button(text: str, url: str) -> dict[str, str]:
    return {
        "type": "link",
        "text": text,
        "url": url,
    }


def open_app_button(text: str, web_app: str) -> dict[str, str]:
    return {
        "type": "open_app",
        "text": text,
        "web_app": web_app,
    }


def miniapp_button(text: str, url: str, *, payload: str | None = None) -> dict[str, str]:
    configured_username = os.getenv("MAX_BOT_USERNAME", "").strip()
    if not configured_username:
        configured_username = (get_settings().max_bot_username or "").strip()
    bot_username = configured_username.removeprefix("@")
    if bot_username:
        button = open_app_button(text, bot_username)
        if payload:
            button["payload"] = payload
        return button
    return link_button(text, url)


def miniapp_keyboard(
    label: str, url: str, *, payload: str | None = None,
) -> list[dict[str, Any]]:
    return inline_keyboard([[miniapp_button(label, url, payload=payload)]]) if url else []


def inline_keyboard(rows: list[list[dict[str, str]]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "inline_keyboard",
            "payload": {
                "buttons": rows,
            },
        }
    ]


def without_open_app_buttons(
    attachments: list[dict[str, Any]] | None,
) -> list[dict[str, Any]] | None:
    if not attachments:
        return attachments

    filtered_attachments: list[dict[str, Any]] = []
    changed = False
    for attachment in attachments:
        if attachment.get("type") != "inline_keyboard":
            filtered_attachments.append(attachment)
            continue

        payload = attachment.get("payload") or {}
        rows = payload.get("buttons") or []
        filtered_rows = []
        for row in rows:
            filtered_row = [button for button in row if button.get("type") != "open_app"]
            changed = changed or len(filtered_row) != len(row)
            if filtered_row:
                filtered_rows.append(filtered_row)

        if filtered_rows:
            filtered_attachments.append(
                {
                    **attachment,
                    "payload": {
                        **payload,
                        "buttons": filtered_rows,
                    },
                }
            )

    return filtered_attachments if changed else attachments


def build_miniapp_url(
    user_id: int | None = None,
    tenant_slug: str | None = None,
    view: str | None = None,
    product_id: str | None = None,
) -> str:
    # Keep the configured site URL exact for the external-link fallback.
    # User and tenant context come from signed WebApp init data after launch.
    _ = user_id, tenant_slug
    configured_url = os.getenv("MAX_MINIAPP_URL", "").strip()
    settings_url = get_settings().max_miniapp_url
    base_url = configured_url or ("" if is_placeholder(settings_url) else str(settings_url).strip())
    return base_url


STAFF_ROLE_LABELS = {
    "partner_director": "Директор",
    "admin": "Администратор",
    "curator": "Куратор",
    "teacher": "Преподаватель",
}


def staff_role_label(role: str) -> str:
    return STAFF_ROLE_LABELS.get(role, role)


def cabinet_keyboard(
    user_id: int | None = None,
    tenant_slug: str | None = None,
    role: str | None = None,
) -> list[dict[str, Any]]:
    label = {
        "parent": "Открыть семейный кабинет",
        "teacher": "Открыть рабочий кабинет",
        "admin": "Открыть рабочий кабинет",
        "curator": "Открыть кабинет куратора",
        "partner_director": "Открыть кабинет директора",
        "superadmin": "Открыть кабинет суперадминистратора",
    }.get((role or "").casefold(), "Открыть личный кабинет")
    return miniapp_keyboard(label, build_miniapp_url(user_id, tenant_slug))
