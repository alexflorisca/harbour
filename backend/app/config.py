import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
# Load the whole file into the environment so the Anthropic and AWS SDKs see their keys too.
load_dotenv(ENV_FILE)

# Harbour was called Recall, and its settings were RECALL_ variables. Those still work: each RECALL_ variable stands
# in for its HARBOUR_ name when that isn't set. These are the HARBOUR_ names filled in that way, so they follow a
# RECALL_ value that changes (as tests do) rather than keeping the first one.
_FROM_OLD_NAMES: dict[str, str] = {}


def use_old_names() -> None:
    # A HARBOUR_ name set since (its value no longer the one copied in) is the person's own, and is left alone.
    for name, copied in list(_FROM_OLD_NAMES.items()):
        if os.environ.get(name) != copied:
            del _FROM_OLD_NAMES[name]
        elif f"RECALL_{name[len('HARBOUR_'):]}" not in os.environ:
            del os.environ[name]
            del _FROM_OLD_NAMES[name]
    for old, value in list(os.environ.items()):
        if old.startswith("RECALL_"):
            new = "HARBOUR_" + old[len("RECALL_"):]
            if new not in os.environ or new in _FROM_OLD_NAMES:
                os.environ[new] = value
                _FROM_OLD_NAMES[new] = value


use_old_names()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HARBOUR_", extra="ignore")

    data_dir: Path = Path(__file__).resolve().parent.parent / "data"
    public_url: str = "http://localhost:8000"
    # Lets Claude's phone, web and desktop apps in from the internet, and nobody else: see door.py. For when public_url is
    # opened with `tailscale funnel`.
    open_to_claude: bool = False
    # Where Claude's apps connect from: https://platform.claude.com/docs/en/api/ip-addresses (outbound).
    claude_addresses: list[str] = ["160.79.104.0/21", "153.61.208.0/20"]
    # When set, every API and MCP request must send it as a bearer token.
    app_token: str | None = None
    cors_origins: list[str] = []
    # Extra host names the server answers to when no app token is set (localhost and public_url's host always work).
    allowed_hosts: list[str] = []
    # Largest single file accepted, in MB: uploads, attachments and each file inside an imported zip.
    max_file_mb: int = 1024

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: Path | None = None
    s3_bucket: str | None = None
    s3_prefix: str = "recall/"
    s3_endpoint_url: str | None = None
    s3_region: str | None = None

    ocr_languages: str = "eng"
    # Docling rebuilds headings and tables for display. It never affects search.
    layout: Literal["docling", "off"] = "docling"
    transcription: Literal["local", "off"] = "local"
    whisper_model: str = "small"
    # 1 is greedy decoding, about 1.5x faster than 5 (Whisper's own default) with near-identical transcripts.
    whisper_beam_size: int = 1

    # Titles for untitled items: a small local model, the first sentence ("heuristic"), or off.
    auto_titles: Literal["local", "heuristic", "off"] = "local"
    title_model: str = "Qwen/Qwen2.5-1.5B-Instruct"
    # How spoken commands become tasks and notes: a local model (with the rules as a backup), the rules alone, or off.
    voice_commands: Literal["local", "rules", "off"] = "local"
    # People, places and things items are about, read by the local title model, linking items automatically.
    entities: Literal["local", "off"] = "local"
    # Local model for spoken commands. Empty shares title_model, so only one model is held in memory.
    voice_model: str = ""

    # Meaning-based search with a local embedding model (about 440 MB), alongside keyword search.
    semantic: Literal["local", "off"] = "local"
    embed_model: str = "BAAI/bge-base-en-v1.5"
    # Reorders the top results of longer searches by how well each answers the query.
    rerank: Literal["local", "off"] = "local"
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # A meaning match must score at least this, and be within semantic_margin of the best match for the query.
    semantic_min_score: float = 0.55
    semantic_margin: float = 0.15
    # Meaning matches stop at a drop this big between one score and the next when several weaker ones follow:
    # a clear match and then a run of weaker ones means the run is noise.
    semantic_gap: float = 0.06
    # Items whose meaning is at least this close are checked for near-identical text as possible duplicates.
    duplicate_threshold: float = 0.95

    ai: Literal["auto", "on", "off"] = "auto"
    ai_model: str = "claude-opus-5-5"

    # Email in: messages arriving in this IMAP folder become notes, with attachments. Use an app password.
    imap_host: str | None = None
    imap_port: int = 993
    imap_user: str | None = None
    imap_password: str | None = None
    imap_folder: str = "Harbour"
    # Only mail from these addresses is imported (anyone could email the folder's address); the account's own
    # address is always allowed.
    imap_allowed_senders: list[str] = []
    # Daily database copies kept in data/backups; 0 turns them off.
    local_backups: int = 7

    google_client_id: str | None = None
    google_client_secret: str | None = None
    # Lets Gmail say when an email arrives, for everyone on this server: what scripts/instant-email.sh prints.
    gmail_push_key: str | None = None
    # Outlook: the ID of an app registered with Microsoft. With a secret too, people sign in on Microsoft's own page and
    # come back; without one, they type a code there.
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    # Seals saved passwords and mail sign-ins. Without it, a key is made in the data folder.
    secret_key: str | None = None
    # Turns on accounts: people sign in with Google, each with their own library. This person's library is the
    # data folder itself; people they invite get theirs under data/users.
    owner_email: str | None = None

    @property
    def db_path(self) -> Path:
        from .tenant import data_dir

        return data_dir() / "recall.db"

    @property
    def files_path(self) -> Path:
        from .tenant import current, data_dir

        user = current()
        if self.local_storage_path:
            return self.local_storage_path if user is None or user.owner else self.local_storage_path / "users" / user.id
        return data_dir() / "files"


def _keep_private(path: Path, mode: int) -> None:
    """Close a file or folder to the computer's other users: the library and the sign-ins to Google and banks are
    in the data folder, and keys in .env. Left alone where that isn't possible (a mounted volume, Windows)."""
    try:
        if path.stat().st_mode & 0o077:
            path.chmod(mode)
    except OSError:
        pass


@lru_cache
def get_settings() -> Settings:
    use_old_names()
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    _keep_private(s.data_dir, 0o700)
    # Copies kept of it (.env.old) hold the same keys.
    for path in ENV_FILE.parent.glob(".env*"):
        if path.name != ".env.example" and path.is_file():
            _keep_private(path, 0o600)
    return s
