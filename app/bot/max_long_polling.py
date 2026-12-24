from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

from app.bot.backend_client import AccessBackendClient, BackendApiError
from app.bot.error_messages import format_backend_error
from app.bot.keyboards import cabinet_keyboard, staff_role_label, without_open_app_buttons
from app.bot.max_client import MaxApiClient, MaxApiError, SimulationMaxClient
from app.bot.models import BotResponse
from app.bot.onboarding_state import OnboardingState
from app.bot.runtime import MARKER_FILE, configure_logging
from app.core.config import get_settings, is_placeholder
from app.services.deep_links import MAX_PAYLOAD_LIMIT, parse_contact_payload, parse_shop_payload
from app.services.staff_invitations import (
    STAFF_INVITATION_PAYLOAD_PREFIX,
    parse_staff_invitation_payload,
)

logger = logging.getLogger("algo_bot_max.bot")
POLL_RETRY_INITIAL_SECONDS = 1.0
POLL_RETRY_MAX_SECONDS = 30.0


def display_name_from_user(user: dict[str, Any]) -> str | None:
    first_name = user.get("first_name")
    last_name = user.get("last_name")
    parts = [str(value).strip() for value in (first_name, last_name) if value]
    if parts:
        return " ".join(parts)

    for key in ("display_name", "name"):
        value = user.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


