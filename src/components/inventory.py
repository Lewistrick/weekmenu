"""Citry component for the inventory management page."""

import asyncio
from dataclasses import dataclass

from citry import CitryElement, Component
from citry.ext.events import EventError, EventRequest
from citry.ext.events.actions import Redirect
from litestar import Request
from loguru import logger

from src.auth import get_current_user
from src.categories import (
    group_by_category,
    load_categories,
    load_ingredient_category_ids,
)
from src.citry_app import citry
from src.i18n.service import load_i18n_context_for_user, t
from src.inventory import (
    INVENTORY_SORT_CATEGORY,
    INVENTORY_SORT_EMPTY_FIRST,
    INVENTORY_SORTS,
    InventoryRow,
    add_inventory_item,
    delete_inventory_item,
    group_by_stock,
    load_inventory,
    normalize_inventory_sort,
    update_inventory_item,
)
from src.models import InventoryItem, Unit
from src.url_path import path_with_base


@dataclass(frozen=True, slots=True)
class InventoryRowView:
    """One inventory row, prepared for the Citry template."""

    id: int
    name: str
    quantity: str
    unit: str
    unit_options: tuple[str, ...]
    is_empty: bool
    element_id: str
    delete_trigger_id: str
    delete_confirm_id: str


@dataclass(frozen=True, slots=True)
class InventorySectionView:
    """A group of inventory rows, with its optional heading."""

    name: str
    show_heading: bool
    entries: tuple[InventoryRowView, ...]


@dataclass(frozen=True, slots=True)
class SortOptionView:
    """One choice in the inventory sort select."""

    value: str
    label: str


@dataclass(slots=True)
class AddInventoryIn:
    """Form fields for adding inventory stock."""

    ingredient: str
    quantity: str
    unit: str
    sort: str


@dataclass(slots=True)
class UpdateInventoryIn:
    """Form fields for editing one inventory row."""

    item_id: int
    ingredient: str
    quantity: str
    unit: str
    sort: str


@dataclass(slots=True)
class DeleteInventoryIn:
    """Arguments for deleting one inventory row."""

    item_id: int
    sort: str


@dataclass(slots=True)
class SortInventoryIn:
    """Argument for changing the inventory sort order."""

    sort: str


def _row_view(row: InventoryRow, unit_abbrevs: tuple[str, ...]) -> InventoryRowView:
    """Turn a service row into the values the Citry template renders."""
    unit_options = unit_abbrevs
    if row["unit"] not in unit_abbrevs:
        unit_options = (row["unit"], *unit_abbrevs)
    return InventoryRowView(
        id=row["id"],
        name=row["name"],
        quantity=f"{row['quantity']:g}",
        unit=row["unit"],
        unit_options=unit_options,
        is_empty=row["quantity"] <= 0,
        element_id=f"inventory-item-{row['id']}",
        delete_trigger_id=f"inventory-delete-trigger-{row['id']}",
        delete_confirm_id=f"inventory-delete-confirm-{row['id']}",
    )


def _row_labels() -> dict[str, str]:
    return {
        "name_label": t("common.name"),
        "amount_label": t("common.amount"),
        "unit_label": t("common.unit"),
        "save_label": t("inventory.aria.save"),
        "delete_label": t("inventory.aria.delete"),
        "confirm_label": t("common.confirm") + "?",
        "confirm_aria": t("common.confirm"),
        "cancel_label": t("common.cancel"),
        "dismiss_label": t("common.dismiss"),
    }


async def _load_units(owner_id: int) -> tuple[str, ...]:
    unit_rows = await Unit.filter(owner_id=owner_id).order_by("abbrev")
    return tuple(unit.abbrev for unit in unit_rows)


