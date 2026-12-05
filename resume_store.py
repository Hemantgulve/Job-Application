"""Local persistence for the active resume (data/resume.txt + data/resume_meta.json)."""
from __future__ import annotations

import json
import os
from datetime import datetime

import config


def _atomic_write(path, content: str) -> None:
    """Write via temp file + rename so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def text_stats(text: str) -> dict:
    return {"word_count": len(text.split()), "char_count": len(text)}


def save_resume(text: str, source: str = "pasted") -> dict:
    """Persist resume text and metadata. Returns the metadata dict."""
    text = text.strip()
    meta = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        **text_stats(text),
    }
    _atomic_write(config.RESUME_PATH, text)
    _atomic_write(config.RESUME_META_PATH, json.dumps(meta, indent=2))
    return meta


def load_resume() -> tuple[str, dict]:
    """Return (resume_text, metadata). Missing/corrupt files yield ("", {})."""
    text, meta = "", {}
    try:
        if config.RESUME_PATH.exists():
            text = config.RESUME_PATH.read_text(encoding="utf-8")
        if config.RESUME_META_PATH.exists():
            meta = json.loads(config.RESUME_META_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        meta = {}
    if text and not meta:
        meta = text_stats(text)
    return text, meta
