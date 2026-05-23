"""
ErlandasTradingBot - Atnaujinta versija
Strategija: Wyckoff Spring/Upthrust + Last Kiss
Timeframe: D1 + H4
Indikatoriai: EMA200, EMA50, RSI14, Volume, ATR14
Instrumentai: Visi Pepperstone instrumentai
"""

import asyncio
import logging
import time
from datetime import datetime, timezone
import requests
from telegram import Bot
from telegram.constants import ParseMode

# ─────────────────────────────────────────
# NUSTATYMAI
# ─────────────────────────────────────────

TELEGRAM_TOKEN = "8940055419:AAHq0a9BICZC9X7tpvII1AvnKNlLFEeXYGs"
CHAT_ID = "344554550"
SCAN_INTERVAL_MINUTES = 60  # kas kiek minučių skenuoti (D1+H4 → 60 min pakanka)

# Visi Pepperstone instrumentai
INSTRUMENTS = {
    "Forex": [
        "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
        "AUDUSD", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY",
        "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY", "EURAUD",
        "EURCAD", "EURCHF", "EURNZD", "GBPAUD", "GBPCAD",
        "GBPCHF", "GBPNZD", "AUDCAD", "AUDCHF", "AUDNZD",
        "NZDCAD", "NZDCHF", "CADCHF", "NZDSGD", "CADSGD",
    ],
    "Crypto": [
        "BTCUSD", "ETHUSD", "XRPUSD", "SOLUSD", "ADAUSD",
        "DOTUSD", "LINKUSD", "LTCUSD", "BCHUSD", "AVAXUSD",
    ],
    "Indices": [
        "US30", "US500", "US100", "UK100", "GER40",
        "AUS200", "JPN225", "FRA40", "ESP35", "HKG50",
    ],
    "Commodities": [
        "XAUUSD", "XAGUSD", "USOIL", "UKOIL", "NATGAS",
    ],
    "Stocks": [
        "AAPL", "TSLA", "AMZN", "MSFT", "GOOGL",
        "META", "NVDA", "NFLX",
    ],
}

# Flattened sąrašas
ALL_SYMBOLS = [s for group in INSTRUMENTS.values() for s in group]

# ─────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("trading_bot.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────
# DUOMENŲ GAVIMAS (Yahoo Finance)
# ─────────────────────────────────────────

def get_yahoo_symbol(symbol: str) -> str:
    """Konvertuoja Pepperstone simbolį į Yahoo Finance formatą."""
    forex_pairs = [
        "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
        "AUDUSD", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY",
        "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY", "EURAUD",
        "EURCAD", "EURCHF", "EURNZD", "GBPAUD", "GBPCAD",
        "GBPCHF", "GBPNZD", "AUDCAD", "AUDCHF", "AUDNZD",
        "NZDCAD", "NZDCHF", "CADCHF", "NZDSGD", "CADSGD",
    ]
    crypto_map = {
        "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD", "XRPUSD": "XRP-USD",
        "SOLUSD": "SOL-USD", "ADAUSD": "ADA-USD", "DOTUSD": "DOT-USD",
        "LINKUSD": "LINK-USD", "LTCUSD": "LTC-USD", "BCHUSD": "BCH-USD",
        "AVAXUSD": "AVAX-USD",
    }
    indices_map = {
        "US30": "^DJI", "US500": "^GSPC", "US100": "^NDX",
        "UK100": "^FTSE", "GER40": "^GDAXI", "AUS200": "^AXJO",
        "JPN225": "^N225", "FRA40": "^FCHI", "ESP35": "^IBEX",
        "HKG50": "^HSI",
    }
    commodities_map = {
        "XAUUSD": "GC=F", "XAGUSD": "SI=F", "USOIL": "CL=F",
        "UKOIL": "BZ=F", "NATGAS": "NG=F",
    }

    if symbol in forex_pairs:
        return symbol[:3] + symbol[3:] + "=X"
    if symbol in crypto_map:
        return crypto_map[symbol]
    if symbol in indices_map:
        return indices_map[symbol]
    if symbol in commodities_map:
        return commodities_map[symbol]
    return symbol  # Stocks - toks pat

