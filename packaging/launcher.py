"""Entry point used by PyInstaller to start the ScrapePilot desktop app.

Running ``ScrapePilot.exe --self-test <url> <output.json>`` exercises the frozen
analyzer, browser automation, SQLite writer, and CSV export without opening a
window. It is used to verify packaged builds.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def _self_test(url: str, output: str) -> int:
    home = Path(tempfile.mkdtemp(prefix="sp-exe-selftest-"))
    os.environ["SCRAPEPILOT_HOME"] = str(home)
    summary: dict[str, object] = {"ok": False}
    try:
        from scrapepilot.config import utc_now
        from scrapepilot.gui import services
        from scrapepilot.models import Destination, Recipe

        analysis = services.analyze(url)
        if not analysis.candidates:
            raise RuntimeError("analyzer found no repeated item groups")
        group = analysis.candidates[0]
        now = utc_now()
        recipe = Recipe(
            name="exe_selftest",
            title=analysis.title or "Self test",
            url=analysis.final_url or url,
            item_selector=group.item_selector,
            fields=group.fields,
            follow_pagination=False,
            max_pages=1,
            table="exe_selftest",
            destination=Destination(type="sqlite", path=str(home / "selftest.db")),
            created_at=now,
            updated_at=now,
        )
        services.save_recipe(recipe)
        stats, updated = services.run_saved_recipe(recipe)
        preview = services.read_recipe_rows(updated)
        csv_rows, csv_path = services.export_recipe(updated, "csv", home / "selftest.csv")
        summary.update(
            {
                "ok": preview.total > 0 and csv_rows == preview.total,
                "title": analysis.title,
                "groups": len(analysis.candidates),
                "item_selector": group.item_selector,
                "fields": [field.name for field in group.fields],
                "pages_attempted": stats.pages_attempted,
                "rows": preview.total,
                "csv_rows": csv_rows,
                "csv_exists": csv_path.is_file(),
            }
        )
    except Exception as exc:  # noqa: BLE001 - report any packaged-runtime failure
        summary["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        shutil.rmtree(home, ignore_errors=True)
    return 0 if summary.get("ok") else 1


def _run_gui() -> int:
    from scrapepilot.gui.app import main

    return main()


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        return _self_test(sys.argv[2], sys.argv[3])
    return _run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
