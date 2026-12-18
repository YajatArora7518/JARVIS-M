# actions/stock_market.py
# Production-Grade Read-Only Stock Market & Financial Intelligence Engine for JARVIS
# Indian & Global Equities, Indices, Market Status, Watchlists, Price Alerts & Hinglish Voice Formatting
# STRICT SAFETY: READ-ONLY EDUCATIONAL DATA ONLY. NO TRADING, NO BROKERAGE ACCESS.

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo
import requests

from core.storage_security import atomic_write_json, safe_read_json

logger = logging.getLogger("JARVIS.StockMarket")

ROOT = Path(__file__).resolve().parent.parent
WATCHLIST_FILE = ROOT / "memory" / "watchlist.json"
ALERTS_FILE = ROOT / "memory" / "price_alerts.json"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Common symbol dictionary for Indian and global markets
SYMBOL_MAP = {
    # Indian Benchmark Indices
    "nifty": "^NSEI",
    "nifty 50": "^NSEI",
    "nifty50": "^NSEI",
    "nifty fifty": "^NSEI",
    "निफ्टी": "^NSEI",
    "sensex": "^BSESN",
    "bse sensex": "^BSESN",
    "bsesn": "^BSESN",
    "सेंसेक्स": "^BSESN",
    "bank nifty": "^NSEBANK",
    "banknifty": "^NSEBANK",
    "nifty bank": "^NSEBANK",
    "nifty it": "^CNXIT",
    "midcap nifty": "^NSEMDCP50",

    # Major Indian Equities (NSE)
    "reliance": "RELIANCE.NS",
    "ril": "RELIANCE.NS",
    "reliance industries": "RELIANCE.NS",
    "tcs": "TCS.NS",
    "tata consultancy": "TCS.NS",
    "infosys": "INFY.NS",
    "infy": "INFY.NS",
    "hdfc": "HDFCBANK.NS",
    "hdfc bank": "HDFCBANK.NS",
    "hdfcbank": "HDFCBANK.NS",
    "icici": "ICICIBANK.NS",
    "icici bank": "ICICIBANK.NS",
    "sbi": "SBIN.NS",
    "sbin": "SBIN.NS",
    "state bank of india": "SBIN.NS",
    "tata motors": "TATAMOTORS.NS",
    "tatamotors": "TATAMOTORS.NS",
    "itc": "ITC.NS",
    "bharti airtel": "BHARTIARTL.NS",
    "airtel": "BHARTIARTL.NS",
    "wipro": "WIPRO.NS",
    "l&t": "LT.NS",
    "lt": "LT.NS",
    "larsen": "LT.NS",
    "maruti": "MARUTI.NS",
    "bajaj finance": "BAJFINANCE.NS",
    "kotak": "KOTAKBANK.NS",
    "kotak bank": "KOTAKBANK.NS",
    "asian paints": "ASIANPAINT.NS",
    "zomato": "ZOMATO.NS",
    "paytm": "PAYTM.NS",

    # Global Indices
    "s&p 500": "^GSPC",
    "sp500": "^GSPC",
    "s&p": "^GSPC",
    "nasdaq": "^IXIC",
    "dow": "^DJI",
    "dow jones": "^DJI",
    "dji": "^DJI",
    "ftse": "^FTSE",
    "ftse 100": "^FTSE",
    "nikkei": "^N225",

    # Global Tech
    "apple": "AAPL",
    "aapl": "AAPL",
    "microsoft": "MSFT",
    "msft": "MSFT",
    "google": "GOOGL",
    "alphabet": "GOOGL",
    "tesla": "TSLA",
    "tsla": "TSLA",
    "nvidia": "NVDA",
    "nvda": "NVDA",
    "amazon": "AMZN",
    "amzn": "AMZN",
    "meta": "META",

    # Commodities & Currencies
    "gold": "GC=F",
    "sona": "GC=F",
    "silver": "SI=F",
    "chandi": "SI=F",
    "crude": "CL=F",
    "crude oil": "CL=F",
    "oil": "CL=F",
    "usdinr": "USDINR=X",
    "usd inr": "USDINR=X",
    "dollar rupee": "USDINR=X",
    "dollar": "USDINR=X",
}

