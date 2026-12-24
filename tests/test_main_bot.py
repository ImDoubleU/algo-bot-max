"""MAX accepts link launches and revocations only. No chat actions or live MAX calls."""

from unittest.mock import Mock

import pytest

import app.bot.max_long_polling as max_bot
from app.api.routes import max_webhook
from app.bot.backend_client import AccessBackendClient, BackendApiError
from app.bot.keyboards import build_miniapp_url
from app.bot.max_client import UPDATE_TYPES, MaxApiError, SimulationMaxClient
from app.bot.onboarding_state import OnboardingState
from main_bot import LongPollingBot, simulate_callback, simulate_command


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_MINIAPP_URL", "https://example.test/miniapp?source=max")
    monkeypatch.setenv("MAX_BOT_USERNAME", "example_bot")
    backend = Mock(spec=AccessBackendClient)
    backend.resolve_contact.return_value = {"contact_id": "681"}
    backend.create_links.return_value = {"links": [{"id": "link-1"}]}
    backend.create_student_invite_link.return_value = {
        "tenant_slug": "bor",
        "student_name": "Алиса",
        "group_name": "Питон",
    }
    backend.redeem_staff_invitation.return_value = {
        "tenant_slug": "bor",
        "city_name": "Бор",
        "role": "teacher",
    }
    backend.revoke_stopped_bot_access.return_value = {}
    return LongPollingBot(
        SimulationMaxClient(),
        backend_client=backend,
        default_tenant_slug="default",
        onboarding_state_path=tmp_path / "onboarding.sqlite3",
    )


def start(bot, payload):
    bot.handle_update(
        {
            "update_type": "bot_started",
            "payload": payload,
            "chat_id": 88,
            "user": {"user_id": 77, "username": "demo", "first_name": "Анна", "last_name": "Л."},
        }
    )


@pytest.mark.parametrize(
    "text",
    [
        "Текст",
        "/start",
        "/help",
        "/shop",
        "/start shop_bor~681",
        "681",
        "cid_681",
        "https://max.ru/example_bot?start=shop_bor~681",
        "student_token",
        "/staff",
        "",
    ],
)
def test_messages_are_inert(bot, text):
    bot.handle_update(
        {
            "update_type": "message_created",
            "message": {
                "sender": {"user_id": 77},
                "body": {"text": text},
            },
        }
    )
    assert not bot.client.sent_messages and not bot.backend_client.mock_calls


@pytest.mark.parametrize(
    "payload",
    [
        "menu",
        "role:parent",
        "support:start",
        "support:reply:5",
        "knowledge",
        "staff_join:approve:2",
        "pending:confirm:5",
        "onboarding:restart",
        "help",
        "miniapp:open",
    ],
)
def test_callback_cannot_continue_old_workflow(bot, payload):
    bot.handle_update(
        {
            "update_type": "message_callback",
            "callback": {
                "payload": payload,
                "user": {"user_id": 77},
                "callback_id": "test",
            },
        }
    )
    assert not bot.client.sent_messages and not bot.backend_client.mock_calls


def test_simulation_has_no_chat_replies(bot):
    args = dict(user_id=77, backend_client=bot.backend_client, default_tenant_slug="default")
    assert simulate_command(command_text="/start", **args) == {}
    assert simulate_callback(payload="support:start", **args) == {}
    assert not bot.backend_client.mock_calls


def test_launch_without_invitation_does_nothing(bot):
    for payload in [None, "", "   "]:
        start(bot, payload)
    assert not bot.client.sent_messages and not bot.backend_client.mock_calls


@pytest.mark.parametrize(
    "payload, tenant",
    [
        ("shop_bor~681", "bor"),
        ("shop_681", "default"),
        ("cid_681", "default"),
        ("681", "default"),
        ("contact_681", "default"),
    ],
)
def test_parent_link_needs_no_followup_message(bot, payload, tenant, caplog):
    start(bot, payload)
    profile = dict(
        tenant_slug=tenant,
        contact_id="681",
        max_user_id=77,
        username="demo",
        display_name="Анна Л.",
    )
    bot.backend_client.resolve_contact.assert_called_once_with(**profile)
    bot.backend_client.create_links.assert_called_once_with(**profile, role="parent")
    assert "681" not in caplog.text
    (message,) = bot.client.sent_messages
    assert "родителя" in message["text"] and "681" not in message["text"]
    assert message["user_id"] == 77
    assert build_miniapp_url(77, tenant, "orders") == "https://example.test/miniapp?source=max"
    assert message["attachments"][0]["payload"]["buttons"] == [
        [
            {
                "type": "open_app",
                "text": "Открыть семейный кабинет",
                "web_app": "example_bot",
            }
        ]
    ]


def test_failed_link_cannot_bind_previous_contact_even_after_restart(bot):
    OnboardingState(bot.onboarding_state_path).save(
        77,
        contact_id="100",
        tenant_slug="old",
        role="parent",
        correlation_id="old",
        ttl=600,
    )
    bot.backend_client.resolve_contact.side_effect = BackendApiError("private", status_code=404)
    start(bot, "shop_bor~681")
    bot.handle_message_callback({"callback": {"user": {"user_id": 77}, "payload": "role:parent"}})
    bot.backend_client.create_links.assert_not_called()
    (message,) = bot.client.sent_messages
    assert not message["attachments"] and "private" not in message["text"]


