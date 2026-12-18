"""News sources collected every day.

Each source is an RSS/Atom feed. Google News RSS queries restricted to one site
(`site:...`) are used as a stable route to newspapers whose own feeds change often.
Add, remove or disable sources here; nothing else needs to change.

group  : Government | Newspaper | Market | Aggregator | API
agri   : True when the feed itself is agriculture-focused (helps the lite keyword filter)
"""

def gnews(query):
    from urllib.parse import quote_plus
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"


SOURCES = [
    # ---------------- Government ----------------
    {
        "id": "pib",
        "name": "Press Information Bureau (PIB)",
        "group": "Government",
        "url": "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        # PIB's server often refuses automated requests (HTTP 403). When that happens the same
        # PIB releases are collected through Google News, limited to pib.gov.in.
        "fallback": gnews("site:pib.gov.in when:7d"),
        "home": "https://pib.gov.in/",
        "agri": False,  # all ministries: the relevance step keeps the agriculture releases
        "enabled": True,
    },
    {
        "id": "pib_agri",
        "name": "PIB – Ministry of Agriculture & Farmers Welfare",
        "group": "Government",
        "url": gnews('site:pib.gov.in (agriculture OR farmers OR kisan OR crop OR "Ministry of Agriculture")'),
        "home": "https://pib.gov.in/",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "gov_agri",
        "name": "Govt. agriculture portals (ICAR, APEDA, agricoop)",
        "group": "Government",
        "url": gnews("site:icar.org.in OR site:apeda.gov.in OR site:agriwelfare.gov.in OR site:agricoop.nic.in"),
        "home": "https://icar.org.in/",
        "agri": True,
        "enabled": True,
    },
    # ---------------- Newspapers ----------------
    {
        "id": "et_agri",
        "name": "The Economic Times – Agriculture",
        "group": "Newspaper",
        "url": "https://economictimes.indiatimes.com/news/economy/agriculture/rssfeeds/1202099874.cms",
        "home": "https://economictimes.indiatimes.com/news/economy/agriculture",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "hbl_agri",
        "name": "The Hindu BusinessLine – Agri-Business",
        "group": "Newspaper",
        "url": "https://www.thehindubusinessline.com/economy/agri-business/feeder/default.rss",
        "home": "https://www.thehindubusinessline.com/economy/agri-business/",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "hindu_agri",
        "name": "The Hindu – Agriculture",
        "group": "Newspaper",
        "url": "https://www.thehindu.com/sci-tech/agriculture/feeder/default.rss",
        "home": "https://www.thehindu.com/sci-tech/agriculture/",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "dte_agri",
        "name": "Down To Earth – Agriculture",
        "group": "Newspaper",
        "url": gnews("site:downtoearth.org.in agriculture"),
        "home": "https://www.downtoearth.org.in/agriculture",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "bs_agri",
        "name": "Business Standard – Agriculture",
        "group": "Newspaper",
        "url": gnews("site:business-standard.com agriculture farmers"),
        "home": "https://www.business-standard.com/",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "fe_agri",
        "name": "Financial Express – Agriculture",
        "group": "Newspaper",
        "url": gnews("site:financialexpress.com agriculture"),
        "home": "https://www.financialexpress.com/about/agriculture/",
        "agri": True,
        "enabled": True,
    },
    {
        "id": "krishijagran",
        "name": "Krishi Jagran",
        "group": "Newspaper",
        "url": gnews("site:krishijagran.com"),
        "home": "https://krishijagran.com/",
        "agri": True,
        "enabled": True,
    },
    # ---------------- Market ----------------
    {
        "id": "market",
        "name": "Agri commodity & mandi market news",
        "group": "Market",
        "url": gnews('India (mandi prices OR MSP OR "commodity prices" OR NCDEX OR "agri exports") when:7d'),
        "home": "https://agmarknet.gov.in/",
        "agri": True,
        "enabled": True,
    },
    # ---------------- Aggregator ----------------
    {
        "id": "gnews_agri",
        "name": "Google News – Indian agriculture",
        "group": "Aggregator",
        "url": gnews("India agriculture farmers when:2d"),
        "home": "https://news.google.com/",
        "agri": True,
        "enabled": True,
    },
]

# Optional keyed APIs (used only when a key is present in .env)
API_SOURCES = [
    {"id": "newsapi", "name": "NewsAPI.org", "group": "API", "home": "https://newsapi.org/"},
    {"id": "gnewsio", "name": "GNews.io", "group": "API", "home": "https://gnews.io/"},
    {"id": "newsdata", "name": "NewsData.io", "group": "API", "home": "https://newsdata.io/"},
]
