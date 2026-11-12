"""Install and start isolated demo and ngrok macOS LaunchAgents."""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from freight_agent.config import Settings


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "freight_demo_ui.db"
CSV_PATH = ROOT / "data" / "freight_demo_ui_master.csv"
WORKSPACE_PATH = ROOT / "data" / "freight_demo_ui_workspace"
LABEL_SERVER = "com.freightagent.competition-demo-server"
LABEL_TUNNEL = "com.freightagent.competition-demo-ngrok"


def _launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True, check=False)


def _write_plist(path: Path, value: dict[str, object]) -> None:
    payload = plistlib.dumps(value, fmt=plistlib.FMT_XML, sort_keys=True)
    if path.exists() and path.read_bytes() != payload:
        raise SystemExit(f"Refusing to overwrite a different LaunchAgent: {path.name}")
    if not path.exists():
        path.write_bytes(payload)
        path.chmod(0o600)


def _ensure_loaded(label: str, path: Path, domain: str) -> None:
    check = _launchctl("print", f"{domain}/{label}")
    if check.returncode == 0:
        return
    result = _launchctl("bootstrap", domain, str(path))
    if result.returncode:
        raise SystemExit(f"Could not load LaunchAgent {label}; inspect launchctl locally.")


def _wait_for_local_health() -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8766/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.5)
    raise SystemExit("Demo server did not become healthy on 127.0.0.1:8766.")


def main() -> int:
    settings = Settings()
    if not DB_PATH.is_file() or not CSV_PATH.is_file():
        raise SystemExit("The isolated synthetic demo database and supplier CSV must be seeded first.")
    if not settings.reviewer_username or not settings.reviewer_password:
        raise SystemExit("Set REVIEWER_USERNAME and REVIEWER_PASSWORD in the local .env first.")
    if not settings.ngrok_authtoken or not settings.ngrok_domain:
        raise SystemExit("Set NGROK_AUTHTOKEN and NGROK_DOMAIN in the local .env first.")

    freight = shutil.which("freight")
    ngrok = Path.home() / ".local" / "bin" / "ngrok"
    if not freight or not ngrok.is_file():
        raise SystemExit("Install the freight CLI and ngrok CLI before loading the demo agents.")

    logs = ROOT / "data" / "freight_demo_logs"
    logs.mkdir(parents=True, exist_ok=True)
    agents = Path.home() / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    server_path = agents / f"{LABEL_SERVER}.plist"
    tunnel_path = agents / f"{LABEL_TUNNEL}.plist"
    environment = {
        "DATABASE_URL": f"sqlite:///{DB_PATH}",
        "SUPPLIER_MASTER_CSV_PATH": str(CSV_PATH),
        "WORKSPACE_DIR": str(WORKSPACE_PATH),
        "DEMO_LOGIN_ENABLED": "true",
        "PUBLIC_DEMO_MODE": "true",
        "GMAIL_BACKGROUND_ENABLED": "false",
        "ENABLE_GMAIL_SEND": "false",
        "PYTHONUNBUFFERED": "1",
    }
    common: dict[str, object] = {"RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10}
    server = {
        **common,
        "Label": LABEL_SERVER,
        "ProgramArguments": [freight, "review", "--port", "8766", "--no-open"],
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": environment,
        "StandardOutPath": str(logs / "server.log"),
        "StandardErrorPath": str(logs / "server.log"),
    }
    tunnel = {
        **common,
        "Label": LABEL_TUNNEL,
        "ProgramArguments": [sys.executable, str(ROOT / "scripts" / "run_demo_ngrok.py")],
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"},
        "StandardOutPath": str(logs / "ngrok.log"),
        "StandardErrorPath": str(logs / "ngrok.log"),
    }
    _write_plist(server_path, server)
    _write_plist(tunnel_path, tunnel)

    uid = os.getuid()
    launch_domain = f"gui/{uid}"
    keep_alive = _launchctl("setenv", "OLLAMA_KEEP_ALIVE", "-1")
    if keep_alive.returncode:
        raise SystemExit("Could not set OLLAMA_KEEP_ALIVE in the launchd user environment.")
    _ensure_loaded(LABEL_SERVER, server_path, launch_domain)
    _wait_for_local_health()
    _ensure_loaded(LABEL_TUNNEL, tunnel_path, launch_domain)
    print("Demo server and ngrok tunnel LaunchAgents are loaded; local health check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
