import logging
from datetime import datetime

import pandas as pd
from ta.momentum import RSIIndicator
from ta.trend import MACD, SMAIndicator

logger = logging.getLogger(__name__)


def _rsi(df, period=14):
    if len(df) < period + 1:
        return None
    val = RSIIndicator(close=df["close"], window=period).rsi().iloc[-1]
    return float(val) if not pd.isna(val) else None


def _macd(df):
    if len(df) < 35:
        return None, None, None
    ind = MACD(close=df["close"], window_fast=12, window_slow=26, window_sign=9)
    m = ind.macd().iloc[-1]
    s = ind.macd_signal().iloc[-1]
    h = ind.macd_diff().iloc[-1]
    if pd.isna(m):
        return None, None, None
    return float(m), float(s), float(h)


def _sma(df, period):
    if len(df) < period:
        return None
    val = SMAIndicator(close=df["close"], window=period).sma_indicator().iloc[-1]
    return float(val) if not pd.isna(val) else None


def _prev_sma(df, period):
    if len(df) < period + 1:
        return None
    val = SMAIndicator(close=df["close"].iloc[:-1], window=period).sma_indicator().iloc[-1]
    return float(val) if not pd.isna(val) else None


def _pivot_points(df):
    if len(df) < 2:
        return None
    last = df.iloc[-2]
    h, l, c = float(last["high"]), float(last["low"]), float(last["close"])
    p = (h + l + c) / 3
    return {
        "pivot": p,
        "r1": 2 * p - l,
        "r2": p + (h - l),
        "s1": 2 * p - h,
        "s2": p - (h - l),
    }


def _volume_anomaly(df, threshold=2.0, lookback=20):
    if len(df) < lookback + 1:
        return False, 1.0
    avg = df["volume"].iloc[-lookback - 1 : -1].mean()
    cur = float(df["volume"].iloc[-1])
    ratio = cur / avg if avg > 0 else 1.0
    return ratio >= threshold, round(ratio, 2)


