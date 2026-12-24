import asyncio

from sqlalchemy import select
from test_support import auth, event, image, ticket
from test_support import support_client as _support_client

from app.core.config import Settings, get_settings
from app.models.support import SupportDraft, SupportPhoto, SupportReply, SupportTicket

support_client = _support_client


def test_public_intake_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("SUPPORT_INTAKE_OPEN", raising=False)
    assert Settings(_env_file=None).support_intake_open is False
    monkeypatch.setenv("SUPPORT_INTAKE_OPEN", "true")
    assert Settings(_env_file=None).support_intake_open is True


def test_closed_intake_blocks_stale_miniapp_forms_but_keeps_owner_access(
    support_client, monkeypatch,
):
    client, factory = support_client
    monkeypatch.setattr(get_settings(), "support_intake_open", False)
    assert client.get("/api/v1/support/context", headers=auth()).json() == {
        "inbox_enabled": False, "intake_enabled": False,
    }
    photo = {"photo": ("image.png", image(), "image/png")}
    assert client.post("/api/v1/support/photos", headers=auth(), files=photo).status_code == 403
    for role in ("parent", "student", "staff"):
        response = client.post("/api/v1/support/tickets", headers=auth(), json=ticket(role=role))
        assert response.status_code == 403
    assert client.get("/api/v1/support/tickets", headers=auth()).status_code == 403

    async def verify_empty():
        async with factory() as db:
            for model in (SupportPhoto, SupportTicket, SupportReply, SupportDraft):
                assert await db.scalar(select(model)) is None

    asyncio.run(verify_empty())
    owner = auth(4242)
    assert client.get("/api/v1/support/context", headers=owner).json() == {
        "inbox_enabled": True, "intake_enabled": True,
    }
    uploaded = client.post("/api/v1/support/photos", headers=owner, files=photo)
    assert uploaded.status_code == 201
    body = ticket(photo_ids=[uploaded.json()["id"]])
    assert client.post("/api/v1/support/tickets", headers=owner, json=body).status_code == 201
    assert client.get("/api/v1/support/tickets", headers=owner).json()["total"] == 1


def test_closed_intake_rejects_new_and_in_progress_bot_forms(support_client, monkeypatch):
    client, factory = support_client
    event(client, "start")
    event(client, "role", role="student")
    event(client, "message", text="Иван Петров")
    event(client, "message", text="Бор")
    assert event(client, "message", text="Проблема").json()["stage"] == "photos"
    monkeypatch.setattr(get_settings(), "support_intake_open", False)

    async def no_download(*args, **kwargs):
        raise AssertionError("Closed intake should never fetch photos")

    monkeypatch.setattr("app.services.support._fetch_remote_bytes", no_download)
    for action in ("start", "role", "message", "submit", "cancel", "exit"):
        result = event(client, action, text="Ещё вопрос", role="parent",
                       photo_urls=["https://example.com/image.png"])
        assert result.status_code == 200 and result.json()["active"] is False
        assert "закрыт" in result.json()["text"]
    for user in (88, 4242):
        result = client.post("/api/v1/support/bot-event", headers=auth(user), json={
            "max_user_id": user, "tenant_slug": "test-city", "action": "start",
        })
        assert result.status_code == 200 and result.json()["active"] is False
    assert event(client, "start", max_user_id=4242).status_code == 403

    async def verify_draft():
        async with factory() as db:
            draft, = (await db.scalars(select(SupportDraft))).all()
            assert draft.max_user_id == 77 and draft.message == "Проблема"
            assert await db.scalar(select(SupportPhoto)) is None
            assert await db.scalar(select(SupportTicket)) is None

    asyncio.run(verify_draft())
