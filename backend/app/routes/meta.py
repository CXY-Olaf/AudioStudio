"""Health, model catalogue, help documents, backup/export, graceful shutdown."""

import shutil
import zipfile
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse

from .. import config, db, engines, scheduler

router = APIRouter(tags=["meta"])

DOCS_DIR = config.PROJECT / "docs"


def _shutdown_sequence():
    try:
        engines.stop_all()
    finally:
        try:
            db.close()
        finally:
            import os
            os._exit(0)


@router.get("/health")
def health():
    return {
        "app": "Audio Studio",
        "status": "ok",
        "mock": config.MOCK,
        "engines": engines.engine_status(),
        "queue": scheduler.queued_count(),
        "db_size_bytes": config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0,
        "backups": db.backup_files(),
        "data_dir": str(config.DATA_DIR),
    }


@router.get("/models")
def models():
    return [
        {
            "id": model_id,
            "name": spec["name"],
            "languages": spec["languages"],
            "default_language": spec["default_language"],
            "sample_rate": spec["sample_rate"],
            "params": spec["params"],
            **engines.engine_status().get(model_id, {}),
        }
        for model_id, spec in config.ENGINES.items()
    ]


@router.get("/samples")
def samples():
    target = config.DATA_DIR / "samples"
    return [dict(sample, available=(target / sample["file"]).is_file()) for sample in config.SAMPLES]


@router.get("/samples/{sample_id}/file")
def sample_file(sample_id: str):
    sample = next((item for item in config.SAMPLES if item["id"] == sample_id), None)
    if sample is None:
        raise HTTPException(404, "示例不存在")
    path = config.DATA_DIR / "samples" / sample["file"]
    if not path.is_file():
        raise HTTPException(404, "示例文件缺失")
    return FileResponse(str(path), media_type="audio/wav", filename=path.name)


@router.get("/help")
def help_index():
    pages = sorted(p.stem for p in DOCS_DIR.glob("*.md"))
    return {"pages": pages}


@router.get("/help/{page}")
def help_page(page: str):
    import re
    if not re.fullmatch(r"[a-z0-9-]{1,60}", page):
        raise HTTPException(400, "无效的文档名")
    path = DOCS_DIR / (page + ".md")
    if not path.is_file():
        raise HTTPException(404, "文档不存在")
    return {"page": page, "content": path.read_text(encoding="utf-8")}


@router.post("/backup")
def backup():
    name = db.backup_now()
    return {"ok": True, "file": name}


@router.get("/backup/zip")
def backup_zip():
    db.backup_now()
    latest = sorted(config.BACKUPS_DIR.glob("studio-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[0]
    name = "studio-data-%s.zip" % datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = config.EXPORTS_DIR / name
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(latest, "studio.db")
        for folder in (config.AUDIO_DIR, config.VOICES_DIR):
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(config.DATA_DIR).as_posix())
    stale = sorted(config.EXPORTS_DIR.glob("studio-data-*.zip"),
                   key=lambda p: p.stat().st_mtime, reverse=True)[5:]
    for path in stale:
        try:
            path.unlink()
        except OSError:
            pass
    return FileResponse(str(destination), media_type="application/zip", filename=name)


@router.post("/shutdown")
def shutdown(background: BackgroundTasks):
    background.add_task(_shutdown_sequence)
    return {"ok": True, "status": "stopping"}