def fetch_candles(symbol: str, interval: str, count: int = 220) -> list:
    """
    Gauna žvakides iš Yahoo Finance.
    interval: '1d' = D1, '4h' = H4
    Grąžina sąrašą dict: {time, open, high, low, close, volume}
    """
    yahoo_sym = get_yahoo_symbol(symbol)

    # Nustatome periodo ilgį pagal intervalą
    if interval == "1d":
        period = "2y"
    elif interval == "4h":
        period = "60d"
    else:
        period = "60d"

    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_sym}"
        f"?interval={interval}&range={period}"
    )
    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        result = data["chart"]["result"]
        if not result:
            return []

        timestamps = result[0]["timestamp"]
        ohlcv = result[0]["indicators"]["quote"][0]

        candles = []
        for i in range(len(timestamps)):
            o = ohlcv["open"][i]
            h = ohlcv["high"][i]
            l = ohlcv["low"][i]
            c = ohlcv["close"][i]
            v = ohlcv.get("volume", [None] * len(timestamps))[i]

            if None in (o, h, l, c):
                continue

            candles.append({
                "time": timestamps[i],
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": v or 0,
            })

        return candles[-count:]  # Paskutinės N žvakidės

    except Exception as e:
        logger.debug(f"Klaida gaunant {symbol} ({interval}): {e}")
        return []

# ─────────────────────────────────────────
# INDIKATORIAI
# ─────────────────────────────────────────

def calc_ema(closes: list, period: int) -> list:
    """Skaičiuoja EMA."""
    if len(closes) < period:
        return []
    k = 2 / (period + 1)
    ema = [sum(closes[:period]) / period]
    for price in closes[period:]:
        ema.append(price * k + ema[-1] * (1 - k))
    return ema

def calc_rsi(closes: list, period: int = 14) -> float:
    """Skaičiuoja paskutinį RSI reikšmę."""
    if len(closes) < period + 1:
        return 50.0
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [d if d > 0 else 0 for d in deltas]
    losses = [-d if d < 0 else 0 for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)

def calc_atr(candles: list, period: int = 14) -> float:
    """Skaičiuoja paskutinį ATR reikšmę."""
    if len(candles) < period + 1:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        pc = candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return round(atr, 6)

def avg_volume(candles: list, period: int = 20) -> float:
    """Vidutinis volume per paskutinius N periodų."""
    vols = [c["volume"] for c in candles[-period:] if c["volume"] > 0]
    return sum(vols) / len(vols) if vols else 0

# ─────────────────────────────────────────
# SIGNALŲ LOGIKA
# ─────────────────────────────────────────

def detect_wyckoff_spring(candles: list, ema200: list, ema50: list) -> dict | None:
    """
    Wyckoff Spring (LONG signalas):
    - Kaina žemiau EMA200 (support zona)
    - Paskutinė žvakidė pralaužė žemumą, bet užsidarė aukščiau
    - Volume padidėjęs (Wyckoff absorption)
    - RSI < 35 (per daug parduota)
    - Kaina grįžta virš EMA50
    """
    if len(candles) < 50 or len(ema200) < 5 or len(ema50) < 5:
        return None

    last = candles[-1]
    prev = candles[-2]
    closes = [c["close"] for c in candles]

    ema200_last = ema200[-1]
    ema50_last = ema50[-1]
    rsi = calc_rsi(closes)
    atr = calc_atr(candles)
    avg_vol = avg_volume(candles, 20)
    last_vol = last["volume"]

    # Sąlygos
    price_below_ema200 = last["close"] < ema200_last * 1.01  # ±1%
    wick_below_prev_low = last["low"] < min(c["low"] for c in candles[-10:-1])
    close_above_open = last["close"] > last["open"]  # Bullish žvakidė
    volume_spike = last_vol > avg_vol * 1.3 if avg_vol > 0 else True
    rsi_oversold = rsi < 38
    recovering_above_ema50 = last["close"] > ema50_last

    if (price_below_ema200 and wick_below_prev_low and
            close_above_open and volume_spike and rsi_oversold):
        strength = "🔥 STIPRUS" if (recovering_above_ema50 and rsi < 30) else "✅ VIDUTINIS"
        return {
            "type": "WYCKOFF_SPRING",
            "direction": "LONG 📈",
            "strength": strength,
            "rsi": rsi,
            "atr": atr,
            "ema200": ema200_last,
            "ema50": ema50_last,
            "close": last["close"],
            "volume_ratio": round(last_vol / avg_vol, 2) if avg_vol > 0 else "N/A",
        }
    return None

