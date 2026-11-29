import hmac
import re
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from app.api.dependencies import get_miniapp_identity
from app.core.config import get_settings, is_local_environment, is_placeholder
from app.core.miniapp_auth import MiniAppIdentity
from app.services.crm_import import build_crm_import_template
from app.services.student_invitations import (
    STUDENT_INVITE_PREFIX,
    StudentInvitationError,
    invitation_qr_png,
    verify_student_invitation_token,
)

router = APIRouter()
STATIC_ROOT = Path(__file__).resolve().parent / "static"
MINIAPP_INDEX = STATIC_ROOT / "miniapp" / "index.html"
HELP_ASSETS = (MINIAPP_INDEX.parent / "assets" / "help").resolve()
HELP_SCRIPTS = {"app-help.js", "app-help-media-catalog.js"}
HELP_COOKIE = "algo_help_access"
HELP_COOKIE_PATH = "/miniapp/help/"
HELP_PRIVATE_HEADERS = {"Cache-Control": "private, no-store", "Vary": "Cookie"}


class MiniappStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        if not is_local_environment(get_settings().app_env):
            target = (MINIAPP_INDEX.parent / path).resolve()
            if target.is_relative_to(HELP_ASSETS) or target in {
                MINIAPP_INDEX.parent / script for script in HELP_SCRIPTS
            }:
                raise HTTPException(404, headers=HELP_PRIVATE_HEADERS)
        return await super().get_response(path, scope)


@router.get("/miniapp", include_in_schema=False)
async def miniapp_index() -> Response:
    settings = get_settings()
    markup = MINIAPP_INDEX.read_text(encoding="utf-8")
    if not is_local_environment(settings.app_env):
        markup = re.sub(r"^\s*<script [^\n]* data-local-help></script>\n", "", markup, flags=re.M)
    if settings.arcade_pilot_enabled:
        from app.web.arcade_pilot import inject_pilot

        markup = inject_pilot(markup, settings.arcade_pilot_max_ids)
    return HTMLResponse(
        markup,
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


def help_signature(owner: str, expires: str, secret: str) -> str:
    return hmac.digest(secret.encode(), f"miniapp.help:{owner}:{expires}".encode(), "sha256").hex()


@router.post("/miniapp/help/access", include_in_schema=False)
async def authorize_help(
    identity: Annotated[MiniAppIdentity | None, Depends(get_miniapp_identity)],
):
    settings = get_settings()
    owner = (settings.initial_superadmin_max_user_id or "").strip()
    secret = settings.app_secret_key
    secure = not is_local_environment(settings.app_env)
    now = int(time.time())
    allowed = identity and owner == str(identity.max_user_id) and not is_placeholder(secret)
    expires = min(identity.expires_at, now + 3600) if allowed else now
    if expires <= now:
        response = Response(status_code=403, headers=HELP_PRIVATE_HEADERS)
        response.delete_cookie(
            HELP_COOKIE,
            path=HELP_COOKIE_PATH,
            secure=secure,
            httponly=True,
            samesite="none" if secure else "lax",
        )
        if secure:
            response.headers["Set-Cookie"] += "; Partitioned"
        return response
    response = Response(status_code=204, headers=HELP_PRIVATE_HEADERS)
    signature = help_signature(owner, str(expires), secret)
    response.set_cookie(
        HELP_COOKIE,
        f"{expires}.{signature}",
        max_age=expires - now,
        path=HELP_COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite="none" if secure else "lax",
    )
    if secure:
        response.headers["Set-Cookie"] += "; Partitioned"
    return response


def help_file(name: str, headers: dict[str, str]) -> FileResponse:
    if name in HELP_SCRIPTS:
        path = MINIAPP_INDEX.parent / name
    else:
        path = (HELP_ASSETS / name).resolve()
        if not path.is_relative_to(HELP_ASSETS):
            raise HTTPException(404, headers=headers)
    if not path.is_file():
        raise HTTPException(404, headers=headers)
    return FileResponse(path, headers=headers)


@router.api_route(
    "/miniapp/help/files/{name:path}", methods=["GET", "HEAD"], include_in_schema=False
)
async def private_help_file(name: str, request: Request) -> FileResponse:
    settings = get_settings()
    owner = (settings.initial_superadmin_max_user_id or "").strip()
    secret = settings.app_secret_key
    expires, sep, signature = request.cookies.get(HELP_COOKIE, "").partition(".")
    if (
        not owner
        or is_placeholder(secret)
        or not sep
        or not re.fullmatch(r"[0-9]{1,12}", expires)
        or not re.fullmatch(r"[0-9a-f]{64}", signature)
        or int(expires) <= int(time.time())
        or not hmac.compare_digest(signature, help_signature(owner, expires, secret))
    ):
        raise HTTPException(404, headers=HELP_PRIVATE_HEADERS)
    return help_file(name, HELP_PRIVATE_HEADERS)


@router.get("/miniapp/import-template.xlsx", include_in_schema=False)
async def crm_import_template() -> Response:
    return Response(
        content=build_crm_import_template(),
        media_type=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        headers={
            "Cache-Control": "public, max-age=3600",
            "Content-Disposition": (
                'attachment; filename="algo-max-students-import-template.xlsx"'
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/miniapp/qr/{token}.png", include_in_schema=False)
async def student_invitation_qr(token: str, preview: bool = Query(default=False)) -> Response:
    try:
        verify_student_invitation_token(token)
    except StudentInvitationError as exc:
        raise HTTPException(status_code=404, detail="QR-код не найден") from exc

    bot_username = str(get_settings().max_bot_username or "").strip().lstrip("@")
    if not bot_username:
        raise HTTPException(status_code=503, detail="Бот не настроен")
    link = f"https://max.ru/{bot_username}?start={STUDENT_INVITE_PREFIX}{token}"
    return Response(
        content=invitation_qr_png(link),
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "Content-Disposition": (
                'inline; filename="algo-max-student-qr.png"'
                if preview
                else 'attachment; filename="algo-max-student-qr.png"'
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )
