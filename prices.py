import asyncio
import json
import logging
from datetime import datetime

import aiohttp
import pandas as pd
import websockets
import yfinance as yf

logger = logging.getLogger(__name__)

# Live price cache: {asset: {price, change_pct_24h, high_24h, low_24h, volume, type, updated}}
prices: dict = {}

# Historical OHLCV DataFrames for indicator calculation: {asset: pd.DataFrame}
historical: dict = {}

CRYPTO_SYMBOLS = {
    "BTC": "BTCUSDT",
    "ETH": "ETHUSDT",
    "SOL": "SOLUSDT",
    "BNB": "BNBUSDT",
    "XRP": "XRPUSDT",
}

STOCK_SYMBOLS = {
    "VUAA": "VUAA.L",
    "VWCE": "VWCE.DE",
    "GOOGL": "GOOGL",
    "MSFT": "MSFT",
    "NVDA": "NVDA",
    "AAPL": "AAPL",
    "META": "META",
    "EMBC": "EMBC.L",
}


async def fetch_binance_historical():
    async with aiohttp.ClientSession() as session:
        for asset, symbol in CRYPTO_SYMBOLS.items():
            try:
                url = (
                    f"https://api.binance.com/api/v3/klines"
                    f"?symbol={symbol}&interval=1d&limit=250"
                )
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    data = await resp.json()
                cols = [
                    "timestamp", "open", "high", "low", "close", "volume",
                    "close_time", "quote_vol", "trades", "tb_base", "tb_quote", "ignore",
                ]
                df = pd.DataFrame(data, columns=cols)
                df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
                df = df[["timestamp", "open", "high", "low", "close", "volume"]].copy()
                for col in ["open", "high", "low", "close", "volume"]:
                    df[col] = df[col].astype(float)
                df.set_index("timestamp", inplace=True)
                historical[asset] = df

                last = df.iloc[-1]
                prev = df.iloc[-2] if len(df) > 1 else last
                change_pct = (float(last["close"]) - float(prev["close"])) / float(prev["close"]) * 100
                prices[asset] = {
                    "price": float(last["close"]),
                    "change_pct_24h": round(change_pct, 2),
                    "high_24h": float(last["high"]),
                    "low_24h": float(last["low"]),
                    "volume": float(last["volume"]),
                    "type": "crypto",
                    "updated": datetime.utcnow().isoformat(),
                }
                logger.info(f"[prices] {asset}: {len(df)} giorni caricati da Binance")
            except Exception as e:
                logger.error(f"[prices] Errore storico Binance {asset}: {e}")


def _load_stocks_sync():
    for asset, ticker in STOCK_SYMBOLS.items():
        try:
            df = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=True)
            if df is None or df.empty:
                logger.warning(f"[prices] Nessun dato yfinance per {asset} ({ticker})")
                continue
            df.index = pd.to_datetime(df.index)
            df = df[["Open", "High", "Low", "Close", "Volume"]].rename(
                columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"}
            )
            # Flatten MultiIndex columns if present (yfinance quirk)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            historical[asset] = df

            last = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else last
            change_pct = (float(last["close"]) - float(prev["close"])) / float(prev["close"]) * 100
            prices[asset] = {
                "price": round(float(last["close"]), 4),
                "change_pct_24h": round(change_pct, 2),
                "high_24h": round(float(last["high"]), 4),
                "low_24h": round(float(last["low"]), 4),
                "volume": float(last["volume"]),
                "type": "stock",
                "updated": datetime.utcnow().isoformat(),
            }
            logger.info(f"[prices] {asset} ({ticker}): {len(df)} giorni caricati da yfinance")
        except Exception as e:
            logger.error(f"[prices] Errore yfinance {asset} ({ticker}): {e}")


async def binance_websocket():
    streams = "/".join([f"{sym.lower()}@ticker" for sym in CRYPTO_SYMBOLS.values()])
    url = f"wss://stream.binance.com:9443/stream?streams={streams}"

    while True:
        try:
            async with websockets.connect(url, ping_interval=20) as ws:
                logger.info("[prices] Connesso al WebSocket Binance")
                async for raw in ws:
                    msg = json.loads(raw)
                    if "data" not in msg:
                        continue
                    t = msg["data"]
                    symbol = t.get("s")
                    asset = next(
                        (k for k, v in CRYPTO_SYMBOLS.items() if v == symbol), None
                    )
                    if not asset:
                        continue
                    price = float(t["c"])
                    prices[asset] = {
                        "price": price,
                        "change_pct_24h": float(t["P"]),
                        "high_24h": float(t["h"]),
                        "low_24h": float(t["l"]),
                        "volume": float(t["v"]),
                        "type": "crypto",
                        "updated": datetime.utcnow().isoformat(),
                    }
                    # Update last candle close price in historical for live indicator calc
                    if asset in historical and not historical[asset].empty:
                        historical[asset].iloc[-1, historical[asset].columns.get_loc("close")] = price
        except Exception as e:
            logger.error(f"[prices] WebSocket Binance disconnesso: {e}. Riconnessione in 5s...")
            await asyncio.sleep(5)


async def stock_update_loop():
    while True:
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _load_stocks_sync)
        except Exception as e:
            logger.error(f"[prices] Errore aggiornamento azioni: {e}")
        await asyncio.sleep(60)


async def init_prices():
    await fetch_binance_historical()
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _load_stocks_sync)
