"""Whether a name in a sentence is the shop, clinic or company meant. Names held against each other are in the Money tests."""

from app import place_names


def test_a_place_is_known_in_a_sentence_however_it_is_spaced():
    for name, text in [("Northwind Dental", "Dental check at Northwind"), ("NorthwindDental", "Northwind Dental at 9"),
                       ("Northwind Dental", "northwinddental reminder"), ("Rosewood Clinic", "Rosewood at 3")]:
        assert place_names.about(name, text), (name, text)
    for name, text in [("Northwind Dental", "Northwind boiler"), ("Green", "Greenhouse visit"), ("Payment", "Card payment"),
                       ("The Clinic", "Clinic"), ("", "Dentist")]:
        assert not place_names.about(name, text), (name, text)
