from __future__ import annotations

import argparse
import asyncio
import json

import app.db.base  # noqa: F401
from app.db.session import AsyncSessionLocal
from app.services.order_teacher_sync import sync_order_teachers


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Синхронизировать преподавателей заказов с текущими карточками учеников",
    )
    parser.add_argument(
        "--order",
        dest="orders",
        action="append",
        default=[],
        help="Публичный номер заказа. Можно указать несколько раз, например 1010014.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Проверить все заказы. Без --order команда тоже проверяет все заказы.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Показать изменения без сохранения.",
    )
    return parser


async def run(args: argparse.Namespace) -> dict[str, object]:
    numbers = [] if args.all or not args.orders else args.orders
    async with AsyncSessionLocal() as db:
        result = await sync_order_teachers(
            db,
            public_numbers=numbers,
            commit=not args.dry_run,
        )
    return {
        "requested": result.requested,
        "found": result.found,
        "changed": result.changed,
        "unchanged": result.unchanged,
        "skipped_without_teacher": result.skipped_without_teacher,
        "missing": result.missing,
        "saved": not args.dry_run,
    }


def main() -> None:
    args = build_parser().parse_args()
    print(json.dumps(asyncio.run(run(args)), ensure_ascii=False))


if __name__ == "__main__":
    main()