def detect_wyckoff_upthrust(candles: list, ema200: list, ema50: list) -> dict | None:
    """
    Wyckoff Upthrust (SHORT signalas):
    - Kaina virš EMA200 (resistance zona)
    - Paskutinė žvakidė pralaužė aukštumą, bet užsidarė žemiau
    - Volume padidėjęs (distribution)
    - RSI > 65 (per daug pirkta)
    """
    if len(candles) < 50 or len(ema200) < 5 or len(ema50) < 5:
        return None

    last = candles[-1]
    closes = [c["close"] for c in candles]

    ema200_last = ema200[-1]
    ema50_last = ema50[-1]
    rsi = calc_rsi(closes)
    atr = calc_atr(candles)
    avg_vol = avg_volume(candles, 20)
    last_vol = last["volume"]

    price_above_ema200 = last["close"] > ema200_last * 0.99
    wick_above_prev_high = last["high"] > max(c["high"] for c in candles[-10:-1])
    close_below_open = last["close"] < last["open"]  # Bearish žvakidė
    volume_spike = last_vol > avg_vol * 1.3 if avg_vol > 0 else True
    rsi_overbought = rsi > 62
    below_ema50 = last["close"] < ema50_last

    if (price_above_ema200 and wick_above_prev_high and
            close_below_open and volume_spike and rsi_overbought):
        strength = "🔥 STIPRUS" if (below_ema50 and rsi > 70) else "✅ VIDUTINIS"
        return {
            "type": "WYCKOFF_UPTHRUST",
            "direction": "SHORT 📉",
            "strength": strength,
            "rsi": rsi,
            "atr": atr,
            "ema200": ema200_last,
            "ema50": ema50_last,
            "close": last["close"],
            "volume_ratio": round(last_vol / avg_vol, 2) if avg_vol > 0 else "N/A",
        }
    return None

def detect_last_kiss(candles: list, ema50: list, ema200: list) -> dict | None:
    """
    Last Kiss strategija:
    - LONG: Kaina buvo virš EMA50, nukrito iki EMA50 (paliečia), atšoko aukštyn
      + EMA50 virš EMA200 (bull trend)
      + RSI > 45 (ne per daug silpna)
      + Volume normalus arba padidėjęs
    - SHORT: Priešingai
    """
    if len(candles) < 10 or len(ema50) < 5 or len(ema200) < 5:
        return None

    last = candles[-1]
    prev = candles[-2]
    closes = [c["close"] for c in candles]

    ema50_last = ema50[-1]
    ema50_prev = ema50[-2] if len(ema50) >= 2 else ema50[-1]
    ema200_last = ema200[-1]
    rsi = calc_rsi(closes)
    atr = calc_atr(candles)
    avg_vol = avg_volume(candles, 20)
    last_vol = last["volume"]
    vol_ok = last_vol >= avg_vol * 0.8 if avg_vol > 0 else True

    # LONG Last Kiss
    bull_trend = ema50_last > ema200_last
    touched_ema50 = (prev["low"] <= ema50_prev * 1.005) and (prev["close"] >= ema50_prev * 0.995)
    bounced_up = last["close"] > ema50_last and last["close"] > prev["close"]
    rsi_ok_long = 40 < rsi < 65

    if bull_trend and touched_ema50 and bounced_up and rsi_ok_long and vol_ok:
        return {
            "type": "LAST_KISS",
            "direction": "LONG 📈",
            "strength": "✅ VIDUTINIS",
            "rsi": rsi,
            "atr": atr,
            "ema200": ema200_last,
            "ema50": ema50_last,
            "close": last["close"],
            "volume_ratio": round(last_vol / avg_vol, 2) if avg_vol > 0 else "N/A",
        }

    # SHORT Last Kiss
    bear_trend = ema50_last < ema200_last
    touched_ema50_short = (prev["high"] >= ema50_prev * 0.995) and (prev["close"] <= ema50_prev * 1.005)
    bounced_down = last["close"] < ema50_last and last["close"] < prev["close"]
    rsi_ok_short = 35 < rsi < 60

    if bear_trend and touched_ema50_short and bounced_down and rsi_ok_short and vol_ok:
        return {
            "type": "LAST_KISS",
            "direction": "SHORT 📉",
            "strength": "✅ VIDUTINIS",
            "rsi": rsi,
            "atr": atr,
            "ema200": ema200_last,
            "ema50": ema50_last,
            "close": last["close"],
            "volume_ratio": round(last_vol / avg_vol, 2) if avg_vol > 0 else "N/A",
        }

    return None

