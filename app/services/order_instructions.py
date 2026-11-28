"""Validate private documents; never accept executable or arbitrary remote files."""

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from PIL import Image, UnidentifiedImageError

MAX_INSTRUCTION_BYTES = 10 * 1024 * 1024
INSTRUCTION_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class InstructionFile:
    filename: str
    media_type: str
    content: bytes

    @property
    def sha256(self):
        return hashlib.sha256(self.content).hexdigest()


def validate_instruction(filename: str, content: bytes) -> InstructionFile:
    filename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    filename = "".join(c for c in filename if c.isprintable()).strip()
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in INSTRUCTION_TYPES:
        raise ValueError("Инструкция должна быть файлом PDF, DOCX, TXT или WebP")
    if not content:
        raise ValueError("Файл инструкции пуст")
    if len(content) > MAX_INSTRUCTION_BYTES:
        raise ValueError("Файл инструкции должен быть не больше 10 МБ")
    if suffix == ".pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("Содержимое файла не соответствует формату PDF")
    if suffix == ".webp":
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format != "WEBP" or image.width * image.height > 20_000_000:
                    raise ValueError("Нужен файл WebP размером до 20 мегапикселей")
                image.load()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Изображение WebP повреждено") from exc
    if suffix == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Сохраните текстовую инструкцию в кодировке UTF-8") from exc
        if not text.strip() or "\x00" in text:
            raise ValueError("Файл не содержит текстовую инструкцию")
    if suffix == ".docx":
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = set(archive.namelist())
                if not {"[Content_Types].xml", "word/document.xml"} <= names:
                    raise ValueError("Файл не является документом DOCX")
                if (len(names) > 2000 or any("vbaproject" in n.lower() for n in names)
                        or sum(i.file_size for i in archive.infolist()) > 40 * 1024 * 1024):
                    raise ValueError("Этот документ DOCX не поддерживается")
        except BadZipFile as exc:
            raise ValueError("Документ DOCX повреждён") from exc
    filename = filename[:160 - len(suffix)] + suffix if len(filename) > 160 else filename
    return InstructionFile(filename, INSTRUCTION_TYPES[suffix], content)
