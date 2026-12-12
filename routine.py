"""Daily Market Routine: 18 indicators, tarteeb ke saath, last 10 din + trend."""
import io, csv, requests
from datetime import date, datetime, timezone
import yfinance as yf
import db

N = 10
H = {"User-Agent": "Mozilla/5.0"}

# ---------------- helpers ----------------
def yf_series(ticker):
    h = yf.Ticker(ticker).history(period="1mo")["Close"].dropna()
    return [(d.strftime("%Y-%m-%d"), float(v)) for d, v in h.tail(N).items()]

def fred_series(sid):
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                     params={"id": sid}, headers=H, timeout=15)
    rows = list(csv.reader(io.StringIO(r.text)))[1:]
    out = [(d, float(v)) for d, v in rows if v not in ("", ".")]
    return out[-N:]

def treasury_series(col):
    """US Treasury ki official CSV (FRED na chale to backup)."""
    year = date.today().year
    url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
           f"daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
           f"&field_tdr_date_value={year}&submit=time+series+1")
    r = requests.get(url, headers=H, timeout=30)
    out = []
    for row in csv.DictReader(io.StringIO(r.text)):
        v = row.get(col)
        if v in (None, ""):
            continue
        d = datetime.strptime(row["Date"], "%m/%d/%Y").strftime("%Y-%m-%d")
        out.append((d, float(v)))
    return sorted(out)[-N:]

def yield_series(fred_id, tcol):
    try:
        return fred_series(fred_id)
    except Exception:
        return treasury_series(tcol)