def generate_signal(asset: str, df, current_price: float) -> dict:
    base = {
        "asset": asset,
        "price": current_price,
        "signal": "HOLD",
        "confidence": 0,
        "confirmations": [],
        "indicators": {},
        "crash_alert": False,
        "pump_alert": False,
        "near_key_level": False,
        "key_level": None,
        "timestamp": datetime.utcnow().isoformat(),
    }

    if df is None or len(df) < 30:
        base["reason"] = "Dati storici insufficienti"
        return base

    # --- Indicators ---
    rsi = _rsi(df)
    macd_val, macd_sig, macd_hist = _macd(df)
    sma50 = _sma(df, 50)
    sma200 = _sma(df, 200)
    prev_sma50 = _prev_sma(df, 50) if sma50 and len(df) >= 201 else None
    prev_sma200 = _prev_sma(df, 200) if sma200 and len(df) >= 201 else None
    pivots = _pivot_points(df)
    vol_anomaly, vol_ratio = _volume_anomaly(df)

    golden_cross = (
        prev_sma50 is not None
        and prev_sma200 is not None
        and prev_sma50 <= prev_sma200
        and sma50 > sma200
    )
    death_cross = (
        prev_sma50 is not None
        and prev_sma200 is not None
        and prev_sma50 >= prev_sma200
        and sma50 < sma200
    )

    base["indicators"] = {
        "rsi": round(rsi, 2) if rsi is not None else None,
        "macd": round(macd_val, 6) if macd_val is not None else None,
        "macd_signal": round(macd_sig, 6) if macd_sig is not None else None,
        "macd_hist": round(macd_hist, 6) if macd_hist is not None else None,
        "sma50": round(sma50, 4) if sma50 is not None else None,
        "sma200": round(sma200, 4) if sma200 is not None else None,
        "golden_cross": golden_cross,
        "death_cross": death_cross,
        "pivots": {k: round(v, 4) for k, v in pivots.items()} if pivots else None,
        "volume_anomaly": vol_anomaly,
        "volume_ratio": vol_ratio,
    }

    # --- Score ---
    buy_score = 0
    sell_score = 0
    buy_conf = []
    sell_conf = []

    # RSI (weight 25)
    if rsi is not None:
        if rsi < 30:
            buy_score += 25
            buy_conf.append(f"RSI ipervenduto ({rsi:.1f})")
        elif rsi < 40:
            buy_score += 12
            buy_conf.append(f"RSI basso ({rsi:.1f})")
        elif rsi > 70:
            sell_score += 25
            sell_conf.append(f"RSI ipercomprato ({rsi:.1f})")
        elif rsi > 60:
            sell_score += 12
            sell_conf.append(f"RSI alto ({rsi:.1f})")

    # MACD (weight 30)
    if macd_val is not None and macd_sig is not None:
        if macd_val > macd_sig and macd_hist > 0:
            buy_score += 30
            buy_conf.append("MACD rialzista (istogramma positivo)")
        elif macd_val < macd_sig and macd_hist < 0:
            sell_score += 30
            sell_conf.append("MACD ribassista (istogramma negativo)")
        elif macd_val > macd_sig:
            buy_score += 15
            buy_conf.append("MACD sopra signal line")
        elif macd_val < macd_sig:
            sell_score += 15
            sell_conf.append("MACD sotto signal line")

    # SMA / Cross (weight 30)
    if golden_cross:
        buy_score += 30
        buy_conf.append("Golden Cross: SMA50 > SMA200")
    elif death_cross:
        sell_score += 30
        sell_conf.append("Death Cross: SMA50 < SMA200")
    elif sma50 and sma200:
        if current_price > sma50 > sma200:
            buy_score += 20
            buy_conf.append("Prezzo sopra SMA50 e SMA200")
        elif current_price < sma50 < sma200:
            sell_score += 20
            sell_conf.append("Prezzo sotto SMA50 e SMA200")
        elif current_price > sma50:
            buy_score += 10
            buy_conf.append("Prezzo sopra SMA50")
        elif current_price < sma50:
            sell_score += 10
            sell_conf.append("Prezzo sotto SMA50")
    elif sma50:
        if current_price > sma50:
            buy_score += 10
            buy_conf.append("Prezzo sopra SMA50")
        else:
            sell_score += 10
            sell_conf.append("Prezzo sotto SMA50")

    # Volume (weight 15)
    if vol_anomaly:
        if buy_score >= sell_score:
            buy_score += 15
            buy_conf.append(f"Volume anomalo ({vol_ratio:.1f}x media)")
        else:
            sell_score += 15
            sell_conf.append(f"Volume anomalo ({vol_ratio:.1f}x media)")

    # --- Determine signal ---
    if buy_score > sell_score and buy_score >= 40:
        base["signal"] = "BUY" if buy_score >= 55 else "WATCH"
        base["confidence"] = min(buy_score, 100)
        base["confirmations"] = buy_conf
    elif sell_score > buy_score and sell_score >= 40:
        base["signal"] = "SELL" if sell_score >= 55 else "WATCH"
        base["confidence"] = min(sell_score, 100)
        base["confirmations"] = sell_conf
    else:
        base["signal"] = "HOLD"
        base["confidence"] = 0

    # --- Alerts ---
    if len(df) >= 2:
        prev_close = float(df["close"].iloc[-2])
        if prev_close > 0:
            chg = (current_price - prev_close) / prev_close * 100
            base["change_pct_24h"] = round(chg, 2)
            base["crash_alert"] = chg <= -5
            base["pump_alert"] = chg >= 10

    # --- Near key level ---
    if pivots:
        for name, level in pivots.items():
            if level > 0:
                diff_pct = abs(current_price - level) / level * 100
                if diff_pct < 1.5:
                    base["near_key_level"] = True
                    base["key_level"] = {"name": name.upper(), "price": round(level, 4)}
                    break

    return base
