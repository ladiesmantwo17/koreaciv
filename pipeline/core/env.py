"""Secrets from the project's .env file (git-ignored, never packaged). See .env.example."""

import os

from .paths import ROOT


def get(name: str) -> str:
    """The value of `name` from the environment, else from ROOT/.env. Exits with a hint if it is missing."""
    value = os.environ.get(name)
    env_file = ROOT / ".env"
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, val = line.partition("=")
            if sep and key.strip() == name:
                value = val.strip().strip('"').strip("'")
    if not value:
        raise SystemExit(f"{name} is not set: copy .env.example to .env and fill it in")
    return value
