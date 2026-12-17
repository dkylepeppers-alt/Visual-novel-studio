"""Non-generating checks against CLI sessions owned by the Studio server user."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from fastapi import HTTPException

COMMANDS = {
    "chatgpt": ("codex", "login", "status"),
    "claude": ("claude", "auth", "status"),
    "grok": ("grok", "models"),
}


def cached_codex_models():
    home = Path(os.getenv("CODEX_HOME") or Path.home()/".codex")
    try:
        path = home/"models_cache.json"
        if path.stat().st_size > 8_000_000:
            return []
        rows = json.loads(path.read_bytes())["models"]
        return sorted({row["slug"] for row in rows if isinstance(row, dict)
                       and isinstance(row.get("slug"), str) and row.get("visibility") != "hide"})
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return []


CLAUDE_ALIASES = ["sonnet", "opus", "haiku"]


def cached_claude_models():
    """Model IDs from Claude Code's account catalog cache, newest file first, in catalog order."""
    home = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home()/".claude")
    try:
        files = sorted((p for p in (home/"cache"/"model-catalog").glob("*-cc.json")),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    for path in files:
        try:
            if path.stat().st_size > 8_000_000:
                continue
            rows = json.loads(path.read_bytes())["catalog"]["config"]["models"]
            models = []
            for row in rows:
                model = row.get("id") if isinstance(row, dict) else None
                if (isinstance(model, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", model)
                        and model not in models):
                    models.append(model)
            if models:
                return models
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return []


def cli_environment():
    env = {k:v for k,v in os.environ.items() if k in {
        "HOME","PATH","USER","LANG","TMPDIR","CODEX_HOME","CLAUDE_CONFIG_DIR",
        "XDG_CONFIG_HOME","XDG_DATA_HOME","XDG_CACHE_HOME","XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS","SSL_CERT_FILE","SSL_CERT_DIR","LD_LIBRARY_PATH"}}
    env["NO_COLOR"] = "1"
    return env


def check_account(name):
    command = COMMANDS[name]
    # An API-key login must never be mistaken for a subscription. No user-supplied
    # executable, flags, model IDs or project text enter this command.
    env = cli_environment()
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(command, cwd=folder, env=env, timeout=30,
                                    stdin=subprocess.DEVNULL, capture_output=True)
    except FileNotFoundError:
        raise HTTPException(422, f"{command[0]} is missing from the server PATH.") from None
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(502, f"Could not run {command[0]}. Check the installation and retry.") from None
    if result.returncode:
        raise HTTPException(422, f"Check sign-in for {command[0]} in the server terminal.")
    output = result.stdout.decode(errors="replace")
    if name == "chatgpt":
        report = output + result.stderr.decode(errors="replace")
        if not re.search(r"logged in (?:with|using) chatgpt\b", report, re.I):
            raise HTTPException(422, "Select ChatGPT sign-in in Codex and retry.")
        models = cached_codex_models()
        note = "Codex reports a ChatGPT login. Model suggestions use its local cache."
    elif name == "claude":
        try:
            status = json.loads(output)
        except (ValueError, RecursionError):
            status = None
        if not isinstance(status,dict) or not status.get("loggedIn") or status.get("authMethod") != "claude.ai":
            raise HTTPException(422, "Sign in to Claude Code with your Claude account and retry.")
        models = cached_claude_models()
        if models:
            note = "Claude Code reports an account login. Model suggestions use its local catalog cache."
        else:
            models = CLAUDE_ALIASES
            note = "Claude Code reports an account login. No catalog cache found, so suggestions are CLI aliases."
    else:
        clean = re.sub(r"\x1b\[[0-9;]*m", "", output)
        models = sorted({match.group(0) for line in clean.splitlines()
                         if not re.search("unavailable|disabled|no access|not available", line, re.I)
                         for match in re.finditer(r"\bgrok-[A-Za-z0-9._:/-]+", line)})
        if not models:
            raise HTTPException(422, "No Grok models returned. Check grok login and grok models.")
        note = "Grok CLI returned models. This does not verify generation access."
    return dict(provider=name, models=models, note=note)
