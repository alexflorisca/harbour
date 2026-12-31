"""Where in a shop something is, so a shopping list can be walked down once: vegetables together, spices together.

Read from the words alone, on this computer. The longest name in a line decides, then the last one, as English puts the
thing itself last: "vegetable stock" is stock, and "black pepper" isn't with the peppers. What isn't known goes at the end."""

import re

from .ingredients import singular

VEG, BREAD, MEAT, DAIRY, GRAINS, TINS, BAKING, SAUCES, SPICES, NUTS, SNACKS, DRINKS, FROZEN, HOUSE, HEALTH, BABY = (
    "Fruit and vegetables", "Bread and cakes", "Meat and fish", "Dairy, eggs and chilled", "Pasta, rice and pulses",
    "Tins and stock", "Baking", "Oils, sauces and spreads", "Herbs and spices", "Nuts, seeds and dried fruit",
    "Cereal and snacks", "Drinks", "Frozen", "Household", "Toiletries and health", "Baby and pets")
OTHER = "Everything else"
#: In the order they are walked past.
AISLES = [VEG, BREAD, MEAT, DAIRY, GRAINS, TINS, BAKING, SAUCES, SPICES, NUTS, SNACKS, DRINKS, FROZEN, HOUSE, HEALTH, BABY, OTHER]

