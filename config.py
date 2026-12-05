"""Central configuration: file paths and constants shared by all modules."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RESUME_PATH = DATA_DIR / "resume.txt"
RESUME_META_PATH = DATA_DIR / "resume_meta.json"
APPLICATIONS_PATH = DATA_DIR / "applications.csv"

# Pipeline statuses for the application tracker (order = typical progression).
STATUSES = ["Drafted", "Ready to Apply", "Applied", "Interview", "Rejected"]

# Model can be overridden with ANTHROPIC_MODEL or in the sidebar.
DEFAULT_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024   # 10 MB upload cap
MAX_PROMPT_CHARS = 20_000             # truncate resume / JD sent to the LLM
