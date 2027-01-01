"""Application version and optional GitHub Releases source for update checks."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from utils.paths import APP_ROOT

load_dotenv(APP_ROOT / ".env")

# Bump for releases; compared to GitHub release tag names (e.g. v1.2.0 or 1.2.0).
CURRENT_VERSION = "0.1.0"

# owner/repo for https://api.github.com/repos/{owner}/{repo}/releases/latest
# Set in .env as GH_EDITOR_RELEASES_REPO=octocat/Hello-World — omit to skip background checks.
GITHUB_RELEASES_REPO = (os.environ.get("GH_EDITOR_RELEASES_REPO") or "").strip() or None