_KNOWN = {
    VEG: """apple, apricot, artichoke, asparagus, aubergine, eggplant, avocado, baby corn, banana, basil, bean sprout, beansprout,
        beet, beetroot, berry, blackberry, blueberry, bok choy, pak choi, broad bean, broccoli, brussels sprout, brussel sprout,
        butternut, cabbage, carrot, cauliflower, cavolo nero, celeriac, celery, chard, cherry, chicory, chilli, chili, chile, chive,
        cilantro, clementine, coriander, corn, corn on the cob, courgette, zucchini, cranberry, cress, cucumber, edamame, endive,
        fennel, fennel bulb, fig, french bean, fruit, garlic, ginger, grape, grapefruit, green bean, green onion, greens, jalapeno,
        jalapeño, kale, kiwi, kohlrabi, leek, lemon, lemon juice, lemon zest, lemongrass, lettuce, lime, lime juice, lime zest,
        mandarin, mango, mangetout, melon, mint, mushroom, nectarine, okra, onion, orange, orange zest, papaya, parsley, parsnip,
        passion fruit, pea shoot, peach, pear, pepper bell, bell pepper, green pepper, red pepper, yellow pepper, orange pepper,
        sweet pepper, romano pepper, hot pepper, chilli pepper, chili pepper, pineapple, plum, pomegranate, potato, pumpkin, radish,
        raspberry, rhubarb, rocket, arugula, runner bean, salad, salad leaf, satsuma, scallion, scotch bonnet, shallot, snap pea,
        spinach, spring greens, spring onion, sprout, squash, strawberry, sugar snap, swede, sweet potato, sweetcorn, tomato, turnip,
        vegetable, veg, watercress, watermelon, yam""",
    BREAD: """bagel, baguette, bap, bread, brioche, bun, burger bun, cake, chapati, ciabatta, croissant, crumpet, flatbread, focaccia,
        loaf, muffin, naan, panettone, pastry, pitta, pita, roll, bread roll, scone, sourdough, tortilla, wrap, wraps, roti""",
    MEAT: """anchovy, bacon, beef, brisket, burger, chicken, chorizo, cod, crab, duck, fish, gammon, haddock, halibut, ham, lamb,
        lardon, lobster, mackerel, meat, meatball, mince, mussel, oxtail, pancetta, pepperoni, pork, prawn, prosciutto, rib, salami,
        salmon, sardine, sausage, sea bass, seafood, shrimp, sirloin, squid, steak, trout, tuna steak, turkey, veal, venison""",
    DAIRY: """brie, butter, buttermilk, camembert, cheddar, cheese, cottage cheese, cream, crème fraîche, creme fraiche, custard,
        egg, egg white, egg yolk, falafel, feta, gouda, gruyere, gruyère, halloumi, houmous, hummus, kefir, margarine, mascarpone,
        milk, mozzarella, paneer, parmesan, pecorino, quark, ricotta, seitan, skyr, stilton, tempeh, tofu, yoghurt, yogurt,
        fresh pasta, puff pastry, shortcrust pastry, filo pastry, pizza dough""",
    GRAINS: """barley, bean, black bean, borlotti bean, buckwheat, bulgur, bulgur wheat, butter bean, cannellini bean, chana dal,
        chickpea, couscous, dal, daal, dahl, egg noodle, farro, freekeh, gnocchi, haricot bean, kidney bean, lasagne, lasagna, lentil,
        linguine, macaroni, millet, moong, mung, mung bean, noodle, orzo, pasta, pearl barley, penne, pinto bean, polenta, pulse,
        quinoa, ramen, rice, rice noodle, rigatoni, risotto, soba, spaghetti, split pea, tagliatelle, toor, udon, urad, fusilli""",
    TINS: """baked bean, bouillon, broth, chopped tomato, coconut cream, coconut milk, passata, plum tomato tin, soup, stock,
        stock cube, stock pot, sun-dried tomato, tin tomato, tinned tomato, canned tomato, tomato paste, tomato puree, tomato purée,
        tuna, olive, caper, gherkin, pickle, sauerkraut, kimchi""",
    BAKING: """agar, almond extract, arrowroot, baking powder, baking soda, bicarbonate of soda, bicarb, breadcrumb, caster sugar,
        chocolate chip, cocoa, cocoa powder, coconut sugar, condensed milk, corn flour, cornflour, cornstarch, cream of tartar,
        dark chocolate, evaporated milk, flour, food colouring, gelatine, gelatin, golden syrup, icing, icing sugar, jaggery, marzipan,
        molasses, oat, oatmeal, porridge oat, rolled oat, semolina, sugar, sweetener, syrup, treacle, vanilla, vanilla extract,
        vanilla essence, yeast, desiccated coconut, coconut, corn syrup""",
    SAUCES: """almond butter, bbq sauce, chilli oil, chilli sauce, chutney, coconut oil, curry paste, dressing, fish sauce, ghee, gravy,
        harissa, hoisin, honey, horseradish, hot sauce, jam, ketchup, marinade, marmalade, marmite, mayonnaise, mayo, mirin, miso,
        mustard, nutella, oil, olive oil, oyster sauce, peanut butter, pesto, relish, salsa, sauce, soy, soy sauce, spread, sriracha,
        tabasco, tahini, tamari, tamarind, tomato ketchup, tomato sauce, vinegar, worcestershire sauce, maple syrup, paste""",
    SPICES: """allspice, amchoor, amchur, asafoetida, asafetida, hing, heeng, bay, bay leaf, black pepper, white pepper, caraway, cardamom,
        cayenne, cayenne pepper, chilli flake, chilli powder, chili powder, chipotle, cinnamon, clove, coriander seed, cumin,
        cumin seed, curry leaf, curry powder, dill, dukkah, fennel seed, fenugreek, five spice, garam masala, garlic granule, garlic
        powder, ginger powder, herb, herbes de provence, juniper, mace, marjoram, masala, methi, mixed herb, mixed spice, mustard seed,
        nigella, nigella seed, nutmeg, onion powder, oregano, paprika, pepper, peppercorn, ras el hanout, red pepper flake, rosemary,
        saffron, sage, salt, seasoning, smoked paprika, spice, star anise, sumac, szechuan pepper, sichuan pepper, tarragon, thyme,
        turmeric, za'atar, zaatar, zatar""",
    NUTS: """almond, brazil nut, cashew, chestnut, chia, chia seed, currant, date, dried apricot, dried cranberry, dried fig,
        dried fruit, flaxseed, linseed, hazelnut, macadamia, nut, peanut, pecan, pine nut, pistachio, poppy seed, prune, pumpkin seed,
        raisin, seed, sesame, sesame seed, sultana, sunflower seed, trail mix, walnut""",
    SNACKS: """biscuit, cereal, cereal bar, chocolate, cookie, corn flake, cornflake, cracker, crisp, chip, granola, muesli, oatcake,
        popcorn, porridge, pretzel, rice cake, sweet, snack, weetabix, tortilla chip, breadstick""",
    DRINKS: """ale, beer, champagne, cider, coffee, coffee bean, coke, cola, cordial, drink, fizzy water, gin, herbal tea, juice, kombucha,
        lager, lemonade, oat drink, prosecco, rum, rum, soda, sparkling water, squash drink, tea, tea bag, teabag, tonic, tonic water, vodka,
        water, whisky, wine, brandy""",
    FROZEN: """fish finger, frozen, ice cream, ice cube, ice lolly, ice, oven chip, sorbet, waffle""",
    HOUSE: """aluminium foil, bag, baking paper, baking parchment, battery, bin bag, bin liner, bleach, bulb, candle, charcoal, cleaner,
        cleaning spray, cling film, clingfilm, descaler, detergent, dishwasher salt, dishwasher tablet, fabric softener, foil,
        freezer bag, glue, greaseproof paper, kitchen roll, kitchen towel, laundry, light bulb, lightbulb, limescale remover, loo roll,
        match, napkin, paper towel, rinse aid, rubber glove, sandwich bag, scourer, sponge, tape, tin foil, toilet paper, toilet roll,
        washing capsule, washing liquid, washing powder, washing up liquid, washing-up liquid, birthday card, card, wrapping paper""",
    HEALTH: """bandage, body wash, conditioner, contact lens solution, cotton bud, cotton wool, dental floss, deodorant, face cream, floss,
        hand cream, hand wash, handwash, ibuprofen, medicine, moisturiser, mouthwash, paracetamol, plaster, razor, razor blade,
        sanitary pad, sanitary towel, shampoo, shaving foam, shower gel, soap, sun cream, suncream, sunscreen, tampon, tissue,
        toothbrush, toothpaste, vitamin""",
    BABY: """baby food, baby milk, baby wipe, bird food, cat food, cat litter, dog food, dog treat, formula, nappy, nappies, diaper, wipe,
        pet food, bird seed""",
}