def test_bot_stopped_revokes_access_and_clears_legacy_state_silently(bot):
    storage = OnboardingState(bot.onboarding_state_path)
    storage.save(
        77, contact_id="100", tenant_slug="old", role="parent", correlation_id="old", ttl=600
    )
    bot.handle_update({"update_type": "bot_stopped", "user": {"user_id": 77}})
    bot.backend_client.revoke_stopped_bot_access.assert_called_once_with(
        max_user_id=77,
        tenant_slug="default",
    )
    assert not storage.get(77) and not bot.client.sent_messages


def test_student_and_staff_links_open_the_app_without_menu(bot):
    token = "AbCdEfGhIjKlMnOpQrStUvWxYz_12345"
    start(bot, "student_token")
    start(bot, "staffi_" + token)
    child, staff = bot.client.sent_messages
    assert "Алиса" in child["text"] and "Питон" in child["text"]
    assert "Преподаватель" in staff["text"] and "Бор" in staff["text"]
    assert bot.backend_client.create_student_invite_link.call_args.kwargs["token"] == "token"
    assert bot.backend_client.redeem_staff_invitation.call_args.kwargs["token"] == token
    assert not bot.backend_client.resolve_contact.called
    for message in [child, staff]:
        ((button,),) = message["attachments"][0]["payload"]["buttons"]
        assert button["type"] == "open_app" and "payload" not in button


def test_used_staff_link_returns_only_error(bot):
    bot.backend_client.redeem_staff_invitation.side_effect = BackendApiError(
        "private",
        status_code=409,
        detail="Это приглашение уже использовано",
    )
    start(bot, "staffi_AbCdEfGhIjKlMnOpQrStUvWxYz_12345")
    (message,) = bot.client.sent_messages
    assert "уже использована" in message["text"] and not message["attachments"]


@pytest.mark.parametrize(
    "payload",
    [
        "staff_bor~teacher",
        "shop_bor~",
        "shop_",
        "student_",
        "staffi_bad",
        "cid_",
        "/help",
    ],
)
def test_bad_invitation_or_obsolete_shared_staff_link_does_not_assign_access(bot, payload):
    start(bot, payload)
    (message,) = bot.client.sent_messages
    assert message["text"] and not message["attachments"]
    assert not bot.backend_client.mock_calls


@pytest.mark.parametrize(
    "method, payload",
    [
        ("resolve_contact", "shop_bor~681"),
        ("create_links", "cid_681"),
        ("create_student_invite_link", "student_teacher-token"),
    ],
)
@pytest.mark.parametrize("existing_role,label", [("student", "ученик"), ("parent", "родитель")])
def test_role_conflict_has_no_help_buttons(bot, method, payload, existing_role, label):
    getattr(bot.backend_client, method).side_effect = BackendApiError(
        "private",
        status_code=409,
        error_code="account_role_conflict",
        existing_role=existing_role,
    )
    start(bot, payload)
    (message,) = bot.client.sent_messages
    assert f"Этот аккаунт MAX уже подключён как {label}." in message["text"]
    assert "нужны отдельные аккаунты MAX" in message["text"]
    assert "private" not in message["text"] and not message["attachments"]


def test_rejected_application_button_falls_back_to_plain_confirmation(bot):
    bot.client.send_message = Mock(side_effect=[MaxApiError("rejected"), {}])
    start(bot, "shop_bor~681")
    assert not bot.client.send_message.call_args.kwargs["attachments"]
    assert bot.backend_client.create_links.call_count == 1


def test_webhook_excludes_chat_before_storage(monkeypatch):
    runtime = Mock()
    monkeypatch.setattr(max_webhook, "get_webhook_runtime", lambda: runtime)
    monkeypatch.setattr(max_webhook.get_settings(), "bot_mode", "webhook")
    monkeypatch.setattr(max_webhook.get_settings(), "max_webhook_secret", "unit-test-only")
    for kind in ("message_created", "message_callback"):
        event = {"update_type": kind, "message": {"body": {"text": "private"}}}
        assert max_webhook.receive_max_webhook(event, "unit-test-only") == {"ok": True}
    runtime.submit.assert_not_called()
    assert set(UPDATE_TYPES.split(",")) == {"bot_started", "bot_stopped"}
    for kind in UPDATE_TYPES.split(","):
        event = {"update_type": kind, "user": {"user_id": 77}, "payload": "shop_bor~681"}
        max_webhook.receive_max_webhook(event, "unit-test-only")
        runtime.submit.assert_called_with(event)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 429, 500, None])
def test_binding_errors_never_expose_server_text(status):
    from app.bot.backend_client import BackendApiError

    text = max_bot.format_backend_error(
        BackendApiError(
            "HTTP 500 Error: secret-token database internal error",
            status_code=status,
        )
    )
    assert "HTTP" not in text
    assert "secret-token" not in text
    assert "500" not in text