class LongPollingBot:
    def __init__(
        self,
        client: MaxApiClient,
        *,
        backend_client: AccessBackendClient | None = None,
        default_tenant_slug: str | None = None,
        onboarding_state_path: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.client = client
        self.backend_client = backend_client
        self.default_tenant_slug = default_tenant_slug or settings.default_tenant_slug
        self.bot_info = self.client.get_me()
        self.bot_user_id = self.bot_info.get("user_id")
        self.onboarding_state_path = onboarding_state_path or Path(
            os.getenv(
                "MAX_ONBOARDING_STATE_PATH",
                str(MARKER_FILE.parent / "storage" / "bot" / "onboarding.sqlite3"),
            )
        )
        self.running = True
        self.stop_event = threading.Event()

    def binding_event(self, stage: str, user_id: int | None, **fields: Any) -> None:
        logger.info(
            "binding_event %s",
            json.dumps(
                {
                    "stage": stage,
                    "max_user_id": user_id,
                    "webhook_event_id": getattr(self, "webhook_event_id", None),
                    **fields,
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
        )

    def stop(self) -> None:
        self.running = False
        self.stop_event.set()

    def load_marker(self) -> int | None:
        if not MARKER_FILE.exists():
            return None

        value = MARKER_FILE.read_text(encoding="utf-8").strip()
        if not value:
            return None

        try:
            return int(value)
        except ValueError:
            return None

    def save_marker(self, marker: int | None) -> None:
        if marker is not None:
            MARKER_FILE.write_text(str(marker), encoding="utf-8")

    def reset_marker(self) -> None:
        if MARKER_FILE.exists():
            MARKER_FILE.unlink()

    def ensure_polling_available(self, *, drop_webhooks: bool) -> None:
        data = self.client.get_subscriptions()
        subscriptions = data.get("subscriptions") or []

        if not subscriptions:
            return

        urls = [item.get("url") for item in subscriptions if item.get("url")]
        if drop_webhooks:
            for url in urls:
                self.client.delete_subscription(url)
                logger.info("Удалена webhook-подписка: %s", url)
            return

        joined = ", ".join(urls) if urls else "unknown"
        raise SystemExit(
            "Активна webhook-подписка, поэтому long polling не получит события.\n"
            f"Текущие подписки: {joined}\n"
            "Запустите `python main_bot.py --drop-webhooks`, задайте "
            "`MAX_DROP_WEBHOOKS_ON_START=true` или удалите webhook в MAX."
        )

    def send_reply(
        self,
        *,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
        chat_id: int | None = None,
        user_id: int | None = None,
    ) -> None:
        self.client.send_message(
            text=text,
            attachments=attachments,
            chat_id=chat_id,
            user_id=user_id,
        )

    def send_response(
        self,
        response: BotResponse,
        *,
        chat_id: int | None = None,
        user_id: int | None = None,
    ) -> None:
        try:
            self.send_reply(
                text=response.text,
                attachments=response.attachments,
                chat_id=chat_id,
                user_id=user_id,
            )
        except MaxApiError:
            fallback_attachments = without_open_app_buttons(response.attachments)
            if fallback_attachments == response.attachments:
                raise
            logger.warning("MAX rejected open_app button; retrying response without it")
            self.send_reply(
                text=response.text,
                attachments=fallback_attachments,
                chat_id=chat_id,
                user_id=user_id,
            )

    def handle_contact_payload_response(
        self,
        *,
        payload: str | None,
        user_id: int | None,
        username: str | None = None,
        display_name: str | None = None,
    ) -> BotResponse | None:
        """Only signed MAX start events reach here, never a message pasted into chat."""
        value = payload.strip() if isinstance(payload, str) else ""
        if not value:
            return None
        invalid = BotResponse("Ссылка повреждена. Попросите школу отправить новую ссылку.")
        if len(value) > MAX_PAYLOAD_LIMIT or any(c.isspace() for c in value):
            return invalid
        if not user_id or self.backend_client is None:
            return BotResponse("Сейчас не удалось проверить ссылку. Попробуйте открыть её позже.")
        profile = dict(max_user_id=user_id, username=username, display_name=display_name)
        tenant = self.default_tenant_slug
        try:
            if value.startswith(STAFF_INVITATION_PAYLOAD_PREFIX):
                token = parse_staff_invitation_payload(value)
                if not token:
                    return invalid
                result = self.backend_client.redeem_staff_invitation(
                    token=token,
                    auth_tenant_slug=tenant,
                    **profile,
                )
                tenant = str(result.get("tenant_slug") or tenant)
                city = result.get("city_name") or result.get("tenant_name") or tenant
                role = result.get("role") or (result.get("assignment") or {}).get("role")
                text = f"Доступ сотрудника подключён.\nГород: {city}"
                if role:
                    text += f"\nРоль: {staff_role_label(role)}"
            elif value.casefold().startswith("staff_"):
                # Legacy shared links used to require an interactive approval in chat.
                return BotResponse(
                    "Регистрация по общей ссылке отключена. "
                    "Попросите руководителя прислать персональную ссылку."
                )
            elif value.casefold().startswith("student_"):
                token = value[len("student_") :]
                if not token:
                    return BotResponse("Попросите преподавателя или родителя открыть новый QR-код.")
                result = self.backend_client.create_student_invite_link(
                    tenant_slug=tenant,
                    token=token,
                    **profile,
                )
                tenant = str(result.get("tenant_slug") or tenant)
                role = "student"
                name = result.get("student_name") or "ученика"
                text = f"Профиль {name} привязан."
                if result.get("group_name"):
                    text += f"\nГруппа: {result['group_name']}."
            else:
                if value.casefold().startswith("shop_"):
                    linked_tenant, contact = parse_shop_payload(value)
                    tenant = linked_tenant or tenant
                elif (
                    value.startswith(("cid_", "sid_", "contact_", "contact:", "id_", "id:"))
                    or value.isdecimal()
                ):
                    contact = parse_contact_payload(value)
                else:
                    return invalid
                if not contact:
                    return invalid
                # Resolve and bind this exact link in one event. No pending role, ID or
                # school is read from another message, process or previous invitation.
                resolved = self.backend_client.resolve_contact(
                    tenant_slug=tenant,
                    contact_id=contact,
                    **profile,
                )
                role = "parent"
                result = self.backend_client.create_links(
                    tenant_slug=tenant,
                    contact_id=str(resolved.get("contact_id") or contact),
                    role=role,
                    **profile,
                )
                text = "Профиль родителя подключён."
        except BackendApiError as exc:
            self.binding_event(
                "link_failed",
                user_id,
                error_code=exc.error_code,
                http_status=exc.status_code,
                request_id=exc.request_id,
            )
            if (
                value.startswith(STAFF_INVITATION_PAYLOAD_PREFIX)
                and exc.status_code == 409
                and exc.detail == "Это приглашение уже использовано"
            ):
                return BotResponse(
                    "Эта ссылка-приглашение уже использована. "
                    "Если вы уже подключились, откройте мини-приложение Algo MAX."
                )
            return BotResponse(format_backend_error(exc))

        self.binding_event(
            "link_succeeded",
            user_id,
            tenant_slug=tenant,
            role=role,
            request_id=getattr(self.backend_client, "last_request_id", None),
        )
        return BotResponse(text, cabinet_keyboard(user_id, tenant, role))

    def handle_bot_started(self, update: dict[str, Any]) -> None:
        user = update.get("user") or {}
        user_id = user.get("user_id")
        if not user_id or user.get("is_bot") or user_id == self.bot_user_id:
            return
        response = self.handle_contact_payload_response(
            payload=update.get("payload"),
            user_id=user_id,
            username=user.get("username"),
            display_name=display_name_from_user(user),
        )
        if response is not None:
            self.send_response(response, chat_id=update.get("chat_id"), user_id=user_id)

    def handle_bot_stopped(self, update: dict[str, Any]) -> None:
        user = update.get("user") or {}
        raw_user_id = user.get("user_id") or update.get("user_id")
        try:
            user_id = int(raw_user_id)
        except (TypeError, ValueError):
            logger.warning("bot_stopped received without MAX user_id")
            return

        self.binding_event("bot_stopped", user_id)
        # Discard any legacy role selection, but never let it block revocation.
        if self.onboarding_state_path.is_file():
            try:
                OnboardingState(self.onboarding_state_path).delete(user_id)
            except (OSError, sqlite3.Error):
                logger.warning("Could not clear obsolete onboarding state for user %s", user_id)

        if self.backend_client is None:
            logger.error(
                "Cannot revoke access after bot_stopped: backend client is disabled "
                "for max_user_id=%s",
                user_id,
            )
            return
        try:
            result = self.backend_client.revoke_stopped_bot_access(
                tenant_slug=self.default_tenant_slug,
                max_user_id=user_id,
            )
        except BackendApiError as exc:
            self.binding_event(
                "bot_stopped_revoke_failed",
                user_id,
                error_code=exc.error_code,
                http_status=exc.status_code,
                request_id=exc.request_id,
            )
            logger.exception(
                "Failed to revoke access after bot_stopped for max_user_id=%s",
                user_id,
            )
            return

        self.binding_event(
            "bot_stopped_revoke_succeeded",
            user_id,
            account_links=result.get("revoked_account_links", 0),
            child_links=result.get("revoked_child_links", 0),
        )
        logger.info(
            "Access revoked after bot_stopped: max_user_id=%s "
            "account_links=%s child_links=%s tenants=%s",
            user_id,
            result.get("revoked_account_links", 0),
            result.get("revoked_child_links", 0),
            result.get("affected_tenants", 0),
        )

    def handle_message_created(self, update: dict[str, Any]) -> None:
        """Old subscriptions may still deliver chat messages. Ignore them."""

    def handle_message_callback(self, update: dict[str, Any]) -> None:
        """Buttons in previously sent messages cannot trigger any action."""

    def handle_update(self, update: dict[str, Any]) -> None:
        if update.get("update_type") == "bot_started":
            self.handle_bot_started(update)
        elif update.get("update_type") == "bot_stopped":
            self.handle_bot_stopped(update)

    def run(self) -> None:
        marker = self.load_marker()
        retry_delay = POLL_RETRY_INITIAL_SECONDS
        bot_name = self.bot_info.get("first_name") or self.bot_info.get("name") or "MAX bot"
        bot_username = self.bot_info.get("username") or "-"

        logger.info("Бот запущен: %s (@%s)", bot_name, bot_username)
        logger.info("Файл marker: %s", MARKER_FILE)
        logger.info("Жду события. Для остановки нажмите Ctrl+C.")

        while self.running:
            try:
                page = self.client.get_updates(marker)
                updates = page.get("updates") or []
                next_marker = page.get("marker")

                for update in updates:
                    try:
                        self.handle_update(update)
                    except Exception as exc:  # noqa: BLE001
                        logger.exception("Не получилось обработать событие: %s", exc)

                if next_marker is not None:
                    marker = next_marker
                    self.save_marker(marker)
                retry_delay = POLL_RETRY_INITIAL_SECONDS

            except KeyboardInterrupt:
                logger.info("Остановлено пользователем.")
                break
            except MaxApiError as exc:
                logger.error("%s; повтор через %.0f сек.", exc, retry_delay)
                if self.stop_event.wait(retry_delay):
                    break
                retry_delay = min(retry_delay * 2, POLL_RETRY_MAX_SECONDS)
            except Exception as exc:  # noqa: BLE001
                logger.exception(
                    "Неожиданная ошибка: %s; повтор через %.0f сек.",
                    exc,
                    retry_delay,
                )
                if self.stop_event.wait(retry_delay):
                    break
                retry_delay = min(retry_delay * 2, POLL_RETRY_MAX_SECONDS)

        self.stop()
        logger.info("Long polling завершен.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MAX-бот Алгоритмики в режиме long polling")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Проверить токен, данные бота и подписки без запуска polling",
    )
    parser.add_argument(
        "--config-check",
        action="store_true",
        help="Проверить локальную конфигурацию без сетевых запросов к MAX API",
    )
    simulate_group = parser.add_mutually_exclusive_group()
    simulate_group.add_argument(
        "--simulate-command",
        metavar="TEXT",
        help="Локально обработать текст команды и вывести JSON ответа без запуска polling",
    )
    simulate_group.add_argument(
        "--simulate-callback",
        metavar="PAYLOAD",
        help=(
            "Локально обработать callback payload кнопки и вывести JSON ответа без запуска polling"
        ),
    )
    parser.add_argument(
        "--simulate-user-id",
        type=int,
        default=1,
        help="MAX user_id для --simulate-command или --simulate-callback",
    )
    parser.add_argument(
        "--simulate-offline",
        action="store_true",
        help="Не подключать backend API во время локальной симуляции команды или callback",
    )
    parser.add_argument(
        "--drop-webhooks",
        action="store_true",
        help="Удалить активные webhook-подписки перед запуском",
    )
    parser.add_argument(
        "--reset-marker",
        action="store_true",
        help="Удалить сохраненный marker перед запуском",
    )
    return parser.parse_args()


def simulate_command(
    *,
    command_text: str,
    user_id: int,
    backend_client: AccessBackendClient | None,
    default_tenant_slug: str,
) -> dict[str, Any]:
    client = SimulationMaxClient()
    bot = LongPollingBot(
        client,
        backend_client=backend_client,
        default_tenant_slug=default_tenant_slug,
    )
    bot.handle_update(
        {
            "update_type": "message_created",
            "message": {
                "sender": {
                    "user_id": user_id,
                    "username": "local_simulation",
                    "first_name": "Local",
                    "last_name": "Simulation",
                },
                "recipient": {"chat_id": user_id},
                "body": {"text": command_text},
            },
        }
    )
    return client.sent_messages[-1] if client.sent_messages else {}


def simulate_callback(
    *,
    payload: str,
    user_id: int,
    backend_client: AccessBackendClient | None,
    default_tenant_slug: str,
) -> dict[str, Any]:
    client = SimulationMaxClient()
    bot = LongPollingBot(
        client,
        backend_client=backend_client,
        default_tenant_slug=default_tenant_slug,
    )
    bot.handle_update(
        {
            "update_type": "message_callback",
            "callback": {
                "payload": payload,
                "callback_id": "local-simulation-callback",
                "user": {
                    "user_id": user_id,
                    "username": "local_simulation",
                    "first_name": "Local",
                    "last_name": "Simulation",
                },
                "message": {"recipient": {"chat_id": user_id}},
            },
        }
    )
    return client.sent_messages[-1] if client.sent_messages else {}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    if args.config_check:
        report = settings.safe_config_report()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if not report["errors"] else 1

    if args.simulate_command:
        backend_client = (
            None
            if args.simulate_offline or is_placeholder(settings.max_backend_api_base)
            else AccessBackendClient(
                settings.max_backend_api_base,
                timeout_seconds=settings.max_backend_timeout_seconds,
            )
        )
        response = simulate_command(
            command_text=args.simulate_command,
            user_id=args.simulate_user_id,
            backend_client=backend_client,
            default_tenant_slug=settings.default_tenant_slug,
        )
        print(json.dumps(response, ensure_ascii=False, indent=2))
        return 0

    if args.simulate_callback:
        backend_client = (
            None
            if args.simulate_offline or is_placeholder(settings.max_backend_api_base)
            else AccessBackendClient(
                settings.max_backend_api_base,
                timeout_seconds=settings.max_backend_timeout_seconds,
            )
        )
        response = simulate_callback(
            payload=args.simulate_callback,
            user_id=args.simulate_user_id,
            backend_client=backend_client,
            default_tenant_slug=settings.default_tenant_slug,
        )
        print(json.dumps(response, ensure_ascii=False, indent=2))
        return 0

    token = settings.max_bot_token
    if is_placeholder(token):
        print("Переменная MAX_BOT_TOKEN не задана.", file=sys.stderr)
        print('Пример PowerShell: $env:MAX_BOT_TOKEN = "your_token_here"', file=sys.stderr)
        print(
            "Для локальной проверки без токена: python main_bot.py --config-check",
            file=sys.stderr,
        )
        return 1
    token_value = token.strip()

    config_errors = settings.bot_config_errors()
    if config_errors:
        for message in config_errors:
            print(f"[config] {message}", file=sys.stderr)
        return 1

    client = MaxApiClient(
        token_value,
        api_base=settings.max_api_base,
        timeout_seconds=settings.max_api_timeout_seconds,
        poll_timeout_seconds=settings.max_poll_timeout_seconds,
    )
    backend_client = (
        AccessBackendClient(
            settings.max_backend_api_base,
            timeout_seconds=settings.max_backend_timeout_seconds,
        )
        if not is_placeholder(settings.max_backend_api_base)
        else None
    )
    bot = LongPollingBot(
        client,
        backend_client=backend_client,
        default_tenant_slug=settings.default_tenant_slug,
    )

    if args.reset_marker:
        bot.reset_marker()
        print(f"[info] Marker удален: {MARKER_FILE}")

    if args.check:
        subscriptions = client.get_subscriptions().get("subscriptions") or []
        print(json.dumps(bot.bot_info, ensure_ascii=False, indent=2))
        print(f"[info] Активные webhook-подписки: {len(subscriptions)}")
        print(f"[info] Tenant по умолчанию: {settings.default_tenant_slug}")
        print(f"[info] Backend API: {settings.max_backend_api_base or 'выключен'}")
        print(f"[info] Bot mode: {settings.bot_mode}")
        for warning in settings.config_warnings():
            print(f"[warn] {warning}")
        for item in subscriptions:
            url = item.get("url")
            if url:
                print(f" - {url}")
        return 0

    if settings.bot_mode.strip().lower() == "webhook":
        print(
            "BOT_MODE=webhook: события принимает FastAPI endpoint. Запустите uvicorn app.main:app.",
            file=sys.stderr,
        )
        return 1

    drop_webhooks = args.drop_webhooks or settings.max_drop_webhooks_on_start
    bot.ensure_polling_available(drop_webhooks=drop_webhooks)

    bot.run()
    return 0