def _words(text: str) -> list[str]:
    return [singular(w) for w in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", text.lower())]


_AISLE = {tuple(_words(name)): aisle for aisle, names in _KNOWN.items() for name in names.split(",")}
_LONGEST = max(map(len, _AISLE))
# Fresh ones are with the vegetables, dried ones with the spices.
_EITHER = set("basil chilli chili chile chive cilantro coriander fennel garlic ginger mint onion parsley".split())
_DRIED = set("dried ground powder powdered flake granule".split())
_USUALLY_DRIED = set("dill oregano rosemary sage tarragon thyme".split())
_FRESH = set("fresh bunch sprig leaf handful pot".split())


def aisle(what: str, line: str = "") -> str:
    """The aisle for `what`, one of AISLES. `line` is all that was written, which can say it is dried or fresh."""
    # "Lime or lemon juice": the first will do.
    words = _words(re.split(r"(?<!\s)\s+or\s+|[,;/(]", what.strip(), maxsplit=1)[0])
    said = {*words, *_words(line)}
    if "frozen" in said:
        return FROZEN
    if re.search(r"\bpeppers\b", what, re.IGNORECASE) and "black" not in said:
        return VEG
    found = max(((n, at, name) for at in range(len(words)) for n in range(1, _LONGEST + 1)
                 if (name := tuple(words[at:at + n])) in _AISLE and at + n <= len(words)), default=None)
    if not found:
        return OTHER
    name = found[2]
    if len(name) == 1 and name[0] == "seed" and len(words) > 1 and (before := _AISLE.get((words[-2],))) == SPICES:
        return before  # "cardamom seeds"
    if name[-1] in _EITHER and said & _DRIED:
        return SPICES
    if name[-1] in _USUALLY_DRIED and said & _FRESH and not said & _DRIED:
        return VEG
    return _AISLE[name]


# How many grams a cup of it weighs, for buying by weight what a recipe measures by the cup.
_CUP = {name: grams for names, grams in [
    ("flour cornflour cornstarch cocoa", 125), ("icing", 120), ("sugar jaggery", 200), ("oat oatmeal granola muesli cereal", 90),
    ("breadcrumb couscous quinoa bulgur polenta semolina barley", 175), ("rice lentil dal daal dahl moong mung bean chickpea pea", 190),
    ("pasta macaroni penne fusilli noodle", 100), ("butter margarine", 227), ("cheese cheddar parmesan mozzarella feta", 110),
    ("ricotta mascarpone", 245), ("spinach kale rocket arugula lettuce salad greens chard watercress", 30),
    ("basil parsley cilantro coriander mint", 25), ("mushroom", 75), ("coconut", 85), ("chocolate", 170), ("almond walnut pecan nut", 120),
    ("berry blueberry raspberry strawberry", 145), ("raisin sultana currant date", 150)] for name in names.split()}
_BY_AISLE = {VEG: 130, GRAINS: 180, NUTS: 140, MEAT: 140}
_POURED = set("milk juice stock broth cream oil sauce water passata puree purée wine vinegar syrup yogurt yoghurt buttermilk soup".split())


def grams_per_cup(what: str) -> float | None:
    """None for what is poured, or what isn't known."""
    words = _words(re.split(r"(?<!\s)\s+or\s+|[,;/(]", what, maxsplit=1)[0])
    if set(words) & _POURED:
        return None
    return next((_CUP[w] for w in reversed(words) if w in _CUP), _BY_AISLE.get(aisle(what)))
