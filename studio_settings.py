"""Server-wide Studio preferences. Never embed this file's state in a project."""
from contextlib import contextmanager
import fcntl
from http.client import HTTPSConnection, HTTPException as TransportError
import json
import os
import re
import shutil
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from studio_vault import MAGIC, seal, unseal
from studio_accounts import COMMANDS, check_account
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BUILTINS = {
    "nano": ("https://api.nano-gpt.com/api/v1", "NANOGPT_API_KEY"),
    "spicy": ("https://api.spicyapi.ai/api/v1", "SPICYAPI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
}
CUSTOM = ("custom_text", "custom_image")
NAMES = (*BUILTINS, *CUSTOM)
SEEDREAM = "bytedance/seedream-5.5/"
ASPECTS = ("1:1","2:3","3:2","3:4","4:3","9:16","16:9","4:5","5:4","21:9")
# Phase 6. Checked before any request, in the browser and again on the server. Nothing is truncated.
# references: most input images; bytes: per reference; aspects: None means every Studio aspect; options: extra fields.
LIMITS = {
    "spicy": dict(references=10, bytes=10_000_000, aspects=None, options=True),
    "nano": dict(references=10, bytes=25_000_000, aspects=None, options=False),
    "openai": dict(references=10, bytes=25_000_000, aspects=["1:1","3:2","2:3"], options=False),
    "xai": dict(references=10, bytes=25_000_000, aspects=None, options=False),
    "custom_image": dict(references=10, bytes=25_000_000, aspects=None, options=True),
}
KINDS = {
    "text": {"nano", "spicy", "openai", "anthropic", "xai", "custom_text", "chatgpt", "claude", "grok"},
    "image": {"spicy", "nano", "openai", "xai", "custom_image"},
}
# Providers that publish separate catalogs per model type. Others use /models and are filtered.
CATALOG_PATHS = {("nano", "image"): "/image-models", ("xai", "text"): "/language-models",
                 ("xai", "image"): "/image-generation-models",
                 ("spicy", "text"): "/models?modality=text", ("spicy", "image"): "/models?modality=image"}
# Declared row types that can serve neither text drafting nor image generation.
NEITHER = {"embedding", "embeddings", "audio", "video", "speech", "tts", "stt", "transcription",
           "rerank", "reranker", "moderation"}
# Model IDs treated as image-capable. API connections only; CLIs are text-only.
VISION = (r"(?:^|/)(?:gpt-4o|gpt-4\.1|gpt-5|o[34]|claude-(?:3|sonnet|opus|haiku)|gemini-[23]|grok-(?:[24]|vision)|qwen[^/]*-vl)"
          r"(?:[.:-]|$)")
OPENAI_IMAGE = re.compile(r"(?:^|[/-])(?:dall-e|gpt-image|chatgpt-image)", re.I)
OPENAI_NOT_TEXT = re.compile(r"embed|tts|whisper|transcri|moderation|realtime|audio|speech|sora|dall-e|image"
                             r"|^(?:babbage|davinci)", re.I)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Text(Strict):
    provider: Literal["nano", "spicy", "openai", "anthropic", "xai", "custom_text", "chatgpt", "claude", "grok"] = "nano"
    model: str = Field(default="", max_length=256)
    temperature: float = Field(default=0.5, ge=0, le=2)
    tokens: int = Field(default=4096, ge=1, le=1000000)


class Image(Strict):
    provider: Literal["spicy", "nano", "openai", "xai", "custom_image"] = "spicy"
    model: str = Field(max_length=256)
    aspect: Literal["1:1","2:3","3:2","3:4","4:3","9:16","16:9","4:5","5:4","21:9"]
    resolution: Literal["1k","2k","3k","4k"]


class Defaults(Strict):
    # Phase 11A. The Assistant profile also runs manuscript analysis. `analysis` is the
    # pre-11A profile, kept so older settings files load; nothing reads it now.
    assistant: Text = Text()
    analysis: Text = Text()
    prompts: Text = Text(temperature=0.7)
    prompts_same: bool = True
    analysis_context: int = Field(default=32768, ge=4096, le=2000000)
    analysis_target: int = Field(default=8000, ge=512, le=16000)
    analysis_format: Literal["Auto","Schema","JSON","Prompt"] = "Auto"
    references: Image = Image(model=SEEDREAM+"text-to-image", aspect="3:4", resolution="2k")
    scenes: Image = Image(model=SEEDREAM+"edit", aspect="16:9", resolution="3k")
    face: Literal["head and bare shoulders", "head and shoulders", "close-up"] = "head and bare shoulders"
    figure: Literal["knees up", "waist up", "full length"] = "knees up"
    reference_limit: int = Field(default=10, ge=1, le=10)
    concurrency: int = Field(default=1, ge=1, le=16)
    retries: int = Field(default=0, ge=0, le=10)

    @model_validator(mode="before")
    @classmethod
    def legacy_assistant(cls, data):
        # Settings saved before Phase 11A keep their analysis model for the Assistant and
        # their own prompt-writing profile.
        if isinstance(data, dict) and "assistant" not in data and "analysis" in data:
            data = dict(data, assistant=data["analysis"])
            data.setdefault("prompts_same", False)
        return data


def task_profile(defaults, task):
    """The profile a task runs on. Analysis uses the Assistant profile."""
    if task == "analysis" or (task == "prompts" and defaults.prompts_same):
        return defaults.assistant
    return getattr(defaults, task)



class Settings(Strict):
    revision: int = Field(default=0, ge=0)
    defaults: Defaults = Defaults()
    endpoints: dict[str, str] = {"custom_text": "", "custom_image": ""}
    keys: dict[str, str] = {}

    @field_validator("endpoints")
    @classmethod
    def validate_urls(cls, values):
        if set(values) != set(CUSTOM):
            raise ValueError
        for name, value in values.items():
            if not value:
                continue
            if len(value)>512 or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?(?:/[a-zA-Z0-9._~/-]*)?", value):
                raise ValueError
            parsed = urlsplit(value)
            if not parsed.hostname or parsed.port == 0 or ".." in parsed.path.split("/"):
                raise ValueError
            values[name] = value.rstrip("/")
        return values

    @field_validator("keys")
    @classmethod
    def validate_keys(cls, values):
        if any(k not in NAMES or not re.fullmatch(r"[!-~]{0,4096}", v) for k,v in values.items()):
            raise ValueError
        return values

    @model_validator(mode="after")
    def configured_endpoint(self):
        for task in ("assistant", "prompts", "references", "scenes"):
            name = task_profile(self.defaults, task).provider
            if name in CUSTOM and not self.endpoints[name]:
                raise ValueError
        if any(self.keys.get(name) and not self.endpoints[name] for name in CUSTOM):
            raise ValueError
        return self

    def credentials(self, name):
        if name in BUILTINS:
            base, env = BUILTINS[name]
            if os.getenv(env):
                return base, os.environ[env], "environment"
        else:
            base = self.endpoints[name]
        key = self.keys.get(name)
        return base, key, "saved" if key else "unset"

    def public(self):
        profiles = {}
        for name in NAMES:
            base, _, source = self.credentials(name)
            profiles[name] = dict(base=base, source=source, stored=bool(self.keys.get(name)))
        for name, command in COMMANDS.items():
            # Cheap presence check only. Test connection runs the login check.
            profiles[name] = dict(base="", source="cli" if shutil.which(command[0]) else "missing", stored=False)
        return dict(revision=self.revision, defaults=self.defaults.model_dump(), profiles=profiles, limits=LIMITS,
                    vision=VISION)


class Preferences:
    def __init__(self, home, write):
        self.file = home / "providers.json"
        self.write = write
        with self.lock():
            if self.file.exists():
                self.read(migrate=True)

    @contextmanager
    def lock(self):
        with (self.file.parent / "providers.lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def read(self, migrate=False):
        if not self.file.exists():
            return Settings()
        if self.file.is_symlink() or self.file.stat().st_mode & 0o077:
            raise HTTPException(500, "Check providers.json permissions. Use mode 600.")
        try:
            raw = self.file.read_bytes()
            if raw.startswith(MAGIC):
                return Settings.model_validate_json(unseal(raw))
            if not migrate:
                raise ValueError
            data = json.loads(raw)
            for field in ("session_cents", "project_cents"):
                data.get("defaults", {}).pop(field, None)
            settings = Settings.model_validate(data)
            self.write(self.file, seal(settings.model_dump_json().encode()))
            return settings
        except (ValueError, TypeError, AttributeError, RecursionError):
            raise HTTPException(500, "Invalid server preferences. Check providers.json.") from None

    def update(self, raw):
        # Validate manually so FastAPI never returns an input containing a key.
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"revision","defaults","endpoints","keys"}:
                raise ValueError
            new = Settings.model_validate(data)
        except (ValueError, RecursionError):
            raise HTTPException(422, "Check task values, keys and custom HTTPS base URLs.") from None
        with self.lock():
            old = self.read()
            if new.revision != old.revision:
                raise HTTPException(409, "Settings changed elsewhere. Close and reopen to reload.")
            # Allow unrelated edits on an unconfigured server, including legacy files.
            for task in ("assistant", "prompts"):
                if task == "prompts" and new.defaults.prompts_same:
                    continue
                profile = getattr(new.defaults, task)
                previous = getattr(old.defaults, task)
                activated = task == "prompts" and old.defaults.prompts_same
                if (profile.provider not in COMMANDS and not profile.model.strip()
                        and (activated or profile.provider != previous.provider or previous.model.strip())):
                    raise HTTPException(422, "Enter a model ID for the selected text API.")
            for name in NAMES:
                if name in new.keys:
                    if new.keys[name] and name in BUILTINS and os.getenv(BUILTINS[name][1]):
                        raise HTTPException(409, "An environment key is active. Change it on the server.")
                elif name in CUSTOM and new.endpoints[name] != old.endpoints[name]:
                    # Never forward a saved key to a different endpoint.
                    continue
                elif name in old.keys:
                    new.keys[name] = old.keys[name]
            new.keys = {k:v for k,v in new.keys.items() if v}
            new.revision += 1
            self.write(self.file, seal(new.model_dump_json().encode()))
            return new.public()

    def discover(self, name, revision, kind=None):
        if name not in NAMES and name not in COMMANDS:
            raise HTTPException(404, "Unknown provider.")
        kind = kind or ("text" if name in KINDS["text"] else "image")
        if name not in KINDS.get(kind, ()):
            raise HTTPException(422, f"This provider has no {kind} models.")
        settings = self.read()
        if revision != settings.revision:
            raise HTTPException(409, "Reopen settings before testing the connection.")
        if name in COMMANDS:
            return dict(check_account(name), kind=kind)
        base, key, _ = settings.credentials(name)
        if not base or (not key and name in BUILTINS):
            raise HTTPException(422, "Save the endpoint and provider key before testing.")
        return catalog(name, base, key, kind)


def row_kinds(row):
    """Model types a catalog row declares, or None when its output type is unknown."""
    arch = row.get("architecture") if isinstance(row.get("architecture"), dict) else {}
    out = row.get("output_modalities", arch.get("output_modalities"))
    if not isinstance(out, list):
        # "text+image->image" names inputs and output; a bare "video" or "text" is the output alone.
        modality = row.get("modality", arch.get("modality"))
        out = modality.split("->")[-1].split("+") if isinstance(modality, str) else None
    if isinstance(out, list):
        return {kind for kind in KINDS if kind in out}
    kind = row.get("type")
    kind = kind.lower() if isinstance(kind, str) else None
    if kind in NEITHER:
        return set()
    if kind in ("image", "images", "image-generation", "text-to-image"):
        return {"image"}
    if kind in ("chat", "text", "language", "completion", "llm"):
        return {"text"}
    return None


def matches(name, row, model, kind):
    tasks = row.get("tasks")
    if kind == "text" and isinstance(tasks, list) and "chat" not in tasks:
        return False  # Embedding, rerank and classifier models cannot draft text.
    kinds = row_kinds(row)
    if kinds is not None:
        return kind in kinds
    if name == "openai":
        return bool(OPENAI_IMAGE.search(model)) if kind == "image" else not OPENAI_NOT_TEXT.search(model)
    if name == "anthropic":
        return kind == "text"
    return True  # Custom endpoints without type metadata cannot be told apart.


def catalog(name, base, key, kind="text"):
    """Only GET the configured catalog. Never follow redirects or return upstream errors."""
    url = urlsplit(base)
    headers = {"Accept":"application/json"}
    if name == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    elif key:
        headers["Authorization"] = "Bearer " + key
    connection = HTTPSConnection(url.hostname, url.port, timeout=12)
    try:
        connection.request("GET", url.path + CATALOG_PATHS.get((name, kind), "/models"), headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise HTTPException(502, f"Model listing returned HTTP {response.status}. Check endpoint and access.")
        raw = response.read(8_000_001)
        if len(raw)>8_000_000:
            raise ValueError
        payload = json.loads(raw)
        rows = payload["data"] if "data" in payload else payload
        if isinstance(rows, dict):
            rows = rows.get("items", rows.get("models"))
        if not isinstance(rows, list):
            raise ValueError
        models, contexts = set(), {}
        for row in rows:
            if not isinstance(row,dict):
                continue
            if name=="spicy" and (row.get("enabled") is not True or row.get("available") is not True):
                continue
            model = row.get("model" if name=="spicy" else "id")
            if (isinstance(model,str) and 0<len(model)<=256 and model.isprintable() and not (key and key in model)
                    and matches(name, row, model, kind)):
                models.add(model)
                size = row.get("context_length", row.get("context_window"))
                if kind == "text" and type(size) is int and 4096 <= size <= 2000000:
                    contexts[model] = size
        return {**({"contexts": contexts} if contexts else {}), "models": sorted(models), "provider": name, "kind": kind,
                "note": "Catalog reached. A public listing does not verify billing or generation access."}
    except (OSError, TransportError, ValueError, TypeError, RecursionError):
        raise HTTPException(502, "Could not read model list. Check HTTPS, network and provider format.") from None
    finally:
        connection.close()
