from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import Mock, patch

from app.bot.backend_client import AccessBackendClient
from app.bot.max_long_polling import simulate_callback, simulate_command
from app.core.config import get_settings

# A pasted invitation is ordinary text. Only a bot_started update may bind an account.
PROFILE_COMMANDS = {
    "basic": ("/start", "Привет", "cid_123456"),
    "store": ("/shop", "/orders"),
    "ops": ("/menu", "/help"),
}
PROFILE_CALLBACKS = {
    "basic": ("help", "menu", "support:start", "support:reply:1"),
    "store": ("miniapp:open",),
    "ops": ("knowledge", "role:parent", "staff_join:approve:1"),
}
SMOKE_PROFILES = tuple(PROFILE_COMMANDS)
ALL_PROFILE = "all"


def response_summary(response: dict[str, Any]) -> dict[str, Any]:
    text = str(response.get("text") or "")
    attachments = response.get("attachments") or []
    return {
        "text_len": len(text),
        "first_line": text.splitlines()[0] if text else "",
        "attachments": len(attachments) if isinstance(attachments, list) else 0,
    }


def error_result(name: str, message: str, **details: Any) -> dict[str, Any]:
    return {
        "name": name,
        "status": "error",
        "first_line": message,
        "text_len": len(message),
        "attachments": 0,
        **details,
    }


def profile_checks(profile: str) -> tuple[list[str], list[str]]:
    profiles = SMOKE_PROFILES if profile == ALL_PROFILE else (profile,)
    commands = list(
        dict.fromkeys(
            command
            for selected_profile in profiles
            for command in PROFILE_COMMANDS[selected_profile]
        )
    )
    callbacks = list(
        dict.fromkeys(
            payload
            for selected_profile in profiles
            for payload in PROFILE_CALLBACKS[selected_profile]
        )
    )
    return commands, callbacks


def check_silence(
    kind: str, value: str, *, user_id: int, with_backend: bool, default_tenant_slug: str,
) -> dict[str, Any]:
    name = f"{kind}:{value}"
    # A configured backend must not receive the message either. Keep this CLI offline.
    backend = Mock(spec=AccessBackendClient) if with_backend else None
    options = {
        "user_id": user_id,
        "backend_client": backend,
        "default_tenant_slug": default_tenant_slug,
    }
    try:
        if kind == "command":
            response = simulate_command(command_text=value, **options)
        else:
            response = simulate_callback(payload=value, **options)
    except Exception as exc:
        return error_result(name, str(exc), error_type=exc.__class__.__name__)

    if backend is not None and backend.method_calls:
        return error_result(name, f"Unexpected backend call: {backend.method_calls[0][0]}")
    if response != {}:
        return error_result(name, "Unexpected bot reply", response=response_summary(response))

    result = {"name": name, "status": "ok", **response_summary(response)}
    if kind == "callback":
        result.update(callback_answered=False, notification=None)
    return result


def run_smoke(
    *,
    user_id: int,
    with_backend: bool,
    profile: str,
    commands: list[str] | None = None,
    callbacks: list[str] | None = None,
) -> list[dict[str, Any]]:
    if commands is None and callbacks is None:
        commands, callbacks = profile_checks(profile)

    tenant_slug = get_settings().default_tenant_slug
    with TemporaryDirectory() as directory, patch.dict(
        os.environ, MAX_ONBOARDING_STATE_PATH=str(Path(directory) / "onboarding.sqlite3"),
    ):
        return [
            check_silence(
                kind, value, user_id=user_id, with_backend=with_backend,
                default_tenant_slug=tenant_slug,
            )
            for kind, values in (("command", commands), ("callback", callbacks))
            for value in values or []
        ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check offline that the MAX bot ignores chat messages and old buttons."
    )
    parser.add_argument(
        "--user-id",
        type=int,
        default=1,
        help="MAX user_id for local simulation.",
    )
    parser.add_argument(
        "--with-backend",
        action="store_true",
        help="Use a simulated backend and fail if the bot tries to call it.",
    )
    parser.add_argument(
        "--profile",
        choices=sorted((*SMOKE_PROFILES, ALL_PROFILE)),
        default="basic",
        help="Local scenarios to run when no explicit command or callback is provided.",
    )
    parser.add_argument(
        "--command",
        action="append",
        dest="commands",
        help="Chat message or command to simulate. Can be passed multiple times.",
    )
    parser.add_argument(
        "--callback",
        action="append",
        dest="callbacks",
        help="Legacy button payload to simulate. Can be passed multiple times.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON result.",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args()
    results = run_smoke(
        user_id=args.user_id,
        with_backend=args.with_backend,
        profile=args.profile,
        commands=args.commands,
        callbacks=args.callbacks,
    )
    has_errors = any(item["status"] != "ok" for item in results)

    if args.json:
        print(
            json.dumps(
                {"status": "error" if has_errors else "ok", "checks": results},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for item in results:
            detail = item["first_line"] or "ignored"
            print(f"{item['status']}: {item['name']} - {detail}")

    return 1 if has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