async def build_inventory_row(
    owner_id: int,
    item_id: int,
    *,
    sort: object = None,
    units: tuple[str, ...] | None = None,
    messages: tuple[str, ...] = (),
    warnings: tuple[str, ...] = (),
    removed: bool = False,
) -> CitryElement:
    """Load one inventory row as a standalone Citry component."""
    active_sort = normalize_inventory_sort(sort)
    if units is None:
        units = await _load_units(owner_id)
    row = (
        await InventoryItem.filter(id=item_id, owner_id=owner_id)
        .select_related("ingredient", "unit")
        .first()
    )
    view = None
    if row is not None and not removed:
        view = _row_view(
            InventoryRow(
                id=row.id,
                ingredient_id=row.ingredient.id,
                name=row.ingredient.name,
                unit=row.unit.abbrev,
                quantity=row.quantity,
                updated_at=row.updated_at,
            ),
            units,
        )
    return InventoryRowEntry(
        item_id=item_id,
        row=view,
        units=units,
        sort=active_sort,
        messages=messages,
        warnings=warnings,
        removed=removed or view is None,
    )


async def build_inventory_page(
    owner_id: int,
    *,
    sort: object = None,
    messages: list[str] | None = None,
    warnings: list[str] | None = None,
) -> CitryElement:
    """Load a user's inventory and prepare the Citry page component."""
    active_sort = normalize_inventory_sort(sort)
    items, unit_rows = await asyncio.gather(
        load_inventory(owner_id, active_sort),
        Unit.filter(owner_id=owner_id).order_by("abbrev"),
    )
    units = tuple(unit.abbrev for unit in unit_rows)
    rows = {item["id"]: _row_view(item, units) for item in items}

    sections: list[InventorySectionView] = []
    if active_sort == INVENTORY_SORT_CATEGORY:
        ingredient_category_ids, categories = await asyncio.gather(
            load_ingredient_category_ids(owner_id),
            load_categories(owner_id),
        )
        category_sections = group_by_category(
            items,
            ingredient_category_ids,
            categories,
            uncategorised_label=t("categories.uncategorised"),
            always=True,
        )
        sections = [
            InventorySectionView(
                name=section["name"],
                show_heading=True,
                entries=tuple(rows[entry["id"]] for entry in section["entries"]),
            )
            for section in category_sections
        ]
    elif active_sort == INVENTORY_SORT_EMPTY_FIRST:
        ingredient_category_ids, categories = await asyncio.gather(
            load_ingredient_category_ids(owner_id),
            load_categories(owner_id),
        )
        stock_sections = group_by_stock(
            items,
            ingredient_category_ids,
            categories,
            empty_label=t("inventory.group.empty"),
            in_stock_label=t("inventory.group.in_stock"),
        )
        sections = [
            InventorySectionView(
                name=section["name"],
                show_heading=True,
                entries=tuple(rows[entry["id"]] for entry in section["entries"]),
            )
            for section in stock_sections
        ]

    page_rows = tuple(rows[item["id"]] for item in items)
    if not sections and page_rows:
        sections = [
            InventorySectionView(
                name="",
                show_heading=False,
                entries=page_rows,
            )
        ]

    return InventoryPage(
        sections=tuple(sections),
        units=units,
        sort=active_sort,
        sort_options=tuple(
            SortOptionView(value=option, label=t(f"inventory.sort.{option}"))
            for option in INVENTORY_SORTS
        ),
        messages=tuple(messages or ()),
        warnings=tuple(warnings or ()),
        has_rows=bool(page_rows),
    )


def serialize_inventory_page(page: CitryElement) -> tuple[str, str, str]:
    """Return the page fragment, its head tags, and its body scripts."""
    result = page.render().serialize_result(
        deps_strategy="document",
        deps_position="separate",
    )
    groups = (result.runtime_assets, result.component_assets, result.app_assets)
    head = "".join(tag for group in groups for tag in group.css)
    body = "".join(tag for group in groups for tag in group.js)
    return result.html, head, body


