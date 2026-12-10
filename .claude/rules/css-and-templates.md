# CSS & Template Reuse Rules

This project has a CSS design-token system and shared template primitives.
New code MUST use them. Do not duplicate what already exists.

## CSS: use tokens, never raw values

All colour, spacing, and radius values live in `src/static/css/tokens.css`.

- **Colours:** use `var(--token)`. Never write a raw `#hex` or `rgb()` in a rule.
  The only permitted raw hex values are DB-driven fallbacks inside an existing
  `var()`, e.g. `var(--tag-bg, #2563eb)`.
- **Spacing** (padding, margin, gap): use `var(--space-px)` through
  `var(--space-7)`. The scale is 0.125/0.25/0.5/0.75/1/1.25/1.5/2 rem.
  Snap to the nearest step; resolve ties downward.
- **Border-radius:** use `var(--radius-xs)` through `var(--radius-circle)`.
  Never write a raw `px` or `rem` radius.
- **Shadows:** use `var(--shadow-sm)`, `--shadow-md`, or `--shadow-lg`.

If no existing token fits, add a new one to `tokens.css` with a semantic name
before referencing it. Do not inline a magic value and plan to "tokenize later."

## CSS: use shared component classes

Shared classes live in `src/static/css/components.css`. Before writing a new
class, check whether one of these already covers the need:

- **Buttons:** `.btn` + modifiers (`.btn-primary`, `.btn-secondary`,
  `.btn-danger`, `.btn-ghost`, `.btn-sm`, `.icon-btn`).
- **Surface boxes** (cards, panels, editors): the `.surface` group rule. Any
  element with `border + --radius-md + --bg-surface` should compose with the
  existing surface rule, not redefine those three properties.
- **Chips/pills:** the `.chip` group rule (inline-flex + pill radius).
- **Forms:** `.form-group`, `.form-control`, `.form-actions`.
- **Inline confirm:** `.inline-confirm-wrap`, `.inline-confirm`,
  `.inline-confirm-trigger`, `.inline-confirm-cancel`, `.inline-confirm-label`.
- **Name/amount/unit rows:** `.ingredient-input.item-row` with the buttons in
  `.item-row-actions` (one line on desktop, two on phones); a list of such
  editable rows is `ul.editable-list > li.editable-list-item`.
- **Label + single control** (e.g. a sort select): `.inline-field`.
- **Row variants** on `.ingredient-input.item-row`: `.item-row--icon` (emoji
  field `.form-control.icon-input` + name + buttons; add `.item-row--handle`
  for a leading drag grip) and `.item-row--flow` (a name followed by a
  `.shop-chip-row` of choices that wraps below the name when it does not fit).
  All stay usable on phones.
- **Drag to reorder:** `<ul data-sortable-url="...">` with `data-id` on each
  `<li>` and a `<span class="drag-handle">⠿</span>` in each row; load
  `vendor/sortablejs/Sortable.min.js` and `js/sortable-lists.js` in the page's
  `{% block scripts %}`. The new order is POSTed as `ids=3,1,2`.
- **Swipe rows:** give a list item `class="swipe-row"` and
  `data-swipe-right="<selector>"`; load `js/swipe-actions.js` in the page's
  `{% block scripts %}`. A swipe right clicks that button inside the row, so
  there must always be a button as well (swiping is never the only way).
- **Progress bar:** `.progress` > `.progress-bar` (width in %).
- **Checkbox rows:** `.ingredient-input.item-row.item-row--check` (checkbox,
  label, amount field, unit).
- **Static files:** link JS (and any other static asset) as
  `{{ base_path }}/static/{{ static_url('js/x.js') }}` so it gets a
  `?v=<mtime>` cache buster. This is required, not optional: `/static/` is
  served with a one-year `immutable` cache, so an unversioned link would stay
  stale (`tests/test_static_caching.py` checks every template). Third-party
  scripts are vendored under `static/vendor/` (with their LICENSE), not loaded
  from a CDN.
- **Hiding:** use the `hidden` attribute; a global `[hidden]` rule in
  `base.css` beats any class that sets `display`, so no per-class
  `[hidden]` rules are needed.
- **Shop-page actions** (bad reception): a `<form method="post"
  data-queue="...">` on a page that includes `partials/shopping-sync.html` and
  loads `js/shopping-queue.js` is updated in the page right away and sent in
  the background, retried until it arrives. The endpoint must be idempotent
  ("set this state", not "toggle") and answer the `X-Shopping-Queue` header
  with a 204. Links/forms with `data-queue-wait` wait until the queue is sent.
