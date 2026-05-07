import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import List

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import database
import notifications
import prices as price_module
import signals as signal_module

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Cooldown per evitare spam di segnali: 1 ora per asset
SIGNAL_COOLDOWN = 3600
last_signal_sent: dict = {}

# WebSocket clients connessi
ws_clients: List[WebSocket] = []

# Cache segnali correnti (aggiornata ogni 5 min)
current_signals: List[dict] = []


async def _resolve_old_signals():
    """Risolve segnali storici controllando se erano corretti."""
    unresolved = database.get_unresolved_signals()
    now = datetime.utcnow()
    for s in unresolved:
        created = datetime.fromisoformat(s["created_at"])
        asset = s["asset"]
        original_price = s["price"]
        direction = s["signal"]
        current_price = price_module.prices.get(asset, {}).get("price")
        if current_price is None:
            continue
        for field, delta in [("24h", timedelta(hours=24)), ("7d", timedelta(days=7)), ("30d", timedelta(days=30))]:
            if s.get(f"correct_{field}") is None and now >= created + delta:
                database.update_signal_resolution(s["id"], field, current_price, original_price, direction)


async def signal_loop():
    await asyncio.sleep(20)
    while True:
        try:
            settings = database.get_settings()
            all_assets = {**price_module.CRYPTO_SYMBOLS, **price_module.STOCK_SYMBOLS}
            results = []

            for asset in all_assets:
                price_data = price_module.prices.get(asset)
                if not price_data:
                    continue
                current_price = price_data["price"]
                df = price_module.historical.get(asset)
                sig = signal_module.generate_signal(asset, df, current_price)
                sig["price_data"] = price_data
                sig["asset_type"] = price_data.get("type", "unknown")
                results.append(sig)

                # Crash alert
                if sig.get("crash_alert") and settings.get("notify_crash") == "true":
                    chg = sig.get("change_pct_24h", 0)
                    notifications.notify_crash(asset, chg, current_price, settings)

                # Cross alerts
                ind = sig.get("indicators", {})
                sma50 = ind.get("sma50")
                sma200 = ind.get("sma200")
                if ind.get("golden_cross") and sma50 and sma200:
                    notifications.notify_cross(asset, "golden", sma50, sma200, current_price, settings)
                elif ind.get("death_cross") and sma50 and sma200:
                    notifications.notify_cross(asset, "death", sma50, sma200, current_price, settings)

                # Signal notification (con cooldown)
                now_ts = datetime.utcnow().timestamp()
                if sig["signal"] in ("BUY", "SELL", "WATCH"):
                    if now_ts - last_signal_sent.get(asset, 0) > SIGNAL_COOLDOWN:
                        sent = notifications.notify_signal(sig, settings)
                        if sent:
                            last_signal_sent[asset] = now_ts
                            database.save_signal(
                                asset,
                                price_data.get("type", "unknown"),
                                sig["signal"],
                                sig["confidence"],
                                current_price,
                                sig["indicators"],
                            )

            results.sort(key=lambda x: x["confidence"], reverse=True)
            global current_signals
            current_signals = results

            await _resolve_old_signals()

        except Exception as e:
            logger.error(f"[signal_loop] Errore: {e}", exc_info=True)

        await asyncio.sleep(300)


async def broadcast_loop():
    while True:
        if ws_clients and price_module.prices:
            payload = json.dumps({"type": "prices", "data": price_module.prices})
            dead = []
            for client in ws_clients:
                try:
                    await client.send_text(payload)
                except Exception:
                    dead.append(client)
            for c in dead:
                ws_clients.remove(c)
        await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    logger.info("Database inizializzato")
    await price_module.init_prices()
    logger.info("Prezzi iniziali caricati")
    asyncio.create_task(price_module.binance_websocket())
    asyncio.create_task(price_module.stock_update_loop())
    asyncio.create_task(signal_loop())
    asyncio.create_task(broadcast_loop())
    logger.info("SGNL avviato ✅")
    yield
    logger.info("SGNL fermato")


app = FastAPI(title="SGNL", lifespan=lifespan)


# ── WebSocket ──────────────────────────────────────────────────────────────────


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    ws_clients.append(websocket)
    try:
        if price_module.prices:
            await websocket.send_text(
                json.dumps({"type": "prices", "data": price_module.prices})
            )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in ws_clients:
            ws_clients.remove(websocket)


# ── REST API ───────────────────────────────────────────────────────────────────


@app.get("/api/prices")
async def get_prices():
    return price_module.prices


@app.get("/api/signals")
async def get_signals():
    if current_signals:
        return current_signals
    # Fallback: calcola al volo se il loop non ha ancora girato
    results = []
    all_assets = {**price_module.CRYPTO_SYMBOLS, **price_module.STOCK_SYMBOLS}
    for asset in all_assets:
        price_data = price_module.prices.get(asset)
        if not price_data:
            continue
        df = price_module.historical.get(asset)
        sig = signal_module.generate_signal(asset, df, price_data["price"])
        sig["price_data"] = price_data
        sig["asset_type"] = price_data.get("type", "unknown")
        results.append(sig)
    results.sort(key=lambda x: x["confidence"], reverse=True)
    return results


@app.get("/api/signals/history")
async def get_signal_history():
    return database.get_recent_signals()


@app.get("/api/performance")
async def get_performance():
    return database.get_performance()


@app.get("/api/settings")
async def get_settings():
    settings = database.get_settings()
    settings["telegram_configured"] = bool(settings.get("telegram_token"))
    if settings.get("telegram_token"):
        settings["telegram_token"] = "***"
    return settings


@app.post("/api/settings")
async def update_settings(data: dict):
    allowed = {
        "strategy", "budget", "telegram_token", "telegram_chat_id",
        "notify_buy", "notify_sell", "notify_watch",
        "notify_crash", "notify_golden_cross", "notify_resistance",
    }
    for key, value in data.items():
        if key in allowed:
            database.update_setting(key, str(value))
    return {"status": "ok"}


@app.post("/api/test-notification")
async def test_notification():
    settings = database.get_settings()
    if not settings.get("telegram_token") or not settings.get("telegram_chat_id"):
        raise HTTPException(status_code=400, detail="Telegram non configurato")
    ok = notifications.send_telegram(
        settings["telegram_token"],
        settings["telegram_chat_id"],
        "🔔 <b>SGNL — Test notifica</b>\n\nSe leggi questo messaggio, tutto funziona! ✅",
    )
    if not ok:
        raise HTTPException(status_code=500, detail="Errore invio notifica")
    return {"status": "ok"}


# ── Static frontend ────────────────────────────────────────────────────────────

app.mount("/", StaticFiles(directory="static", html=True), name="static")
