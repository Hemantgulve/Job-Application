"""CSV-backed application tracker (data/applications.csv).

Nothing here talks to job boards - it only records what *you* decide to do.
"""
from __future__ import annotations

import os
from datetime import datetime

import pandas as pd

import config

COLUMNS = ["timestamp", "company", "role", "url", "match_notes", "status", "notes"]


def load_applications() -> pd.DataFrame:
    """Load all tracked applications (empty frame with the right columns if none)."""
    if not config.APPLICATIONS_PATH.exists():
        return pd.DataFrame(columns=COLUMNS)
    try:
        df = pd.read_csv(config.APPLICATIONS_PATH, dtype=str).fillna("")
    except (pd.errors.EmptyDataError, pd.errors.ParserError):
        return pd.DataFrame(columns=COLUMNS)
    for col in COLUMNS:                      # tolerate hand-edited / older files
        if col not in df.columns:
            df[col] = ""
    return df[COLUMNS].reset_index(drop=True)


def save_applications(df: pd.DataFrame) -> None:
    """Atomically overwrite the CSV with the given frame."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.APPLICATIONS_PATH.with_suffix(".csv.tmp")
    df[COLUMNS].to_csv(tmp, index=False)
    os.replace(tmp, config.APPLICATIONS_PATH)


def add_application(company: str, role: str, url: str = "", match_notes: str = "",
                    status: str = "Drafted", notes: str = "") -> None:
    if status not in config.STATUSES:
        raise ValueError(f"Invalid status '{status}'.")
    row = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "company": company.strip(), "role": role.strip(), "url": url.strip(),
        "match_notes": match_notes.strip(), "status": status, "notes": notes.strip(),
    }
    df = pd.concat([load_applications(), pd.DataFrame([row])], ignore_index=True)
    save_applications(df)
