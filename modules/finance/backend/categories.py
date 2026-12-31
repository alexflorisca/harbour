"""What money was spent on, guessed from who it went to, and learned from every correction.

A transaction's category comes from, in order: a rule learned when its category was changed by hand, then a list of
well-known UK merchants and words, then its direction (money in is Income). Changing one transaction's category
teaches every past and future one from the same place.
"""

import re

# (key, label, kind). Kind says how the plan treats it: income, bills (fixed, due every period), spending
# (flexible), savings, or transfer (money moving between your own accounts, which isn't spending).
CATEGORIES: list[tuple[str, str, str]] = [
    ("income", "Income", "income"),
    ("bills", "Bills", "bills"),
    ("housing", "Rent and mortgage", "bills"),
    ("subscriptions", "Subscriptions", "bills"),
    ("groceries", "Groceries", "spending"),
    ("eating_out", "Eating out", "spending"),
    ("transport", "Transport", "spending"),
    ("shopping", "Shopping", "spending"),
    ("home", "Home", "spending"),
    ("health", "Health", "spending"),
    ("fun", "Going out and fun", "spending"),
    ("travel", "Holidays", "spending"),
    ("gifts", "Gifts and giving", "spending"),
    ("cash", "Cash", "spending"),
    ("cards", "Cards and pay later", "spending"),
    ("fees", "Fees and interest", "spending"),
    ("other", "Other", "spending"),
    ("savings", "Savings", "savings"),
    ("transfer", "Between my accounts", "transfer"),
]
KEYS = {k for k, _, _ in CATEGORIES}
KIND = {k: kind for k, _, kind in CATEGORIES}

