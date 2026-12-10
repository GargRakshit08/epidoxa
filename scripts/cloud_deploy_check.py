"""Check deployment tooling readiness (Cloud Run, Cloudflare, Vercel, GitHub) for Devfolio submission."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    tools = {
        "docker": shutil.which("docker"),
        "gcloud": shutil.which("gcloud"),
        "cf": shutil.which("cf") or shutil.which("cloudflare"),
        "vercel": shutil.which("vercel"),
        "git": shutil.which("git"),
    }
    print("=== Deployment CLI Availability ===")
    for name, path in tools.items():
        print(f"  {name:8s}: {path or 'not installed'}")
    print("\n=== Required Files Check ===")
    for rel in ("Dockerfile", "requirements.txt", "README.md", "outputs/forecasts.json", "outputs/portfolio.json"):
        p = ROOT / rel
        print(f"  {rel:26s}: {'OK' if p.exists() else 'MISSING'}")


if __name__ == "__main__":
    main()
