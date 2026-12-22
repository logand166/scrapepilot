# ScrapePilot

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-lightgrey.svg)

A friendly desktop app and command-line web scraper for Windows. Point it at a public listing page, pick the repeated items you want, preview them, and save them to SQLite, PostgreSQL, or MySQL - without writing CSS or XPath selectors by hand.

ScrapePilot is a working demo (version 0.1.0) built with Python 3.12, Playwright, PySide6, Typer/Rich, questionary, Pydantic, and SQLAlchemy. Everything runs locally on your PC; no AI service or external account is involved. The desktop app and the CLI share the same engine, recipes, and database connections.

## Contents

- [What is ScrapePilot?](#what-is-scrapepilot)
- [Features](#features)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Desktop app](#desktop-app)
  - [Getting around](#getting-around)
  - [Creating a scrape](#creating-a-scrape)
  - [Recipes, data, and exports](#recipes-data-and-exports)
  - [Connections and help](#connections-and-help)
  - [Building a standalone EXE](#building-a-standalone-exe)
- [Usage](#usage)
  - [The new wizard](#the-new-wizard)
  - [Running a recipe again](#running-a-recipe-again)
  - [Exporting data](#exporting-data)
  - [Managing recipes](#managing-recipes)
  - [Managing database connections](#managing-database-connections)
- [Command reference](#command-reference)
- [Saving data and reruns](#saving-data-and-reruns)
- [Where things are stored](#where-things-are-stored)
- [How it works](#how-it-works)
- [Recipe file format](#recipe-file-format)
- [Supported sites and limitations](#supported-sites-and-limitations)
- [Verified behavior](#verified-behavior)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Responsible use](#responsible-use)
- [License](#license)

## What is ScrapePilot?

ScrapePilot turns a public web page that shows a list of similar things (products, quotes, articles, search results, and so on) into rows in a database table:

1. It opens the page in a real browser (Microsoft Edge, or Playwright's Chromium as a fallback), so JavaScript-rendered pages work.
2. It looks for repeated item groups and the fields inside each item (text, links, image URLs, prices).
3. It previews the first items and asks you which group and columns you want.
4. It saves your answers as a reusable **recipe** (a small JSON file) and stores the scraped rows in the database you choose.
5. You can rerun the recipe later, and export its table to CSV or JSON.

No selectors are written by hand. Recipes are saved automatically, so a scrape can be repeated with a single command.

## Features

- **Desktop app included** - a polished PySide6 workspace with a dark navigation sidebar and light cards: visual wizard, recipe manager with table preview and exports, connection editor, and an in-app help page. The CLI stays available alongside it.
- **Guided wizard** - analyze a URL, pick a repeated item group, preview the rows, choose columns, confirm pagination, pick a destination, and run - from the terminal (`new`) or the desktop app.
- **Deterministic analyzer (no AI)** - scores repeated sibling structures and ignores navigation, headers, footers, sidebars, and similar page chrome.
- **Smart selectors** - prefers stable attributes and short class names over long class chains, so incidental classes that a site adds or removes between visits (for example Amazon's `gsx-ies-anchor`) do not break a saved recipe.
- **Marketplace-aware extraction** - sponsored/ad cards that share the item structure but carry a marker class (for example Amazon's `AdHolder`) are left out with a `:not(...)` clause, and struck-through old prices are ranked below the current price.
- **Pagination** - detects `rel="next"`, Next/Previous-style links, and numbered pagination controls, and follows up to a page limit you choose.
- **Duplicate-safe writes** - each row has a stable `_row_key`. Reruns either update existing rows (`upsert`, default) or keep them unchanged and only insert new ones (`append`).
- **Canonical item URLs** - product links are normalized for row identity (tracking parameters, `ref=` path segments, and slug/query variants of `/dp/<ID>` or `/gp/product/<ID>` collapse to one URL), so reruns update the same row instead of duplicating it.
- **Three databases** - SQLite (zero setup, the default), PostgreSQL, and MySQL through SQLAlchemy Core.
- **Secure password storage** - PostgreSQL/MySQL passwords go to **Windows Credential Manager** via `keyring`; they never touch JSON files, recipes, exports, or logs.
- **Exports** - CSV (UTF-8 with BOM, ready for Excel) and JSON.
- **Polite by design** - respects `robots.txt` with an RFC 9309-style parser, identifies itself as `ScrapePilot`, and waits at least 1 second between pages.
- **Clear errors** - readable messages instead of stack traces, and an exit code of 1 when a run ends with warnings or errors.

## Requirements

- Windows 10 or 11
- Python 3.12 (64-bit) with the `py` launcher
- Microsoft Edge (already on most Windows PCs). If Edge is missing, ScrapePilot falls back to Playwright's Chromium after you run `.venv\Scripts\python.exe -m playwright install chromium`
- Internet access for the websites you scrape; Python packages are installed by `setup.cmd`

## Quick start

Clone the repository (or download and extract the ZIP), then run the setup script once. It creates a local virtual environment in `.venv`, installs ScrapePilot in editable mode, and puts a `scrapepilot` command in it.

```bat
git clone https://github.com/logand166/scrapepilot.git
cd scrapepilot
setup.cmd
```

Then try the built-in demo shop and follow the wizard:

```bat
scrapepilot.cmd new https://books.toscrape.com/
```

`scrapepilot.cmd` finds its own virtual environment, so you can call it by full path from any folder (or add the project folder to `PATH`). The default SQLite database lives in `%LOCALAPPDATA%\ScrapePilot\scrapepilot.db`, and default exports are written to `.\exports\` inside the folder you ran the command from.

Other easy public pages to try:

```bat
scrapepilot.cmd new https://quotes.toscrape.com/
scrapepilot.cmd new https://news.ycombinator.com/
```

Add `--headed` to any `new` or `run` command to watch what the browser is doing.

Prefer a window? After setup, launch the desktop app:

```bat
scrapepilot_gui.cmd
```

or `scrapepilot.cmd gui`. See [Desktop app](#desktop-app) below.

## Desktop app

The desktop app is a native PySide6 window (no Electron, no browser tab) that uses the same analyzer, runner, recipes, exports, and connections as the CLI. Launch it with `scrapepilot_gui.cmd`, `scrapepilot.cmd gui`, or `.venv\Scripts\scrapepilot-gui.exe`. The first launch takes a few seconds while Qt loads.

![ScrapePilot desktop app - Home](docs/screenshots/home.png)

| New scrape | Recipes |
| --- | --- |
| ![New scrape wizard](docs/screenshots/new-scrape.png) | ![Recipes manager](docs/screenshots/recipes.png) |

### Getting around

- **Home** - counts of saved recipes and database connections, your recent recipes with one-click **Open** buttons, a four-step quick start, and a privacy reminder.
- **New scrape** - the three-step visual wizard for turning a public listing page into a saved recipe and a scraped table.
- **Recipes** - search saved recipes, inspect fields, run a recipe with live progress, preview stored rows, export CSV/JSON, copy the recipe JSON, or delete the recipe file.
- **Connections** - add, edit, test, and remove PostgreSQL/MySQL connections; passwords go to Windows Credential Manager.
- **Help & safety** - what ScrapePilot is good for, what it deliberately does not do, tips for reliable recipes, where data lives (with an **Open data folder** button), and a link to the GitHub repository.

The slim status bar at the bottom shows what is happening right now and reminds you that ScrapePilot is local-first (no accounts, no telemetry). Long operations (page analysis, scraping, exports, server tests, table previews) run on background threads, so the window stays responsive; it will not close while a task is still running.

### Creating a scrape

1. **Source page** - paste a public listing URL and press **Analyze page**. Tick **Show the browser window while working** if a page loads slowly or you want to watch. The detected page title and URL appear once analysis finishes.
2. **Choose items, columns & pages** - pick the repeated item group from the detected groups table, uncheck any columns you do not need, and watch the live preview update. If a Next link was found you can follow pagination and set the maximum number of pages; otherwise only the current page is scraped.
3. **Destination & run** - choose the local SQLite database (the default path is shown and **Browse...** picks another file) or a saved PostgreSQL/MySQL connection. Edit the table and recipe names, then press **Save recipe & start scrape**. The recipe is saved before scraping starts, the console shows per-page counts, and the summary offers **Export CSV**, **Export JSON**, and **Open recipe**. If a recipe with the same name exists, you are asked before overwriting it.

### Recipes, data, and exports

- The left side lists recipes with column count, page limit, and last run time; use the search box to filter.
- The right side shows the recipe's URL, table, destination, columns, pagination, default write mode, and last run time.
- **Run** sets max pages, write mode (upsert or append), and the optional browser window, then runs the recipe with a live console, progress indicator, and summary cards.
- **Fields** shows every column, its type, attribute, and CSS selector.
- **Data** lazily loads the first 100 rows from the recipe's table with a row count; **Refresh** reloads it after a run.
- **JSON** shows the stored recipe file; **Copy JSON** puts it on the clipboard.
- **Export CSV** / **Export JSON** open a save dialog (defaulting to `.\exports\<recipe>_<timestamp>.<format>`) and export the recipe's table without internal `_` columns.
- **Delete** removes only the recipe file; rows already saved in the database stay.

### Connections and help

- **Add connection** opens a dialog with name, type (PostgreSQL or MySQL), host, port (defaults 5432/3306), database, user, password with a show/hide button, and SSL mode for PostgreSQL. Fields are validated locally, then the server is tested in the background before the connection and password are saved. **Edit** keeps the connection name fixed so existing recipes keep working.
- The connections table shows each server, user, and whether its password is `saved`, `missing`, or `unknown` - never the password itself.
- **Help & safety** explains the intended use (public listing pages), the deliberate limits (no login-protected pages, CAPTCHA/anti-bot bypass, infinite scroll, detail-page crawling, scheduling, or AI extraction), recipe tips, storage locations, and app version.

### Building a standalone EXE

To build a single-file `dist\ScrapePilot.exe` that runs without Python installed:

```bat
build_exe.cmd
```

The build script installs PyInstaller and Pillow into `.venv` if needed, renders the multi-size application icon from the app's own logo tile (`packaging\scrapepilot.ico`), and compiles `packaging\ScrapePilot.spec`. The EXE bundles Python, PySide6, Playwright's driver, SQLAlchemy, and the database drivers; it uses Microsoft Edge on the target PC and stores data in `%LOCALAPPDATA%\ScrapePilot` just like the source version. Build folders (`dist\`, `build\`) are git-ignored, and the launcher exposes a diagnostic `--self-test <url> <output.json>` mode that analyzes a page, runs a sample recipe, and writes a JSON summary without opening a window.

## Usage

### The new wizard

`scrapepilot new URL` walks through these steps:

1. **Analyze** - checks `robots.txt`, opens the page headlessly, waits briefly for JavaScript-rendered content, and lists the repeated item groups it found (item count, detected fields, an example item).
2. **Choose a group** - asks which group to scrape. The first suggestion (highest ranked) is usually right.
3. **Preview and choose columns** - shows the first three items and asks `Use all N detected fields?` (default Yes). If you answer No, a checklist lets you keep only the columns you want (space toggles, Enter confirms).
4. **Pagination** - if a likely Next link was found, shows it and asks whether to follow pagination (default Yes), then asks for the maximum number of pages (default 3, allowed 1-100). If you choose 1 page, pagination is turned off for the recipe.
5. **Destination** - asks where to save the data: SQLite (default, no setup needed) or a saved PostgreSQL/MySQL connection. For SQLite it suggests `%LOCALAPPDATA%\ScrapePilot\scrapepilot.db` and lets you type another path.
6. **Table and recipe name** - suggests a table name from the domain (for example `books_toscrape`; local or IP pages use the page path) and a recipe name (defaults to the table name). You can type your own; names are normalized to lowercase letters, digits, and underscores. If a recipe with that name already exists, you are asked before it is overwritten.
7. **Save and run** - checks the destination, saves the recipe first, and then scrapes immediately with per-page progress and a summary table.

Each page line looks like:

```text
Page 1: 20 found -> 20 new, 0 updated, 0 already there, 0 duplicate(s) skipped
```

At the end, the summary shows the recipe, destination, table, mode, pages scraped, rows found/new/updated/already there/duplicates skipped, and whether more pages are available. If a later page fails, earlier pages stay saved and the recipe remains available for reruns.

### Running a recipe again

```bat
scrapepilot.cmd run books_toscrape
scrapepilot.cmd run books_toscrape --pages 2
scrapepilot.cmd run books_toscrape --mode append
scrapepilot.cmd run books_toscrape --pages 5 --mode upsert --headed
```

- `--pages N` (`-p N`, 1-100) overrides the recipe's saved page limit for this run. If the recipe had pagination turned off and you pass `--pages` greater than 1, ScrapePilot looks for a Next link during the run.
- `--mode upsert|append` overrides the recipe's saved mode for this run only. `upsert` (default) updates rows with the same key and inserts new ones; `append` leaves existing rows untouched and only inserts new ones.
- `--headed` shows the browser window.
- The command exits with code `1` if the run recorded errors (for example, a later page failed or was blocked); rows saved before the problem remain in the table.

### Exporting data

```bat
scrapepilot.cmd export books_toscrape
scrapepilot.cmd export books_toscrape -f json -o books.json
scrapepilot.cmd export books_toscrape --format csv --output .\my_exports\books.csv
scrapepilot.cmd export books_toscrape -f csv --include-metadata
```

- Default format is CSV; default output is `.\exports\<recipe>_<timestamp>.<format>` in the current folder.
- CSV is UTF-8 with a BOM so Excel opens accents and non-Latin text correctly. JSON is UTF-8 and contains an array of row objects.
- Internal columns that start with `_` are excluded unless you pass `--include-metadata`.
- `export` reads the table from the destination stored in the recipe (SQLite file or saved server connection).

### Managing recipes

```bat
scrapepilot.cmd recipes list
scrapepilot.cmd recipes show books_toscrape
scrapepilot.cmd recipes delete books_toscrape
scrapepilot.cmd recipes delete books_toscrape --yes
```

- `recipes list` shows each recipe's name, page, field count, table, page limit, and last run time.
- `recipes show` prints the full JSON definition.
- `recipes delete` removes only the recipe file; rows already saved in the database are kept.
- Recipe names must match `[a-z0-9][a-z0-9_]{0,39}`; table and field names must be lowercase identifiers like `[a-z_][a-z0-9_]*`.

### Managing database connections

Save a connection once, then choose it in the `new` wizard whenever you create a recipe.

```bat
scrapepilot.cmd connections add --name warehouse --type postgresql --host localhost --database analytics --user scraper
scrapepilot.cmd connections add --name shop --type mysql --host 127.0.0.1 --database shop --user root
scrapepilot.cmd connections list
scrapepilot.cmd connections test warehouse
scrapepilot.cmd connections remove shop
```

- `--type` accepts `postgresql` (aliases `postgres`, `pg`) or `mysql` (alias `mariadb`).
- Default ports are 5432 for PostgreSQL and 3306 for MySQL; pass `--port` to change them.
- PostgreSQL accepts `--sslmode disable|prefer|require|verify-ca|verify-full`.
- Pass `--overwrite` to replace a saved connection with the same name.
- The password prompt hides what you type. ScrapePilot first runs `SELECT 1` against the server; if that fails, the connection is not saved.
- Passwords are stored in **Windows Credential Manager** through `keyring` under the service name `scrapepilot`. They are never written to `connections.json`, recipe files, exports, or logs.
- Non-secret connection details (name, type, host, port, database, user, sslmode) live in `%LOCALAPPDATA%\ScrapePilot\connections.json`.
- `connections list` shows whether each password is `saved` or `missing` (never the password itself).
- `connections remove` deletes the connection and its stored password; existing database tables are untouched.
- Drivers bundled with ScrapePilot: `psycopg` (PostgreSQL) and `PyMySQL` (MySQL).

To move an existing recipe to a server database, run `new` again and choose the saved connection, or edit the `"destination"` object in the recipe JSON: use `{"type": "connection", "name": "warehouse"}` instead of `{"type": "sqlite", "path": "..."}`.

## Command reference

Run all commands through `scrapepilot.cmd` on Windows (or `.venv\Scripts\scrapepilot.exe` directly). Every command supports `--help`, for example `scrapepilot.cmd run --help`.

| Command | What it does |
| --- | --- |
| `scrapepilot new URL [--headed]` | Guided wizard: analyze the page, preview, save a reusable recipe, and scrape. |
| `scrapepilot run NAME [--pages N] [--mode upsert\|append] [--headed]` | Run a saved recipe again and save fresh data to its configured database. |
| `scrapepilot export NAME [--format csv\|json] [--output PATH] [--include-metadata]` | Export the recipe's table. Defaults to CSV in `.\exports\<recipe>_<time>.<format>`. |
| `scrapepilot recipes list` | List saved recipes. |
| `scrapepilot recipes show NAME` | Print a recipe's full JSON definition. |
| `scrapepilot recipes delete NAME [--yes]` | Delete the recipe file. Rows already in the database are kept. |
| `scrapepilot connections add --name ... --type postgresql\|mysql --host ... --database ... --user ... [--port ...] [--sslmode ...] [--overwrite]` | Test and save a PostgreSQL or MySQL connection. The password is asked for without echo. |
| `scrapepilot connections list` | List saved connections and whether each password is stored (never shows passwords). |
| `scrapepilot connections test NAME` | Open a saved connection with its stored password. |
| `scrapepilot connections remove NAME [--yes]` | Remove a saved connection and its password. Database tables are untouched. |
| `scrapepilot gui` | Open the desktop app. `scrapepilot_gui.cmd` is a shortcut for this. |
| `scrapepilot version` | Print the version. |

Short options: `run -p N`, `export -f csv|json`, `export -o PATH`, `recipes delete -y`, `connections add -n NAME -t TYPE -d DATABASE -u USER`, `connections remove -y`.

If you prefer not to use the wrapper, run ScrapePilot directly:

```bat
.venv\Scripts\scrapepilot.exe --help
.venv\Scripts\scrapepilot-gui.exe
.venv\Scripts\python.exe -m scrapepilot --help
.venv\Scripts\python.exe -m scrapepilot.gui
```

## Saving data and reruns

### SQLite (default)

No setup is needed. The wizard suggests `%LOCALAPPDATA%\ScrapePilot\scrapepilot.db`; you can type another path at the prompt. SQLite stores everything in one file you can copy, back up, or open with any SQLite tool.

### Tables and columns

Each scraped field becomes a `TEXT` column named after the field, with values trimmed and stored as text. Five bookkeeping columns are added to every table:

| Column | Meaning |
| --- | --- |
| `_row_key` | Primary key: SHA-256 hash used to detect duplicates across runs. |
| `_page_url` | URL of the listing page where the row was found. |
| `_item_url` | Canonicalized URL of the item (when the item has a URL field; otherwise the page URL). The original link stays unchanged in the `link` column. |
| `_scraped_at` | UTC timestamp when the row was extracted. |
| `_job_id` | Identifier of the run that last touched the row. |

### Row identity and reruns

- Every row gets a stable `_row_key`: a SHA-256 hash of the canonical item URL if the group has a URL field, otherwise of the page URL plus the canonical field values.
- **upsert mode** (default): rows whose key already exists are updated in place; new rows are inserted. Running the same recipe twice does not duplicate rows.
- **append mode** (`run NAME --mode append`): rows whose key already exists are left untouched and counted as "already there"; only new rows are inserted.
- Duplicate keys found within the same page or run are skipped (the first occurrence wins) and reported as "duplicate(s) skipped".
- Writes happen page by page inside a transaction, so data from earlier pages is kept if a later page fails.
- If a recipe is changed to include a new field, the next run adds the missing column to the existing table. Tables that exist but lack `_row_key` are refused, so ScrapePilot will not write into an unrelated table.

### Canonical item URLs

`_item_url` is produced by `canonicalize_item_url()` in `src/scrapepilot/models.py`:

- Drops URL fragments and common tracking parameters (`utm_*`, `gclid`, `fbclid`, `msclkid`, `mc_*`, `ref`, `_encoding`, `qid`, `sr`, `dib`, `dib_tag`, `spc`, `pd_rd_*`, `pf_rd_*`, and similar) and sorts the remaining query parameters.
- Removes inline `/ref=...` path segments such as Amazon's `/ref=sr_1_5`.
- Normalizes product links that contain `/dp/<id>` or `/gp/product/<id>` to `<scheme>://<host>/dp/<id>`, because the slug, locale prefix, and tracking query of such links can change between visits for the same product.
- Keeps other URLs without tracking noise, so reruns of normal sites still match the same rows.

## Where things are stored

| Item | Location |
| --- | --- |
| App data folder | `%LOCALAPPDATA%\ScrapePilot` (override with the `SCRAPEPILOT_HOME` environment variable) |
| Recipes | `%LOCALAPPDATA%\ScrapePilot\recipes\<name>.json` |
| Default SQLite database | `%LOCALAPPDATA%\ScrapePilot\scrapepilot.db` |
| Non-secret connection settings | `%LOCALAPPDATA%\ScrapePilot\connections.json` |
| Server passwords | Windows Credential Manager (service `scrapepilot`) |
| Technical log | `%LOCALAPPDATA%\ScrapePilot\logs\scrapepilot.log` |
| Default exports | `.\exports\` inside the folder you ran the command from |

Nothing in the app data folder is needed to run ScrapePilot from a fresh clone except your recipes and connections; secrets never live in the repository.

## How it works

- A Playwright browser (Microsoft Edge first, Chromium as fallback) loads the page with a 1366x900 viewport so JavaScript-rendered listings and layout-dependent detectors work. Fonts and media are skipped to save bandwidth; the page is given up to 4 seconds to reach network idle plus a short settle delay.
- A deterministic DOM analyzer in `src/scrapepilot/engine/dom_analyzer.js` scores repeated sibling structures, ignores navigation, headers, footers, sidebars, and footer-like chrome, and derives a selector for each item and for each field (text, link, image). No AI or external service is involved.
- Item selectors prefer explicit attributes (for example `data-component-type`, `itemprop`, `data-testid`) and short class combinations over long class chains. For each candidate, ScrapePilot prefers an exact match and, when the candidate also matches unrelated cards, narrows it with a `:not(.marker)` exclusion such as `:not(.AdHolder)`.
- Field selectors are scored for stability (semantic class names beat presentation/utility classes) and coverage: the simplest selector that fills the field for at least 90% of the group's items wins, with a positional `:scope > ...` path kept as a last resort.
- Price detection recognizes currency patterns and price-related class context, prefers the current price inside `.a-price` over struck-through old prices (`data-a-strike`, `.a-text-price`, old/was/regular classes), and avoids `aria-hidden="true"` duplicates.
- Pagination is detected from `rel="next"`, Next/Previous-style link text, and numbered pagination controls.
- Before every page is fetched, `robots.txt` is checked with the `ScrapePilot` user agent using an RFC 9309-style parser: the most specific user-agent group wins (a specific `ScrapePilot` group replaces `*`), the longest matching rule wins, `Allow` wins ties, and `*`/`$` wildcards and percent-encoding are handled. A missing, unreachable, or 4xx `robots.txt` is treated leniently and the page is allowed.
- Pages are requested at least 1 second apart, and already-visited URLs are not fetched twice in the same run.
- Fields are extracted with the browser's own CSS selector engine, trimmed, and stored as text.

## Recipe file format

Recipes are plain JSON files in `%LOCALAPPDATA%\ScrapePilot\recipes\<name>.json` and are validated with Pydantic when loaded. Illustrative example (your selectors and paths will differ):

```json
{
  "version": 1,
  "name": "books_toscrape",
  "title": "All products | Books to Scrape - Sandbox",
  "url": "https://books.toscrape.com/",
  "item_selector": "article.product_pod",
  "fields": [
    { "name": "link", "selector": "h3 > a", "attr": "href", "type": "url" },
    { "name": "image_url", "selector": "img.thumbnail", "attr": "image", "type": "image" },
    { "name": "title", "selector": "h3", "attr": "text", "type": "text" },
    { "name": "price", "selector": "p.price_color", "attr": "text", "type": "text" }
  ],
  "follow_pagination": true,
  "max_pages": 3,
  "table": "books_toscrape",
  "destination": {
    "type": "sqlite",
    "path": "C:\\Users\\<you>\\AppData\\Local\\ScrapePilot\\scrapepilot.db"
  },
  "mode": "upsert",
  "created_at": "2026-12-18T12:00:00+00:00",
  "updated_at": "2026-12-18T12:05:00+00:00",
  "last_run_at": "2026-12-18T12:05:00+00:00"
}
```

Key points:

- `fields[].attr` is `text`, `href`, `src`/`image` (image URL), or another attribute the analyzer detected; `type` is `text`, `url`, or `image`.
- `destination` is either `{"type": "sqlite", "path": "..."}` or `{"type": "connection", "name": "warehouse"}`.
- `follow_pagination` and `max_pages` (1-100) control the page limit; `mode` is `upsert` or `append`.
- Recipes are created by the wizard; you can inspect them with `recipes show`, copy the JSON file under a new name to duplicate a scrape, or edit `destination`, `mode`, or `max_pages` carefully.

## Supported sites and limitations

ScrapePilot is designed for **public listing pages** with repeated items and an optional Next link. It works best on category pages, search results, and index pages.

Verified on:

- `books.toscrape.com` - full wizard run, multiple pages, reruns in both modes, CSV/JSON exports.
- `quotes.toscrape.com` and `news.ycombinator.com` - analysis, group detection, field detection, and Next link detection.
- Amazon Egypt search results (`amazon.eg`, hoodies search URL) - 48 organic products per page, 2 pages scraped in one run (96 rows, 0 empty fields), sponsored cards excluded, current prices preferred over struck-through prices, canonical `https://www.amazon.eg/dp/<ASIN>` identity URLs, and page 2 allowed by `robots.txt`.
- Local static fixture website in `tests/fixtures/site` - automated end-to-end runner, pagination failure, robots, and storage tests.

Limitations of this demo:

- Public listing pages only. Logged-in areas, CAPTCHA/verification pages, anti-bot circumvention, and paywalled content are out of scope. Some sites may still show a CAPTCHA or a different layout to automated browsers; ScrapePilot will report an error instead of bypassing it.
- No detail-page crawling, infinite scroll handling, scheduling, or AI-assisted extraction.
- Pages that need clicks, filters, or tabs to reveal data are not supported - ScrapePilot scrapes the URL exactly as given.
- The analyzer picks repeated item groups on one page at a time. If a site's layout changes, create a fresh recipe with `new`.
- Image fields store image URLs; image files are not downloaded.
- A page disallowed by `robots.txt` stops the run. Pages are not fetched after a later-page failure; pages already saved remain in the table.
- Custom user-defined fields or hand-written selectors are not editable from the CLI in this version. Recipes are plain JSON and may be inspected or adjusted carefully.
- Marketplace result order and prices can change between visits, so reruns may add newly listed items or update existing prices even when the layout is unchanged.
- SQLite and exports are verified end to end by automated tests on this machine. PostgreSQL and MySQL URL building, password handling, and table DDL are unit-tested, but live server connections were not exercised here because no server was available. Run `scrapepilot.cmd connections test <name>` after adding yours.

Tips for good results:

- Start with a public category, search, or index page rather than a home page full of unrelated sections.
- Pick the top-ranked group first; it usually has the most consistent repeated items.
- Use `--headed` when you want to see whether a page loads slowly, shows a CAPTCHA, or needs interaction.
- Keep page counts small and scrape responsibly.
- If a saved recipe later reports no matching items, re-run `scrapepilot.cmd new <url>` to build a fresh recipe for the current layout.

## Verified behavior

- Automated test suite: **118 tests passing** (`pytest`), covering analyzer/extractor, robots parser, URL canonicalization, prompt parsing, recipes, storage/upsert/append/exports, connections/keyring, CLI, browser-backed runner tests against the local fixture site, and offscreen Qt GUI tests (window navigation, wizard analysis/run flow, recipes preview/export/run/delete, connection dialog validation and edit flows, connections page, theme/icons, and GUI service helpers).
- Linting and formatting: `ruff check src tests` and `ruff format --check src tests` pass.
- GUI end-to-end check: the visual wizard analyzed the local fixture site through Edge, saved a recipe, scraped 6 rows into SQLite, displayed them in the Data tab, and exported them; the packaged `scrapepilot_gui.cmd` launcher was smoke-tested as well.
- Standalone EXE check: `build_exe.cmd` produced `dist\ScrapePilot.exe` and its `--self-test` mode analyzed the fixture site, scraped 6 rows into SQLite, read them back, and exported CSV successfully from the frozen bundle.
- Live end-to-end checks were run against `books.toscrape.com` (multiple pages, reruns, CSV/JSON export) and the Amazon Egypt search results URL described above.
- Not exercised live in this environment: real PostgreSQL and MySQL servers (unit tests and URL/DDL construction only).

## Troubleshooting

- **"Could not start Microsoft Edge or Chromium"** - install the bundled Chromium with `.venv\Scripts\python.exe -m playwright install chromium`.
- **"Could not connect to ..."** - check the host, port, database name, user, password, and whether the server accepts connections from this PC. Trusted local servers need no `--sslmode`.
- **"robots.txt ... does not allow"** - the site's rules forbid automated fetching of that page. Pick another public page or site.
- **"No items matched the saved selectors"** - the site layout changed. Run `scrapepilot.cmd new <url>` to make a fresh recipe.
- **"No repeated item groups were found on this page"** - the page is not a listing page, loads content only after interaction, or is showing a block/CAPTCHA page. Try a public listing URL or open it with `--headed` (CLI) / the browser checkbox (desktop app) to inspect.
- **"Recipe ... already exists"** - choose another recipe name or confirm overwrite in the wizard.
- **The desktop app does not open** - run `scrapepilot.cmd gui` in a terminal to see the error, then reinstall dependencies with `.venv\Scripts\python.exe -m pip install -e .`. `setup.cmd` installs PySide6-Essentials automatically.
- **`scrapepilot.cmd` is not recognized** - run it from this folder or use the full path to `scrapepilot.cmd`.
- **Strange characters in a terminal** - the CLI replaces characters the current code page cannot print; exports and databases always keep full UTF-8 text.
- **`setup.cmd` fails** - make sure Python 3.12 is installed and the `py -3.12 --version` command works in a new terminal.
- **Run ended with exit code 1** - check the summary and error lines; earlier pages remain saved and the recipe can be rerun.

## Development

```bat
git clone https://github.com/logand166/scrapepilot.git
cd scrapepilot
setup.cmd
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\ruff.exe check src tests
.venv\Scripts\ruff.exe format --check src tests
.venv\Scripts\python.exe -m pytest
```

The test suite uses a local static fixture website (`tests/fixtures/site`) and does not depend on external websites. Browser-backed tests need Edge or Playwright Chromium.

Project layout:

```text
src/scrapepilot/
  cli.py            Typer commands
  wizard.py         interactive `new` flow
  prompts.py        questionary wrappers
  ui.py             Rich tables, summaries, error boundary
  engine/           Playwright browser wrapper, robots.txt checker, DOM analyzer
    browser.py      Edge/Chromium session, JS bridge
    dom_analyzer.js group/field/pagination detection and extraction
    robots.py       RFC 9309-style robots.txt rules and checker
    analyzer.py     high-level page analysis
  models.py         Pydantic models and URL/identifier helpers
  recipes.py        JSON recipe store
  connections.py    server connections and Windows Credential Manager
  storage.py        schema management, upsert/append writes, CSV/JSON export
  runner.py         pagination loop and per-page persistence
  config.py         paths, constants, logging
  gui/              PySide6 desktop app
    app.py          QApplication bootstrap and entry point
    main_window.py  sidebar shell, pages, status bar
    pages/          Home, New scrape, Recipes, Connections, Help & safety
    services.py     GUI backend wrapper around the engine
    widgets.py      shared cards, banners, progress, worker thread
    theme.py        palette and Qt style sheet
    icons.py        inline SVG icon set
packaging/          PyInstaller spec, launcher, icon generator, version resource
build_exe.cmd       builds the standalone dist\ScrapePilot.exe
tests/              pytest suite, local fixture website, offscreen GUI tests
```

## Responsible use

Only scrape pages you are allowed to access and reuse, follow the website's terms and `robots.txt`, and keep the number of pages small. ScrapePilot deliberately includes no login automation, CAPTCHA solving, or stealth features.

## License

MIT - see [LICENSE](LICENSE).