# Words in a transaction's description or payee, by category. Checked in this order, so "uber eats" is eating out
# before "uber" is transport.
_WORDS: list[tuple[str, tuple[str, ...]]] = [
    # Fuel first, so a supermarket's petrol station isn't the weekly shop.
    ("transport", ("petrol", "fuel", "filling station", "service station")),
    ("cards", ("american express", "amex", "barclaycard", "capital one", "mbna", "credit card", "klarna", "clearpay",
               "laybuy", "paypal credit", "paypal pay in 3", "zilch", "monzo flex", "jaja", "aqua card", "vanquis")),
    ("eating_out", ("uber eats", "deliveroo", "just eat", "justeat", "pret a manger", "pret ", "starbucks", "costa",
                    "caffe nero", "greggs", "mcdonald", "burger king", "kfc", "nando", "pizza", "wagamama", "leon ",
                    "itsu", "wasabi", "five guys", "domino", "restaurant", "cafe", "coffee", "bakery", "pub ",
                    "wetherspoon", "brewdog", "dishoom", "pizza express", "franco manca", "honest burgers",
                    "byron", "gbk", "gourmet burger", "zizzi", "prezzo", "bella italia", "ask italian", "côte", "cote brasserie",
                    "yo sushi", "wahaca", "tortilla", "chipotle", "subway", "pizza hut", "papa john", "toby carvery",
                    "harvester", "beefeater", "frankie & benny", "las iguanas", "turtle bay", "giraffe", "pho",
                    "bills restaurant", "hawksmoor", "flat iron", "bao", "busaba", "rosa's thai", "tim hortons", "joe & the juice",
                    "black sheep coffee", "gail's", "paul uk", "eat.", "popeyes", "taco bell", "wingstop", "bistro",
                    "brasserie", "trattoria", "pizzeria", "grill", "diner", "takeaway", "kebab", "sushi", "noodle")),
    ("groceries", ("tesco", "sainsbury", "asda", "morrisons", "aldi", "lidl", "waitrose", "ocado", "co-op", "coop ",
                   "co op", "iceland", "m&s food", "marks & spencer simply food", "m&s simply food", "spar ",
                   "budgens", "farmfoods", "whole foods", "planet organic", "abel & cole", "gousto", "hellofresh",
                   "riverford", "nisa", "deli", "greengrocer", "butcher", "fishmonger", "farm shop", "londis", "one stop",
                   "premier stores", "costcutter", "booths", "m local", "little waitrose")),
    ("housing", ("rent", "mortgage", "letting", "lettings", "landlord", "nationwide bs mortgage")),
    ("subscriptions", ("netflix", "spotify", "disney plus", "disney+", "amazon prime", "prime video", "apple.com/bill",
                       "apple music", "icloud", "google storage", "google one", "youtube premium", "audible",
                       "now tv", "nowtv", "patreon", "chatgpt", "openai", "anthropic", "claude.ai", "github",
                       "dropbox", "microsoft 365", "adobe", "headspace", "calm.com", "strava", "duolingo",
                       "google play", "railway", "medium", "medium monthly", "vercel", "cloudflare", "fly.io",
                       "digitalocean", "linode", "hetzner", "namecheap", "squarespace", "wix", "youtube", "kindle",
                       "playstation plus", "xbox game pass", "nintendo online", "tidal", "deezer", "paramount",
                       "the guardian", "times newspapers", "economist", "substack", "1password", "notion")),
    ("bills", ("council tax", "octopus energy", "british gas", "edf", "e.on", "eon next", "ovo", "bulb", "scottish power",
               "so energy", "thames water", "severn trent", "anglian water", "united utilities", "yorkshire water",
               "southern water", "affinity water", "tv licen", "bt group", "bt broadband", "virgin media", "sky uk",
               "sky digital", "talktalk", "plusnet", "hyperoptic", "community fibre", "vodafone", "ee limited", "ee ",
               "o2 ", "three.co", "giffgaff", "smarty", "lebara", "insurance", "aviva", "direct line", "admiral",
               "legal & general", "vitality", "dvla", "gym", "puregym", "the gym group", "virgin active",
               "better leisure", "nuffield", "everyone active", "leisure centre", "david lloyd", "anytime fitness",
               "bannatyne", "fusion lifestyle", "bristol water", "wessex water", "south west water", "dwr cymru")),
    ("transport", ("tfl", "transport for london", "trainline", "national rail", "lner", "gwr", "avanti",
                   "southern rail", "southeastern", "thameslink", "northern rail", "uber", "bolt", "addison lee",
                   "free now", "lime", "santander cycles", "dott", "tier", "voi", "beryl", "garage", "vehicle", "motors",
                   "cars", "car wash", "mot", "tyres", "kwik fit", "halfords", "rac", "aa membership", "taxi", "cabs", "shell", "bp ", "esso", "texaco", "jet ", "petrol",
                   "parking", "ringgo", "paybyphone", "justpark", "dart charge", "congestion", "ulez", "zipcar",
                   "enterprise rent", "stagecoach", "first bus", "arriva", "national express", "megabus")),
    ("travel", ("airbnb", "booking.com", "expedia", "easyjet", "ryanair", "british airways", "jet2", "wizz",
                "eurostar", "premier inn", "travelodge", "hotel", "hostel", "skyscanner", "tui ", "virgin atlantic")),
    ("health", ("boots", "superdrug", "pharmacy", "chemist", "lloyds pharmacy", "dentist", "dental", "optician",
                "specsavers", "vision express", "physio", "physiotherapy", "bupa", "nhs", "doctor", "clinic", "osteopath",
                "osteopathy", "chiro", "chiropractic", "chiropractor", "healing", "therapy", "therapist", "counselling",
                "massage", "acupuncture", "treatment rooms", "hospital", "yoga", "pilates")),
    ("home", ("ikea", "b&q", "wickes", "homebase", "screwfix", "toolstation", "dunelm", "john lewis", "habitat",
              "argos", "wilko", "the range", "robert dyas", "made.com", "wayfair", "cleaning")),
    ("fun", ("cinema", "odeon", "vue ", "cineworld", "picturehouse", "everyman", "ticketmaster", "see tickets",
             "dice.fm", "eventbrite", "theatre", "museum", "steam", "playstation", "xbox", "nintendo", "bowling",
             "spotify live", "football", "five-a-side", "climbing", "bouldering", "golf", "tennis", "cricket club")),
    ("gifts", ("donation", "charity", "justgiving", "gofundme", "oxfam", "red cross", "moonpig", "funky pigeon",
               "interflora", "children in need", "comic relief", "macmillan", "cancer research", "british heart",
               "rspca", "unicef", "shelter", "wateraid")),
    ("shopping", ("amazon", "amzn", "ebay", "etsy", "asos", "zara", "h&m", "uniqlo", "primark", "next ", "boohoo",
                  "zalando", "vinted", "depop", "apple store", "currys", "waterstones", "whsmith", "tk maxx",
                  "marks & spencer", "m&s", "selfridges", "harrods", "decathlon", "sports direct", "jd sports")),
    ("cash", ("atm", "cash withdrawal", "cash machine", "link atm", "cashpoint")),
    ("fees", ("interest charged", "overdraft", "monthly fee", "account fee", "late fee", "non-sterling", "foreign fee")),
    ("savings", ("vanguard", "trading 212", "freetrade", "hargreaves", "aj bell", "nutmeg", "moneybox", "chip ",
                 "plum ", "premium bonds", "ns&i", "isa")),
    ("income", ("salary", "payroll", "wages", "hmrc refund", "tax refund", "dividend", "interest paid", "cashback")),
]

