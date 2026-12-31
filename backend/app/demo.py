"""Sample notes for trying Harbour out: a made-up household's notes across a few notebooks, with some left unfiled so
auto-filing and Tidy up have something to do."""

from datetime import UTC, date, datetime, timedelta

from . import reminders
from .db import connect, transaction
from .items import create_item, ensure_notebook

# (notebook or None, title, body, tags, days ago)
NOTES: list[tuple[str | None, str, str, list[str], int]] = [
    ("Home", "Boiler service 2026",
     "<p>Annual boiler service done by Hartley Heating. Engineer: Dan. Pressure topped up to 1.4 bar, flue checked, "
     "carbon monoxide reading normal. Next service due in October. Cost £95, paid by card.</p>", ["boiler", "receipts"], 40),
    ("Home", "Wifi and router",
     "<p>Router is the white box in the hall cupboard. Network: Willow-Home. Guest network: Willow-Guest, password on "
     "the fridge. If the internet drops, unplug the router for 30 seconds. Support line on the back of the router.</p>",
     ["wifi"], 200),
    ("Home", "Bin collection days",
     "<p>General waste: every other Tuesday. Recycling: every Tuesday. Garden waste: Fridays from March to November, "
     "the brown bin needs its yearly sticker renewed in February.</p>", ["council"], 120),
    ("Home", "Council tax 2026/27",
     "<p>Council tax band C. Annual charge £1,842.30, paid by direct debit over 10 monthly instalments of £184.23 "
     "from April. Account reference 4471 2290. Single person discount does not apply.</p>", ["council", "bills"], 60),
    ("Home", "Water meter reading",
     "<p>Meter is under the cover by the front gate. Reading on 1 March: 0412.7 cubic metres. Submit readings online "
     "every six months to avoid an estimated bill.</p>", ["bills"], 90),
    ("Car", "Car insurance renewal",
     "<p>Policy with Meadow Insurance renews on 14 March. Comprehensive cover, £320 excess, no claims bonus 6 years. "
     "This year's quote is £512, up from £468. Compare quotes before renewing; the renewal letter is in the glovebox.</p>",
     ["insurance", "car"], 30),
    ("Car", "MOT and service",
     "<p>MOT passed at Greenway Garage with advisories: front tyres close to the legal limit, slight oil leak. Booked "
     "a full service for next month. Tyre pressure: 32 psi front, 30 psi rear.</p>", ["car"], 75),
    ("Car", "Parking permit",
     "<p>Residents' parking permit for zone F, renewed online. Valid for 12 months. Visitor permits come in books of "
     "ten from the council website.</p>", ["car", "council"], 150),
    ("Money", "Savings plan",
     "<p>Emergency fund target: three months of spending. Move £300 to the easy-access saver on payday. Review the "
     "ISA allowance before April. Pension contributions: 5% matched by work.</p>", ["savings"], 25),
    ("Money", "Energy bills",
     "<p>Dual fuel tariff, fixed until September. Monthly direct debit £118. Gas meter reading 08721, electricity "
     "41530 taken on the first of the month. The supplier owes a credit of £64 from last winter.</p>",
     ["bills", "energy"], 15),
    ("Money", "Tax return checklist",
     "<p>Self assessment due by 31 January. Gather: P60 from work, interest statements from the bank, receipts for "
     "the freelance design work, and the pension statement. UTR is on the letter from HMRC.</p>", ["tax"], 100),
    ("Health", "Dentist",
     "<p>Check-up and scale and polish at Brook Street Dental every six months. Next appointment Tuesday 9:40. "
     "Bring the NHS exemption form. Crown on the lower left molar is under guarantee for five years.</p>",
     ["appointments"], 20),
    ("Health", "Running plan",
     "<p>Couch to 5k, week 6. Three runs a week: Monday, Wednesday, Saturday morning in the park. Stretch "
     "afterwards; the left knee was sore after the long run, so ice it and keep the pace easy.</p>", ["exercise"], 10),
    ("Travel", "Lisbon trip",
     "<p>Flights out on Friday 6:50 from Gate 22, back Monday evening. Hotel near the river in Alfama, check-in from "
     "3pm. Pastéis de Belém, tram 28 early to beat the queues, LX Factory on Sunday. Passport expires next year.</p>",
     ["holiday"], 45),
    ("Travel", "Packing list",
     "<p>Passport, travel adaptor, chargers, sunglasses, walking shoes, rain jacket, medication, EHIC card, a pen "
     "for landing forms, snacks for the flight.</p>", ["holiday"], 44),
    ("Recipes", "Weeknight dal",
     "<p>Rinse 200g red lentils. Fry onion, garlic, ginger and a chilli in oil, add cumin, turmeric and garam masala. "
     "Add the lentils and 700ml water, simmer 20 minutes. Finish with lemon juice, coriander and a tarka of mustard "
     "seeds.</p>", ["vegetarian"], 80),
    ("Recipes", "Sunday roast timings",
     "<p>Chicken 1.6kg: 20 minutes per 500g plus 20 at 190°C, rest 15 minutes. Potatoes parboiled 8 minutes, then "
     "roast 50 minutes in hot oil. Yorkshire puddings go in when the chicken comes out.</p>", [], 110),
    # Unfiled ones that read like an existing notebook, for auto-filing and Tidy up's suggestions.
    (None, "Chickpea curry",
     "<p>Fry onion, garlic and ginger, add cumin, turmeric, garam masala and a tin of tomatoes. Add two tins of "
     "chickpeas and spinach, simmer 15 minutes, finish with lemon juice and coriander. Serve with rice.</p>", [], 5),
    (None, "Home insurance renewal",
     "<p>Buildings and contents policy renews on 2 June. Quote £286, excess £250. Check the cover for accidental "
     "damage and compare quotes before renewing.</p>", [], 3),
    # Unfiled notes about something no notebook covers yet: Tidy up offers to make a notebook for them.
    (None, "Allotment diary: 3 May",
     "<p>Allotment, plot 14 at Elm Road. This week: sowed runner beans and courgettes in the greenhouse, planted out onion sets, weeded the potato bed. Weather dry, water butt half full. Next week: keep watering and weeding, check the potatoes and beans.</p>", [], 26),
    (None, "Allotment diary: 10 May",
     "<p>Allotment, plot 14 at Elm Road. This week: watered the courgette seedlings, earthed up the potatoes, netted the brassicas against pigeons. Weather dry, water butt half full. Next week: keep watering and weeding, check the potatoes and beans.</p>", [], 19),
    (None, "Allotment diary: 17 May",
     "<p>Allotment, plot 14 at Elm Road. This week: planted out the runner beans by the canes, weeded the onion bed, turned the compost heap. Weather dry, water butt half full. Next week: keep watering and weeding, check the potatoes and beans.</p>", [], 12),
    (None, "Allotment diary: 24 May",
     "<p>Allotment, plot 14 at Elm Road. This week: tied the runner beans to the canes, watered the courgettes, earthed up the potatoes again. Weather dry, water butt half full. Next week: keep watering and weeding, check the potatoes and beans.</p>", [], 5),
    (None, "Ideas for the spare room",
     "<p>Paint it sage green, put up shelves for books, a fold-out sofa bed for guests, blackout blinds, and move the "
     "desk under the window.</p>", [], 6),
]

REMINDERS = [("Car insurance renewal", 20, "Car insurance renews"), ("Boiler service 2026", 150, "Boiler service due"),
             ("Tax return checklist", 50, "Self assessment deadline")]


def seed(force: bool = False) -> int:
    """Add the sample notes. Refuses when the library already has items, unless forced. Returns the number added."""
    with connect() as c:
        if not force and c.execute("SELECT 1 FROM items LIMIT 1").fetchone():
            raise RuntimeError("Harbour already has items; sample notes only go into an empty library.")
    ids = {}
    today = datetime.now(UTC)
    with transaction() as c:
        for notebook, title, body, tags, days_ago in NOTES:
            stamp = (today - timedelta(days=days_ago)).isoformat(timespec="seconds")
            ids[title] = create_item(
                c, kind="note", title=title, body_html=body, tags=tags, source="manual", created_at=stamp,
                notebook_id=ensure_notebook(c, notebook) if notebook else None,
            )
    for title, days, text in REMINDERS:
        reminders.add(ids[title], (date.today() + timedelta(days=days)).isoformat(), text)
    return len(ids)
