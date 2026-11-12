"""Launch the configured ngrok endpoint for the isolated competition demo."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from freight_agent.config import Settings


def main() -> int:
    settings = Settings()
    domain = settings.ngrok_domain.strip()
    if not settings.ngrok_authtoken or not re.fullmatch(r"[A-Za-z0-9.-]+", domain):
        print("Competition tunnel is missing a valid NGROK_AUTHTOKEN or NGROK_DOMAIN.", file=sys.stderr)
        return 2

    candidate = Path.home() / ".local" / "bin" / "ngrok"
    executable = str(candidate) if candidate.is_file() else shutil.which("ngrok")
    if not executable:
        print("ngrok CLI is not installed.", file=sys.stderr)
        return 2

    # ngrok stores its own protected agent config; capture output so the token is
    # never echoed into the LaunchAgent log.
    configured = subprocess.run(
        [executable, "config", "add-authtoken", settings.ngrok_authtoken],
        capture_output=True,
        text=True,
        check=False,
    )
    if configured.returncode:
        print("ngrok authentication setup failed; check the local token configuration.", file=sys.stderr)
        return 1

    os.execv(executable, [executable, "http", "8766", "--url", f"https://{domain}"])
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
