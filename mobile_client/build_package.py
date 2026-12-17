"""EventHub mobil istemcisi için paketleme ve sürüm derleme yardımcısı (TG-336).

Bu modül Flet içe aktarmaz; standart kütüphane ile bağımsız çalıştırılabilir ``.pyz``
(zipapp) paketi oluşturabilir veya ``flet.cli build`` ile hedef platform (apk/windows)
derlemesini tetikleyebilir. Derleme çıktıları depoya eklenmez.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipapp
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
MOBILE_DIR = REPO_ROOT / "mobile_client"
APP_API_DIR = REPO_ROOT / "app" / "api"

PACKAGE_API_FILES = (
    "events.json",
    "venues.json",
    "seats.json",
    "tickets.json",
    "payments.json",
    "users.json",
)


def build_zipapp(output_path: Optional[Path] = None) -> Path:
    """mobile_client + app/api fallback verilerini tek çalıştırılabilir .pyz paketine toplar."""
    target = (
        Path(output_path)
        if output_path is not None
        else REPO_ROOT / "build" / "eventhub-mobile.pyz"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp_dir:
        staging = Path(tmp_dir) / "pkg"
        shutil.copytree(
            MOBILE_DIR,
            staging / "mobile_client",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        api_dest = staging / "app" / "api"
        api_dest.mkdir(parents=True, exist_ok=True)
        for name in PACKAGE_API_FILES:
            src = APP_API_DIR / name
            if src.exists():
                shutil.copy2(src, api_dest / name)

        (staging / "__main__.py").write_text(
            '"""EventHub mobil paket giriş noktası."""\n\n'
            "import flet as ft\n"
            "from mobile_client.main import main\n\n"
            'if __name__ == "__main__":\n'
            "    ft.run(main)\n",
            encoding="utf-8",
        )
        zipapp.create_archive(staging, target=target, interpreter="/usr/bin/env python3")

    return target


def build_flet_target(target: str, output_dir: Optional[Path] = None) -> int:
    """flet.cli build ile hedef platform (apk, windows, linux, macos, web) derlemesi başlatır."""
    out = Path(output_dir) if output_dir is not None else REPO_ROOT / "build" / target
    out.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "flet.cli",
        "build",
        target,
        str(MOBILE_DIR),
        "--output",
        str(out),
        "--project",
        "eventhub-mobile",
        "--product",
        "EventHub Mobil",
    ]
    completed = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    return int(completed.returncode)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Komut satırı argümanlarını ayrıştırır."""
    parser = argparse.ArgumentParser(description="EventHub Mobil Paketleme Aracı")
    parser.add_argument(
        "--target",
        choices=("zipapp", "apk", "windows", "linux", "macos", "web"),
        default="zipapp",
        help="Hedef paket türü (varsayılan: zipapp)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Çıktı dosyası (zipapp) veya klasörü",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    """Paketleme aracını çalıştırır."""
    args = parse_args(argv)
    if args.target == "zipapp":
        artifact = build_zipapp(output_path=args.output)
        print(f"Paket oluşturuldu: {artifact}")
        return 0
    return build_flet_target(args.target, output_dir=args.output)


if __name__ == "__main__":
    raise SystemExit(main())
