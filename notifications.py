import logging

import requests

logger = logging.getLogger(__name__)

SIGNAL_EMOJI = {"BUY": "🟢", "SELL": "🔴", "WATCH": "🟡", "HOLD": "⚪"}
ASSET_EMOJI = {
    "BTC": "₿", "ETH": "⟠", "SOL": "◎", "BNB": "🔶", "XRP": "✕",
    "VUAA": "📊", "VWCE": "🌍", "GOOGL": "🔍", "MSFT": "🪟",
    "NVDA": "🎮", "AAPL": "🍎", "META": "👤", "EMBC": "🌐",
}
CONFIDENCE_THRESHOLDS = {"conservative": 72, "balanced": 58, "aggressive": 45}


def send_telegram(token: str, chat_id: str, message: str) -> bool:
    if not token or not chat_id:
        logger.warning("[notify] Telegram non configurato")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"[notify] Errore Telegram: {e}")
        return False


def _format_signal(signal: dict, budget: float) -> str:
    asset = signal["asset"]
    sig = signal["signal"]
    price = signal["price"]
    confidence = signal["confidence"]
    confirmations = signal.get("confirmations", [])

    emoji = SIGNAL_EMOJI.get(sig, "⚪")
    a_emoji = ASSET_EMOJI.get(asset, "📈")
    conf_lines = "\n".join(f"  • {c}" for c in confirmations) or "  • —"

    currency = "$" if signal.get("asset_type") != "stock" else "€"
    msg = (
        f"<b>{emoji} {sig} — {a_emoji} {asset}</b>\n\n"
        f"💰 Prezzo: <b>{currency}{price:,.4f}</b>\n"
        f"📊 Confidenza: <b>{confidence:.0f}%</b>\n"
        f"💼 Budget: <b>€{budget:.0f}</b>\n\n"
        f"✅ <b>Conferme:</b>\n{conf_lines}"
    )

    ind = signal.get("indicators", {})
    if ind.get("golden_cross"):
        msg += "\n\n🌟 <b>GOLDEN CROSS</b>: SMA50 ha superato SMA200"
    elif ind.get("death_cross"):
        msg += "\n\n💀 <b>DEATH CROSS</b>: SMA50 è scesa sotto SMA200"

    if signal.get("crash_alert"):
        chg = signal.get("change_pct_24h", 0)
        msg += f"\n\n⚠️ <b>CROLLO</b>: {chg:.1f}% nelle ultime 24h"

    if signal.get("near_key_level") and signal.get("key_level"):
        kl = signal["key_level"]
        msg += f"\n\n🎯 Vicino a <b>{kl['name']}</b>: {currency}{kl['price']:,.4f}"

    return msg


def notify_signal(signal: dict, settings: dict) -> bool:
    sig = signal["signal"]
    confidence = signal["confidence"]
    strategy = settings.get("strategy", "balanced")
    budget = float(settings.get("budget", "100"))
    threshold = CONFIDENCE_THRESHOLDS.get(strategy, 58)

    if confidence < threshold:
        return False

    notify_map = {
        "BUY": settings.get("notify_buy", "true") == "true",
        "SELL": settings.get("notify_sell", "true") == "true",
        "WATCH": settings.get("notify_watch", "false") == "true",
        "HOLD": False,
    }
    if not notify_map.get(sig, False):
        return False

    message = _format_signal(signal, budget)
    return send_telegram(
        settings.get("telegram_token", ""),
        settings.get("telegram_chat_id", ""),
        message,
    )


def notify_crash(asset: str, change_pct: float, price: float, settings: dict):
    if settings.get("notify_crash", "true") != "true":
        return
    a_emoji = ASSET_EMOJI.get(asset, "📈")
    msg = (
        f"⚠️ <b>ALERT CROLLO — {a_emoji} {asset}</b>\n\n"
        f"📉 Variazione: <b>{change_pct:.1f}%</b> in 24h\n"
        f"💰 Prezzo: <b>${price:,.4f}</b>"
    )
    send_telegram(
        settings.get("telegram_token", ""),
        settings.get("telegram_chat_id", ""),
        msg,
    )


def notify_cross(asset: str, cross_type: str, sma50: float, sma200: float, price: float, settings: dict):
    if settings.get("notify_golden_cross", "true") != "true":
        return
    a_emoji = ASSET_EMOJI.get(asset, "📈")
    if cross_type == "golden":
        msg = (
            f"🌟 <b>GOLDEN CROSS — {a_emoji} {asset}</b>\n\n"
            f"SMA50 ({sma50:,.2f}) ha superato SMA200 ({sma200:,.2f})\n"
            f"💰 Prezzo: <b>${price:,.4f}</b>"
        )
    else:
        msg = (
            f"💀 <b>DEATH CROSS — {a_emoji} {asset}</b>\n\n"
            f"SMA50 ({sma50:,.2f}) è scesa sotto SMA200 ({sma200:,.2f})\n"
            f"💰 Prezzo: <b>${price:,.4f}</b>"
        )
    send_telegram(
        settings.get("telegram_token", ""),
        settings.get("telegram_chat_id", ""),
        msg,
    )
