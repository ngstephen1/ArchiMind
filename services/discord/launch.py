"""Start an isolated OpenClaw profile and the Town bridge."""

import json
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    state = Path(os.environ["ARCHIMIND_DISCORD_STATE"]).resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ.update(
        OPENCLAW_STATE_DIR=str(state),
        OPENCLAW_CONFIG_PATH=str(state / "openclaw.json"),
        ARCHIMIND_BRIDGE_TOKEN=secrets.token_urlsafe(32),
    )
    guild = os.environ["DISCORD_ALLOWED_GUILD_IDS"]
    channel = os.environ["DISCORD_ALLOWED_CHANNEL_IDS"]
    if not all(x.isdecimal() for x in (guild, channel)):
        raise SystemExit("The pilot requires exactly one guild and parent channel.")
    plugin = str(HERE / "plugin")
    config = {
        "gateway": {
            "mode": "local",
            "bind": "loopback",
            "port": 18914,
            "auth": {"mode": "token", "token": secrets.token_urlsafe(32)},
        },
        "channels": {
            "discord": {
                "enabled": True,
                "dmPolicy": "disabled",
                "groupPolicy": "allowlist",
                "allowBots": False,
                "guilds": {
                    guild: {
                        "requireMention": False,
                        "channels": {channel: {"requireMention": False}},
                    }
                },
            }
        },
        "tools": {"deny": ["*"]},
        "commands": {"native": False, "nativeSkills": False, "text": False},
        "plugins": {
            "allow": ["discord", "archimind-discord"],
            "entries": {
                "archimind-discord": {
                    "enabled": True,
                    "hooks": {"allowConversationAccess": True},
                }
            },
            "load": {"paths": [plugin, os.environ["ARCHIMIND_DISCORD_PLUGIN"]]},
        },
        "agents": {"defaults": {"workspace": str(state / "workspace")}},
    }
    os.umask(0o077)
    (state / "openclaw.json").write_text(json.dumps(config))
    bridge = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "services.discord.bridge:app",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ.get("PORT", "8914"),
            "--no-access-log",
        ]
    )
    # The hook talks to a fixed loopback port, which is also the container port.
    gateway_env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "PATH",
            "PORT",
            "HOME",
            "TMPDIR",
            "LANG",
            "DISCORD_BOT_TOKEN",
            "OPENCLAW_STATE_DIR",
            "OPENCLAW_CONFIG_PATH",
            "ARCHIMIND_BRIDGE_TOKEN",
        }
    }
    gateway = None
    slash = None

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        gateway = subprocess.Popen(["openclaw", "gateway", "run"], env=gateway_env)
        slash = subprocess.Popen([sys.executable, "-m", "services.discord.slash"])
        while all(p.poll() is None for p in (bridge, gateway)):
            if slash.poll() is not None:
                # Keep ordinary chat available while the command client reconnects.
                time.sleep(30)
                if bridge.poll() is None and gateway.poll() is None:
                    slash = subprocess.Popen(
                        [sys.executable, "-m", "services.discord.slash"]
                    )
            time.sleep(1)
        raise SystemExit(1)
    finally:
        for process in (bridge, gateway, slash):
            if process and process.poll() is None:
                process.terminate()
        for process in (bridge, gateway, slash):
            if process:
                process.wait(timeout=15)


if __name__ == "__main__":
    main()