def init_snap():
    with db.conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS snapshots(
            key TEXT, day TEXT, value REAL, PRIMARY KEY(key, day))""")

def snap(key, value):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?)",
                  (key, date.today().isoformat(), float(value)))

def snap_series(key):
    with db.conn() as c:
        rows = c.execute("SELECT day, value FROM snapshots WHERE key=? "
                         "ORDER BY day DESC LIMIT ?", (key, N)).fetchall()
    return [(r["day"], r["value"]) for r in reversed(rows)]

def day_of(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")

# ---------------- crypto sources ----------------
def take_snapshots():
    try:  # CoinGecko global: total mcap, BTC.D, USDT.D (sirf aaj ki value)
        g = requests.get("https://api.coingecko.com/api/v3/global",
                         headers=H, timeout=20).json()["data"]
        snap("total_mcap", g["total_market_cap"]["usd"])
        snap("btc_d", g["market_cap_percentage"]["btc"])
        snap("usdt_d", g["market_cap_percentage"]["usdt"])
    except Exception:
        pass
    try:  # Deribit: BTC options open interest (BTC me)
        res = requests.get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency",
                           params={"currency": "BTC", "kind": "option"}, timeout=20).json()["result"]
        snap("options_oi", sum(x.get("open_interest", 0) for x in res))
    except Exception:
        pass

def stable():  # DefiLlama: total stablecoin market cap (history ke saath)
    data = requests.get("https://stablecoins.llama.fi/stablecoincharts/all",
                        headers=H, timeout=30).json()[-N:]
    out = []
    for p in data:
        v = (p.get("totalCirculatingUSD") or p.get("totalCirculating") or {}).get("peggedUSD")
        d = datetime.fromtimestamp(int(p["date"]), timezone.utc).strftime("%Y-%m-%d")
        out.append((d, float(v)))
    return out

def funding():  # BTC perp funding rate (%), din ka average
    def binance():
        j = requests.get("https://fapi.binance.com/fapi/v1/fundingRate",
                         params={"symbol": "BTCUSDT", "limit": 60}, timeout=20).json()
        return [(int(x["fundingTime"]), float(x["fundingRate"])) for x in j]
    def bybit():
        j = requests.get("https://api.bybit.com/v5/market/funding/history",
                         params={"category": "linear", "symbol": "BTCUSDT", "limit": 60},
                         timeout=20).json()["result"]["list"]
        return [(int(x["fundingRateTimestamp"]), float(x["fundingRate"])) for x in j]
    def okx():
        j = requests.get("https://www.okx.com/api/v5/public/funding-rate-history",
                         params={"instId": "BTC-USDT-SWAP", "limit": 100}, timeout=20).json()["data"]
        return [(int(x["fundingTime"]), float(x["fundingRate"])) for x in j]
    rows = None
    for f in (binance, bybit, okx):
        try:
            rows = f()
            if rows:
                break
        except Exception:
            continue
    if not rows:
        raise RuntimeError("Funding API nahi mili (region block ho sakta hai)")
    by = {}
    for ts, r in rows:
        by.setdefault(day_of(ts), []).append(r * 100)
    return [(d, sum(by[d]) / len(by[d])) for d in sorted(by)[-N:]]

def liquidations():
    raise RuntimeError("Free API nahi hai (Coinglass key chahiye). Abhi manual dekho.")

def farside():  # Farside BTC ETF total daily flow (US$ million), best-effort scrape
    import pandas as pd
    html = requests.get("https://farside.co.uk/btc/", headers=H, timeout=30).text
    df = pd.read_html(io.StringIO(html))[0]
    date_col = df.columns[0]
    tot_col = "Total" if "Total" in df.columns else df.columns[-1]
    df["_d"] = pd.to_datetime(df[date_col], format="%d %b %Y", errors="coerce")
    df = df.dropna(subset=["_d"])
    def num(x):
        s = str(x).strip().replace(",", "")
        if s in ("-", "", "nan"):
            return None
        neg = s.startswith("(")
        v = float(s.strip("()"))
        return -v if neg else v
    out = [(r["_d"].strftime("%Y-%m-%d"), num(r[tot_col])) for _, r in df.iterrows()]
    return [(d, v) for d, v in out if v is not None][-N:]

# ---------------- tarteeb (aap ki list) ----------------
ITEMS = [
    ("US10Y",  "yield", lambda: yf_series("^TNX")),
    ("DXY",    "pct",   lambda: yf_series("DX-Y.NYB")),
    ("US20Y",  "yield", lambda: yield_series("DGS20", "20 Yr")),
    ("US2Y",   "yield", lambda: yield_series("DGS2", "2 Yr")),
    ("SPX 500", "pct",  lambda: yf_series("^GSPC")),
    ("NDX",    "pct",   lambda: yf_series("^NDX")),
    ("VIX",    "pct",   lambda: yf_series("^VIX")),
    ("XAUUSD (Gold)", "pct", lambda: yf_series("GC=F")),
    ("USOIL (WTI)",   "pct", lambda: yf_series("CL=F")),
    ("BTC.D %", "abs",  lambda: snap_series("btc_d")),
    ("Crypto Total Market Cap", "pct", lambda: snap_series("total_mcap")),
    ("BTC",    "pct",   lambda: yf_series("BTC-USD")),
    ("USDT.D %", "abs", lambda: snap_series("usdt_d")),
    ("BTC Options Open Interest (BTC)", "pct", lambda: snap_series("options_oi")),
    ("Funding Rate % (BTC)", "abs", funding),
    ("Liquidations", "abs", liquidations),
    ("Farside BTC ETF Flow ($m)", "abs", farside),
]

# ---------------- trend + formatting ----------------
def fmt(v):
    a = abs(v)
    if a >= 1e12: return f"{v/1e12:.2f}T"
    if a >= 1e9:  return f"{v/1e9:.2f}B"
    if a >= 1e6:  return f"{v/1e6:.2f}M"
    if a >= 1000: return f"{v:,.0f}"
    return f"{v:.3f}" if a < 10 else f"{v:,.2f}"

def delta(kind, old, new):
    if kind == "yield": return f"{(new - old) * 100:+.0f} bps"
    if kind == "pct":   return f"{(new - old) / abs(old) * 100:+.2f}%" if old else "-"
    return f"{new - old:+.3f}"

def trend(vals):
    if len(vals) < 3:
        return "⏳ History ban rahi hai"
    k = min(3, len(vals) // 2)
    a, b = sum(vals[:k]) / k, sum(vals[-k:]) / k
    ch = (b - a) / max(abs(a), abs(b), 1e-9) * 100
    return "📈 Up" if ch > 1 else "📉 Down" if ch < -1 else "➡️ Sideways"

def build_row(name, kind, series):
    days = [d for d, _ in series]
    vals = [v for _, v in series]
    return {"name": name, "latest": fmt(vals[-1]), "last_date": days[-1],
            "d1": delta(kind, vals[-2], vals[-1]) if len(vals) > 1 else "-",
            "d10": delta(kind, vals[0], vals[-1]) if len(vals) > 1 else "-",
            "trend": trend(vals), "days": days, "values": vals}

def fetch_routine():
    init_snap()
    take_snapshots()
    rows = []
    for name, kind, fn in ITEMS:
        try:
            s = fn()
            if not s:
                raise ValueError("data nahi mila")
            rows.append(build_row(name, kind, s))
        except Exception as e:
            rows.append({"name": name, "error": str(e)[:150]})
    return {"rows": rows}