async def _event_owner_id(request: EventRequest) -> int:
    """Resolve the logged-in user for an event call and load their language."""
    http_request = Request(scope=request.native)
    user = await get_current_user(http_request)
    if user is None:
        raise EventError("Authentication required.", status=401)
    await load_i18n_context_for_user(user.id)
    return user.id


class InventoryRowEntry(Component):
    """One inventory row. Updates/deletes rerender only this row."""

    citry = citry

    class Kwargs:  # ty: ignore[invalid-attribute-override]
        item_id: int = 0
        row: InventoryRowView | None = None
        units: tuple[str, ...] = ()
        sort: str = "updated_desc"
        messages: tuple[str, ...] = ()
        warnings: tuple[str, ...] = ()
        removed: bool = False

    class Events:  # ty: ignore[invalid-attribute-override]
        async def update_item(
            self, data: UpdateInventoryIn, request: EventRequest
        ) -> CitryElement | Redirect:
            """Update this row; fall back to a full refresh when a merge affects other rows."""
            owner_id = await _event_owner_id(request)
            success, message = await update_inventory_item(
                owner_id,
                data.item_id,
                data.ingredient,
                data.quantity,
                data.unit,
            )
            if not success:
                return await build_inventory_row(
                    owner_id,
                    data.item_id,
                    sort=data.sort,
                    warnings=(message,),
                )
            still_exists = await InventoryItem.filter(
                id=data.item_id, owner_id=owner_id
            ).exists()
            if not still_exists:
                # Merged into another row: that row changed too, so refresh the list.
                return Redirect(
                    path_with_base(
                        f"/inventory?sort={normalize_inventory_sort(data.sort)}"
                    )
                )
            return await build_inventory_row(
                owner_id,
                data.item_id,
                sort=data.sort,
                messages=(message,),
            )

        async def delete_item(
            self, data: DeleteInventoryIn, request: EventRequest
        ) -> CitryElement:
            """Delete this row and replace it with a small status row."""
            owner_id = await _event_owner_id(request)
            if await delete_inventory_item(owner_id, data.item_id):
                logger.info(f"Deleted inventory item: {data.item_id}")
                return InventoryRowEntry(
                    item_id=data.item_id,
                    row=None,
                    units=(),
                    sort=normalize_inventory_sort(data.sort),
                    messages=(t("message.inventory.deleted"),),
                    removed=True,
                )
            return await build_inventory_row(
                owner_id,
                data.item_id,
                sort=data.sort,
                warnings=(t("message.inventory.not_found"),),
            )

    def template_data(self, kwargs, slots):  # noqa: ANN001, ANN201
        return {
            "item_id": kwargs.item_id,
            "row": kwargs.row,
            "units": kwargs.units,
            "sort": kwargs.sort,
            "messages": kwargs.messages,
            "warnings": kwargs.warnings,
            "removed": kwargs.removed,
            "row_id": f"inventory-item-{kwargs.item_id}",
            **_row_labels(),
        }

    template = """
<li c-if="not removed and row"
    c-class="'editable-list-item' + (' editable-list-item--empty' if row.is_empty else '')"
    c-id="row.element_id">
    <form @c-submit.prevent="update_item" class="inline-form">
        <input type="hidden" name="item_id" c-value="row.id" />
        <input type="hidden" name="sort" c-value="sort" />
        <div class="ingredient-input item-row">
            <input type="text" name="ingredient" class="form-control" c-value="row.name" required
                c-aria-label="name_label" />
            <input type="number" name="quantity" class="form-control" c-value="row.quantity" min="0"
                step="any" required c-aria-label="amount_label" />
            <select name="unit" class="form-control grocery-unit-select" required c-aria-label="unit_label">
                <option c-for="option in row.unit_options" c-value="option"
                    c-selected="option == row.unit">{{ option }}</option>
            </select>
            <div class="item-row-actions">
                <button type="submit" class="btn btn-sm icon-btn" c-title="save_label"
                    c-aria-label="save_label">💾</button>
                <c-if cond="row.is_empty">
                    <button type="button" class="btn btn-sm icon-btn" data-direct-delete="true"
                        @c-click="delete_item({ item_id: row.id, sort: sort })"
                        c-title="delete_label" c-aria-label="delete_label">🗑️</button>
                </c-if>
                <c-else>
                    <div class="inline-confirm-wrap">
                        <button type="button" class="btn btn-sm inline-confirm-trigger icon-btn"
                            c-id="row.delete_trigger_id"
                            c-data-confirm-id="row.delete_confirm_id"
                            c-title="delete_label" c-aria-label="delete_label">🗑️</button>
                        <div class="inline-confirm" c-id="row.delete_confirm_id" hidden>
                            <span class="inline-confirm-label">{{ confirm_label }}</span>
                            <button type="button" class="shop-chip-btn shop-chip-btn--warn"
                                @c-click="delete_item({ item_id: row.id, sort: sort })"
                                c-title="confirm_aria" c-aria-label="confirm_aria">✓</button>
                            <button type="button"
                                class="shop-chip-btn shop-chip-btn--clear inline-confirm-cancel"
                                c-data-confirm-id="row.delete_confirm_id"
                                c-data-trigger-id="row.delete_trigger_id"
                                c-title="cancel_label" c-aria-label="cancel_label">✕</button>
                        </div>
                    </div>
                </c-else>
            </div>
        </div>
    </form>
    <div c-if="messages" class="messages">
        <div c-for="message in messages" class="flash-banner single-message" data-dismiss-after="5000">
            <span class="flash-banner-text">{{ message }}</span>
            <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
        </div>
    </div>
    <div c-if="warnings" class="messages">
        <div c-for="warning in warnings" class="flash-banner warning-message" data-dismiss-after="5000">
            <span class="flash-banner-text">{{ warning }}</span>
            <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
        </div>
    </div>
</li>
<li c-elif="messages or warnings" class="editable-list-item" c-id="row_id">
    <div c-if="messages" class="messages">
        <div c-for="message in messages" class="flash-banner single-message" data-dismiss-after="5000">
            <span class="flash-banner-text">{{ message }}</span>
            <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
        </div>
    </div>
    <div c-if="warnings" class="messages">
        <div c-for="warning in warnings" class="flash-banner warning-message" data-dismiss-after="5000">
            <span class="flash-banner-text">{{ warning }}</span>
            <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
        </div>
    </div>
</li>
"""