FRIENDLY_NAMES = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "BSE SENSEX",
    "^NSEBANK": "BANK NIFTY",
    "^CNXIT": "NIFTY IT",
    "^GSPC": "S&P 500",
    "^IXIC": "NASDAQ",
    "^DJI": "Dow Jones",
    "^FTSE": "FTSE 100",
    "^N225": "Nikkei 225",
    "RELIANCE.NS": "Reliance Industries",
    "TCS.NS": "TCS",
    "INFY.NS": "Infosys",
    "HDFCBANK.NS": "HDFC Bank",
    "ICICIBANK.NS": "ICICI Bank",
    "SBIN.NS": "State Bank of India",
    "TATAMOTORS.NS": "Tata Motors",
    "ITC.NS": "ITC Limited",
    "BHARTIARTL.NS": "Bharti Airtel",
    "WIPRO.NS": "Wipro",
    "LT.NS": "Larsen & Toubro",
    "GC=F": "Gold Futures",
    "SI=F": "Silver Futures",
    "CL=F": "Crude Oil",
    "USDINR=X": "USD / INR",
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "GOOGL": "Google",
    "TSLA": "Tesla",
    "NVDA": "NVIDIA",
    "AMZN": "Amazon",
}


def resolve_symbol(name: str) -> Optional[str]:
    """Resolves natural language or abbreviated asset name to standard market symbol."""
    if not name:
        return None
    clean = name.strip().lower()
    clean = re.sub(r"\b(ka\s+latest\s+value|ka\s+price|ka\s+performance|share|stock|price|value|index|bata|batao)\b", "", clean).strip()

    # Direct exact match in symbol map (keys or values)
    if clean in SYMBOL_MAP:
        return SYMBOL_MAP[clean]

    # Explicit ticker syntax check (.NS, .BO, ^INDEX, =X, =F)
    raw_upper = name.strip().upper()
    if raw_upper in FRIENDLY_NAMES or raw_upper in SYMBOL_MAP.values():
        return raw_upper
    if re.fullmatch(r"\^[A-Z0-9]{1,10}", raw_upper) or re.fullmatch(r"[A-Z0-9]{1,12}\.(?:NS|BO)", raw_upper) or raw_upper.endswith("=X") or raw_upper.endswith("=F"):
        return raw_upper

    # Substring match only if clean has at least 3 chars and matches a specific phrase
    for k, v in SYMBOL_MAP.items():
        if len(k) >= 3 and (k == clean or re.search(r"\b" + re.escape(k) + r"\b", clean)):
            return v

    return None


