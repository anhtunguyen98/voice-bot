"""Function tools available to the LiveKit agent's LLM.

Every endpoint here is keyless / public so the user can run the voicebot
without signing up for anything:

- Weather  → open-meteo.com  (geocoding + current weather)
- Crypto   → CoinGecko        (simple price endpoint)
- Stock    → Yahoo Finance    (unofficial JSON; rate-limited but fine for demos)
- News     → Hacker News      (Firebase top stories)

All tools return short, speech-friendly strings — the LLM is told its replies
will be spoken aloud, so brevity matters more than completeness.
"""

from __future__ import annotations

import logging

import httpx
from livekit.agents import RunContext, function_tool

log = logging.getLogger("voicebot.tools")

# Shared async client. Pooling + small timeout = snappy tool calls.
_client = httpx.AsyncClient(
    timeout=httpx.Timeout(8.0, connect=4.0),
    headers={"User-Agent": "voicebot/0.2 (httpx)"},
)


async def _safe_get(url: str, **kwargs) -> dict | list | None:
    try:
        r = await _client.get(url, **kwargs)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("tool fetch failed: %s — %s", url, e)
        return None


# ─────────────────────────── weather ────────────────────────────


@function_tool
async def get_weather(_ctx: RunContext, location: str) -> str:
    """Get current weather for a city or place name.

    Args:
        location: City or place name, e.g. "Hanoi", "San Francisco, CA".
    """
    geo = await _safe_get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": location, "count": 1, "language": "en", "format": "json"},
    )
    if not geo or not geo.get("results"):
        return f"Sorry, I couldn't find a place called {location}."
    place = geo["results"][0]
    lat, lon, label, country = place["latitude"], place["longitude"], place["name"], place.get("country", "")

    wx = await _safe_get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
            "temperature_unit": "celsius",
            "wind_speed_unit": "kmh",
        },
    )
    if not wx or not wx.get("current"):
        return f"I couldn't fetch weather for {label} right now."

    cur = wx["current"]
    temp = round(cur["temperature_2m"])
    humid = round(cur["relative_humidity_2m"])
    wind = round(cur["wind_speed_10m"])
    condition = _wmo_code_to_text(cur["weather_code"])
    where = f"{label}, {country}" if country else label
    return (
        f"In {where} it is {temp} degrees Celsius and {condition}. "
        f"Humidity {humid} percent, wind {wind} kilometers per hour."
    )


def _wmo_code_to_text(code: int) -> str:
    # https://open-meteo.com/en/docs#weathervariables — WMO weather codes
    return {
        0: "clear",
        1: "mostly clear",
        2: "partly cloudy",
        3: "overcast",
        45: "foggy",
        48: "freezing fog",
        51: "light drizzle",
        53: "drizzle",
        55: "heavy drizzle",
        61: "light rain",
        63: "rain",
        65: "heavy rain",
        71: "light snow",
        73: "snow",
        75: "heavy snow",
        80: "rain showers",
        81: "heavy showers",
        82: "violent showers",
        95: "thunderstorms",
        96: "thunderstorms with hail",
        99: "violent thunderstorms",
    }.get(int(code), "unsettled")


# ─────────────────────────── crypto ─────────────────────────────


@function_tool
async def get_crypto_price(_ctx: RunContext, coin: str = "bitcoin", vs: str = "usd") -> str:
    """Get the current price of a cryptocurrency.

    Args:
        coin: CoinGecko id, e.g. "bitcoin", "ethereum", "solana". Defaults to "bitcoin".
        vs: Quote currency, e.g. "usd", "vnd", "eur". Defaults to "usd".
    """
    coin = coin.strip().lower()
    vs = vs.strip().lower()
    data = await _safe_get(
        "https://api.coingecko.com/api/v3/simple/price",
        params={"ids": coin, "vs_currencies": vs, "include_24hr_change": "true"},
    )
    if not data or coin not in data or vs not in data[coin]:
        return f"I couldn't fetch the {coin} price right now."
    price = data[coin][vs]
    change = data[coin].get(f"{vs}_24h_change")
    pretty = f"{price:,.2f}" if price >= 1 else f"{price:.4f}"
    move = ""
    if isinstance(change, (int, float)):
        direction = "up" if change >= 0 else "down"
        move = f", {direction} {abs(change):.1f} percent in the last 24 hours"
    return f"{coin.capitalize()} is at {pretty} {vs.upper()}{move}."


# ─────────────────────────── stock ──────────────────────────────


@function_tool
async def get_stock_price(_ctx: RunContext, symbol: str) -> str:
    """Get the current price of a stock.

    Args:
        symbol: Ticker symbol, e.g. "AAPL", "TSLA", "NVDA".
    """
    symbol = symbol.strip().upper()
    data = await _safe_get(
        f"https://query1.finance.yahoo.com/v7/finance/quote",
        params={"symbols": symbol},
    )
    quotes = (data or {}).get("quoteResponse", {}).get("result", []) if data else []
    if not quotes:
        return f"I couldn't find stock data for {symbol}."
    q = quotes[0]
    price = q.get("regularMarketPrice")
    change_pct = q.get("regularMarketChangePercent")
    currency = q.get("currency") or "USD"
    name = q.get("shortName") or symbol
    if price is None:
        return f"{symbol} has no recent price data."
    move = ""
    if isinstance(change_pct, (int, float)):
        direction = "up" if change_pct >= 0 else "down"
        move = f", {direction} {abs(change_pct):.2f} percent today"
    return f"{name} is at {price:,.2f} {currency}{move}."


# ─────────────────────────── news ───────────────────────────────


@function_tool
async def get_top_news(_ctx: RunContext, count: int = 3) -> str:
    """Get the top tech news headlines from Hacker News.

    Args:
        count: How many headlines to return (1-5). Defaults to 3.
    """
    count = max(1, min(5, int(count or 3)))
    ids = await _safe_get("https://hacker-news.firebaseio.com/v0/topstories.json")
    if not isinstance(ids, list) or not ids:
        return "I couldn't fetch the news right now."

    titles: list[str] = []
    for sid in ids[: count * 2]:  # over-fetch in case some items are dead
        item = await _safe_get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
        if item and item.get("title"):
            titles.append(item["title"])
        if len(titles) >= count:
            break

    if not titles:
        return "I couldn't fetch any news headlines just now."
    return "Top stories on Hacker News: " + "; ".join(titles) + "."


ALL_TOOLS = [get_weather, get_crypto_price, get_stock_price, get_top_news]
