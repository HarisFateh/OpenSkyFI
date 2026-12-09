"""Publish an exported public package to the Hugging Face Hub as a dataset repository.

Usage:
    openskyfi export runs pkg --channel public
    openskyfi hf-prepare pkg hf_dataset --repo-id HarisFateh/openskyfi-vertiport-atlas
    huggingface-cli login            # once, with a write token
    python huggingface/push_to_hub.py hf_dataset HarisFateh/openskyfi-vertiport-atlas [--private]
"""
import argparse
import json
from pathlib import Path

from huggingface_hub import HfApi


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("repo_id")
    ap.add_argument("--private", action="store_true")
    ap.add_argument("--message", default="Update OpenSkyFI Vertiport Atlas dataset")
    a = ap.parse_args()
    card = (a.folder / "README.md").read_text(encoding="utf-8")
    if "license: other" in card:
        raise SystemExit("Effective licence is not open - refusing to publish (check package_manifest.json).")
    api = HfApi()
    api.create_repo(a.repo_id, repo_type="dataset", private=a.private, exist_ok=True)
    api.upload_folder(folder_path=str(a.folder), repo_id=a.repo_id, repo_type="dataset", commit_message=a.message)
    print(json.dumps({"published": a.repo_id, "private": a.private}))


if __name__ == "__main__":
    main()