class StockMarketEngine:
    """
    Dedicated, read-only educational financial intelligence engine.
    Fetches quotes, computes changes, tracks market hours, manages watchlists & price alerts.
    """

    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._cache_time: Dict[str, float] = {}
        self._cache_ttl = 15.0  # 15s cache to avoid excessive requests
        self._lock = threading.RLock()

    def get_quote(self, symbol_or_name: str, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Fetches live or recent quote for an equity, index, currency or commodity.
        Returns price, change, day range, 52-week range, currency, timestamp, attribution.
        """
        symbol = resolve_symbol(symbol_or_name) or symbol_or_name.strip().upper()
        now = time.time()

        with self._lock:
            if not force_refresh and symbol in self._cache and (now - self._cache_time.get(symbol, 0)) < self._cache_ttl:
                return self._cache[symbol]

        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}?interval=1d&range=1d"
        try:
            resp = self.session.get(url, timeout=6.0)
            if resp.status_code != 200:
                return {
                    "success": False,
                    "symbol": symbol,
                    "error": f"HTTP_{resp.status_code}",
                    "message": f"Unable to fetch market data for {symbol} (HTTP {resp.status_code})."
                }

            data = resp.json()
            chart = data.get("chart", {})
            results = chart.get("result", [])
            if not results:
                err = chart.get("error", {}).get("description", "No market data available")
                return {"success": False, "symbol": symbol, "error": "NO_DATA", "message": err}

            meta = results[0].get("meta", {})
            price = meta.get("regularMarketPrice")
            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose") or price

            if price is None:
                return {"success": False, "symbol": symbol, "error": "NO_PRICE", "message": "Price unavailable"}

            change = round(price - prev_close, 2) if prev_close is not None else 0.0
            pct_change = round((change / prev_close * 100), 2) if (prev_close and prev_close > 0) else 0.0

            friendly = FRIENDLY_NAMES.get(symbol, meta.get("shortName") or meta.get("longName") or symbol)
            currency = meta.get("currency", "INR" if ".NS" in symbol or ".BO" in symbol or "^NSE" in symbol else "USD")

            quote_data = {
                "success": True,
                "symbol": symbol,
                "name": friendly,
                "price": price,
                "previous_close": prev_close,
                "change": change,
                "change_percent": pct_change,
                "day_high": meta.get("regularMarketDayHigh"),
                "day_low": meta.get("regularMarketDayLow"),
                "fifty_two_week_high": meta.get("fiftyTwoWeekHigh"),
                "fifty_two_week_low": meta.get("fiftyTwoWeekLow"),
                "volume": meta.get("regularMarketVolume"),
                "currency": currency,
                "market_time": meta.get("regularMarketTime"),
                "timestamp": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
                "data_source": "Yahoo Finance (Educational / Read-Only)",
                "disclaimer": "Educational / informational purposes only. Not financial or investment advice."
            }

            with self._lock:
                self._cache[symbol] = quote_data
                self._cache_time[symbol] = now

            return quote_data

        except requests.RequestException as e:
            logger.warning(f"[StockMarket] Request error for {symbol}: {e}")
            return {
                "success": False,
                "symbol": symbol,
                "error": "NETWORK_UNAVAILABLE",
                "message": f"Network error fetching market data: {e}"
            }
        except Exception as e:
            logger.error(f"[StockMarket] Parse error for {symbol}: {e}")
            return {
                "success": False,
                "symbol": symbol,
                "error": "PARSE_ERROR",
                "message": f"Error parsing market data: {e}"
            }

    def get_historical_summary(self, symbol_or_name: str, period: str = "1mo") -> Dict[str, Any]:
        """
        Fetches historical price summary (5d, 1mo, 1y).
        Calculates period return %, period high, period low.
        """
        symbol = resolve_symbol(symbol_or_name) or symbol_or_name.strip().upper()
        valid_ranges = {"5d": "1d", "1mo": "1d", "3mo": "1d", "6mo": "1wk", "1y": "1wk"}
        interval = valid_ranges.get(period, "1d")

        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}?interval={interval}&range={period}"
        try:
            resp = self.session.get(url, timeout=7.0)
            if resp.status_code != 200:
                return {"success": False, "symbol": symbol, "error": f"HTTP_{resp.status_code}"}

            data = resp.json()
            res = data.get("chart", {}).get("result", [])[0]
            meta = res.get("meta", {})
            indicators = res.get("indicators", {}).get("quote", [{}])[0]
            closes = [c for c in indicators.get("close", []) if c is not None]

            if not closes:
                return {"success": False, "symbol": symbol, "error": "NO_HISTORICAL_DATA"}

            start_price = closes[0]
            end_price = closes[-1]
            period_return = round(((end_price - start_price) / start_price * 100), 2)
            high = max(closes)
            low = min(closes)

            return {
                "success": True,
                "symbol": symbol,
                "name": FRIENDLY_NAMES.get(symbol, symbol),
                "period": period,
                "start_price": round(start_price, 2),
                "end_price": round(end_price, 2),
                "period_return_percent": period_return,
                "period_high": round(high, 2),
                "period_low": round(low, 2),
                "data_points": len(closes),
                "currency": meta.get("currency", "INR")
            }
        except Exception as e:
            return {"success": False, "symbol": symbol, "error": str(e)}

    def get_market_status(self, market: str = "NSE") -> Dict[str, Any]:
        """
        Detects Indian market (NSE / BSE) session status based on IST calendar:
        - Trading hours: 09:15 - 15:30 IST, Monday through Friday.
        - Pre-market: 09:00 - 09:15 IST.
        - Post-market: 15:30 - 16:00 IST.
        - Closed: Weekends and outside hours.
        """
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        weekday = now_ist.weekday()  # 0=Monday, 4=Friday, 5=Saturday, 6=Sunday
        hour_minute = (now_ist.hour, now_ist.minute)

        if weekday >= 5:
            status = "CLOSED"
            reason = "WEEKEND"
            msg = "Indian market (NSE/BSE) weekend par CLOSED hai Boss. Monday subah 09:15 IST par open hoga."
        else:
            if (9, 0) <= hour_minute < (9, 15):
                status = "PRE_MARKET"
                reason = "PRE_MARKET_SESSION"
                msg = "Indian market (NSE/BSE) abhi PRE-MARKET session mein hai (09:00 - 09:15 IST). Normal trading 09:15 IST par shuru hogi."
            elif (9, 15) <= hour_minute < (15, 30):
                status = "OPEN"
                reason = "REGULAR_TRADING"
                msg = "Indian market (NSE/BSE) abhi OPEN hai Boss! Normal trading 15:30 IST tak chalegi."
            elif (15, 30) <= hour_minute < (16, 0):
                status = "POST_MARKET"
                reason = "POST_MARKET_SESSION"
                msg = "Indian market (NSE/BSE) ki normal trading 15:30 IST par close ho gayi. Abhi POST-MARKET session chal raha hai."
            else:
                status = "CLOSED"
                reason = "OUTSIDE_HOURS"
                msg = f"Indian market abhi CLOSED hai Boss. Agla trading session kal 09:15 IST par open hoga."

        return {
            "success": True,
            "market": market.upper(),
            "status": status,
            "reason": reason,
            "current_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "weekday": now_ist.strftime("%A"),
            "trading_hours": "09:15 - 15:30 IST (Mon-Fri)",
            "message": msg
        }

    # Watchlist Management
    def get_watchlist(self) -> List[Dict[str, Any]]:
        default_list = [
            {"symbol": "^NSEI", "name": "NIFTY 50", "added_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()},
            {"symbol": "^BSESN", "name": "BSE SENSEX", "added_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()},
            {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "added_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()}
        ]
        data = safe_read_json(WATCHLIST_FILE, default={"watchlist": default_list})
        return data.get("watchlist", [])

    def add_to_watchlist(self, symbol_or_name: str, note: str = "") -> Dict[str, Any]:
        symbol = resolve_symbol(symbol_or_name) or symbol_or_name.strip().upper()
        current = self.get_watchlist()
        if any(item["symbol"] == symbol for item in current):
            return {"success": True, "symbol": symbol, "message": f"{symbol} already watchlist mein hai, Boss."}

        quote = self.get_quote(symbol)
        name = quote.get("name", symbol)
        new_entry = {
            "symbol": symbol,
            "name": name,
            "note": note,
            "added_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
        }
        current.append(new_entry)
        atomic_write_json(WATCHLIST_FILE, {"watchlist": current})
        return {"success": True, "symbol": symbol, "name": name, "message": f"{name} ({symbol}) watchlist mein add kar diya gaya hai, Boss."}

    def remove_from_watchlist(self, symbol_or_name: str) -> Dict[str, Any]:
        symbol = resolve_symbol(symbol_or_name) or symbol_or_name.strip().upper()
        current = self.get_watchlist()
        updated = [item for item in current if item["symbol"] != symbol]
        if len(updated) == len(current):
            return {"success": False, "symbol": symbol, "message": f"{symbol} watchlist mein nahi mila, Boss."}
        atomic_write_json(WATCHLIST_FILE, {"watchlist": updated})
        return {"success": True, "symbol": symbol, "message": f"{symbol} watchlist se remove kar diya gaya hai, Boss."}

    def get_watchlist_summary(self) -> Dict[str, Any]:
        items = self.get_watchlist()
        quotes = []
        summary_lines = []
        for item in items:
            q = self.get_quote(item["symbol"])
            if q.get("success"):
                quotes.append(q)
                curr = q.get("currency", "INR")
                sym_curr = "₹" if curr == "INR" else ("$" if curr == "USD" else "")
                sign = "+" if q.get("change", 0) >= 0 else ""
                summary_lines.append(f"• {q['name']}: {sym_curr}{q['price']:,.2f} ({sign}{q['change']:,.2f} / {sign}{q['change_percent']}%)")

        msg = f"Boss, aapki watchlist ka current status:\n" + "\n".join(summary_lines)
        return {
            "success": True,
            "count": len(quotes),
            "quotes": quotes,
            "message": msg
        }

    # Price Alerts
    def get_alerts(self) -> List[Dict[str, Any]]:
        data = safe_read_json(ALERTS_FILE, default={"alerts": []})
        return data.get("alerts", [])

    def add_alert(self, symbol_or_name: str, condition: str, target_price: float) -> Dict[str, Any]:
        """Adds a price alert: condition must be 'ABOVE' or 'BELOW'."""
        symbol = resolve_symbol(symbol_or_name) or symbol_or_name.strip().upper()
        cond = condition.strip().upper()
        if cond not in ("ABOVE", "BELOW"):
            return {"success": False, "error": "INVALID_CONDITION", "message": "Condition must be ABOVE or BELOW"}

        alerts = self.get_alerts()
        alert_id = f"ALT-{len(alerts) + 1}"
        new_alert = {
            "id": alert_id,
            "symbol": symbol,
            "name": FRIENDLY_NAMES.get(symbol, symbol),
            "condition": cond,
            "target_price": float(target_price),
            "triggered": False,
            "created_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
        }
        alerts.append(new_alert)
        atomic_write_json(ALERTS_FILE, {"alerts": alerts})
        return {
            "success": True,
            "alert": new_alert,
            "message": f"Alert set: {new_alert['name']} jab {target_price} ke {cond.lower()} jayega to notify karunga, Boss."
        }

    def check_alerts(self) -> List[Dict[str, Any]]:
        """Evaluates active alerts against current prices; marks triggered ones."""
        alerts = self.get_alerts()
        triggered = []
        updated = False

        for a in alerts:
            if a.get("triggered"):
                continue
            q = self.get_quote(a["symbol"])
            if not q.get("success"):
                continue
            price = q.get("price")
            target = a.get("target_price")
            cond = a.get("condition")

            hit = False
            if cond == "ABOVE" and price >= target:
                hit = True
            elif cond == "BELOW" and price <= target:
                hit = True

            if hit:
                a["triggered"] = True
                a["triggered_at"] = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
                a["triggered_price"] = price
                triggered.append(a)
                updated = True

        if updated:
            atomic_write_json(ALERTS_FILE, {"alerts": alerts})

        return triggered


def format_hinglish_quote(quote: Dict[str, Any]) -> str:
    """Formats market quote into natural Hinglish voice output for Charon."""
    if not quote.get("success"):
        return quote.get("message", "Market data retrieve nahi ho saka Boss.")

    name = quote.get("name", quote.get("symbol"))
    price = quote.get("price", 0.0)
    change = quote.get("change", 0.0)
    pct = quote.get("change_percent", 0.0)
    curr = quote.get("currency", "INR")
    sym_curr = "₹" if curr == "INR" else ("$" if curr == "USD" else "")

    direction = "up" if change >= 0 else "down"
    sign = "+" if change >= 0 else ""

    day_high = quote.get("day_high")
    day_low = quote.get("day_low")

    text = f"Boss, {name} abhi {sym_curr}{price:,.2f} par trade ho raha hai ({sign}{change:,.2f} points, {sign}{pct}% {direction})."
    if day_high and day_low:
        text += f" Aaj ka high {sym_curr}{day_high:,.2f} aur low {sym_curr}{day_low:,.2f} raha."
    return text


def handle_market_query(text: str) -> Dict[str, Any]:
    """
    Main dispatcher for natural language stock market queries.
    Handles price quotes, market status, watchlists, and price alerts.
    """
    engine = StockMarketEngine()
    clean = (text or "").strip().lower()

    # 1. Market Hours / Status query
    if any(k in clean for k in ["market open", "market aaj open", "bazaar open", "trading hours", "market kab open", "market status"]):
        status_info = engine.get_market_status()
        return {
            "success": True,
            "action": "market_status",
            "data": status_info,
            "message": status_info["message"],
            "disclaimer": "Informational purpose ke liye hai Boss."
        }

    # 2. Watchlist queries
    if any(k in clean for k in ["watchlist check", "meri watchlist", "show watchlist", "watchlist bata"]):
        summary = engine.get_watchlist_summary()
        return {
            "success": True,
            "action": "watchlist_summary",
            "data": summary,
            "message": summary["message"],
            "disclaimer": "Informational purpose ke liye hai Boss."
        }

    # 3. Add to watchlist
    add_match = re.search(r"(?:add|dal|daal)\s+([a-zA-Z0-9_\s\.\^]+)\s+(?:to|in|mein)?\s+watchlist", clean)
    if add_match:
        target = add_match.group(1).strip()
        res = engine.add_to_watchlist(target)
        return {**res, "action": "add_watchlist"}

    # 4. Remove from watchlist
    rem_match = re.search(r"(?:remove|hata|delete)\s+([a-zA-Z0-9_\s\.\^]+)\s+(?:from|se)?\s+watchlist", clean)
    if rem_match:
        target = rem_match.group(1).strip()
        res = engine.remove_from_watchlist(target)
        return {**res, "action": "remove_watchlist"}

    # 5. Price Alert queries
    alert_match = re.search(r"alert\s+(?:set\s+karo|lagao)?\s+([a-zA-Z0-9_\s\.\^]+)\s+(above|below|upar|niche)\s+(\d+(?:\.\d+)?)", clean)
    if alert_match:
        sym = alert_match.group(1).strip()
        raw_cond = alert_match.group(2).lower()
        cond = "ABOVE" if raw_cond in ("above", "upar") else "BELOW"
        target_val = float(alert_match.group(3))
        res = engine.add_alert(sym, cond, target_val)
        return {**res, "action": "add_alert"}

    # 6. Specific Symbol / Index Quote
    symbol = resolve_symbol(clean)
    if symbol:
        q = engine.get_quote(symbol)
        msg = format_hinglish_quote(q)
        return {
            "success": q.get("success", False),
            "action": "quote",
            "symbol": symbol,
            "data": q,
            "message": msg,
            "disclaimer": "Educational / informational purposes only. No trading advice."
        }

    # 7. Fallback search for general equity/index mention
    for key, sym in SYMBOL_MAP.items():
        if key in clean:
            q = engine.get_quote(sym)
            msg = format_hinglish_quote(q)
            return {
                "success": q.get("success", False),
                "action": "quote",
                "symbol": sym,
                "data": q,
                "message": msg,
                "disclaimer": "Educational / informational purposes only. No trading advice."
            }

    return {
        "success": False,
        "action": "unknown",
        "message": "Stock ya index ka naam clearly samajh nahi aaya Boss. Jaise 'Nifty ka performance' ya 'Reliance ka price' pooch sakte hain."
    }


# Singleton instance
stock_market_engine = StockMarketEngine()