_NOISE = re.compile(r"(\*|#|\bref\b.*$|\b(card|payment|purchase|pos|dd|so|fpi|fpo|bgc|vis|visa|contactless|"
                    r"direct debit|standing order|faster payment|to|from|gb|gbr|london|uk|ltd|limited|plc)\b|\b\d+\b|\d{3,}|"
                    r"[^\w&+.\s])", re.I)


def merchant_key(text: str) -> str:
    """The part of a description that names who was paid, the same each time: "CARD PAYMENT TO TESCO STORES 2041
    ON 12 DEC" and "Tesco Stores 3112" are both "tesco stores"."""
    text = re.sub(r"\bon \d{1,2} \w{3}\b", " ", text.lower())
    words = [w for w in (w.strip(".") for w in _NOISE.sub(" ", text).split()) if w]
    return " ".join(words[:3])


_PATTERNS = [(category, re.compile("|".join(rf"(?<!\w){re.escape(w.strip())}(?:'?s)?(?!\w)" for w in words)))
             for category, words in _WORDS]


def guess(text: str, amount: int) -> str:
    """A category from the words alone, for a transaction no rule covers."""
    t = " ".join(re.sub(r"\*", " ", text.lower()).split())
    for category, pattern in _PATTERNS:
        if category == "income" and amount < 0:
            continue
        if pattern.search(t):
            return category
    return "income" if amount > 0 else "other"


def tidy(name: str) -> str:
    """A name as people write it: "netflix.com" is "Netflix.com", "TESCO STORES" is "Tesco Stores"."""
    if name != name.lower() and name != name.upper():
        return name
    return " ".join(w.upper() if w.lower() in INITIALS else w if any(ch.isdigit() for ch in w) or w in ("&",)
                    else w[:1].upper() + w[1:].lower() for w in name.split())


# Names people write in capitals. Other short words ("TAX", "TO", "LTD") read better in ordinary case.
INITIALS = {"ee", "bt", "o2", "uk", "tfl", "hmrc", "dvla", "nhs", "aa", "rac", "bp", "hsbc", "tsb", "rbs", "dhl", "dpd",
            "ups", "tv", "jd", "gbk", "pdsa", "rspca", "rspb", "ymca", "tkmaxx", "hp", "ibm", "bbc", "itv", "dfs", "atm",
            "cex", "edf", "sse", "npower", "vat"}