class InventoryPage(Component):
    """Interactive inventory content: add form, sort, and row components."""

    citry = citry

    class Kwargs:  # ty: ignore[invalid-attribute-override]
        sections: tuple[InventorySectionView, ...] = ()
        units: tuple[str, ...] = ()
        sort: str = "updated_desc"
        sort_options: tuple[SortOptionView, ...] = ()
        messages: tuple[str, ...] = ()
        warnings: tuple[str, ...] = ()
        has_rows: bool = False

    class Events:  # ty: ignore[invalid-attribute-override]
        async def add_item(
            self, data: AddInventoryIn, request: EventRequest
        ) -> CitryElement:
            """Add stock, merging into an existing ingredient/unit item."""
            owner_id = await _event_owner_id(request)
            success, message = await add_inventory_item(
                owner_id, data.ingredient, data.quantity, data.unit
            )
            if success:
                logger.info("Inventory item added")
            return await build_inventory_page(
                owner_id,
                sort=data.sort,
                messages=[message] if success else None,
                warnings=None if success else [message],
            )

        async def change_sort(
            self, data: SortInventoryIn, request: EventRequest
        ) -> CitryElement:
            """Re-render the page in the newly chosen order."""
            owner_id = await _event_owner_id(request)
            return await build_inventory_page(owner_id, sort=data.sort)

    def template_data(self, kwargs, slots):  # noqa: ANN001, ANN201
        """Expose render-ready data and translated labels to the template."""
        section_components = []
        for section in kwargs.sections:
            section_components.append(
                {
                    "name": section.name,
                    "show_heading": section.show_heading,
                    "rows": [
                        {
                            "id": row.id,
                            "component": InventoryRowEntry(
                                item_id=row.id,
                                row=row,
                                units=kwargs.units,
                                sort=kwargs.sort,
                            ),
                        }
                        for row in section.entries
                    ],
                }
            )
        return {
            "sections": section_components,
            "units": kwargs.units,
            "sort": kwargs.sort,
            "sort_options": kwargs.sort_options,
            "messages": kwargs.messages,
            "warnings": kwargs.warnings,
            "has_rows": kwargs.has_rows,
            "add_section_label": t("inventory.section.add"),
            "yours_section_label": t("inventory.section.yours"),
            "sort_label": t("inventory.sort.label"),
            "empty_label": t("inventory.empty"),
            "name_label": t("common.name"),
            "amount_label": t("common.amount"),
            "unit_label": t("common.unit"),
            "add_label": t("inventory.aria.add"),
            "dismiss_label": t("common.dismiss"),
        }

    template = """
<div class="inventory-app">
    <c-if cond="messages">
        <div class="messages">
            <div c-for="message in messages" class="flash-banner single-message" data-dismiss-after="5000">
                <span class="flash-banner-text">{{ message }}</span>
                <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                    c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
            </div>
        </div>
    </c-if>

    <c-if cond="warnings">
        <div class="messages">
            <div c-for="warning in warnings" class="flash-banner warning-message" data-dismiss-after="5000">
                <span class="flash-banner-text">{{ warning }}</span>
                <button type="button" class="btn btn-sm icon-btn icon-action-btn flash-dismiss"
                    c-title="dismiss_label" c-aria-label="dismiss_label">✕</button>
            </div>
        </div>
    </c-if>

    <section class="recipe-section">
        <div class="section-heading">
            <h2 class="section-title">{{ add_section_label }}</h2>
        </div>
        <form @c-submit.prevent="add_item" class="inline-form">
            <input type="hidden" name="sort" c-value="sort" />
            <div class="form-group">
                <div class="ingredient-input item-row">
                    <input type="text" name="ingredient" class="form-control" c-placeholder="name_label" required />
                    <input type="number" name="quantity" class="form-control" c-placeholder="amount_label" min="0"
                        step="any" required />
                    <select name="unit" class="form-control grocery-unit-select" required c-aria-label="unit_label">
                        <option c-for="unit in units" c-value="unit">{{ unit }}</option>
                    </select>
                    <div class="item-row-actions">
                        <button type="submit" class="btn btn-sm icon-btn" c-title="add_label"
                            c-aria-label="add_label">➕</button>
                    </div>
                </div>
            </div>
        </form>
    </section>

    <section class="recipe-section">
        <div class="section-heading">
            <h2 class="section-title">{{ yours_section_label }}</h2>
            <div class="inline-field">
                <label class="field-label" for="inventory-sort">{{ sort_label }}</label>
                <select id="inventory-sort" class="form-control"
                    @change="$sendEvent('change_sort', { sort: $event.target.value })">
                    <option c-for="option in sort_options" c-value="option.value"
                        c-selected="option.value == sort">{{ option.label }}</option>
                </select>
            </div>
        </div>

        <c-if cond="has_rows">
            <c-for each="section in sections">
                <h3 c-if="section['show_heading']" class="category-heading">{{ section['name'] }}</h3>
                <ul class="editable-list">
                    <c-for each="entry in section['rows']">
                        {{ entry['component'] }}
                    </c-for>
                </ul>
            </c-for>
        </c-if>
        <c-else>
            <p class="search-placeholder">{{ empty_label }}</p>
        </c-else>
    </section>
</div>
"""
