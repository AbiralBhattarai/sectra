"""Model files for the headless engine: the same pinned, checksummed downloads that
``Dockerfile.worker`` bakes into the worker image, fetched into a cache directory on
first run instead."""

import asyncio
import hashlib
import logging
import platform
import shutil
import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

_RHUBARB = "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/"


@dataclass(frozen=True)
class ModelFile:
    name: str
    #: None: not downloadable yet (built locally; see ``hint``).
    url: str | None
    sha256: str | None
    #: Path inside the cache directory once installed.
    target: str
    #: Zip archives are unpacked; ``target`` is then a file inside the unpacked folder.
    archive_dir: str | None = None
    hint: str = ""


def _rhubarb() -> ModelFile:
    system = platform.system()
    os_name, sha = {
        "Windows": ("Windows", "62fa416a8d5e382a3828ee4bef358ce520d0b4cabdeaea75a7ac266d098d1fe3"),
        "Darwin": ("macOS", "f991deacac6c973a14a4431a16a58b842f436531e120cfaea142c87c0d3ab4c5"),
    }.get(system, ("Linux", "a9a9074862cff47b2d59b8bf399a678a3b0b74f9452ad6ad94cb292913dd8667"))
    folder = f"Rhubarb-Lip-Sync-1.14.0-{os_name}"
    binary = "rhubarb.exe" if system == "Windows" else "rhubarb"
    return ModelFile(
        name="rhubarb",
        url=f"{_RHUBARB}{folder}.zip",
        sha256=sha,
        target=f"rhubarb/{folder}/{binary}",
        archive_dir="rhubarb",
    )


MODELS: dict[str, ModelFile] = {
    m.name: m
    for m in [
        ModelFile(
            "silero_vad",
            "https://github.com/snakers4/silero-vad/raw/v6.2.3/src/silero_vad/data/silero_vad.onnx",
            "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3",
            "silero_vad.onnx",
        ),
        ModelFile(
            "yunet",
            "https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/"
            "models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
            "face_detection_yunet.onnx",
        ),
        ModelFile(
            "kokoro",
            "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
            "kokoro-v1.0.int8.onnx",
            "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
            "kokoro-v1.0.int8.onnx",
        ),
        ModelFile(
            "kokoro_voices",
            "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
            "voices-v1.0.bin",
            "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
            "voices-v1.0.bin",
        ),
        _rhubarb(),
        ModelFile(
            "light_asd",
            None,
            None,
            "light_asd.onnx",
            hint=(
                "Face tracking needs Light-ASD converted to ONNX: run "
                "`docker build -f backend/Dockerfile.worker --target asd-model -o <dir> backend` "
                "and copy light_asd.onnx into the models folder (or set ASD_MODEL_PATH)."
            ),
        ),
    ]
}


class ModelStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, name: str) -> Path:
        return self.root / MODELS[name].target

    def missing(self) -> list[str]:
        return [name for name in MODELS if not self.path(name).exists()]

    async def ensure_all(self, on_progress: Callable[[str, float], None] | None = None) -> None:
        """Download every downloadable model that isn't installed yet. A failure is logged
        and skipped: only the jobs that need that model fail later."""
        for name in self.missing():
            if MODELS[name].url is None:
                logger.warning("Model %s is not installed. %s", name, MODELS[name].hint)
                continue
            try:
                await self.ensure(name, on_progress)
            except Exception:
                logger.exception("Could not download model %s", name)

    async def ensure(
        self, name: str, on_progress: Callable[[str, float], None] | None = None
    ) -> Path:
        model = MODELS[name]
        target = self.path(name)
        if target.exists():
            return target
        if model.url is None:
            raise FileNotFoundError(model.hint)
        self.root.mkdir(parents=True, exist_ok=True)
        partial = self.root / f".{name}.partial"
        logger.info("Downloading model %s", name)
        digest = hashlib.sha256()
        async with (
            httpx.AsyncClient(follow_redirects=True, timeout=120) as client,
            client.stream("GET", model.url) as response,
        ):
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            done = 0
            with partial.open("wb") as out:
                async for chunk in response.aiter_bytes(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if on_progress and total:
                        on_progress(name, done / total)
        if model.sha256 and digest.hexdigest() != model.sha256:
            partial.unlink(missing_ok=True)
            raise ValueError(f"Checksum mismatch for model {name}")
        if model.archive_dir:
            await asyncio.to_thread(self._unpack, partial, self.root / model.archive_dir)
            partial.unlink()
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        else:
            partial.replace(target)
        return target

    @staticmethod
    def _unpack(archive: Path, dest: Path) -> None:
        shutil.rmtree(dest, ignore_errors=True)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(dest)
