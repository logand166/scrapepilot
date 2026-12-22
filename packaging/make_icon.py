"""Render the ScrapePilot logo into a multi-size Windows .ico for packaged builds."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SCRAPEPILOT_HOME"] = tempfile.mkdtemp(prefix="sp-icon-home-")

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from scrapepilot.gui.widgets import app_pixmap  # noqa: E402

SIZES = [16, 24, 32, 48, 64, 128, 256]


def main() -> int:
    output = Path(__file__).resolve().parent / "scrapepilot.ico"
    scratch = Path(tempfile.mkdtemp(prefix="sp-icon-"))
    app = QApplication.instance() or QApplication(["make-icon"])
    images: list[Image.Image] = []
    try:
        for size in SIZES:
            target = scratch / f"icon-{size}.png"
            if not app_pixmap(size).save(str(target), "PNG"):
                raise RuntimeError(f"Could not render icon at {size}px")
            images.append(Image.open(target).convert("RGBA"))
        largest = images[-1]
        largest.save(output, format="ICO", sizes=[(size, size) for size in SIZES], append_images=images[:-1])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.rmtree(os.environ["SCRAPEPILOT_HOME"], ignore_errors=True)
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
