# Weekmenu

Plan dinners for the week from your own recipes, then turn that plan into a grocery list sorted by shop.

## What you can do

- **Recipes** — Add, edit, search, and tag recipes. Optionally attach an image via an http(s) URL (`.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, or `.avif` — not SVG). Mark recipes public so others can view or import them; keep yours private by default. Find recipes missing tags or a description and fill them in quickly.
- **Week menu** — Fill each day with a recipe (search, pin, or randomize). Set servings per day, reorder days, and optionally constrain random picks by tags (same tag all week, vary across the week, or at least N days with a tag). Copy the week as plain text when you want to share it.
- **Grocery list** — Generate from the week menu (replace, add to, or keep an existing list). Sort items into shops, mark things to check or already have, edit amounts, and copy a shop-grouped list for messaging. Add one-off items or your saved weekly staples in one click.
- **Shopping** — A phone-friendly page for walking through a shop: pick a shop, then work through its items shelf by shelf (collapsible, in your shelf order). Swipe an item to the right, or tap 🛒, to put it in your basket; "?" moves it to "To check". Nothing here touches your inventory. Taps show straight away, also with bad reception in the shop: the changes are kept on your phone and sent in the background as soon as there is a connection (a line at the top says when some are still waiting). When you're home, "Done shopping" lets you tick what should go into the inventory (nothing starts ticked: what you bought for your recipes and weekly groceries is for this week); the basket is then cleared from the grocery list.
- **Inventory** — Keep track of what you have at home, per ingredient and unit. When a grocery list is generated or your weekly groceries are added, items your inventory fully covers go straight to "already have" and their amount is subtracted from the inventory; move them back to a list and the amount returns. Marking an item "already have" on the grocery list adds it to the inventory (amount 0) so you can fill in how much you have. Sort by last update or name; saving an item into an existing ingredient/unit merges the amounts.
- **Sections** — Say which section each ingredient comes from: vegetables, the freezer, herbs & spices, ... You start with a starter set you can rename, reorder, extend, or delete under Settings → Sections, where you also give your ingredients a section. The grocery list groups items by section, in your order, inside each shop and under "To check" (one drawer or cupboard at a time); the inventory can be sorted by section too, or "empty first" to see at a glance what has run out (in any unit).
- **Your catalog** — Ingredients, units, tag groups, and shops are yours alone. Merge duplicate ingredients or units when things get messy. Manage recurring weekly groceries under Settings.

Open pages from the home screen tiles or the navbar (same destinations).

## Accounts

You need an account to use the app. Self-registration is closed: an **admin** creates users under **Admin → Users** and shows a one-time temporary password. The new person logs in, sets their own password, then can use the app.

In **Account** (Settings) you can change email, language, default servings, password, or delete your account.

Admins can also edit UI translations under **Admin → Translations**, and view deployment details under **Admin → Technical info** (database backend, PostgreSQL version, and runtime info).

## Run it locally

```bash
uv run litestar --app src.app:app run -r
```

Drop `-r` when you are not editing code. For other devices on your network:

```bash
uv run litestar --app src.app:app run -r --host 0.0.0.0 --port 8000
```

Local `uv run` defaults to SQLite at `src/recipes.sqlite3` unless `DATABASE_URL` is set. API docs: [http://127.0.0.1:8000/schema/swagger](http://127.0.0.1:8000/schema/swagger)

## Deploy with Docker

1. Copy `.env.example` to `.env` and set a strong `SESSION_SECRET` and `POSTGRES_PASSWORD`.
2. `docker compose up --build`
3. One-time data import from an existing SQLite file (after Postgres is healthy):
   `uv run python scripts/migrate_sqlite_to_postgres.py --sqlite data/recipes.sqlite3`

The Compose stack runs the app and PostgreSQL only. The app listens on `127.0.0.1:8000` (override with `APP_PORT`). Put a reverse proxy in front for HTTPS and any path prefix; set `APP_BASE_PATH` to match (for example `/weekmenu`). See [`deploy/Caddyfile.example`](deploy/Caddyfile.example) for a minimal Caddy snippet. Leave Postgres closed to the public.

When this host uses the shared Docker network `host-edge` for a front-door proxy, Compose expects that network to already exist (start the proxy stack first, or `docker network create host-edge`).

### Second/test deployment

A second copy can run under another base path on the same host. Keep all deployment-specific values in the test project's `.env` (it is not tracked) and point `COMPOSE_FILE` at the extra test compose file:

```dotenv
APP_BASE_PATH=/weekmenu-test
APP_PORT=8001
EDGE_ALIAS=weekmenu-test
SESSION_COOKIE_KEY=session_weekmenu_test
SESSION_COOKIE_PATH=/weekmenu-test
POSTGRES_PORT=5433
POSTGRES_DB=weekmenu-test
DATABASE_URL=postgres://weekmenu:...@postgres:5432/weekmenu-test
COMPOSE_FILE=docker-compose.yml:docker-compose.test.yml
PROD_DB_HOST=weekmenu-postgres-1
PROD_DB_NAME=weekmenu
PROD_NETWORK=weekmenu_default
```

`docker-compose.test.yml` adds a `db-sync` service that runs before the app. It reads the production database and fills the test database only when it is empty. Production is never written to. For a one-off refresh:

```bash
FORCE_SYNC=1 docker compose up -d --force-recreate db-sync app
```

The test deployment must use different `APP_PORT`, `POSTGRES_PORT`, `EDGE_ALIAS`, and session cookie values so it cannot collide with production.

Keep SQLite backups under `data/backups/` before migrating. Compose stores Postgres data in the `pg-data` volume.

## For developers

**Database** — Models live in `src/models.py`. Docker Compose runs **PostgreSQL**; set `DATABASE_URL` accordingly. Tests keep using in-memory SQLite. Local SQLite still uses aerich migrations (`uv run aerich migrate` / `upgrade`). Postgres schemas are created with Tortoise `generate_schemas` on startup. Diagram sketch: paste `dbdiagram.txt` into [dbdiagram.io](https://dbdiagram.io).

**Tests / lint** — `uv run pytest`, `uv run ruff format`, `uv run ruff check`. Optional: `uv run pre-commit install`.

**i18n** — UI strings seed from `src/i18n/catalog_en.py` and `catalog_nl.py`; icons from `src/i18n/icons.py`. Dutch catalog can be rebuilt with `uv run python scripts/build_catalog_nl.py`.
