"""Fail fast when $HF_TOKEN cannot publish, before the monthly refresh spends 20 minutes building.

    python tools/check_hf_token.py

The publish step is the last one in the workflow, so an expired token used to surface only there
(2026-11-01 and 2026-11-03: `401 … OAuth token has expired` in `list_repo_refs`). This makes the
same call first, and prints the token's role (never the token) so a read-only one is visible too.
Exits 1 with the reason on any failure.
"""
from __future__ import annotations

import os
import sys

from huggingface_hub import HfApi

REPO = os.environ.get("JLAWCITE_HF_REPO", "yabooung/jp-law-citation-graph")


def main() -> int:
    api = HfApi()
    try:
        who = api.whoami()
        tags = api.list_repo_refs(REPO, repo_type="dataset").tags
    except Exception as e:  # noqa: BLE001 — any failure here means the publish step would fail too
        print(f"[check_hf_token] cannot use HF_TOKEN on {REPO}: {type(e).__name__}: {e}", file=sys.stderr)
        print("[check_hf_token] replace the HF_TOKEN repository secret with a write token for this "
              "dataset (Hugging Face → Settings → Access Tokens), then re-run.", file=sys.stderr)
        return 1
    role = ((who.get("auth") or {}).get("accessToken") or {}).get("role", "unknown")
    print(f"[check_hf_token] ok: {REPO}, {len(tags)} snapshot tags, token role: {role}")
    if role == "read":
        print("[check_hf_token] the token is read-only; publishing needs write access", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