- **Category headings** over a run of list items: `.category-heading`. Build
  the runs with `group_by_category()` in `src/categories.py`; for grocery rows
  render them with `partials/grocery-item-sections.html` (falls back to a flat
  list when nothing is categorised).
  In the UI, ingredient categories are called **Section** (EN) / **Schap**
  (NL), i.e. where an ingredient comes from; code, URLs, i18n keys and the
  database keep saying "category".

If a new component is genuinely distinct, add it to `components.css`.
Feature-specific rules go in their feature file (`grocery.css`, `recipes.css`,
etc.), not in `components.css`.

## CSS: file organisation

`src/static/style.css` is a hub of `@import` directives (one per file below). Never add rules to
it directly. Pages do not link the hub itself: `partials/stylesheets.html`
links each imported module in hub order with a `?v=<mtime>` cache buster
(see `stylesheet_hrefs()` in `src/app.py`). A new module only needs its
`@import` line in the hub. Place new rules in the correct feature file:

| File | Scope |
|---|---|
| `tokens.css` | `:root` custom properties only |
| `base.css` | body, links, shared primitives |
| `layout.css` | navbar, container, page grids |
| `components.css` | reusable UI components |
| `week-menu.css` | week-menu page |
| `grocery.css` | grocery list page |
| `shopping.css` | in-shop page (shelves, basket rows) |
| `recipes.css` | recipe views and edit page |
| `auth.css` | login/register |
| `admin.css` | admin pages |

## Templates: use shared partials and macros

### `editable_display` macro (`partials/_field_macros.html`)

For any "display value + edit button + scoped flash messages" pattern, use:

```jinja
{% from "partials/_field_macros.html" import editable_display %}
{% call editable_display(section_id, editor_endpoint, edit_label, edit_aria, scope, show_warnings=false) %}
  <p>{{ display_content }}</p>
{% endcall %}
```

The macro renders: caller content, then the hx-get edit button, then
flash-messages (and flash-warnings when `show_warnings=true`).
Do not hand-write this combination; use the macro.

### `inline-confirm.html` partial

For any "trigger button that reveals a confirm/cancel pair" pattern, use:

```jinja
{% with trigger_id="...", confirm_id="...", trigger_label=..., confirm_label=..., ... %}
{% include "partials/inline-confirm.html" %}
{% endwith %}
```

Two modes:
- **HTMX request:** pass `confirm_action`, `hx_target`, `hx_swap`, and
  optionally `hx_method` (default `post`; e.g. `delete`). The ✓ is a plain
  `type="button"` with the `hx-*` attributes (no `<form>`), so the partial is
  safe to use inside another form.
- **Plain link:** pass `confirm_href` (renders an `<a>`).

Optional: `trigger_icon` (only shown when truthy), `trigger_icon_only=true`
(icon-only trigger; `trigger_label` becomes its title/aria-label),
`trigger_class` (defaults to `grocery-clear-list-trigger`).

The toggle JS lives in `base.html` and works globally via event delegation on
`.inline-confirm-trigger` / `.inline-confirm-cancel`. Do not add per-page
toggle scripts.

On a migrated Citry page, keep the same inline-confirm markup: the trigger and
cancel buttons still use the global `base.html` delegation, and only the confirm
action (plus any direct-delete button for empty rows) is a Citry `@c-click`.
Do not reimplement the show/hide toggle in a component handler.

### Flash messages

Always thread flash scope through the partial or macro that owns the region.
Do not add a bare `{% include "partials/flash-messages.html" %}` without a
`message_scope` when one is available. The `editable_display` macro handles
this automatically.

On a migrated Citry page, render the messages inside the component as
`.flash-banner` elements with `data-dismiss-after`. `base.html` owns the generic
flash auto-dismiss (MutationObserver/timer, `.flash-dismiss` button), so it keeps
working after Citry re-renders; do not add a per-page dismiss script.

## General DRY enforcement

Before creating any new CSS class, partial, or inline HTML pattern:

1. Search `components.css` and `_field_macros.html` for an existing match.
2. Search the feature CSS file for a similar rule.
3. If a match exists, use it. Extend it with a modifier if needed.
4. Only create something new when no existing primitive covers the need.

When you spot duplication during a task (same 3+ CSS properties repeated, same
HTML structure in multiple partials), flag it and consolidate rather than
propagating the copy.
