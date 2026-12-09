from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence, Tuple

from fastapi import UploadFile
from loguru import logger


class FileService:
    """Service for saving uploaded files inside a base directory."""

    def __init__(self, base_dir: str | Path = "/data") -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Initialized FileService with base directory: {self.base_dir}")

    def _sanitize_dir(self, target_dir: str | None) -> Path:
        if not target_dir:
            return self.base_dir
        cleaned = target_dir.lstrip("/")
        parts = [p for p in Path(cleaned).parts if p not in {"..", ".", ""}]
        safe = Path(*parts)
        final = (self.base_dir / safe).resolve()
        base_resolved = self.base_dir.resolve()
        if base_resolved != final and base_resolved not in final.parents:
            raise ValueError("Invalid target directory")
        final.mkdir(parents=True, exist_ok=True)
        return final

    def _safe_filename(self, filename: str | None) -> str:
        """Reduce an upload filename to a single safe path component.

        Multipart filenames are attacker-controlled: without this, values like
        ``../../../../etc/cron.d/x`` escape the upload directory (arbitrary file
        write). We take the final path component only and then verify the
        resolved destination stays inside the target directory.
        """
        if not filename:
            raise ValueError("Uploaded file has no filename")
        # Normalise Windows-style separators, then keep only the last component.
        name = Path(filename.replace("\\", "/")).name
        if not name or name in {".", ".."}:
            raise ValueError(f"Invalid uploaded filename: {filename!r}")
        return name

    async def save_files(self, files: Sequence[UploadFile], target_dir: str | None = None) -> Tuple[Path, list[str]]:
        directory = self._sanitize_dir(target_dir)
        directory_resolved = directory.resolve()
        saved: list[str] = []
        for upload in files:
            contents = await upload.read()
            dest = (directory / self._safe_filename(upload.filename)).resolve()
            # Defence in depth: never write outside the sanitized target directory.
            if directory_resolved != dest and directory_resolved not in dest.parents:
                raise ValueError(f"Refusing to write outside target directory: {upload.filename!r}")
            with open(dest, "wb") as out_file:
                out_file.write(contents)
            saved.append(str(dest))
        return directory, saved
