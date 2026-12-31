"""Receipts: one note layout for every receipt, with reminders for returns and warranties."""

from fastapi import HTTPException
from pydantic import BaseModel

from .. import items, modules, receipts
from ..db import transaction
from ..modules import Module, Routes

routes = Routes()


class WarrantyIn(BaseModel):
    years: int


class ReceiptLineIn(BaseModel):
    what: str = ""
    price: str = ""


class ReceiptIn(BaseModel):
    shop: str = ""
    date: str = ""
    total: str = ""
    lines: list[ReceiptLineIn] = []
    order: str = ""
    paid_with: str = ""
    return_by: str = ""
    warranty_until: str = ""
    notes: list[str] = []


@routes.post("/api/receipts", status_code=201)
def new_receipt():
    """A new note laid out as an empty receipt, in the Receipts notebook."""
    with transaction() as c:
        item_id = items.create_item(c, kind="note", title="New receipt", body_html=receipts.blank(),
                                    notebook_id=receipts.receipts_notebook(c), tags=[receipts.TAG])
    return items.get_item(item_id)


@routes.get("/api/items/{item_id}/receipt/with")
def what_goes_with_receipt(item_id: str):
    """What modules have that goes with a receipt, such as its payment."""
    return modules.going_with(item_id)


@routes.post("/api/items/{item_id}/receipt")
def lay_out_receipt(item_id: str):
    """Lay out a scan, email or note as a receipt, from its text."""
    receipts.lay_out(item_id)
    return items.get_item(item_id)


@routes.put("/api/items/{item_id}/receipt")
def save_receipt(item_id: str, body: ReceiptIn):
    """Save a receipt edited in place. Changed dates move their reminders."""
    receipts.save(item_id, receipts.Receipt(
        shop=body.shop.strip(), day=body.date.strip(), total=body.total.strip(),
        lines=[(line.what, line.price) for line in body.lines], order=body.order.strip(),
        paid_with=body.paid_with.strip(), return_by=body.return_by.strip(),
        warranty_until=body.warranty_until.strip(), notes=body.notes))
    return items.get_item(item_id)


@routes.put("/api/items/{item_id}/receipt/warranty")
def receipt_warranty(item_id: str, body: WarrantyIn):
    """Set how many years the warranty runs from the purchase date (0 for none), with a reminder before it ends."""
    if not 0 <= body.years <= 10:
        raise HTTPException(400, "a warranty of 0 to 10 years")
    receipts.set_warranty(item_id, body.years)
    return items.get_item(item_id)


module = Module(name="receipts", routes=routes)
