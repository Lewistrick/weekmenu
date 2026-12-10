"""Inventory management endpoint."""

from litestar import Controller, Request, get
from litestar.exceptions import NotFoundException
from litestar.response import Template

from src.auth import get_current_user
from src.components.inventory import build_inventory_page, serialize_inventory_page


class InventoryController(Controller):
    """Manage what a user has in stock at home."""

    path = "/inventory"
    tags = ["inventory"]

    @staticmethod
    async def _owner_id(request: Request) -> int:
        """Return the logged-in user's id or raise when unauthenticated."""
        user = await get_current_user(request)
        if user is None:
            raise NotFoundException()
        return user.id

    @get(summary="Manage inventory")
    async def manage_page(self, request: Request) -> Template:
        """Show the user's inventory as a Citry component in the page shell."""
        owner_id = await self._owner_id(request)
        page = await build_inventory_page(
            owner_id, sort=request.query_params.get("sort")
        )
        fragment, head, body = serialize_inventory_page(page)
        return Template(
            template_name="manage-inventory.html",
            context={
                "request": request,
                "inventory_fragment": fragment,
                "inventory_head": head,
                "inventory_body": body,
            },
        )
