"""Data fetchers. Har ek free source use karta hai (API key ki zaroorat nahi)."""
import requests, feedparser, yfinance as yf

def safe(fn, *a, default=None):
    try:
        return fn(*a)
    except Exception as e:
        return default if default is not None else {"error": str(e)}

def rss(url, n=10):
    feed = feedparser.parse(url)
    return [{"title": e.get("title"), "summary": (e.get("summary") or "")[:300],
             "link": e.get("link")} for e in feed.entries[:n]]

def prices(tickers):
    out = {}
    for t in tickers:
        h = yf.Ticker(t).history(period="5d")["Close"].dropna()
        if len(h) >= 2:
            out[t] = {"last": round(float(h.iloc[-1]), 2),
                      "change_pct": round(float((h.iloc[-1] / h.iloc[-2] - 1) * 100), 2)}
    return out

# ---------- AI ----------
def fetch_ai():
    arxiv = rss("http://export.arxiv.org/api/query?search_query=cat:cs.AI+OR+cat:cs.LG"
                "&sortBy=submittedDate&sortOrder=descending&max_results=10")
    hn = safe(lambda: [
        {"title": h["title"], "url": h.get("url"), "points": h.get("points")}
        for h in requests.get("https://hn.algolia.com/api/v1/search_by_date",
                              params={"query": "LLM", "tags": "story", "hitsPerPage": 15},
                              timeout=20).json()["hits"]], default=[])
    return {"arxiv_papers": arxiv, "hacker_news": hn}

# ---------- Crypto ----------
def fetch_crypto():
    market = safe(lambda: [
        {"coin": c["symbol"], "price": c["current_price"],
         "change_24h": c.get("price_change_percentage_24h_in_currency"),
         "change_7d": c.get("price_change_percentage_7d_in_currency")}
        for c in requests.get("https://api.coingecko.com/api/v3/coins/markets",
                              params={"vs_currency": "usd", "order": "market_cap_desc",
                                      "per_page": 10, "price_change_percentage": "24h,7d"},
                              timeout=20).json()], default=[])
    trending = safe(lambda: [c["item"]["name"] for c in requests.get(
        "https://api.coingecko.com/api/v3/search/trending", timeout=20).json()["coins"]], default=[])
    news = safe(rss, "https://www.coindesk.com/arc/outboundfeeds/rss/", default=[])
    return {"top_coins": market, "trending": trending, "news": news}

# ---------- Finance (US stocks + bonds) ----------
def fetch_finance():
    indices = safe(prices, ["^GSPC", "^IXIC", "^DJI", "^VIX"])
    yields = safe(prices, ["^IRX", "^FVX", "^TNX", "^TYX"])  # 13w, 5y, 10y, 30y yield
    stocks = safe(prices, ["AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "GOOGL"])
    news = safe(rss, "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC,AAPL,NVDA"
                     "&region=US&lang=en-US", default=[])
    return {"indices": indices, "treasury_yields_pct": yields,
            "watchlist": stocks, "news": news}