# ─────────────────────────────────────────
# ANALIZĖ VIENAM INSTRUMENTUI
# ─────────────────────────────────────────

def analyze_symbol(symbol: str) -> list:
    """Analizuoja simbolį D1 ir H4. Grąžina rastus signalus."""
    signals = []

    for tf_name, interval in [("D1", "1d"), ("H4", "4h")]:
        candles = fetch_candles(symbol, interval, count=220)
        if len(candles) < 60:
            continue

        closes = [c["close"] for c in candles]
        ema200 = calc_ema(closes, 200)
        ema50 = calc_ema(closes, 50)

        if not ema200 or not ema50:
            continue

        # Tikrina visus signalus
        for detect_fn in [detect_wyckoff_spring, detect_wyckoff_upthrust, detect_last_kiss]:
            result = detect_fn(candles, ema200, ema50)
            if result:
                result["symbol"] = symbol
                result["timeframe"] = tf_name
                signals.append(result)

        time.sleep(0.3)  # Rate limit

    return signals

# ─────────────────────────────────────────
# TELEGRAM PRANEŠIMAS
# ─────────────────────────────────────────

def format_signal_message(sig: dict) -> str:
    """Formatuoja signalo pranešimą."""
    emoji_map = {
        "WYCKOFF_SPRING": "🌱",
        "WYCKOFF_UPTHRUST": "🎯",
        "LAST_KISS": "💋",
    }
    emoji = emoji_map.get(sig["type"], "📊")
    name_map = {
        "WYCKOFF_SPRING": "Wyckoff Spring",
        "WYCKOFF_UPTHRUST": "Wyckoff Upthrust",
        "LAST_KISS": "Last Kiss",
    }
    name = name_map.get(sig["type"], sig["type"])

    atr_fmt = f"{sig['atr']:.5f}" if sig["atr"] < 1 else f"{sig['atr']:.2f}"
    close_fmt = f"{sig['close']:.5f}" if sig["close"] < 10 else f"{sig['close']:.2f}"
    ema50_fmt = f"{sig['ema50']:.5f}" if sig["ema50"] < 10 else f"{sig['ema50']:.2f}"
    ema200_fmt = f"{sig['ema200']:.5f}" if sig["ema200"] < 10 else f"{sig['ema200']:.2f}"

    msg = (
        f"{emoji} *{name}* — {sig['strength']}\n"
        f"📌 *{sig['symbol']}* | ⏱ {sig['timeframe']}\n"
        f"{'─' * 28}\n"
        f"📍 Kaina: `{close_fmt}`\n"
        f"🎯 Kryptis: {sig['direction']}\n"
        f"📊 RSI14: `{sig['rsi']}`\n"
        f"📏 ATR14: `{atr_fmt}`\n"
        f"📈 EMA50: `{ema50_fmt}`\n"
        f"📈 EMA200: `{ema200_fmt}`\n"
        f"📦 Volume ratio: `{sig['volume_ratio']}x`\n"
        f"{'─' * 28}\n"
        f"💡 SL idėja: {sig['direction'].split()[0] == 'LONG' and 'žemiau' or 'aukščiau'} "
        f"ATR × 1.5 = `{round(sig['atr'] * 1.5, 6) if sig['atr'] < 1 else round(sig['atr'] * 1.5, 2)}`\n"
        f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC"
    )

    # SL kryptis korektiškai
    if "LONG" in sig["direction"]:
        sl_hint = f"žemiau ATR × 1.5 = `{round(sig['atr'] * 1.5, 6) if sig['atr'] < 1 else round(sig['atr'] * 1.5, 2)}`"
    else:
        sl_hint = f"aukščiau ATR × 1.5 = `{round(sig['atr'] * 1.5, 6) if sig['atr'] < 1 else round(sig['atr'] * 1.5, 2)}`"

    msg = (
        f"{emoji} *{name}* — {sig['strength']}\n"
        f"📌 *{sig['symbol']}* | ⏱ {sig['timeframe']}\n"
        f"{'─' * 28}\n"
        f"📍 Kaina: `{close_fmt}`\n"
        f"🎯 Kryptis: {sig['direction']}\n"
        f"📊 RSI14: `{sig['rsi']}`\n"
        f"📏 ATR14: `{atr_fmt}`\n"
        f"📈 EMA50: `{ema50_fmt}`\n"
        f"📈 EMA200: `{ema200_fmt}`\n"
        f"📦 Volume ratio: `{sig['volume_ratio']}x`\n"
        f"{'─' * 28}\n"
        f"💡 SL idėja: {sl_hint}\n"
        f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC"
    )
    return msg

