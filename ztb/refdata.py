"""Static reference data used by the generator."""

# code, name, region, is_high_risk, weight (share of customers/merchants)
COUNTRIES = [
    ("PL", "Poland", "EU", 0, 40), ("DE", "Germany", "EU", 0, 10), ("FR", "France", "EU", 0, 6),
    ("ES", "Spain", "EU", 0, 4), ("IT", "Italy", "EU", 0, 4), ("NL", "Netherlands", "EU", 0, 3),
    ("CZ", "Czechia", "EU", 0, 3), ("SK", "Slovakia", "EU", 0, 1), ("LT", "Lithuania", "EU", 0, 1),
    ("SE", "Sweden", "EU", 0, 2), ("AT", "Austria", "EU", 0, 2), ("IE", "Ireland", "EU", 0, 1),
    ("GB", "United Kingdom", "UK", 0, 6), ("NO", "Norway", "EEA", 0, 1), ("CH", "Switzerland", "EEA", 0, 2),
    ("US", "United States", "NA", 0, 5), ("CA", "Canada", "NA", 0, 1), ("UA", "Ukraine", "EU-East", 0, 3),
    ("TR", "Turkey", "EU-East", 1, 1), ("AE", "United Arab Emirates", "ME", 1, 1),
    ("CN", "China", "APAC", 0, 1), ("JP", "Japan", "APAC", 0, 1), ("SG", "Singapore", "APAC", 0, 1),
    ("IN", "India", "APAC", 0, 1), ("BR", "Brazil", "LATAM", 0, 1), ("NG", "Nigeria", "AF", 1, 1),
]

# code, name, minor units, approx. units per 1 EUR, weight in transactions
CURRENCIES = [
    ("EUR", "Euro", 2, 1.0, 30), ("PLN", "Polish zloty", 2, 4.30, 40), ("USD", "US dollar", 2, 1.08, 10),
    ("GBP", "Pound sterling", 2, 0.85, 5), ("CHF", "Swiss franc", 2, 0.95, 2), ("CZK", "Czech koruna", 2, 25.2, 2),
    ("SEK", "Swedish krona", 2, 11.4, 1), ("NOK", "Norwegian krone", 2, 11.6, 1), ("DKK", "Danish krone", 2, 7.46, 1),
    ("HUF", "Hungarian forint", 2, 395.0, 1), ("UAH", "Ukrainian hryvnia", 2, 44.0, 2), ("TRY", "Turkish lira", 2, 35.0, 1),
    ("AED", "UAE dirham", 2, 3.97, 1), ("JPY", "Japanese yen", 0, 162.0, 1), ("CNY", "Chinese yuan", 2, 7.8, 1),
    ("SGD", "Singapore dollar", 2, 1.45, 1), ("INR", "Indian rupee", 2, 90.0, 1), ("BRL", "Brazilian real", 2, 5.9, 1),
    ("CAD", "Canadian dollar", 2, 1.47, 1), ("NGN", "Nigerian naira", 2, 1650.0, 1),
]

FIRST_NAMES = ["Anna", "Piotr", "Katarzyna", "Tomasz", "Maria", "Jan", "Agnieszka", "Pawel", "Magdalena",
               "Michal", "Ewa", "Krzysztof", "Joanna", "Marcin", "Aleksandra", "Lukasz", "Zofia", "Jakub",
               "Emma", "Liam", "Olivia", "Noah", "Sophie", "Lucas", "Mia", "Leon", "Hannah", "Felix"]
LAST_NAMES = ["Nowak", "Kowalski", "Wisniewski", "Wojcik", "Kowalczyk", "Kaminski", "Lewandowski", "Zielinski",
              "Szymanski", "Wozniak", "Dabrowski", "Mazur", "Krawczyk", "Muller", "Schmidt", "Schneider",
              "Fischer", "Martin", "Bernard", "Smith", "Jones", "Brown", "Garcia", "Rossi", "Novak"]
CITIES = ["Krakow", "Warszawa", "Wroclaw", "Gdansk", "Poznan", "Lodz", "Katowice", "Berlin", "Munich", "Paris",
          "Madrid", "Rome", "Amsterdam", "Prague", "Vienna", "London", "Dublin", "New York", "Tokyo", "Singapore"]
MERCHANT_WORDS = ["Market", "Shop", "Store", "Cafe", "Pharmacy", "Travel", "Electronics", "Fuel", "Books",
                  "Fashion", "Grocery", "Cinema", "Hotel", "Airlines", "Software", "Games", "Sport", "Beauty"]
MCC = ["5411", "5812", "5541", "5912", "4511", "7011", "5732", "5942", "5651", "7832", "5814", "5999",
       "5311", "4121", "5815", "7372", "5941", "7230"]

SEGMENTS = (["RETAIL", "PREMIUM", "SME", "CORPORATE"], [0.75, 0.15, 0.08, 0.02])
CHANNELS = (["CARD", "TRANSFER", "BLIK"], [0.70, 0.20, 0.10])
TX_STATUSES = (["SETTLED", "AUTHORIZED", "PENDING", "DECLINED", "REFUNDED", "EXPIRED"],
               [0.80, 0.05, 0.05, 0.05, 0.03, 0.02])
ACCOUNT_STATUSES = (["ACTIVE", "BLOCKED", "CLOSED"], [0.92, 0.03, 0.05])
CARD_BRANDS = (["VISA", "MASTERCARD", "AMEX"], [0.55, 0.40, 0.05])
CARD_TYPES = (["DEBIT", "CREDIT", "VIRTUAL"], [0.60, 0.25, 0.15])
CARD_STATUSES = (["ACTIVE", "BLOCKED", "EXPIRED"], [0.90, 0.03, 0.07])
KYC_DOCS = (["ID_CARD", "PASSPORT", "DRIVING_LICENSE"], [0.6, 0.3, 0.1])
KYC_STATUSES = (["VERIFIED", "PENDING", "REJECTED", "EXPIRED"], [0.85, 0.05, 0.03, 0.07])
RISK_LEVELS = (["LOW", "MEDIUM", "HIGH"], [0.80, 0.15, 0.05])
FRAUD_RULES = ["VELOCITY", "GEO_MISMATCH", "AML_THRESHOLD", "ML_SCORE", "NEW_DEVICE"]
ALERT_STATUSES = (["OPEN", "INVESTIGATING", "CONFIRMED", "DISMISSED"], [0.40, 0.15, 0.10, 0.35])
