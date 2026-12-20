"""仅本机使用的启动凭据。不会覆盖用户配置。"""

import os
import secrets
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / ".env.accounts"
FIELDS = ("DEFAULT_ADMIN_PASSWORD", "DEMO_DEV_PASSWORD", "DEMO_FIN_PASSWORD")


def init():
    if not FILE.exists():
        with os.fdopen(
            os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as out:
            for key in FIELDS:
                out.write(f"{key}={secrets.token_hex(16)}\n")
    FILE.chmod(0o600)


def credential(name="DEFAULT_ADMIN_PASSWORD"):
    if value := os.getenv(name):
        return value
    if FILE.exists():
        for line in FILE.read_text().splitlines():
            k, _, v = line.partition("=")
            if k == name and v:
                return v
    raise RuntimeError(f"请先运行启动脚本或配置 {name}")


if __name__ == "__main__":
    init()