async def send_telegram(bot: Bot, message: str):
    """Siunčia pranešimą į Telegram."""
    try:
        await bot.send_message(
            chat_id=CHAT_ID,
            text=message,
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.error(f"Klaida siunčiant Telegram: {e}")

# ─────────────────────────────────────────
# PAGRINDINIS CIKLAS
# ─────────────────────────────────────────

async def scan_all(bot: Bot):
    """Skenuoja visus instrumentus ir siunčia signalus."""
    now = datetime.now().strftime("%H:%M")
    logger.info(f"🔍 Pradedamas skenavimas {now} — {len(ALL_SYMBOLS)} instrumentų...")

    await send_telegram(
        bot,
        f"🔍 *Pradedamas skenavimas*\n"
        f"⏱ Laikas: `{now}`\n"
        f"📋 Instrumentų: `{len(ALL_SYMBOLS)}`\n"
        f"📊 Strategijos: Wyckoff Spring/Upthrust + Last Kiss\n"
        f"🕯 Timeframe: D1 + H4",
    )

    all_signals = []

    for i, symbol in enumerate(ALL_SYMBOLS):
        logger.info(f"  [{i+1}/{len(ALL_SYMBOLS)}] Analizuojama: {symbol}")
        signals = analyze_symbol(symbol)
        all_signals.extend(signals)
        time.sleep(0.5)  # Vengiam rate limit

    if all_signals:
        logger.info(f"✅ Rasta signalų: {len(all_signals)}")
        for sig in all_signals:
            msg = format_signal_message(sig)
            await send_telegram(bot, msg)
            await asyncio.sleep(1)
    else:
        logger.info("ℹ️ Signalų nerasta")
        await send_telegram(
            bot,
            f"ℹ️ *Signalų nerasta*\n"
            f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC\n"
            f"Kitas skenavimas po {SCAN_INTERVAL_MINUTES} min.",
        )

    logger.info("✅ Skenavimas baigtas\n")

async def main():
    """Pagrindinis botas."""
    bot = Bot(token=TELEGRAM_TOKEN)

    # Patikrinamas ryšys
    try:
        me = await bot.get_me()
        logger.info(f"✅ Botas prisijungė: @{me.username}")
    except Exception as e:
        logger.error(f"❌ Nepavyko prisijungti: {e}")
        return

    await send_telegram(
        bot,
        "🚀 *ErlandasTradingBot paleistas!*\n\n"
        "📊 Strategija: Wyckoff + Last Kiss\n"
        "⏱ Timeframe: D1 + H4\n"
        f"🔄 Skenavimas kas: {SCAN_INTERVAL_MINUTES} min\n"
        f"📋 Instrumentų: {len(ALL_SYMBOLS)}\n\n"
        "Indikatoriai: EMA200 · EMA50 · RSI14 · Volume · ATR14",
    )

    # Pirmasis skenavimas iš karto
    await scan_all(bot)

    # Toliau kas N minučių
    while True:
        await asyncio.sleep(SCAN_INTERVAL_MINUTES * 60)
        await scan_all(bot)

# ─────────────────────────────────────────
# PALEIDIMAS
# ─────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 50)
    print("  ErlandasTradingBot")
    print("  Wyckoff + Last Kiss | D1 + H4")
    print("=" * 50)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ Botas sustabdytas")