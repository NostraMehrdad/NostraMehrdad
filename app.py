# 𓄂 ηοsτrαμεhrδαδ𓆃 | Kronos Stable
# Pre-Alert + Pullback + Entry Chart | NO auto-entry | 4H closed | Notify
# Defaults: BTCUSDT / QNTUSDT | Price up to 4 decimals
import os
import json
import threading
import io
import time
import html
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FormatStrFormatter
from matplotlib.patches import Rectangle
from matplotlib.gridspec import GridSpec

from flask import Flask
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ApplicationBuilder, CommandHandler, ContextTypes, CallbackQueryHandler,
    MessageHandler, filters,
)

try:
    import ccxt
    CCXT_AVAILABLE = True
except ImportError:
    CCXT_AVAILABLE = False

app_web = Flask(__name__)

@app_web.route("/")
def home():
    return "𓄂 ηοsτrαμεhrδαδ𓆃 | Kronos Stable | Entry Chart + Pre-Alert + Pullback | NO auto-entry"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app_web.run(host="0.0.0.0", port=port)

BOT_TOKEN = os.environ.get("BOT_TOKEN")


def load_admin_ids():
    """خواندن پایدار ADMIN_IDS / ADMIN_ID از Environment (با فاصله و کوتیشن)."""
    ids = []
    for key in ("ADMIN_IDS", "ADMIN_ID"):
        raw = os.environ.get(key, "") or ""
        for part in raw.replace(";", ",").split(","):
            part = part.strip().strip('"').strip("'")
            if part.isdigit():
                ids.append(int(part))
    # یکتا با حفظ ترتیب
    return list(dict.fromkeys(ids))


ADMIN_IDS = load_admin_ids()
COINGLASS_API_KEY = os.environ.get("COINGLASS_API_KEY", "").strip()

USDT_WALLET = "TTrC39T9eHNwpGmUu5FKzMWyEHELAmFV5S"
SUBSCRIPTION_PRICE = 10
SUBSCRIPTION_DAYS = 30

# جفت‌های پیش‌فرض
# فقط جفت‌های اصلی مورد تمرکز کاربر
DEFAULT_SYMBOLS = ["BTCUSDT", "QNTUSDT", "XRPUSDT"]
WATCHLIST_MOVE_PCT = 1.8  # درصد حرکت برای نوتیف واچ‌لیست
NOTIFY_RETRY_FILE = "notify_retry.json"
MAX_NOTIFY_RETRIES = 5
SIGNAL_STATE_FILE = "signal_state.json"  # آخرین جهت سیگنال برای جلوگیری از اسپم

USERS_FILE = "users.json"
JOURNAL_FILE = "journal.json"
COUNCIL_STATS_FILE = "council_stats.json"
POSITION_FILE = "position.json"
ALERT_STATE_FILE = "alert_state.json"
PENDING_FILE = "pending_signal.json"
WATCHLIST_FILE = "watchlist.json"
PRICE_ALERTS_FILE = "price_alerts.json"
ONCHAIN_CACHE_FILE = "onchain_btc_cache.json"
SIGNAL_LOCK_FILE = "signal_locks.json"
NOTIFIED_SIGNAL_FILE = "notified_signals.json"
PRE_ALERT_FILE = "pre_alerts.json"
PULLBACK_ZONE_FILE = "pullback_zones.json"

DEFAULT_MARGIN = 5.0
DEFAULT_LEVERAGE = 8
RISK_PER_TRADE = 0.5
RATE_LIMIT_SECONDS = 45
MONITOR_INTERVAL = 55  # سریع‌تر برای هشدار وقتی دستگاه/تلگرام بسته است
DANGER_PERCENT = 0.35
PULLBACK_ALERT_PCT = 0.012
MIN_SIGNAL_SCORE = 72
PRE_ALERT_SCORE_MIN = 78
MIN_RANGE_MOVE_PCT = 3.0
NDS_86 = 0.864
ONCHAIN_CACHE_HOURS = 18
MIN_TF_ALIGN = 3
ALT_BTC_BLOCK_SCORE = 80
SIGNAL_LOCK_HOURS = 3
CAPTION_MAX = 1000
MIN_RR = 1.5
PRE_ALERT_COOLDOWN_MIN = 360  # ۶ ساعت
PRE_ALERT_AUTO_ENABLED = False  # خاموش: اسپم «هنوز قطعی نیست»
# اسکالپ — سلسله‌مراتب Analysis→Entry برای همه سشن‌ها
SCALP_TF_ALLOWED = ("5m", "15m", "30m")
SCALP_HTF_MAP = {
    "5m":  {"primary": "1h", "filters": ["1h", "4h"], "label": "تحلیل ۱H (+۴H)"},
    "15m": {"primary": "4h", "filters": ["4h"],       "label": "تحلیل ۴H"},
    "30m": {"primary": "4h", "filters": ["4h", "1h"], "label": "تحلیل ۴H (+۱H)"},
}
SCALP_LOCK_MINUTES = 75
SCALP_MIN_SCORE = 70

NDS_INTERVALS = [
    ("15m", "۱۵ دقیقه"), ("2h", "۲ ساعت"), ("4h", "۴ ساعت"),
    ("8h", "۸ ساعت"), ("12h", "۱۲ ساعت"), ("1d", "روزانه"),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
user_last_request = defaultdict(float)

DISCLAIMER = (
    "⚠️ این تحلیل آماری است نه توصیه مالی؛ ورود خودکار انجام نمی‌شود و تصمیم نهایی با خودت است."
)
FOOTER_ONCE = DISCLAIMER  # فقط یک‌بار در پایان تحلیل

def esc(x):
    return html.escape(str(x) if x is not None else "")

def pfmt(x):
    """
    نمایش قیمت:
    - اگر قیمت کمتر از ۱ واحد باشد → تا ۴ رقم اعشار
    - قیمت‌های بزرگ‌تر با اعشار کمتر برای خوانایی
    """
    try:
        v = float(x)
        av = abs(v)
        if av < 1:
            return f"{v:.4f}"   # هر ارزی زیر ۱ واحد → ۴ رقم اعشار
        if av < 10:
            return f"{v:.4f}"   # مثل بسیاری آلت‌ها / QNT
        if av < 100:
            return f"{v:.3f}"
        if av < 1000:
            return f"{v:.2f}"
        return f"{v:.1f}"       # BTC و مشابه
    except Exception:
        return str(x)

# سازگاری با نام قدیمی
p1 = pfmt

def load_json(path):
    try:
        if os.path.exists(path):
            with open(path, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def save_json(path, data):
    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print("Save error:", e)

def is_admin(uid):
    return uid in ADMIN_IDS

def is_subscribed(uid):
    users = load_json(USERS_FILE)
    u = users.get(str(uid))
    if not u:
        return False
    return datetime.now(timezone.utc) < datetime.fromisoformat(u["expiry"])

def remaining_days(uid):
    users = load_json(USERS_FILE)
    u = users.get(str(uid))
    if not u:
        return 0
    return max(0, (datetime.fromisoformat(u["expiry"]) - datetime.now(timezone.utc)).days)

def check_rate(uid):
    now = time.time()
    if now - user_last_request[uid] < RATE_LIMIT_SECONDS:
        return False
    user_last_request[uid] = now
    return True

def is_private(update):
    return update.effective_chat.type == "private"

def clip_caption(text, limit=CAPTION_MAX):
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 12] + "\n…"

def unique_lines(items, max_n=12):
    seen = set()
    out = []
    for x in items or []:
        s = str(x).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= max_n:
            break
    return out


def build_beginner_action_card(
    symbol,
    signal="⚪️ صبر",
    direction=None,
    is_strong=False,
    score=0,
    min_score=70,
    entry=None,
    sl=None,
    tp=None,
    rr=None,
    higher_bias=None,
    session=None,
    open_pos=False,
    risks=None,
    reasons=None,
    mode="swing",
):
    """
    پیام جمع‌بندی برای مبتدی: باید / نباید / همین الان چه کار کند.
    """
    risks = risks or []
    reasons = reasons or []
    sess_name = (session or {}).get("name", "—")
    sess_q = (session or {}).get("quality", "")
    lines = [
        f"📘 <b>جمع‌بندی مبتدی | {esc(symbol)}</b>",
        f"حالت: <b>{'سوئینگ ۴H' if mode == 'swing' else 'اسکالپ'}</b> | سشن: <b>{esc(sess_name)}</b>",
        f"سیگنال ربات: <b>{esc(signal)}</b> | امتیاز <code>{int(score)}</code>/{int(min_score)}",
        f"بایاس بالاتر: <b>{esc(higher_bias or '—')}</b>",
        "",
    ]

    # وضعیت کلی
    if open_pos:
        lines += [
            "🟢 <b>وضعیت:</b> پوزیشن باز داری",
            "✅ <b>بایدها</b>",
            "• فقط مدیریت پوزیشن (SL/TP و trailing پیشنهادی)",
            "• با <code>/position</code> وضعیت را چک کن",
            "• تا بسته شدن، سیگنال جدید را ورود نکن",
            "❌ <b>نبایدها</b>",
            "• پوزیشن دوم روی همین یا خلاف جهت باز نکن",
            "• به خاطر هیجان، SL را جابه‌جا نکن مگر طبق Trailing",
            "",
            "👉 <b>همین الان:</b> صبر + رصد نوتیف خطر/سود",
        ]
    elif is_strong and direction in ("LONG", "SHORT"):
        side = "خرید (LONG)" if direction == "LONG" else "فروش (SHORT)"
        lines += [
            f"🟢 <b>وضعیت:</b> سیگنال قطعی {side}",
            "✅ <b>بایدها</b>",
            "• اول روی صرافی خودت چک کن (قیمت، اسپرد، مارجین)",
            f"• ورود حدود <code>{pfmt(entry)}</code>" if entry is not None else "• ورود فقط روی سطح اعلام‌شده",
            f"• حد ضرر <code>{pfmt(sl)}</code> را حتماً بگذار" if sl is not None else "• بدون حد ضرر وارد نشو",
            f"• حد سود <code>{pfmt(tp)}</code>" if tp is not None else "• حد سود مشخص کن",
            f"• R:R حداقل ۱:{rr:.1f} باشد" if rr else "• نسبت سود به ضرر را بسنج",
            "• حجم را با ریسک ثابت حساب کن (مثلاً ۱٪ سرمایه)",
            "• بعد از ورود دستی: <code>/confirm</code> فقط برای ژورنال",
            "❌ <b>نبایدها</b>",
            "• ربات سفارش خودکار نمی‌زند — خودت تصمیم بگیر",
            "• بدون SL وارد نشو",
            "• با اهرم بیش از حد بازی نکن",
            "• اگر سشن ضعیف است یا اخبار سنگین است، صبر کن",
            "",
            "👉 <b>همین الان:</b> اگر همه چک‌لیست اوکی است، ورود دستی روی XT.com؛ وگرنه صبر",
        ]
    else:
        lines += [
            "🟡 <b>وضعیت:</b> فعلاً ورود توصیه نمی‌شود",
            "✅ <b>بایدها</b>",
            "• صبر کن تا امتیاز و هم‌راستایی‌ها کامل شود",
            "• با <code>/predict</code> یا <code>/scalp</code> دوباره چک کن",
            "• Pre-Alert را جدی بگیر ولی هنوز وارد نشو",
            "❌ <b>نبایدها</b>",
            "• سیگنال نصفه یا خلاف بایاس بالاتر را دنبال نکن",
            "• FOMO نکن و وسط رنج بی‌دلیل وارد نشو",
            "• چند پوزیشن همزمان بدون برنامه باز نکن",
            "",
            "👉 <b>همین الان:</b> هیچ سفارشی ثبت نکن — فقط رصد",
        ]

    # نکات کوتاه از ریسک/دلیل
    if risks:
        lines.append("")
        lines.append("⚠️ <b>هشدارهای مهم</b>")
        for r in unique_lines(risks, 4):
            lines.append(f"• {esc(r)}")
    if reasons and is_strong:
        lines.append("")
        lines.append("📌 <b>چرا این سیگنال؟</b>")
        for r in unique_lines(reasons, 4):
            lines.append(f"• {esc(r)}")

    lines += [
        "",
        "💡 ژورنال: <code>/confirm</code> · عملکرد: <code>/performance</code>",
        "",
        FOOTER_ONCE,
    ]
    return "\n".join(lines)


# -------------------- سشن بازار (UTC) --------------------

def get_market_session(now=None):
    now = now or datetime.now(timezone.utc)
    h = now.hour
    if 13 <= h < 16:
        return {"name": "هم‌پوشانی اروپا–آمریکا", "quality": "high", "score_boost": 3,
                "min_score_extra": 0, "note": "بهترین نقدینگی روزانه.", "utc_hour": h}
    if 16 <= h < 21:
        return {"name": "آمریکا", "quality": "high", "score_boost": 2,
                "min_score_extra": 0, "note": "حجم بالا؛ روندها معمولاً واضح‌ترند.", "utc_hour": h}
    if 7 <= h < 13:
        return {"name": "اروپا", "quality": "medium", "score_boost": 1,
                "min_score_extra": 2, "note": "نقدینگی متوسط تا خوب.", "utc_hour": h}
    if 0 <= h < 7:
        return {"name": "آسیا", "quality": "medium", "score_boost": 0,
                "min_score_extra": 4, "note": "فقط سیگنال خیلی قوی.", "utc_hour": h}
    return {"name": "پس از آمریکا / کم‌نقدینگی", "quality": "low", "score_boost": -4,
            "min_score_extra": 8, "note": "فقط امتیاز خیلی بالا.", "utc_hour": h}

def effective_min_score(session):
    return MIN_SIGNAL_SCORE + int(session.get("min_score_extra", 0))

# -------------------- پوزیشن / کاربران --------------------

def get_open_position(uid):
    return load_json(POSITION_FILE).get(str(uid))

def set_open_position(uid, symbol, direction, entry, sl, tp, meta=None):
    data = load_json(POSITION_FILE)
    row = {
        "symbol": symbol, "direction": direction, "entry": entry, "sl": sl, "tp": tp,
        "opened_at": datetime.now(timezone.utc).isoformat(), "manual_confirm": True,
    }
    if meta and isinstance(meta, dict):
        row["meta"] = meta
    data[str(uid)] = row
    save_json(POSITION_FILE, data)

def close_position(uid):
    data = load_json(POSITION_FILE)
    if str(uid) in data:
        pos = data.pop(str(uid))
        save_json(POSITION_FILE, data)
        alerts = load_json(ALERT_STATE_FILE)
        if str(uid) in alerts:
            del alerts[str(uid)]
            save_json(ALERT_STATE_FILE, alerts)
        return pos
    return None


def append_journal_trade(uid, symbol, direction, entry, exit_p, pnl, note="", meta=None):
    journal = load_json(JOURNAL_FILE)
    trades = journal.get(str(uid), [])
    row = {
        "time": datetime.now(timezone.utc).isoformat(),
        "symbol": symbol, "direction": direction,
        "entry": entry, "exit": exit_p, "pnl": pnl, "note": note or "",
    }
    if meta and isinstance(meta, dict):
        row["meta"] = meta
    trades.append(row)
    journal[str(uid)] = trades[-500:]  # سقف جلوگیری از رشد بی‌نهایت
    save_json(JOURNAL_FILE, journal)
    return row


def record_council_event(uid, event):
    """ثبت رویداد شورا برای /councilstats (سیگنال، وتو، نتیجه)."""
    data = load_json(COUNCIL_STATS_FILE)
    key = str(uid)
    data.setdefault(key, [])
    event = dict(event or {})
    event.setdefault("ts", datetime.now(timezone.utc).isoformat())
    data[key].append(event)
    data[key] = data[key][-300:]
    save_json(COUNCIL_STATS_FILE, data)


def finalize_position_outcome(uid, pos, exit_price, reason):
    """
    بستن پوزیشن + ژورنال خودکار + به‌روزرسانی آمار شورا.
    reason: SL | TP | manual
    """
    if not pos:
        return None
    symbol = pos.get("symbol")
    direction = pos.get("direction")
    entry = float(pos.get("entry") or 0)
    exit_p = float(exit_price)
    if direction == "LONG":
        pnl_pct = (exit_p - entry) / entry * 100 if entry else 0
    else:
        pnl_pct = (entry - exit_p) / entry * 100 if entry else 0
    meta = pos.get("meta") or {}
    note = f"auto:{reason}"
    append_journal_trade(uid, symbol, direction, entry, exit_p, round(pnl_pct, 3), note=note, meta=meta)
    win = pnl_pct > 0
    record_council_event(uid, {
        "type": "outcome",
        "symbol": symbol,
        "direction": direction,
        "result": "win" if win else "loss",
        "reason": reason,
        "pnl_pct": round(pnl_pct, 3),
        "consensus": meta.get("consensus"),
        "score": meta.get("score"),
        "gate_ok": meta.get("gate_ok"),
        "votes_summary": meta.get("votes_summary"),
    })
    return {"pnl_pct": pnl_pct, "win": win, "symbol": symbol, "direction": direction}

def set_pending_signal(uid, data):
    all_p = load_json(PENDING_FILE)
    all_p[str(uid)] = data
    save_json(PENDING_FILE, all_p)

def get_pending_signal(uid):
    return load_json(PENDING_FILE).get(str(uid))

def clear_pending_signal(uid):
    all_p = load_json(PENDING_FILE)
    if str(uid) in all_p:
        del all_p[str(uid)]
        save_json(PENDING_FILE, all_p)

def get_watchlist(uid):
    return load_json(WATCHLIST_FILE).get(str(uid), [])

def add_to_watchlist(uid, symbols):
    data = load_json(WATCHLIST_FILE)
    current = set(data.get(str(uid), []))
    for s in symbols:
        current.add(s.upper())
    data[str(uid)] = list(current)
    save_json(WATCHLIST_FILE, data)
    return data[str(uid)]

def remove_from_watchlist(uid, symbols):
    data = load_json(WATCHLIST_FILE)
    current = set(data.get(str(uid), []))
    for s in symbols:
        current.discard(s.upper())
    data[str(uid)] = list(current)
    save_json(WATCHLIST_FILE, data)
    return data[str(uid)]

def get_user_price_alerts(uid):
    return load_json(PRICE_ALERTS_FILE).get(str(uid), [])

def add_price_alert(uid, symbol, target, condition):
    data = load_json(PRICE_ALERTS_FILE)
    alerts = data.get(str(uid), [])
    alerts.append({
        "id": int(time.time() * 1000) % 100000000,
        "symbol": symbol.upper(), "target": float(target), "condition": condition,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    data[str(uid)] = alerts
    save_json(PRICE_ALERTS_FILE, data)
    return alerts[-1]

def remove_price_alert(uid, alert_id):
    data = load_json(PRICE_ALERTS_FILE)
    alerts = data.get(str(uid), [])
    new_alerts = [a for a in alerts if int(a.get("id", -1)) != int(alert_id)]
    data[str(uid)] = new_alerts
    save_json(PRICE_ALERTS_FILE, data)
    return len(alerts) - len(new_alerts)

# -------------------- قفل سیگنال + Pre-Alert + Pullback --------------------

def get_signal_lock(uid, symbol):
    data = load_json(SIGNAL_LOCK_FILE)
    key = f"{uid}:{symbol.upper()}"
    item = data.get(key)
    if not item:
        return None
    try:
        if datetime.now(timezone.utc) > datetime.fromisoformat(item["expiry"]):
            del data[key]
            save_json(SIGNAL_LOCK_FILE, data)
            return None
        return item
    except Exception:
        return None

def set_signal_lock(uid, symbol, direction, entry, sl, tp, score, reason, session_name, candle_close_ts=None):
    data = load_json(SIGNAL_LOCK_FILE)
    key = f"{uid}:{symbol.upper()}"
    data[key] = {
        "direction": direction, "entry": float(entry), "sl": float(sl), "tp": float(tp),
        "score": score, "reason": reason, "session": session_name,
        "candle_close_ts": candle_close_ts,
        "created": datetime.now(timezone.utc).isoformat(),
        "expiry": (datetime.now(timezone.utc) + timedelta(hours=SIGNAL_LOCK_HOURS)).isoformat(),
    }
    save_json(SIGNAL_LOCK_FILE, data)

def clear_signal_lock(uid, symbol=None):
    data = load_json(SIGNAL_LOCK_FILE)
    if symbol:
        key = f"{uid}:{symbol.upper()}"
        if key in data:
            del data[key]
    else:
        for k in [k for k in list(data.keys()) if k.startswith(f"{uid}:")]:
            del data[k]
    save_json(SIGNAL_LOCK_FILE, data)

def was_notified(uid, symbol, candle_close_ts):
    data = load_json(NOTIFIED_SIGNAL_FILE)
    return bool(data.get(f"{uid}:{symbol}:{candle_close_ts}"))

def mark_notified(uid, symbol, candle_close_ts):
    data = load_json(NOTIFIED_SIGNAL_FILE)
    data[f"{uid}:{symbol}:{candle_close_ts}"] = datetime.now(timezone.utc).isoformat()
    if len(data) > 500:
        items = sorted(data.items(), key=lambda x: x[1])
        data = dict(items[-300:])
    save_json(NOTIFIED_SIGNAL_FILE, data)

def can_send_pre_alert(uid, symbol):
    data = load_json(PRE_ALERT_FILE)
    key = f"{uid}:{symbol.upper()}"
    item = data.get(key)
    if not item:
        return True
    try:
        last = datetime.fromisoformat(item["ts"])
        return (datetime.now(timezone.utc) - last).total_seconds() >= PRE_ALERT_COOLDOWN_MIN * 60
    except Exception:
        return True

def mark_pre_alert(uid, symbol, score, note):
    data = load_json(PRE_ALERT_FILE)
    key = f"{uid}:{symbol.upper()}"
    data[key] = {
        "score": score, "note": note,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    save_json(PRE_ALERT_FILE, data)


def get_last_signal_state(uid, symbol):
    data = load_json(SIGNAL_STATE_FILE)
    return data.get(f"{uid}:{symbol.upper()}") or {}


def set_last_signal_state(uid, symbol, direction, entry, sl, tp, score):
    data = load_json(SIGNAL_STATE_FILE)
    data[f"{uid}:{symbol.upper()}"] = {
        "direction": direction,
        "entry": float(entry) if entry is not None else None,
        "sl": float(sl) if sl is not None else None,
        "tp": float(tp) if tp is not None else None,
        "score": int(score) if score is not None else None,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    save_json(SIGNAL_STATE_FILE, data)


def signal_changed(uid, symbol, direction, entry, sl, tp):
    """
    فقط وقتی نوتیف بده که:
    - اولین سیگنال باشد، یا
    - جهت عوض شده باشد، یا
    - SL/TP به‌طور معنادار تغییر کرده باشد
    """
    prev = get_last_signal_state(uid, symbol)
    if not prev or not prev.get("direction"):
        return True
    if prev.get("direction") != direction:
        return True
    try:
        if entry and prev.get("entry"):
            if abs(float(entry) - float(prev["entry"])) / max(abs(float(entry)), 1e-9) > 0.008:
                return True
        if sl and prev.get("sl"):
            if abs(float(sl) - float(prev["sl"])) / max(abs(float(sl)), 1e-9) > 0.012:
                return True
        if tp and prev.get("tp"):
            if abs(float(tp) - float(prev["tp"])) / max(abs(float(tp)), 1e-9) > 0.012:
                return True
    except Exception:
        return True
    return False

def set_pullback_zone(uid, symbol, direction, zone_low, zone_high, entry, sl, tp, score):
    data = load_json(PULLBACK_ZONE_FILE)
    key = f"{uid}:{symbol.upper()}"
    data[key] = {
        "direction": direction,
        "zone_low": float(zone_low),
        "zone_high": float(zone_high),
        "entry": float(entry),
        "sl": float(sl),
        "tp": float(tp),
        "score": score,
        "created": datetime.now(timezone.utc).isoformat(),
        "expiry": (datetime.now(timezone.utc) + timedelta(hours=SIGNAL_LOCK_HOURS)).isoformat(),
        "hit_notified": False,
    }
    save_json(PULLBACK_ZONE_FILE, data)

def get_pullback_zone(uid, symbol=None):
    data = load_json(PULLBACK_ZONE_FILE)
    if symbol:
        return data.get(f"{uid}:{symbol.upper()}")
    return {k: v for k, v in data.items() if k.startswith(f"{uid}:")}

def clear_pullback_zone(uid, symbol=None):
    data = load_json(PULLBACK_ZONE_FILE)
    if symbol:
        key = f"{uid}:{symbol.upper()}"
        if key in data:
            del data[key]
    else:
        for k in [k for k in list(data.keys()) if k.startswith(f"{uid}:")]:
            del data[k]
    save_json(PULLBACK_ZONE_FILE, data)

def compute_pullback_zone(direction, entry, atr, geo, price):
    """منطقه ورود ترجیحی روی پولبک — نزدیک ۸۶٫۴٪ یا سوینگ اخیر."""
    level = geo.get("level_864")
    last_low = geo.get("last_low")
    last_high = geo.get("last_high")
    buf = max(atr * 0.35, entry * 0.002)

    if direction == "LONG":
        candidates = []
        if level and level < entry:
            candidates.append(level)
        if last_low and last_low < entry:
            candidates.append(last_low)
        if candidates:
            zone_mid = max(candidates)
        else:
            zone_mid = entry - atr * 0.6
        zone_low = zone_mid - buf
        zone_high = min(entry - buf * 0.3, zone_mid + buf)
        if zone_high <= zone_low:
            zone_high = zone_low + buf
    else:
        candidates = []
        if level and level > entry:
            candidates.append(level)
        if last_high and last_high > entry:
            candidates.append(last_high)
        if candidates:
            zone_mid = min(candidates)
        else:
            zone_mid = entry + atr * 0.6
        zone_high = zone_mid + buf
        zone_low = max(entry + buf * 0.3, zone_mid - buf)
        if zone_high <= zone_low:
            zone_low = zone_high - buf

    return float(zone_low), float(zone_high)

# -------------------- داده بازار --------------------

def get_binance_price(symbol):
    try:
        r = requests.get(
            f"https://data-api.binance.vision/api/v3/ticker/price?symbol={symbol}",
            headers=HEADERS, timeout=8,
        )
        if r.status_code == 200:
            return float(r.json()["price"])
    except Exception:
        pass
    return None

def get_multi_exchange_prices(symbol):
    result = {"binance": None, "coinbase": None, "kraken": None, "consensus": None, "spread_pct": None, "sources_ok": 0}
    result["binance"] = get_binance_price(symbol)
    if not CCXT_AVAILABLE:
        result["consensus"] = result["binance"]
        result["sources_ok"] = 1 if result["binance"] else 0
        return result
    base = symbol.replace("USDT", "").replace("USD", "")
    try:
        t = ccxt.coinbase({"enableRateLimit": True, "timeout": 10000}).fetch_ticker(f"{base}/USD")
        if t and t.get("last"):
            result["coinbase"] = float(t["last"])
    except Exception as e:
        print("Coinbase:", e)
    try:
        t = ccxt.kraken({"enableRateLimit": True, "timeout": 10000}).fetch_ticker(f"{base}/USD")
        if t and t.get("last"):
            result["kraken"] = float(t["last"])
    except Exception as e:
        print("Kraken:", e)
    prices = [p for p in [result["binance"], result["coinbase"], result["kraken"]] if p is not None]
    result["sources_ok"] = len(prices)
    if prices:
        result["consensus"] = sum(prices) / len(prices)
        if len(prices) >= 2:
            result["spread_pct"] = (max(prices) - min(prices)) / result["consensus"] * 100
    return result

def default_symbol_keyboard(prefix: str):
    """دکمه‌های جفت پیش‌فرض در ۲ ردیف."""
    row1 = [InlineKeyboardButton(s, callback_data=f"{prefix}:{s}") for s in DEFAULT_SYMBOLS[:3]]
    row2 = [InlineKeyboardButton(s, callback_data=f"{prefix}:{s}") for s in DEFAULT_SYMBOLS[3:]]
    return InlineKeyboardMarkup([row1, row2] if row2 else [row1])


def _tg_api(method, payload=None, files=None, timeout=30):
    """ارسال مستقیم به Bot API — پایدار در ترد مانیتور (بدون asyncio)."""
    if not BOT_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    try:
        if files:
            r = requests.post(url, data=payload or {}, files=files, timeout=timeout)
        else:
            r = requests.post(url, json=payload or {}, timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            if data.get("ok"):
                return data
            print(f"tg api {method} not ok:", data)
        else:
            print(f"tg api {method} HTTP {r.status_code}:", r.text[:200])
    except Exception as e:
        print(f"tg api {method} err:", e)
    return None


def safe_send_message(bot: Bot, chat_id, text, parse_mode="HTML", important=False):
    """
    ارسال با HTTP مستقیم + تلاش مجدد.
    (PTB v20+ در ترد پس‌زمینه بدون await کار نمی‌کند — این مسیر پایدار است)
    """
    for attempt in range(3):
        res = _tg_api("sendMessage", {
            "chat_id": int(chat_id),
            "text": text[:4000],
            "parse_mode": parse_mode,
            "disable_notification": False,
        })
        if res:
            return True
        time.sleep(1.2 * (attempt + 1))
    try:
        data = load_json(NOTIFY_RETRY_FILE)
        key = str(chat_id)
        data.setdefault(key, [])
        data[key].append({
            "text": text[:3500],
            "parse_mode": parse_mode,
            "tries": 0,
            "ts": datetime.now(timezone.utc).isoformat(),
            "important": bool(important),
            "type": "text",
        })
        data[key] = data[key][-10:]
        save_json(NOTIFY_RETRY_FILE, data)
    except Exception as e:
        print("retry queue:", e)
    return False


def safe_send_photo(bot: Bot, chat_id, photo_bytes, caption="", parse_mode="HTML"):
    """ارسال عکس با کپشن از طریق HTTP مستقیم."""
    if not photo_bytes:
        return safe_send_message(bot, chat_id, caption or "📊", parse_mode=parse_mode)
    for attempt in range(3):
        try:
            files = {"photo": ("session.png", photo_bytes, "image/png")}
            payload = {
                "chat_id": str(int(chat_id)),
                "caption": (caption or "")[:1000],
                "parse_mode": parse_mode,
                "disable_notification": "false",
            }
            url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
            r = requests.post(url, data=payload, files=files, timeout=45)
            if r.status_code == 200 and r.json().get("ok"):
                return True
            print(f"sendPhoto fail {attempt+1}:", r.text[:180])
        except Exception as e:
            print(f"sendPhoto err {attempt+1}:", e)
        time.sleep(1.2 * (attempt + 1))
    # fallback متن
    return safe_send_message(bot, chat_id, caption or "📊 نمودار سشن", parse_mode=parse_mode)


def flush_notify_retries(bot: Bot):
    data = load_json(NOTIFY_RETRY_FILE)
    changed = False
    for uid_str, items in list(data.items()):
        keep = []
        for item in items:
            try:
                ok = safe_send_message(
                    bot,
                    int(uid_str),
                    item.get("text", ""),
                    parse_mode=item.get("parse_mode") or "HTML",
                    important=item.get("important", False),
                )
                if ok:
                    changed = True
                    continue
                item["tries"] = int(item.get("tries") or 0) + 1
                if item["tries"] < MAX_NOTIFY_RETRIES:
                    keep.append(item)
                else:
                    changed = True
            except Exception:
                keep.append(item)
        data[uid_str] = keep
    if changed:
        save_json(NOTIFY_RETRY_FILE, data)
    return


def get_current_price(symbol):
    multi = get_multi_exchange_prices(symbol)
    return multi["consensus"] or multi["binance"]

def format_price_sources(multi):
    parts = []
    if multi["binance"]:
        parts.append(f"Binance: <code>{pfmt(multi['binance'])}</code>")
    if multi["coinbase"]:
        parts.append(f"Coinbase: <code>{pfmt(multi['coinbase'])}</code>")
    if multi["kraken"]:
        parts.append(f"Kraken: <code>{pfmt(multi['kraken'])}</code>")
    if multi["consensus"]:
        parts.append(f"اجماع: <code>{pfmt(multi['consensus'])}</code>")
    if multi.get("spread_pct") and multi["spread_pct"] > 0.15:
        parts.append(f"⚠️ اختلاف: <code>{multi['spread_pct']:.2f}%</code>")
    return " | ".join(parts) if parts else "قیمت در دسترس نیست"

def get_funding_info(symbol):
    result = {"rate": None, "next_time": None, "mark": None, "source": None, "detail": {}}
    pair = f"{symbol.replace('USDT', '')}/USDT:USDT"
    try:
        r = requests.get(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbol}", headers=HEADERS, timeout=8)
        if r.status_code == 200:
            d = r.json()
            result["rate"] = float(d.get("lastFundingRate", 0)) * 100
            result["mark"] = float(d.get("markPrice", 0) or 0) or None
            next_ts = d.get("nextFundingTime")
            if next_ts:
                result["next_time"] = datetime.fromtimestamp(int(next_ts) / 1000, tz=timezone.utc).strftime("%H:%M UTC")
            result["source"] = "Binance"
            return result
    except Exception as e:
        print("Binance funding:", e)
    if CCXT_AVAILABLE:
        for name in ("bybit", "okx", "binance"):
            try:
                ex = getattr(ccxt, name)({"enableRateLimit": True, "timeout": 12000})
                r = ex.fetch_funding_rate(pair)
                fr = r.get("fundingRate")
                if fr is not None:
                    result["detail"][name] = float(fr) * 100
                    if result["rate"] is None:
                        result["rate"] = float(fr) * 100
                        result["source"] = name.capitalize()
                        ts = r.get("fundingTimestamp") or r.get("nextFundingTimestamp")
                        if ts:
                            result["next_time"] = datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc).strftime("%H:%M UTC")
            except Exception as e:
                print(f"Funding {name}:", e)
    return result


# -------------------- HyperDash (Hyperliquid — اختیاری) --------------------
# منبع: https://docs.hyperdash.com/skills/data
# فقط با HYPERDASH_API_KEY در env فعال می‌شود. بدون کلید ربات مثل قبل کار می‌کند.
# داده Hyperliquid به‌عنوان سیگنال متقاطع است؛ اجرا روی XT.com جداست.

HYPERDASH_BASE = "https://data.hyperdash.com"
_HYPERDASH_CACHE = {}
_HYPERDASH_CACHE_TTL = 60  # داده متقاطع کوتاه‌عمر — تازه‌تر


def _hyperdash_key():
    return (os.environ.get("HYPERDASH_API_KEY") or "").strip()


def symbol_to_hd_coin(symbol: str) -> str:
    s = (symbol or "").upper().replace("USDT", "").replace("USD", "").replace("/", "")
    return s or "BTC"


def hyperdash_get(path: str, params=None, timeout=10):
    key = _hyperdash_key()
    if not key:
        return None, "no_key"
    url = f"{HYPERDASH_BASE}{path}"
    try:
        r = requests.get(
            url,
            params=params or {},
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
            timeout=timeout,
        )
        if r.status_code == 401:
            return None, "invalid_key"
        if r.status_code == 429:
            return None, "rate_limited"
        if r.status_code != 200:
            return None, f"http_{r.status_code}"
        return r.json(), None
    except Exception as e:
        return None, str(e)[:80]


def get_hyperdash_market_context(symbol: str):
    """
    فاندینگ + OI + زمینه بازار از Hyperliquid (Hyperdash).
    خروجی برای شورا و بلوک تحلیل — بدون کلید: ok=False.
    """
    out = {
        "ok": False, "coin": None, "funding": None, "mark": None, "mid": None,
        "open_interest": None, "volume_24h": None, "premium": None,
        "note": None, "source": "Hyperdash/Hyperliquid",
    }
    key = _hyperdash_key()
    if not key:
        out["note"] = "اختیاری: HYPERDASH_API_KEY تنظیم نشده"
        return out
    coin = symbol_to_hd_coin(symbol)
    out["coin"] = coin
    cache_k = f"mkt:{coin}"
    now = time.time()
    if cache_k in _HYPERDASH_CACHE and now - _HYPERDASH_CACHE[cache_k][0] < _HYPERDASH_CACHE_TTL:
        return _HYPERDASH_CACHE[cache_k][1]

    data, err = hyperdash_get("/v1/markets", params={"limit": 500})
    if err or not data:
        out["note"] = f"Hyperdash: {err or 'empty'}"
        _HYPERDASH_CACHE[cache_k] = (now, out)
        return out

    # پاسخ ممکن است list یا {data:[...]} باشد
    rows = data if isinstance(data, list) else (data.get("data") or data.get("markets") or [])
    row = None
    for m in rows:
        if not isinstance(m, dict):
            continue
        c = str(m.get("coin") or m.get("name") or m.get("symbol") or "").upper()
        if c == coin or c == f"{coin}-PERP" or c.startswith(coin):
            row = m
            break
    if not row:
        # تلاش تکی funding-rates
        fr, err2 = hyperdash_get(f"/v1/markets/{coin}/funding-rates", params={"limit": 3})
        if fr and not err2:
            items = fr if isinstance(fr, list) else (fr.get("data") or [])
            if items:
                last = items[-1] if isinstance(items[-1], dict) else {}
                rate = last.get("funding_rate") or last.get("rate") or last.get("funding")
                if rate is not None:
                    out["funding"] = float(rate) * (100 if abs(float(rate)) < 1 else 1)
                    out["ok"] = True
                    out["note"] = f"HL {coin} funding {out['funding']:.4f}%"
        else:
            out["note"] = f"بازار {coin} در Hyperdash پیدا نشد"
        _HYPERDASH_CACHE[cache_k] = (now, out)
        return out

    def _f(*keys):
        for k in keys:
            if row.get(k) is not None:
                try:
                    return float(row[k])
                except Exception:
                    pass
        return None

    funding = _f("funding", "funding_rate", "last_funding_rate")
    if funding is not None and abs(funding) < 1:
        funding = funding * 100  # به درصد
    out["funding"] = funding
    out["mark"] = _f("mark", "mark_px", "mark_price")
    out["mid"] = _f("mid", "mid_px", "mid_price")
    out["open_interest"] = _f("open_interest", "openInterest", "oi")
    out["volume_24h"] = _f("volume_24h", "day_ntl_vlm", "volume24h")
    out["premium"] = _f("premium", "premium_rate")
    out["ok"] = any(v is not None for v in (out["funding"], out["open_interest"], out["mark"]))
    parts = []
    if out["funding"] is not None:
        parts.append(f"فاندینگ HL {out['funding']:.4f}%")
    if out["open_interest"] is not None:
        parts.append(f"OI {out['open_interest']:,.0f}")
    out["note"] = " | ".join(parts) if parts else f"HL {coin} دریافت شد"
    _HYPERDASH_CACHE[cache_k] = (now, out)
    return out


def format_hyperdash_html(hd):
    if not hd:
        return ""
    if not hd.get("ok"):
        return f"📡 <b>Hyperdash (Hyperliquid)</b>\n• {esc(hd.get('note') or 'غیرفعال')}"
    lines = [f"📡 <b>Hyperdash | {esc(hd.get('coin') or '')}</b> (متقاطع — اجرا روی XT)"]
    if hd.get("funding") is not None:
        lines.append(f"• فاندینگ HL: <code>{hd['funding']:.4f}%</code>")
    if hd.get("open_interest") is not None:
        lines.append(f"• Open Interest: <code>{hd['open_interest']:,.0f}</code>")
    if hd.get("mark") is not None:
        lines.append(f"• Mark: <code>{pfmt(hd['mark'])}</code>")
    if hd.get("mid") is not None:
        lines.append(f"• Mid: <code>{pfmt(hd['mid'])}</code>")
    if hd.get("volume_24h") is not None:
        lines.append(f"• Vol24h: <code>{hd['volume_24h']:,.0f}</code>")
    if hd.get("note"):
        lines.append(f"• {esc(hd['note'])}")
    return "\n".join(lines)


# -------------------- آن‌چین BTC --------------------

def _load_onchain_cache():
    data = load_json(ONCHAIN_CACHE_FILE)
    if not data or "ts" not in data:
        return None
    try:
        age_h = (time.time() - float(data["ts"])) / 3600.0
        if age_h <= ONCHAIN_CACHE_HOURS:
            payload = data.get("payload") or {}
            payload["_cache_age_hours"] = round(age_h, 1)
            return payload
    except Exception:
        pass
    return None

def _save_onchain_cache(payload):
    save_json(ONCHAIN_CACHE_FILE, {"ts": time.time(), "payload": payload})

def fetch_explore21_realized():
    try:
        r = requests.get("https://data.explore21.com/v1/metrics/bitcoin-realized-price/latest", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None
        j = r.json()
        rows = j.get("data") or []
        if not rows:
            return None
        row = rows[-1]
        return {
            "date": row.get("date"),
            "realized_price": float(row["realized_price_usd"]) if row.get("realized_price_usd") is not None else None,
            "sth_realized_price": float(row["sth_realized_price_usd"]) if row.get("sth_realized_price_usd") is not None else None,
            "btc_close": float(row["btc_close_usd"]) if row.get("btc_close_usd") is not None else None,
            "source": "Explore21",
            "chart": "https://charts.explore21.com/bitcoin-realized-price",
        }
    except Exception as e:
        print("Explore21:", e)
        return None

def fetch_coinglass_lth():
    if not COINGLASS_API_KEY:
        return None
    try:
        r = requests.get(
            "https://open-api-v4.coinglass.com/api/index/bitcoin-lth-realized-price",
            headers={**HEADERS, "CG-API-KEY": COINGLASS_API_KEY}, timeout=12,
        )
        if r.status_code != 200:
            return None
        arr = (r.json().get("data") or [])
        if not arr:
            return None
        last = arr[-1]
        lth = last.get("lth_realized_price") or last.get("lthRealizedPrice")
        return {"lth_realized_price": float(lth) if lth is not None else None, "source": "CoinGlass"}
    except Exception as e:
        print("CoinGlass LTH:", e)
        return None

def get_btc_onchain_realized(live_price=None):
    cached = _load_onchain_cache()
    if cached and live_price is None:
        return cached
    base = fetch_explore21_realized() or {}
    lth_data = fetch_coinglass_lth() or {}
    rp, sth, lth = base.get("realized_price"), base.get("sth_realized_price"), lth_data.get("lth_realized_price")
    px = live_price or base.get("btc_close") or get_binance_price("BTCUSDT")
    sth_mvrv = (px / sth) if (px and sth and sth > 0) else None
    lth_mvrv = (px / lth) if (px and lth and lth > 0) else None
    overall_mvrv = (px / rp) if (px and rp and rp > 0) else None
    notes = []
    if sth_mvrv is not None:
        if sth_mvrv < 0.95:
            notes.append(f"STH زیر هزینه خرید (MVRV {sth_mvrv:.2f})")
        elif sth_mvrv > 1.15:
            notes.append(f"STH در سود (MVRV {sth_mvrv:.2f})")
        else:
            notes.append(f"STH نزدیک سربه‌سر (MVRV {sth_mvrv:.2f})")
    if lth_mvrv is not None:
        notes.append(f"LTH MVRV {lth_mvrv:.2f}")
    else:
        notes.append("LTH RP: COINGLASS_API_KEY اختیاری")
    payload = {
        "ok": bool(rp or sth or lth), "date": base.get("date"), "price": px,
        "realized_price": rp, "sth_realized_price": sth, "lth_realized_price": lth,
        "sth_mvrv": round(sth_mvrv, 3) if sth_mvrv is not None else None,
        "lth_mvrv": round(lth_mvrv, 3) if lth_mvrv is not None else None,
        "overall_mvrv": round(overall_mvrv, 3) if overall_mvrv is not None else None,
        "notes": notes,
        "sources": {"explore21": base.get("source"), "coinglass": lth_data.get("source"),
                    "chart": base.get("chart") or "https://charts.explore21.com/bitcoin-realized-price"},
        "_cache_age_hours": 0.0,
    }
    if payload["ok"]:
        _save_onchain_cache(payload)
    return payload

def format_onchain_html(oc):
    if not oc or not oc.get("ok"):
        return "⛓ <b>آن‌چین BTC</b>\nداده در دسترس نیست."
    lines = ["⛓ <b>آن‌چین BTC | Realized Price</b>"]
    if oc.get("date"):
        lines.append(f"تاریخ داده: <code>{esc(oc['date'])}</code>")
    age = oc.get("_cache_age_hours")
    if age is not None:
        lines.append(f"سن کش: <code>{age}</code> ساعت")
    if oc.get("price"):
        lines.append(f"قیمت: <code>{pfmt(oc['price'])}</code>")
    if oc.get("sth_realized_price"):
        m = f" | MVRV <code>{oc['sth_mvrv']}</code>" if oc.get("sth_mvrv") is not None else ""
        lines.append(f"STH RP: <code>{pfmt(oc['sth_realized_price'])}</code>{m}")
    if oc.get("lth_realized_price"):
        m = f" | MVRV <code>{oc['lth_mvrv']}</code>" if oc.get("lth_mvrv") is not None else ""
        lines.append(f"LTH RP: <code>{pfmt(oc['lth_realized_price'])}</code>{m}")
    else:
        lines.append("LTH RP: — (اختیاری: COINGLASS_API_KEY)")
    if oc.get("realized_price"):
        m = f" | MVRV <code>{oc['overall_mvrv']}</code>" if oc.get("overall_mvrv") is not None else ""
        lines.append(f"Realized کلی: <code>{pfmt(oc['realized_price'])}</code>{m}")
    if oc.get("notes"):
        lines.append("\n<b>تفسیر:</b>")
        for n in oc["notes"][:5]:
            lines.append(f"• {esc(n)}")
    chart = (oc.get("sources") or {}).get("chart")
    if chart:
        lines.append(f'\n<a href="{chart}">Explore21</a>')
    return "\n".join(lines)

# -------------------- مانیتور: SL/TP + نوتیف + پولبک زون --------------------

def monitor_positions(bot: Bot):
    # آخرین قیمت واچ‌لیست برای تشخیص حرکت ناگهانی
    wl_last = {}
    _boot_morning_tried = False
    while True:
        try:
            # صف پیام‌های ناموفق (وقتی تلگرام/دستگاه بسته بوده)
            flush_notify_retries(bot)

            # بلافاصله بعد از بالا آمدن سرویس: یک‌بار تلاش برای پیام صبح ادمین
            if not _boot_morning_tried and ADMIN_IDS:
                _boot_morning_tried = True
                try:
                    admin_session_strategy_scan(bot, force_morning=True)
                except Exception as e:
                    print("Boot morning session:", e)

            positions = load_json(POSITION_FILE)
            alerts = load_json(ALERT_STATE_FILE)
            for uid_str, pos in list(positions.items()):
                try:
                    uid = int(uid_str)
                    symbol, direction = pos["symbol"], pos["direction"]
                    entry, sl, tp = float(pos["entry"]), float(pos["sl"]), float(pos["tp"])
                    price = get_current_price(symbol)
                    if price is None:
                        continue
                    user_alerts = alerts.get(uid_str, {})
                    hit_sl = (direction == "LONG" and price <= sl) or (direction == "SHORT" and price >= sl)
                    hit_tp = (direction == "LONG" and price >= tp) or (direction == "SHORT" and price <= tp)
                    if hit_sl:
                        outcome = finalize_position_outcome(uid, pos, price, "SL")
                        close_position(uid)
                        clear_signal_lock(uid, symbol)
                        clear_pullback_zone(uid, symbol)
                        pnl_txt = f" | PnL {outcome['pnl_pct']:+.2f}%" if outcome else ""
                        safe_send_message(
                            bot, uid,
                            f"🛑 <b>حد ضرر فعال شد</b>\n<code>{esc(symbol)}</code> @ <code>{pfmt(price)}</code>{pnl_txt}\nژورنال + آمار شورا ثبت شد.",
                            important=True,
                        )
                        continue
                    if hit_tp:
                        outcome = finalize_position_outcome(uid, pos, price, "TP")
                        close_position(uid)
                        clear_signal_lock(uid, symbol)
                        clear_pullback_zone(uid, symbol)
                        pnl_txt = f" | PnL {outcome['pnl_pct']:+.2f}%" if outcome else ""
                        safe_send_message(
                            bot, uid,
                            f"🎯 <b>حد سود فعال شد</b>\n<code>{esc(symbol)}</code> @ <code>{pfmt(price)}</code>{pnl_txt}\nژورنال + آمار شورا ثبت شد.",
                            important=True,
                        )
                        continue
                    if direction == "LONG":
                        danger = price <= entry - (entry - sl) * (1 - DANGER_PERCENT)
                        near_tp = price >= entry + (tp - entry) * 0.7
                        pullback = entry > 0 and (entry - price) / entry >= PULLBACK_ALERT_PCT and price > sl
                    else:
                        danger = price >= entry + (sl - entry) * (1 - DANGER_PERCENT)
                        near_tp = price <= entry - (entry - tp) * 0.7
                        pullback = entry > 0 and (price - entry) / entry >= PULLBACK_ALERT_PCT and price < sl
                    if danger and not user_alerts.get("sl_warned"):
                        safe_send_message(
                            bot, uid,
                            f"⚠️ <b>نزدیک حد ضرر</b>\n<code>{esc(symbol)}</code> @ <code>{pfmt(price)}</code>\nSL: <code>{pfmt(sl)}</code>",
                            important=True,
                        )
                        user_alerts["sl_warned"] = True
                    if near_tp and not user_alerts.get("tp_warned"):
                        safe_send_message(
                            bot, uid,
                            f"🎯 <b>نزدیک حد سود</b>\n<code>{esc(symbol)}</code> @ <code>{pfmt(price)}</code>\nTP: <code>{pfmt(tp)}</code>",
                            important=True,
                        )
                        user_alerts["tp_warned"] = True
                    if pullback and not user_alerts.get("pullback_warned"):
                        safe_send_message(
                            bot, uid,
                            f"🔄 <b>پولبک روی پوزیشن</b>\n<code>{esc(symbol)}</code> @ <code>{pfmt(price)}</code>",
                            important=False,
                        )
                        user_alerts["pullback_warned"] = True
                    # Trailing SL پیشنهادی (دستی — سفارش خودکار نیست)
                    # منطق Stage Analysis: بعد از حرکت معنی‌دار، SL را به سمت سر به سر / زیر آخرین سوئینگ بیاور
                    if direction == "LONG":
                        pnl_pct = (price - entry) / entry * 100 if entry else 0
                    else:
                        pnl_pct = (entry - price) / entry * 100 if entry else 0
                    trail_key = None
                    trail_msg = None
                    if pnl_pct >= 1.5 and not user_alerts.get("trail_be"):
                        # به نقطه سر به سر
                        be = entry
                        if direction == "LONG" and sl < be:
                            trail_key, trail_msg = "trail_be", (
                                f"📌 <b>پیشنهاد Trailing SL</b>\n"
                                f"<code>{esc(symbol)}</code> سود ≈ {pnl_pct:.2f}%\n"
                                f"SL فعلی <code>{pfmt(sl)}</code> → پیشنهاد سر به سر <code>{pfmt(be)}</code>\n"
                                f"⚠️ فقط دستی روی صرافی اعمال کنید — ربات سفارش نمی‌زند."
                            )
                        elif direction == "SHORT" and sl > be:
                            trail_key, trail_msg = "trail_be", (
                                f"📌 <b>پیشنهاد Trailing SL</b>\n"
                                f"<code>{esc(symbol)}</code> سود ≈ {pnl_pct:.2f}%\n"
                                f"SL فعلی <code>{pfmt(sl)}</code> → پیشنهاد سر به سر <code>{pfmt(be)}</code>\n"
                                f"⚠️ فقط دستی روی صرافی اعمال کنید — ربات سفارش نمی‌زند."
                            )
                    elif pnl_pct >= 3.0 and not user_alerts.get("trail_lock"):
                        # قفل بخشی از سود (~۵۰٪ فاصله تا قیمت)
                        if direction == "LONG":
                            sug = entry + (price - entry) * 0.45
                            if sug > sl:
                                trail_key, trail_msg = "trail_lock", (
                                    f"📌 <b>Trailing تهاجمی‌تر</b>\n"
                                    f"<code>{esc(symbol)}</code> سود ≈ {pnl_pct:.2f}%\n"
                                    f"پیشنهاد SL قفل سود: <code>{pfmt(sug)}</code>\n"
                                    f"(زیر سوئینگ اخیر نگه دارید؛ پایه ۴–۵ مستعد شکست است)\n"
                                    f"⚠️ فقط دستی — بدون سفارش خودکار."
                                )
                        else:
                            sug = entry - (entry - price) * 0.45
                            if sug < sl:
                                trail_key, trail_msg = "trail_lock", (
                                    f"📌 <b>Trailing تهاجمی‌تر</b>\n"
                                    f"<code>{esc(symbol)}</code> سود ≈ {pnl_pct:.2f}%\n"
                                    f"پیشنهاد SL قفل سود: <code>{pfmt(sug)}</code>\n"
                                    f"⚠️ فقط دستی — بدون سفارش خودکار."
                                )
                    if trail_key and trail_msg:
                        safe_send_message(bot, uid, trail_msg, important=True)
                        user_alerts[trail_key] = True
                    alerts[uid_str] = user_alerts
                except Exception as e:
                    print("Monitor pos:", e)
            save_json(ALERT_STATE_FILE, alerts)

            # نوتیف سیگنال معلق (۴H بسته)
            for uid_str, pend in list(load_json(PENDING_FILE).items()):
                try:
                    uid = int(uid_str)
                    if get_open_position(uid):
                        continue
                    c_ts = pend.get("candle_close_ts")
                    if not c_ts or was_notified(uid, pend["symbol"], c_ts):
                        continue
                    mark_notified(uid, pend["symbol"], c_ts)
                    safe_send_message(
                        bot, uid,
                        (
                            f"🔔 <b>نوتیف فوری — سیگنال پس از بسته شدن کندل ۴H</b>\n\n"
                            f"<code>{esc(pend['symbol'])}</code> | <b>{esc(pend['direction'])}</b>\n"
                            f"ورود پیشنهادی <code>{pfmt(pend['entry'])}</code>\n"
                            f"SL <code>{pfmt(pend['sl'])}</code> | TP <code>{pfmt(pend['tp'])}</code>\n\n"
                            f"📍 ترجیح: صبر برای پولبک به منطقه ورود (اگر تعریف شده).\n"
                            f"⏱ فرصت واکنش داری — سفارش را خودت روی XT.com بزن.\n"
                            f"⛔ ربات ورود خودکار نمی‌کند.\n"
                            f"<code>/confirm</code> فقط ثبت ژورنال"
                        ),
                        important=True,
                    )
                except Exception as e:
                    print("Pending notify:", e)

            # نوتیف رسیدن قیمت به منطقه پولبک
            pb_data = load_json(PULLBACK_ZONE_FILE)
            pb_changed = False
            for key, zone in list(pb_data.items()):
                try:
                    if zone.get("hit_notified"):
                        continue
                    try:
                        if datetime.now(timezone.utc) > datetime.fromisoformat(zone["expiry"]):
                            del pb_data[key]
                            pb_changed = True
                            continue
                    except Exception:
                        pass
                    parts = key.split(":", 1)
                    if len(parts) != 2:
                        continue
                    uid = int(parts[0])
                    symbol = parts[1]
                    if get_open_position(uid):
                        continue
                    price = get_current_price(symbol)
                    if price is None:
                        continue
                    zlo, zhi = float(zone["zone_low"]), float(zone["zone_high"])
                    if zlo <= price <= zhi:
                        zone["hit_notified"] = True
                        pb_data[key] = zone
                        pb_changed = True
                        safe_send_message(
                            bot, uid,
                            (
                                f"📍 <b>قیمت وارد منطقه پولبک شد</b>\n\n"
                                f"<code>{esc(symbol)}</code> | <b>{esc(zone['direction'])}</b>\n"
                                f"قیمت الان: <code>{pfmt(price)}</code>\n"
                                f"منطقه ورود: <code>{pfmt(zlo)}</code> – <code>{pfmt(zhi)}</code>\n"
                                f"Entry پیشنهادی: <code>{pfmt(zone['entry'])}</code>\n"
                                f"SL <code>{pfmt(zone['sl'])}</code> | TP <code>{pfmt(zone['tp'])}</code>\n\n"
                                f"⏱ فرصت ورود روی پولبک.\n"
                                f"⛔ ربات سفارش ثبت نمی‌کند — خودت روی XT.com اقدام کن.\n"
                                f"<code>/confirm</code> برای ثبت ژورنال"
                            ),
                            important=True,
                        )
                except Exception as e:
                    print("PB zone check:", e)
            if pb_changed:
                save_json(PULLBACK_ZONE_FILE, pb_data)

            # هشدار قیمت سفارشی
            all_alerts = load_json(PRICE_ALERTS_FILE)
            changed = False
            for uid_str, user_alerts_list in list(all_alerts.items()):
                remaining = []
                for a in user_alerts_list:
                    try:
                        price = get_current_price(a["symbol"])
                        if price is None:
                            remaining.append(a)
                            continue
                        target, cond = float(a["target"]), a.get("condition", "above")
                        triggered = (cond == "above" and price >= target) or (cond == "below" and price <= target)
                        if triggered:
                            safe_send_message(
                                bot, int(uid_str),
                                f"🚨 <b>هشدار قیمت</b>\n<code>{esc(a['symbol'])}</code> → <code>{pfmt(price)}</code>",
                                important=True,
                            )
                            changed = True
                        else:
                            remaining.append(a)
                    except Exception:
                        remaining.append(a)
                all_alerts[uid_str] = remaining
            if changed:
                save_json(PRICE_ALERTS_FILE, all_alerts)

            # مانیتور واچ‌لیست — حرکت ناگهانی حتی وقتی اپ بسته است
            try:
                wl_all = load_json(WATCHLIST_FILE)
                for uid_str, symbols in list(wl_all.items()):
                    uid = int(uid_str)
                    for sym in symbols or []:
                        px = get_current_price(sym)
                        if px is None:
                            continue
                        key = f"{uid_str}:{sym}"
                        prev = wl_last.get(key)
                        wl_last[key] = px
                        if prev and prev > 0:
                            move = abs(px - prev) / prev * 100
                            if move >= WATCHLIST_MOVE_PCT:
                                direction = "↑" if px > prev else "↓"
                                # جلوگیری از اسپم: فقط اگر از آخرین نوتیف مشابه گذشته باشد در alert_state
                                ua = alerts.get(uid_str, {})
                                stamp_key = f"wl_move_{sym}"
                                last_ts = ua.get(stamp_key)
                                now_ts = time.time()
                                if not last_ts or (now_ts - float(last_ts)) > 900:  # ۱۵ دقیقه
                                    safe_send_message(
                                        bot, uid,
                                        (
                                            f"📡 <b>حرکت واچ‌لیست</b>\n"
                                            f"<code>{esc(sym)}</code> {direction} <code>{pfmt(px)}</code>\n"
                                            f"تغییر ≈ <code>{move:.2f}%</code> از اسکن قبل\n"
                                            f"<code>/predict {esc(sym)}</code> برای تحلیل"
                                        ),
                                        important=True,
                                    )
                                    ua[stamp_key] = now_ts
                                    alerts[uid_str] = ua
                                    save_json(ALERT_STATE_FILE, alerts)
            except Exception as e:
                print("Watchlist monitor:", e)

            # اسکن خودکار جفت‌های پیش‌فرض برای مشترکین (حتی با تلگرام بسته)
            try:
                quick_default_signal_scan(bot, alerts)
            except Exception as e:
                print("Default scan:", e)

            # استراتژی سشن لندن/نیویورک — فقط ادمین، بدون فرمان
            try:
                admin_session_strategy_scan(bot)
            except Exception as e:
                print("Session strategy:", e)
        except Exception as e:
            print("Monitor loop:", e)
        time.sleep(MONITOR_INTERVAL)


# فاصله اسکن خودکار پیش‌فرض‌ها (ثانیه)
DEFAULT_SCAN_INTERVAL = 600  # ۱۰ دقیقه
_last_default_scan = 0.0

# سشن‌ها و هشدار ادمین (فقط ADMIN — بدون فرمان)
SESSION_LEVELS_FILE = "session_levels.json"
SESSION_SCAN_INTERVAL = 60  # اسکن مکرر برای نوتیف صبح ۲۴/۷ وقتی سرویس بیدار است
_last_session_scan = 0.0
# لندن: ۰۷–۱۶ UTC | نیویورک: ۱۳–۲۲ UTC
# ۸:۳۰ صبح ایران (IRST=UTC+3:30) → ۰۵:۰۰ UTC
IRAN_MARKER_UTC_HOUR = 5
# بارگذاری مجدد در صورت خالی بودن در import اولیه
if not ADMIN_IDS:
    ADMIN_IDS = load_admin_ids()


def list_active_subscriber_uids():
    uids = set(ADMIN_IDS)
    users = load_json(USERS_FILE)
    now = datetime.now(timezone.utc)
    for k, v in (users or {}).items():
        try:
            if now < datetime.fromisoformat(v["expiry"]):
                uids.add(int(k))
        except Exception:
            continue
    return list(uids)


def _session_day_key(dt_utc):
    return dt_utc.strftime("%Y-%m-%d")


def _parse_kline_times(df):
    """ستون open_time میلی‌ثانیه → datetime UTC."""
    if df is None or df.empty:
        return df
    out = df.copy()
    ot = out["open_time"]
    # ممکن است int یا قبلاً تبدیل شده باشد
    if not pd.api.types.is_datetime64_any_dtype(ot):
        out["_dt"] = pd.to_datetime(ot, unit="ms", utc=True)
    else:
        out["_dt"] = pd.to_datetime(ot, utc=True)
    out["_hour"] = out["_dt"].dt.hour
    out["_date"] = out["_dt"].dt.strftime("%Y-%m-%d")
    return out


def compute_session_hl(df_1h, date_str, start_h, end_h):
    """
    سقف/کف یک سشن در تاریخ UTC مشخص.
    start_h شامل، end_h غیرشامل (مثلاً لندن ۷ تا ۱۶).
    """
    if df_1h is None or len(df_1h) < 5:
        return None
    d = _parse_kline_times(df_1h)
    mask = (d["_date"] == date_str) & (d["_hour"] >= start_h) & (d["_hour"] < end_h)
    sub = d.loc[mask]
    if sub.empty:
        return None
    return {
        "high": float(sub["high"].max()),
        "low": float(sub["low"].min()),
        "date": date_str,
        "start_h": start_h,
        "end_h": end_h,
        "bars": int(len(sub)),
    }


def compute_iran_marker_level(df_1h, date_str):
    """
    کندل ساعت ۰۵:۰۰ UTC (= ۰۸:۳۰ ایران IRST).
    سطح = mid(high,low) + ذخیره high/low همان کندل.
    """
    if df_1h is None or len(df_1h) < 3:
        return None
    d = _parse_kline_times(df_1h)
    mask = (d["_date"] == date_str) & (d["_hour"] == IRAN_MARKER_UTC_HOUR)
    sub = d.loc[mask]
    if sub.empty:
        return None
    row = sub.iloc[-1]
    h, l, c = float(row["high"]), float(row["low"]), float(row["close"])
    return {
        "date": date_str,
        "high": h,
        "low": l,
        "close": c,
        "mid": (h + l) / 2.0,
        "level": c,  # خط اصلی روی کلوز همان کندل
    }


def load_session_state():
    return load_json(SESSION_LEVELS_FILE) or {}


def save_session_state(data):
    save_json(SESSION_LEVELS_FILE, data)


def refresh_symbol_session_levels(symbol):
    """به‌روزرسانی سطوح لندن / نیویورک / مارکر ایران برای یک جفت."""
    raw = fetch_klines(symbol, "1h", limit=120)
    if raw is None or len(raw) < 24:
        print(f"session levels fetch fail: {symbol}")
        return None
    # برای سشن‌های کامل‌شده از کل داده استفاده می‌کنیم؛ قیمت از آخرین کندل بسته‌شده
    df_all = raw.copy()
    df = closed_klines(raw)
    if df is None or len(df) < 20:
        df = df_all
    now = datetime.now(timezone.utc)
    today = _session_day_key(now)
    yday = _session_day_key(now - timedelta(days=1))

    london = compute_session_hl(df_all, yday, 7, 16)
    if now.hour >= 16:
        london_today = compute_session_hl(df_all, today, 7, 16)
        if london_today and london_today.get("bars", 0) >= 4:
            london = london_today
    # اگر دیروز خالی بود (داده ناقص) از ۲ روز قبل
    if london is None:
        d2 = _session_day_key(now - timedelta(days=2))
        london = compute_session_hl(df_all, d2, 7, 16)

    ny_prev = compute_session_hl(df_all, yday, 13, 22)
    if ny_prev is None:
        d2 = _session_day_key(now - timedelta(days=2))
        ny_prev = compute_session_hl(df_all, d2, 13, 22)

    # مارکر ۸:۳۰ ایران: بعد از بسته شدن کندل ۰۵ UTC (یعنی از ساعت ۶ به بعد امروز)
    marker = None
    if now.hour > IRAN_MARKER_UTC_HOUR:
        marker = compute_iran_marker_level(df_all, today)
    if marker is None:
        marker = compute_iran_marker_level(df_all, yday)

    price = float(df["close"].iloc[-1])
    atr = float(calc_atr(df).iloc[-1] or price * 0.01)
    return {
        "symbol": symbol,
        "price": price,
        "atr": atr,
        "london": london,
        "ny_prev": ny_prev,
        "marker": marker,
        "updated": now.isoformat(),
    }


def format_session_levels_message(symbol, levels, now=None):
    now = now or datetime.now(timezone.utc)
    # ایران IRST = UTC+3:30
    iran = now + timedelta(hours=3, minutes=30)
    lines = [
        f"🌅 <b>سطوح سشن | {esc(symbol)}</b>",
        f"UTC {now.hour:02d}:{now.minute:02d} | ایران {iran.hour:02d}:{iran.minute:02d}",
        f"قیمت: <code>{pfmt(levels.get('price'))}</code>",
        "",
    ]
    lon = levels.get("london")
    if lon:
        lines.append(
            f"🇬🇧 <b>لندن</b> ({esc(lon.get('date'))})\n"
            f"سقف <code>{pfmt(lon['high'])}</code> | کف <code>{pfmt(lon['low'])}</code>"
        )
    else:
        lines.append("🇬🇧 لندن: داده کافی نبود")
    ny = levels.get("ny_prev")
    if ny:
        lines.append(
            f"🇺🇸 <b>نیویورک قبلی</b> ({esc(ny.get('date'))})\n"
            f"سقف <code>{pfmt(ny['high'])}</code> | کف <code>{pfmt(ny['low'])}</code>"
        )
    else:
        lines.append("🇺🇸 نیویورک قبلی: داده کافی نبود")
    mk = levels.get("marker")
    if mk:
        lines.append(
            f"⏰ <b>خط ۰۸:۳۰ ایران</b> ({esc(mk.get('date'))})\n"
            f"سطح <code>{pfmt(mk['level'])}</code> "
            f"(H <code>{pfmt(mk['high'])}</code> / L <code>{pfmt(mk['low'])}</code>)"
        )
    else:
        lines.append("⏰ خط ۰۸:۳۰ ایران: هنوز آماده نیست")
    lines += [
        "",
        "📌 در سشن نیویورک (۱۳–۲۲ UTC): لمس این خطوط → نوتیف ریورس + نمودار برای ادمین.",
        "⛔ ورود خودکار نیست. مدل آماری است نه تضمین برد.",
    ]
    return "\n".join(lines)


def plot_session_levels_chart(symbol, levels):
    """نمودار ۱H شیک: قیمت راست + زمان واقعی + خطوط سشن."""
    try:
        raw = fetch_klines(symbol, "1h", limit=72)
        if raw is None or len(raw) < 20:
            return None
        df = closed_klines(raw)
        if df is None or len(df) < 15:
            df = raw.copy()
        plot_df = df.tail(64).copy().reset_index(drop=True)
        n = len(plot_df)
        price = float(levels.get("price") or plot_df["close"].iloc[-1])
        fig, ax = plt.subplots(figsize=(12, 6.4), facecolor=CHART_BG)
        ax.set_facecolor(CHART_PANEL)
        for spine in ax.spines.values():
            spine.set_color(CHART_SPINE)
        _style_price_axis_right(ax)
        ax.grid(True, alpha=0.14, color=CHART_GRID)
        draw_candles(ax, plot_df, width=0.55)
        ax.axhline(price, color="#e0e0e0", ls="--", lw=0.95, alpha=0.75, label=f"Price {pfmt(price)}")
        lon = levels.get("london") or {}
        if lon.get("high"):
            ax.axhline(float(lon["high"]), color="#ff9800", lw=1.45, label=f"London H {pfmt(lon['high'])}")
        if lon.get("low"):
            ax.axhline(float(lon["low"]), color="#ffb74d", lw=1.25, ls=":", label=f"London L {pfmt(lon['low'])}")
        ny = levels.get("ny_prev") or {}
        if ny.get("high"):
            ax.axhline(float(ny["high"]), color="#42a5f5", lw=1.45, label=f"NY H {pfmt(ny['high'])}")
        if ny.get("low"):
            ax.axhline(float(ny["low"]), color="#90caf9", lw=1.25, ls=":", label=f"NY L {pfmt(ny['low'])}")
        mk = levels.get("marker") or {}
        if mk.get("level"):
            ax.axhline(float(mk["level"]), color="#ce93d8", lw=1.65, label=f"IR 08:30 {pfmt(mk['level'])}")
        now_lbl = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        ax.set_title(f"{symbol} | Session Levels (1H)  ·  {now_lbl}", color="white", fontsize=11.5, pad=8, fontweight="bold")
        ax.yaxis.set_major_formatter(_price_formatter(price))
        ax.legend(loc="upper left", fontsize=6.8, facecolor="#161b22", edgecolor=CHART_SPINE, labelcolor="white")
        ax.set_xlim(-1, n + 2)
        _chart_time_axis(ax, plot_df, max_ticks=9, show_labels=True)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=155, facecolor=CHART_BG, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf.read()
    except Exception as e:
        print("plot_session_levels_chart:", e)
        try:
            plt.close("all")
        except Exception:
            pass
        return None


def _touch_reverse_signal(price, atr, level, side_preference=None):
    """
    لمس سطح + آمادگی ریورس.
    side_preference: 'fade_high' → شورت بعد از لمس سقف | 'fade_low' → لانگ بعد از لمس کف
    """
    if level is None or atr is None or atr <= 0 or price is None:
        return None
    band = max(atr * 0.12, abs(level) * 0.0008)
    dist = price - level
    if abs(dist) > band * 2.5:
        return None  # هنوز نرسیده یا خیلی دور
    # نزدیک سقف → ریورس شورت
    if dist >= -band * 0.3 and dist <= band * 1.2:
        if side_preference in (None, "fade_high"):
            return {
                "direction": "SHORT",
                "entry": price,
                "level": level,
                "sl": level + atr * 0.9,
                "tp": price - atr * 1.6,
                "tag": "لمس سقف سشن → ریورس",
            }
    # نزدیک کف → ریورس لانگ
    if dist <= band * 0.3 and dist >= -band * 1.2:
        if side_preference in (None, "fade_low"):
            return {
                "direction": "LONG",
                "entry": price,
                "level": level,
                "sl": level - atr * 0.9,
                "tp": price + atr * 1.6,
                "tag": "لمس کف سشن → ریورس",
            }
    return None


def admin_session_strategy_scan(bot: Bot, force_morning=False):
    """
    فقط ADMIN_IDS:
    - صبح (یا جبران تا پایان روز اگر سرویس خواب بوده): سطوح سشن
    - در سشن نیویورک: هشدار لمس + ریورس
    """
    global _last_session_scan
    if not ADMIN_IDS:
        # فقط یک‌بار در لاگ هشدار بده
        if not getattr(admin_session_strategy_scan, "_warned", False):
            print("WARNING: ADMIN_IDS/ADMIN_ID خالی است — پیام سشن ارسال نمی‌شود")
            admin_session_strategy_scan._warned = True
        return
    now_ts = time.time()
    if not force_morning and (now_ts - _last_session_scan < SESSION_SCAN_INTERVAL):
        return
    _last_session_scan = now_ts

    now = datetime.now(timezone.utc)
    state = load_session_state()
    day = _session_day_key(now)
    morning_global = f"morning_all_{day}"

    # پیام صبحگاهی: از ساعت ۵ UTC تا ۲۱ UTC اگر هنوز نرفته (جبران sleep رندر)
    should_morning = force_morning or (
        now.hour >= IRAN_MARKER_UTC_HOUR and now.hour < 21 and not state.get(morning_global)
    )

    # صبح: فقط BTC تا اسپم نشود؛ بقیه در لمس NY
    morning_symbols = ["BTCUSDT"] if "BTCUSDT" in DEFAULT_SYMBOLS else DEFAULT_SYMBOLS[:1]
    scan_symbols = list(DEFAULT_SYMBOLS)

    if should_morning:
        any_ok = False
        for symbol in morning_symbols:
            try:
                levels = refresh_symbol_session_levels(symbol)
                if not levels:
                    for admin_id in ADMIN_IDS:
                        safe_send_message(
                            bot, admin_id,
                            f"⚠️ سطوح سشن: دریافت داده <code>{esc(symbol)}</code> ناموفق — دوباره تلاش می‌شود.",
                            important=True,
                        )
                    # فلگ صبح نزن تا دوباره تلاش شود
                    continue
                msg = format_session_levels_message(symbol, levels, now)
                chart = plot_session_levels_chart(symbol, levels)
                sent_one = False
                for admin_id in ADMIN_IDS:
                    if chart:
                        ok = safe_send_photo(bot, admin_id, chart, caption=msg)
                    else:
                        ok = safe_send_message(bot, admin_id, msg, important=True)
                    print(f"morning notify admin={admin_id} ok={ok}")
                    sent_one = sent_one or ok
                if sent_one:
                    any_ok = True
                    prev = state.get(symbol) or {}
                    prev.update({
                        "london": levels.get("london"),
                        "ny_prev": levels.get("ny_prev"),
                        "marker": levels.get("marker"),
                        "updated": levels.get("updated"),
                        f"morning_{day}": True,
                    })
                    state[symbol] = prev
                else:
                    print(f"Session morning FAILED for all admins symbol={symbol} ADMIN_IDS={ADMIN_IDS}")
            except Exception as e:
                print(f"session morning {symbol}:", e)
        # فقط در صورت ارسال موفق فلگ روزانه
        if any_ok:
            state[morning_global] = datetime.now(timezone.utc).isoformat()
            print(f"Session morning OK day={day} admins={ADMIN_IDS}")
        else:
            state.pop(morning_global, None)
            print(f"Session morning not marked — will retry. ADMIN_IDS={ADMIN_IDS}")
        save_session_state(state)

    # لمس در سشن نیویورک
    if not (13 <= now.hour < 22) and not force_morning:
        return

    for symbol in scan_symbols:
        try:
            levels = refresh_symbol_session_levels(symbol)
            if not levels:
                continue
            key = symbol
            prev = state.get(key) or {}
            merged = dict(prev)
            merged.update({
                "london": levels.get("london"),
                "ny_prev": levels.get("ny_prev"),
                "marker": levels.get("marker"),
                "updated": levels.get("updated"),
            })
            state[key] = merged

            if not (13 <= now.hour < 22):
                continue

            price, atr = levels["price"], levels["atr"]
            candidates = []
            lon = levels.get("london")
            if lon:
                s = _touch_reverse_signal(price, atr, lon["high"], "fade_high")
                if s:
                    s["source"] = "لندن سقف"
                    candidates.append(s)
                s = _touch_reverse_signal(price, atr, lon["low"], "fade_low")
                if s:
                    s["source"] = "لندن کف"
                    candidates.append(s)
            ny = levels.get("ny_prev")
            if ny:
                s = _touch_reverse_signal(price, atr, ny["high"], "fade_high")
                if s:
                    s["source"] = "NY دیروز سقف"
                    candidates.append(s)
                s = _touch_reverse_signal(price, atr, ny["low"], "fade_low")
                if s:
                    s["source"] = "NY دیروز کف"
                    candidates.append(s)
            mk = levels.get("marker")
            if mk:
                s = _touch_reverse_signal(price, atr, mk["level"], None)
                if s:
                    s["source"] = "خط ۰۸:۳۰ ایران"
                    candidates.append(s)

            for sig in candidates:
                sig_id = f"sess_{day}_{sig['source']}_{sig['direction']}"
                if merged.get(sig_id):
                    continue
                rr = abs(sig["tp"] - sig["entry"]) / max(abs(sig["entry"] - sig["sl"]), 1e-12)
                if rr < 1.2:
                    continue
                msg = (
                    f"🎯 <b>سیگنال سشن (فقط ادمین)</b>\n"
                    f"<code>{esc(symbol)}</code> | {esc(sig['source'])}\n"
                    f"{'🟢 LONG' if sig['direction'] == 'LONG' else '🔴 SHORT'} — ریورس از خط سشن\n"
                    f"ورود ≈ <code>{pfmt(sig['entry'])}</code>\n"
                    f"SL <code>{pfmt(sig['sl'])}</code> | TP <code>{pfmt(sig['tp'])}</code>\n"
                    f"سطح مبنا <code>{pfmt(sig['level'])}</code> | R:R ≈ 1:{rr:.1f}\n"
                    f"سشن UTC {now.hour:02d}:{now.minute:02d}\n\n"
                    f"⛔ ورود خودکار نیست. اول روی چارت تأیید کن.\n"
                    f"<code>/predict {esc(symbol)}</code> برای تحلیل کامل\n"
                    f"مدل آماری سشن است؛ درصد برد ثابت نیست."
                )
                for admin_id in ADMIN_IDS:
                    safe_send_message(bot, admin_id, msg, important=True)
                state[key][sig_id] = datetime.now(timezone.utc).isoformat()

            time.sleep(0.4)
        except Exception as e:
            print(f"session levels {symbol}:", e)

    save_session_state(state)


def ensure_default_watchlist(uid):
    """جفت‌های پیش‌فرض همیشه در واچ‌لیست کاربر برای هشدار بمانند."""
    try:
        add_to_watchlist(uid, list(DEFAULT_SYMBOLS))
    except Exception:
        pass


def quick_default_signal_scan(bot: Bot, alerts_state=None):
    """
    اسکن BTC/QNT/XRP روی ۴H بسته‌شده.
    فقط وقتی نوتیف می‌دهد که سیگنال کامل (جهت + Entry + SL + TP) باشد.
    Pre-Alert «هنوز قطعی نیست» ارسال نمی‌شود.
    اگر جهت/سطوح نسبت به قبل عوض نشود، دوباره اسپم نمی‌کند.
    """
    global _last_default_scan
    now_ts = time.time()
    if now_ts - _last_default_scan < DEFAULT_SCAN_INTERVAL:
        return
    _last_default_scan = now_ts

    uids = list_active_subscriber_uids()
    if not uids:
        return

    for uid in uids:
        ensure_default_watchlist(uid)

    session = get_market_session()
    for symbol in DEFAULT_SYMBOLS:
        try:
            raw = fetch_klines(symbol, "4h", limit=120)
            if raw is None or len(raw) < 40:
                continue
            df = closed_klines(raw)
            if df is None or len(df) < 30:
                continue
            df = add_indicators(df.copy())
            price = float(df["close"].iloc[-1])
            rsi = float(df["rsi"].iloc[-1]) if "rsi" in df.columns else 50.0
            try:
                geo = analyze_nds_official(df, price=price)
            except Exception:
                try:
                    geo = analyze_nds(df)
                except Exception:
                    geo = {"bias": "خنثی", "trade_allowed": False}
            higher = (geo or {}).get("bias") or "خنثی"
            funding_info = get_funding_info(symbol)
            funding = funding_info.get("rate")
            score = 48.0
            reasons = []
            if geo and geo.get("trade_allowed"):
                score += 18
                reasons.append(geo.get("reason") or "NDS")
            if higher == "صعودی" and rsi < 65:
                score += 8
            if higher == "نزولی" and rsi > 35:
                score += 8
            e20 = float(df["ema20"].iloc[-1]) if "ema20" in df.columns else price
            e50 = float(df["ema50"].iloc[-1]) if "ema50" in df.columns else price
            if higher == "صعودی" and e20 > e50 and price > e20:
                score += 6
            if higher == "نزولی" and e20 < e50 and price < e20:
                score += 6
            # فاندینگ واقعی در امتیاز
            if funding is not None:
                try:
                    fr = float(funding)
                    if higher == "صعودی" and fr < 0:
                        score += 4
                        reasons.append(f"فاندینگ منفی {fr:.4%}")
                    elif higher == "نزولی" and fr > 0:
                        score += 4
                        reasons.append(f"فاندینگ مثبت {fr:.4%}")
                except Exception:
                    pass
            fake = detect_fake_breakout(df, lookback=24)
            if fake and fake.get("ok"):
                score += 4
                reasons.append(fake.get("note") or "FakeBO")
            sh = detect_stop_hunt(df, lookback=20)
            if sh and sh.get("ok"):
                score += 4
                reasons.append(sh.get("note") or "LiqGrab")
            score = max(0, min(100, int(score)))

            direction = None
            if score >= MIN_SIGNAL_SCORE and higher == "صعودی" and (geo or {}).get("trade_allowed"):
                direction = "LONG"
            elif score >= MIN_SIGNAL_SCORE and higher == "نزولی" and (geo or {}).get("trade_allowed"):
                direction = "SHORT"

            # بدون سیگنال کامل → هیچ Pre-Alert خودکاری ارسال نمی‌شود
            if not direction:
                continue

            candle_ts = last_closed_candle_ts(raw)
            atr = float(calc_atr(df).iloc[-1] or price * 0.01)
            if direction == "LONG":
                entry, sl, tp = price, price - atr * 1.2, price + atr * 2.0
            else:
                entry, sl, tp = price, price + atr * 1.2, price - atr * 2.0

            fund_line = "فاندینگ: نامشخص"
            if funding is not None:
                try:
                    fund_line = f"فاندینگ: <code>{float(funding):+.4%}</code>"
                    if funding_info.get("next_time"):
                        fund_line += f" | بعدی {esc(str(funding_info.get('next_time')))}"
                except Exception:
                    pass

            for uid in uids:
                try:
                    if get_open_position(uid):
                        continue
                    # فقط اگر جهت/سطوح نسبت به قبل عوض شده
                    if not signal_changed(uid, symbol, direction, entry, sl, tp):
                        continue
                    if candle_ts and was_notified(uid, symbol, candle_ts):
                        # اگر فقط همان کندل است و state هم عوض نشده، رد
                        continue
                    if candle_ts:
                        mark_notified(uid, symbol, candle_ts)
                    set_last_signal_state(uid, symbol, direction, entry, sl, tp, score)
                    dir_emoji = "🟢 LONG" if direction == "LONG" else "🔴 SHORT"
                    why = " · ".join(reasons[:3]) if reasons else "NDS + ساختار"
                    safe_send_message(
                        bot, uid,
                        (
                            f"🎯 <b>سیگنال خودکار | {esc(symbol)}</b>\n"
                            f"{dir_emoji} | امتیاز <code>{score}</code>\n"
                            f"سشن: {esc(session.get('name'))}\n"
                            f"ورود: <code>{pfmt(entry)}</code>\n"
                            f"SL: <code>{pfmt(sl)}</code>\n"
                            f"TP: <code>{pfmt(tp)}</code>\n"
                            f"{fund_line}\n"
                            f"دلیل: {esc(why)}\n"
                            f"⛔ ورود خودکار نیست — اول تأیید کن.\n"
                            f"<code>/predict {esc(symbol)}</code> · <code>/confirm</code>"
                        ),
                        important=True,
                    )
                except Exception as e:
                    print(f"scan notify {uid} {symbol}:", e)
            time.sleep(0.6)
        except Exception as e:
            print(f"scan {symbol}:", e)


def fetch_klines(symbol, interval, limit=300):
    try:
        r = requests.get(
            f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}",
            headers=HEADERS, timeout=14,
        )
        if r.status_code == 200:
            df = pd.DataFrame(
                r.json(),
                columns=["open_time", "open", "high", "low", "close", "volume",
                         "close_time", "qav", "num_trades", "taker_base", "taker_quote", "ignore"],
            )
            for c in ["open", "high", "low", "close", "volume"]:
                df[c] = df[c].astype(float)
            return df
    except Exception as e:
        print("Fetch:", e)
    return None

def closed_klines(df):
    if df is None or len(df) < 3:
        return df
    return df.iloc[:-1].copy()

def last_closed_candle_ts(df_full):
    if df_full is None or len(df_full) < 2:
        return None
    try:
        return int(df_full["open_time"].iloc[-2])
    except Exception:
        return None

def safe_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - (100 / (1 + rs))).fillna(50)

def calc_atr(df, period=14):
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - df["close"].shift()).abs(),
        (df["low"] - df["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period).mean()

def add_macd(df, fast=12, slow=26, signal=9):
    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
    df["macd"] = ema_fast - ema_slow
    df["macd_signal"] = df["macd"].ewm(span=signal, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]
    return df

def add_indicators(df):
    df = df.copy()
    df["sma20"] = df["close"].rolling(20).mean()
    df["sma50"] = df["close"].rolling(50).mean()
    df["sma200"] = df["close"].rolling(200).mean()
    # اسکالپ + سوئینگ EMA
    df["ema5"] = df["close"].ewm(span=5, adjust=False).mean()
    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema13"] = df["close"].ewm(span=13, adjust=False).mean()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
    df["bb_mid"] = df["close"].rolling(20).mean()
    df["bb_std"] = df["close"].rolling(20).std()
    df["bb_upper"] = df["bb_mid"] + 2 * df["bb_std"]
    df["bb_lower"] = df["bb_mid"] - 2 * df["bb_std"]
    # VWAP تقریبی روی پنجره اخیر (session-style)
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].replace(0, np.nan)
    df["vwap"] = (tp * vol).rolling(48, min_periods=10).sum() / vol.rolling(48, min_periods=10).sum()
    df["tenkan"] = (df["high"].rolling(9).max() + df["low"].rolling(9).min()) / 2
    df["kijun"] = (df["high"].rolling(26).max() + df["low"].rolling(26).min()) / 2
    df["senkou_a"] = ((df["tenkan"] + df["kijun"]) / 2).shift(26)
    df["senkou_b"] = ((df["high"].rolling(52).max() + df["low"].rolling(52).min()) / 2).shift(26)
    df["rsi"] = safe_rsi(df["close"])
    df = add_macd(df)
    atr = calc_atr(df)
    df["atr"] = atr
    df["atr_upper"] = df["close"] + atr
    df["atr_lower"] = df["close"] - atr
    return df


def scalp_indicator_confluence(df):
    """
    هم‌راستایی اسکالپ از روی عکس‌های آموزشی:
    EMA5/9 کراس، VWAP، باند بولینگر، فشار قیمت+حجم.
    """
    out = {"ok": False, "bias": "خنثی", "score_delta": 0, "notes": []}
    if df is None or len(df) < 25:
        return out
    last = df.iloc[-1]
    prev = df.iloc[-2]
    price = float(last["close"])
    notes = []
    delta = 0
    bias_votes = []

    # 5/9 EMA crossover
    if "ema5" in df.columns and "ema9" in df.columns:
        e5, e9 = float(last["ema5"]), float(last["ema9"])
        p5, p9 = float(prev["ema5"]), float(prev["ema9"])
        if p5 <= p9 and e5 > e9:
            notes.append("کراس EMA5 بالای EMA9 → مومنتوم کوتاه صعودی")
            delta += 5
            bias_votes.append("صعودی")
        elif p5 >= p9 and e5 < e9:
            notes.append("کراس EMA5 زیر EMA9 → مومنتوم کوتاه نزولی")
            delta += 5
            bias_votes.append("نزولی")
        elif e5 > e9:
            notes.append(f"EMA5>EMA9 ({pfmt(e5)}/{pfmt(e9)})")
            bias_votes.append("صعودی")
            delta += 1
        elif e5 < e9:
            notes.append(f"EMA5<EMA9 ({pfmt(e5)}/{pfmt(e9)})")
            bias_votes.append("نزولی")
            delta += 1

    # VWAP
    if "vwap" in df.columns and pd.notna(last.get("vwap")):
        vwap = float(last["vwap"])
        if price > vwap * 1.0005:
            notes.append(f"قیمت بالای VWAP ({pfmt(vwap)})")
            bias_votes.append("صعودی")
            delta += 2
        elif price < vwap * 0.9995:
            notes.append(f"قیمت زیر VWAP ({pfmt(vwap)})")
            bias_votes.append("نزولی")
            delta += 2

    # Bollinger touch
    if "bb_upper" in df.columns and "bb_lower" in df.columns:
        bu, bl = float(last["bb_upper"]), float(last["bb_lower"])
        if price >= bu * 0.998:
            notes.append(f"نزدیک باند بالای بولینگر ({pfmt(bu)}) — احتیاط شورت/خروج لانگ")
            bias_votes.append("نزولی")
            delta += 2
        elif price <= bl * 1.002:
            notes.append(f"نزدیک باند پایین بولینگر ({pfmt(bl)}) — احتیاط لانگ/خروج شورت")
            bias_votes.append("صعودی")
            delta += 2

    # Price down + volume up (فشار فروش)
    try:
        closes = df["close"].tail(8)
        vols = df["volume"].tail(8)
        if float(closes.iloc[-1]) < float(closes.iloc[0]) and float(vols.iloc[-1]) > float(vols.mean()) * 1.25:
            notes.append("قیمت↓ + حجم↑ → فشار فروش قوی‌تر")
            bias_votes.append("نزولی")
            delta += 3
        elif float(closes.iloc[-1]) > float(closes.iloc[0]) and float(vols.iloc[-1]) > float(vols.mean()) * 1.25:
            notes.append("قیمت↑ + حجم↑ → مشارکت صعودی")
            bias_votes.append("صعودی")
            delta += 2
    except Exception:
        pass

    # جمع‌بندی بایاس
    up = bias_votes.count("صعودی")
    dn = bias_votes.count("نزولی")
    bias = "صعودی" if up > dn else ("نزولی" if dn > up else "خنثی")
    out.update({"ok": True, "bias": bias, "score_delta": min(12, delta), "notes": notes[:6]})
    return out

def calc_fib(df, lookback=100):
    h = df["high"].tail(lookback).max()
    l = df["low"].tail(lookback).min()
    d = h - l
    return {
        "0.0": h, "0.236": h - d * 0.236, "0.382": h - d * 0.382,
        "0.5": h - d * 0.5, "0.618": h - d * 0.618, "0.786": h - d * 0.786, "1.0": l,
    }

def nearby_fibs(fibs, price, max_n=4):
    """فیبوهای نزدیک به قیمت فعلی برای نمودار سیگنال."""
    if not fibs:
        return {}
    items = sorted(fibs.items(), key=lambda x: abs(float(x[1]) - price))
    return dict(items[:max_n])


def fib_retracement_context(price, fibs):
    """
    تفسیر قدرت اصلاح فیبو (بر اساس تصویر استاندارد):
    • نزدیک ۳۸٫۲٪ → اصلاح کم = روند قوی
    • نزدیک ۵۰٪ → روند نرمال
    • نزدیک ۶۱٫۸٪ → روند ضعیف / اصلاح عمیق
    • نزدیک ۱۰۰٪ → هشدار برگشت ساختاری
    """
    if not fibs or price is None:
        return None
    levels = []
    for k in ("0.382", "0.5", "0.618", "0.786", "1.0"):
        if k in fibs:
            levels.append((k, float(fibs[k])))
    if not levels:
        return None
    nearest_k, nearest_v = min(levels, key=lambda x: abs(x[1] - price))
    dist_pct = abs(nearest_v - price) / price * 100 if price else 999
    if dist_pct > 1.8:
        return None
    meaning = {
        "0.382": "اصلاح کم → روند قوی (ادامه محتمل‌تر)",
        "0.5": "اصلاح نرمال → روند متوسط",
        "0.618": "اصلاح عمیق → روند ضعیف‌تر / احتیاط",
        "0.786": "نزدیک اتمام اصلاح یا ضعف روند",
        "1.0": "لمس ۱۰۰٪ → هشدار برگشت ساختاری",
    }.get(nearest_k, "")
    return {
        "level": nearest_k,
        "price": nearest_v,
        "dist_pct": round(dist_pct, 2),
        "note": f"فیبو {nearest_k} @ {pfmt(nearest_v)} | {meaning}",
    }


def detect_pitchfork(df, lookback=60):
    """
    چنگال اندروز ساده با ۳ لنگر سوئینگ (P1→P2→P3).
    خط میانه + دو بال؛ فقط برای هم‌راستایی سطوح.
    """
    out = {
        "ok": False, "p1": None, "p2": None, "p3": None,
        "median": None, "upper": None, "lower": None, "note": None,
    }
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.5)
    if len(nodes) < 3:
        return out
    # سه نقطه آخر متناوب
    pts = nodes[-5:]
    if len(pts) < 3:
        return out
    # انتخاب: low-high-low یا high-low-high
    p1, p2, p3 = pts[-3], pts[-2], pts[-1]
    if p1["type"] == p2["type"] or p2["type"] == p3["type"]:
        # اجبار به سه نقطه با فاصله
        p1, p2, p3 = nodes[-3], nodes[-2], nodes[-1]
    x1, y1 = float(p1["index"]), float(p1["price"])
    x2, y2 = float(p2["index"]), float(p2["price"])
    x3, y3 = float(p3["index"]), float(p3["price"])
    # نقطه میانی بازوی ۱-۲
    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    # شیب خط میانه از mid(1-2) به P3 تقریب؛ استاندارد: از mid به موازات
    # خط میانه: از mid از طریق جهت P3
    # ساده‌سازی: median در x فعلی = درون‌یابی خط mid→P3 و موازی از P1/P2
    n = len(sub) - 1
    if abs(x3 - mx) < 1e-9:
        return out
    slope = (y3 - my) / (x3 - mx)
    # در ایندکس آخر
    median_now = my + slope * (n - mx)
    # فاصله عمودی P1 از خط میانه برای بال‌ها
    med_at_p1 = my + slope * (x1 - mx)
    half = abs(y1 - med_at_p1)
    if half <= 0:
        half = abs(y2 - (my + slope * (x2 - mx)))
    upper_now = median_now + half
    lower_now = median_now - half
    price = float(sub["close"].iloc[-1])
    pos = "بالای میانه" if price > median_now else "زیر میانه"
    out.update({
        "ok": True,
        "p1": y1, "p2": y2, "p3": y3,
        "median": float(median_now),
        "upper": float(upper_now),
        "lower": float(lower_now),
        "note": (
            f"Pitchfork | میانه <code>{pfmt(median_now)}</code> | "
            f"بالا <code>{pfmt(upper_now)}</code> | پایین <code>{pfmt(lower_now)}</code> | قیمت {pos}"
        ),
    })
    return out


# ===================== Stop Hunt + هارمونیک (هم‌راستایی) =====================

def detect_equal_levels(df, lookback=40, tol_pct=0.12):
    """خوشه‌های equal high / equal low (استخر استاپ خرده‌فروش)."""
    if df is None or len(df) < lookback:
        return {"eq_highs": [], "eq_lows": []}
    sub = df.tail(lookback)
    highs = sub["high"].values
    lows = sub["low"].values
    eq_h, eq_l = [], []
    for i in range(len(highs)):
        for j in range(i + 3, len(highs)):
            if abs(highs[i] - highs[j]) / max(highs[i], 1e-12) * 100 <= tol_pct:
                eq_h.append(float((highs[i] + highs[j]) / 2))
            if abs(lows[i] - lows[j]) / max(lows[i], 1e-12) * 100 <= tol_pct:
                eq_l.append(float((lows[i] + lows[j]) / 2))
    # یکتا و نزدیک‌ترین‌ها
    def uniq_near(vals, n=3):
        if not vals:
            return []
        vals = sorted(set([round(v, 6) for v in vals]))
        return vals[-n:] if len(vals) > n else vals
    return {"eq_highs": uniq_near(eq_h), "eq_lows": uniq_near(eq_l)}

def detect_liquidity_map(df_4h, df_1d=None, lookback=40):
    """
    نقشه نقدینگی ICT:
    BSL = بالای سقف‌ها (استاپ فروش) | SSL = زیر کف‌ها (استاپ خرید)
    External = خارج رنج فعلی | Internal = داخل رنج (FVG/OB تقریبی)
    """
    out = {
        "bsl": [], "ssl": [],
        "external_high": None, "external_low": None,
        "pdh": None, "pdl": None, "pwh": None, "pwl": None,
        "nearest_bsl": None, "nearest_ssl": None,
        "bias_hint": None, "note": None, "ok": False,
    }
    if df_4h is None or len(df_4h) < 20:
        return out
    price = float(df_4h["close"].iloc[-1])
    sub = df_4h.tail(lookback)
    range_high = float(sub["high"].max())
    range_low = float(sub["low"].min())
    out["external_high"] = range_high
    out["external_low"] = range_low

    eq = detect_equal_levels(df_4h, lookback=lookback, tol_pct=0.12)
    # BSL: equal highs + structural highs نزدیک
    bsl_levels = list(eq.get("eq_highs") or [])
    bsl_levels.append(range_high)
    # SSL
    ssl_levels = list(eq.get("eq_lows") or [])
    ssl_levels.append(range_low)

    # Previous Day High/Low از روزانه
    if df_1d is not None and len(df_1d) >= 3:
        # کندل بسته‌شده قبلی
        d = closed_klines(df_1d) if len(df_1d) >= 3 else df_1d
        if d is not None and len(d) >= 2:
            out["pdh"] = float(d["high"].iloc[-1])
            out["pdl"] = float(d["low"].iloc[-1])
            bsl_levels.append(out["pdh"])
            ssl_levels.append(out["pdl"])
        if len(d) >= 6:
            week = d.tail(5)
            out["pwh"] = float(week["high"].max())
            out["pwl"] = float(week["low"].min())
            bsl_levels.append(out["pwh"])
            ssl_levels.append(out["pwl"])

    def uniq_sorted(vals):
        vals = sorted(set([round(float(v), 6) for v in vals if v is not None]))
        return vals

    out["bsl"] = [v for v in uniq_sorted(bsl_levels) if v >= price * 0.995][-4:]
    out["ssl"] = [v for v in uniq_sorted(ssl_levels) if v <= price * 1.005][:4]

    # نزدیک‌ترین BSL بالای قیمت و SSL زیر قیمت
    above = [v for v in uniq_sorted(bsl_levels) if v > price]
    below = [v for v in uniq_sorted(ssl_levels) if v < price]
    out["nearest_bsl"] = min(above) if above else range_high
    out["nearest_ssl"] = max(below) if below else range_low

    # فاصله نسبی
    dist_bsl = (out["nearest_bsl"] - price) / price * 100 if out["nearest_bsl"] else None
    dist_ssl = (price - out["nearest_ssl"]) / price * 100 if out["nearest_ssl"] else None

    notes = []
    if dist_bsl is not None:
        notes.append(f"نزدیک‌ترین BSL: {pfmt(out['nearest_bsl'])} ({dist_bsl:+.2f}%)")
    if dist_ssl is not None:
        notes.append(f"نزدیک‌ترین SSL: {pfmt(out['nearest_ssl'])} ({dist_ssl:+.2f}%)")
    notes.append("BSL=نقدینگی بالای سقف | SSL=نقدینگی زیر کف")
    notes.append("تارگت اول اغلب Internal؛ تارگت نهایی External مخالف")
    out["note"] = " | ".join(notes[:3])
    out["ok"] = True

    # اگر قیمت خیلی نزدیک BSL باشد و شادو زده → احتمال جاروب BSL
    atr = float(calc_atr(df_4h).iloc[-1] or 0)
    last_high = float(df_4h["high"].iloc[-1])
    last_low = float(df_4h["low"].iloc[-1])
    if atr > 0 and out["nearest_bsl"] and last_high >= out["nearest_bsl"] - atr * 0.1:
        out["bias_hint"] = "near_bsl_sweep"
    elif atr > 0 and out["nearest_ssl"] and last_low <= out["nearest_ssl"] + atr * 0.1:
        out["bias_hint"] = "near_ssl_sweep"
    return out

def detect_stop_hunt(df, lookback=24):
    """
    مدل Stop Hunt:
    - جاروب زیر حمایت / بالای مقاومت (شادو تیز)
    - کلوز برگشت داخل رنج (نه شکست بدنه‌ای)
    خروجی: نوع جاروب + سطح + اکستریم شادو (برای SL پشت نقدینگی)
    """
    out = {
        "type": None,  # bullish_sweep | bearish_sweep
        "level": None,
        "extreme": None,
        "note": None,
        "ok": False,
    }
    if df is None or len(df) < lookback + 5:
        return out
    sub = df.tail(lookback).copy().reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    # سوئینگ‌های ساده
    win = min(5, len(sub) // 4)
    swing_low = float(sub["low"].iloc[:-2].min())
    swing_high = float(sub["high"].iloc[:-2].max())
    last = sub.iloc[-1]
    prev = sub.iloc[-2]
    # Long stop hunt: شادو زیر swing low سپس کلوز بالاتر از سطح
    wick_low = float(last["low"])
    wick_high = float(last["high"])
    close = float(last["close"])
    open_ = float(last["open"])
    body_low = min(open_, close)
    body_high = max(open_, close)
    # جاروب نزولی نقدینگی (برای لانگ)
    if wick_low < swing_low - atr * 0.05 and close > swing_low and (swing_low - wick_low) >= atr * 0.35:
        # بدنه نباید زیر سطح بسته شده باشد
        if body_low >= swing_low - atr * 0.15:
            out.update({
                "type": "bullish_sweep",
                "level": swing_low,
                "extreme": wick_low,
                "note": f"Liquidity Grab / Stop Hunt لانگ: جاروب SSL زیر {pfmt(swing_low)} + شادو بلند و برگشت",
                "ok": True,
            })
            return out
    # جاروب صعودی نقدینگی (برای شورت)
    if wick_high > swing_high + atr * 0.05 and close < swing_high and (wick_high - swing_high) >= atr * 0.35:
        if body_high <= swing_high + atr * 0.15:
            out.update({
                "type": "bearish_sweep",
                "level": swing_high,
                "extreme": wick_high,
                "note": f"Liquidity Grab / Stop Hunt شورت: جاروب BSL بالای {pfmt(swing_high)} + شادو بلند و برگشت",
                "ok": True,
            })
            return out
    # شادو قوی روی کندل قبلی هم چک شود
    wick_low2 = float(prev["low"])
    wick_high2 = float(prev["high"])
    close2 = float(prev["close"])
    if wick_low2 < swing_low - atr * 0.05 and close2 > swing_low and close > swing_low:
        if (swing_low - wick_low2) >= atr * 0.4:
            out.update({
                "type": "bullish_sweep",
                "level": swing_low,
                "extreme": min(wick_low, wick_low2),
                "note": f"Liquidity Grab لانگ (۲ کندل) زیر {pfmt(swing_low)}",
                "ok": True,
            })
            return out
    if wick_high2 > swing_high + atr * 0.05 and close2 < swing_high and close < swing_high:
        if (wick_high2 - swing_high) >= atr * 0.4:
            out.update({
                "type": "bearish_sweep",
                "level": swing_high,
                "extreme": max(wick_high, wick_high2),
                "note": f"Liquidity Grab شورت (۲ کندل) بالای {pfmt(swing_high)}",
                "ok": True,
            })
            return out
    return out

def detect_harmonic_confluence(df, lookback=60):
    """
    هم‌راستایی ساده هارمونیک روی آخرین سوئینگ‌ها (AB=CD / Gartley-like).
    فقط برای تارگت و منطقه ورود — شرط اجباری سیگنال نیست.
    """
    result = {"pattern": None, "d_level": None, "targets": [], "note": None, "ok": False}
    if df is None or len(df) < lookback:
        return result
    nodes = detect_swing_nodes(df.tail(lookback).reset_index(drop=True), lb=2, atr_mult=0.55)
    if len(nodes) < 4:
        return result
    # آخرین ۴ نقطه به ترتیب زمانی
    pts = nodes[-4:]
    # نیاز به تناوب high/low
    types = [p["type"] for p in pts]
    prices = [p["price"] for p in pts]
    # XA, AB, BC, CD تقریبی
    # برای سادگی: X=pts[0], A=pts[1], B=pts[2], C=pts[3] اگر الگو باشد
    X, A, B, C = prices[0], prices[1], prices[2], prices[3]
    def ratio(a, b):
        if abs(a) < 1e-12:
            return None
        return abs(b - a) / abs(a) * 100 if False else abs((b - a) / (a if abs(a) > 1e-12 else 1))
    # نسبت‌های طولی
    XA = abs(A - X)
    AB = abs(B - A)
    BC = abs(C - B)
    if XA < 1e-12 or AB < 1e-12:
        return result
    ab_xa = AB / XA
    bc_ab = BC / AB if AB > 1e-12 else 0
    # AB=CD تقریبی: پیش‌بینی D
    cd_pred = BC  # AB=CD ساده
    # جهت: اگر C پایین‌تر از B در روند صعودی بالقوه
    if types[-1] == "low" and types[-2] == "high":
        # احتمال Bullish: D پایین‌تر برای تکمیل
        D = C - cd_pred
        # Gartley-like: AB ~ 0.618 XA
        if 0.55 <= ab_xa <= 0.70:
            result.update({
                "pattern": "Gartley/AB=CD (صعودی محتمل)",
                "d_level": D,
                "targets": [C + 0.38 * abs(A - D) if D else None, C + 0.68 * abs(A - D) if D else None],
                "note": f"هم‌راستایی هارمونیک صعودی | D≈{pfmt(D)}",
                "ok": True,
            })
        elif 0.35 <= ab_xa <= 0.55:
            result.update({
                "pattern": "Bat/AB=CD (صعودی محتمل)",
                "d_level": D,
                "targets": [C + 0.38 * abs(A - D) if D else None, C + 0.68 * abs(A - D) if D else None],
                "note": f"هم‌راستایی Bat صعودی | D≈{pfmt(D)}",
                "ok": True,
            })
    elif types[-1] == "high" and types[-2] == "low":
        D = C + cd_pred
        if 0.55 <= ab_xa <= 0.70:
            result.update({
                "pattern": "Gartley/AB=CD (نزولی محتمل)",
                "d_level": D,
                "targets": [C - 0.38 * abs(A - D) if D else None, C - 0.68 * abs(A - D) if D else None],
                "note": f"هم‌راستایی هارمونیک نزولی | D≈{pfmt(D)}",
                "ok": True,
            })
        elif 0.35 <= ab_xa <= 0.55:
            result.update({
                "pattern": "Bat/AB=CD (نزولی محتمل)",
                "d_level": D,
                "targets": [C - 0.38 * abs(A - D) if D else None, C - 0.68 * abs(A - D) if D else None],
                "note": f"هم‌راستایی Bat نزولی | D≈{pfmt(D)}",
                "ok": True,
            })
    # پاکسازی تارگت‌های None
    result["targets"] = [t for t in (result.get("targets") or []) if t is not None]
    return result

def detect_corrective_wave(df, lookback=50):
    """
    نوع موج اصلاحی (الیوت) — ساده‌سازی عملیاتی:
    Zigzag-like → Sharp Correction
    Flat-like / Triangle-like → Sideway Correction
    فقط برای هم‌راستایی با NDS؛ شمارش کامل الیوت انجام نمی‌شود.
    """
    out = {
        "family": None,       # zigzag | flat | triangle | none
        "subtype": None,      # zigzag / double_zigzag / regular_flat / contracting_triangle ...
        "correction": None,   # sharp | sideway
        "depth_pct": None,
        "note": None,
        "ok": False,
    }
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.5)
    if len(nodes) < 4:
        return out
    pts = nodes[-6:] if len(nodes) >= 6 else nodes
    prices = [p["price"] for p in pts]
    types = [p["type"] for p in pts]
    # ABC تقریبی: سه موج آخر
    if len(pts) < 3:
        return out
    a, b, c = prices[-3], prices[-2], prices[-1]
    ta, tb, tc = types[-3], types[-2], types[-1]
    # عمق اصلاح نسبت به موج قبلی
    swing_span = max(prices) - min(prices)
    if swing_span <= 0:
        return out
    ab = abs(b - a)
    bc = abs(c - b)
    depth = abs(c - a) / swing_span * 100
    out["depth_pct"] = round(depth, 1)

    # Triangle: دامنه در حال کوچک شدن (contracting) یا بزرگ شدن
    if len(prices) >= 5:
        ranges = [abs(prices[i] - prices[i - 1]) for i in range(1, len(prices))]
        if len(ranges) >= 3:
            early = sum(ranges[:2]) / 2
            late = sum(ranges[-2:]) / 2
            if early > 0 and late / early < 0.65:
                out.update({
                    "family": "triangle",
                    "subtype": "contracting_triangle",
                    "correction": "sideway",
                    "note": f"Triangle انقباضی (Sideway) | عمق {out['depth_pct']}%",
                    "ok": True,
                })
                return out
            if early > 0 and late / early > 1.45:
                out.update({
                    "family": "triangle",
                    "subtype": "expanding_triangle",
                    "correction": "sideway",
                    "note": f"Triangle انبساطی (Sideway) | عمق {out['depth_pct']}%",
                    "ok": True,
                })
                return out

    # Zigzag-like: اصلاح تند — BC نزدیک یا بزرگ‌تر از AB، جهت مخالف واضح
    if ta != tc and tb != ta:
        # موج C هم‌جهت با A در خلاف B
        if ab > 0 and bc / ab >= 0.85 and depth >= 38:
            # Double zigzag اگر نوسان زیاد
            if len(pts) >= 5 and depth >= 50:
                out.update({
                    "family": "zigzag",
                    "subtype": "double_zigzag",
                    "correction": "sharp",
                    "note": f"Zigzag تیز / Double (Sharp) | عمق {out['depth_pct']}%",
                    "ok": True,
                })
            else:
                out.update({
                    "family": "zigzag",
                    "subtype": "zigzag",
                    "correction": "sharp",
                    "note": f"Zigzag (Sharp Correction) | عمق {out['depth_pct']}%",
                    "ok": True,
                })
            return out

    # Flat-like: اصلاح کم‌عمق یا موج B نزدیک شروع A
    if ab > 0 and depth < 50:
        # Regular: C نزدیک پایان A
        if abs(c - a) / max(ab, 1e-12) < 0.35:
            out.update({
                "family": "flat",
                "subtype": "regular_flat",
                "correction": "sideway",
                "note": f"Flat معمولی (Sideway) | عمق {out['depth_pct']}%",
                "ok": True,
            })
            return out
        # Irregular / Running: B فراتر از شروع
        if (tb == "high" and b > a) or (tb == "low" and b < a):
            out.update({
                "family": "flat",
                "subtype": "irregular_flat",
                "correction": "sideway",
                "note": f"Flat نامنظم/Running (Sideway) | عمق {out['depth_pct']}%",
                "ok": True,
            })
            return out
        out.update({
            "family": "flat",
            "subtype": "flat",
            "correction": "sideway",
            "note": f"Flat (Sideway Correction) | عمق {out['depth_pct']}%",
            "ok": True,
        })
        return out

    if depth >= 50:
        out.update({
            "family": "zigzag",
            "subtype": "zigzag",
            "correction": "sharp",
            "note": f"اصلاح تیز محتمل (Sharp) | عمق {out['depth_pct']}%",
            "ok": True,
        })
    return out

def detect_rectangle_pattern(df, lookback=36, tol_pct=0.35):
    """
    مستطیل ادامه (Bullish/Bearish Rectangle):
    سقف و کف تقریباً موازی + نوسان داخل رنج + شکست احتمالی.
    تارگت اندازه‌گیری = ارتفاع رنج.
    """
    out = {
        "ok": False, "direction": None, "state": None,  # forming | breakout_up | breakout_down
        "ceil": None, "floor": None, "height": None, "target": None,
        "retest": False, "note": None,
    }
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback)
    highs = sub["high"].values
    lows = sub["low"].values
    closes = sub["close"].values
    # خوشه‌های سقف/کف
    h_sorted = np.sort(highs)
    l_sorted = np.sort(lows)
    # میانگین چند سقف بالا و کف پایین
    ceil = float(np.mean(h_sorted[-max(3, len(h_sorted)//5):]))
    floor = float(np.mean(l_sorted[:max(3, len(l_sorted)//5)]))
    height = ceil - floor
    if height <= 0 or floor <= 0:
        return out
    # تلورانس: نوسان باید عمدتاً داخل رنج باشد
    inside = sum(1 for i in range(len(closes)) if floor * (1 - tol_pct/100) <= closes[i] <= ceil * (1 + tol_pct/100))
    if inside / len(closes) < 0.7:
        return out
    # سقف و کف نباید بیش از حد شیب‌دار باشند
    if (max(highs) - min(highs[-len(highs)//2:])) / ceil * 100 > 2.5 and (max(highs) - ceil) / height > 0.5:
        # هنوز ممکن است مستطیل باشد
        pass
    price = float(closes[-1])
    atr = float(calc_atr(df).iloc[-1] or height * 0.2)
    out["ceil"] = ceil
    out["floor"] = floor
    out["height"] = height
    out["ok"] = True
    # وضعیت شکست
    if price > ceil + atr * 0.15:
        out["state"] = "breakout_up"
        out["direction"] = "bullish"
        out["target"] = ceil + height
        # ریتست: آیا بعد از شکست به سقف برگشته؟
        recent = closes[-5:]
        if any(c <= ceil * 1.002 for c in recent[:-1]) and price >= ceil:
            out["retest"] = True
        out["note"] = f"مستطیل صعودی — شکست سقف | تارگت≈{pfmt(out['target'])}"
    elif price < floor - atr * 0.15:
        out["state"] = "breakout_down"
        out["direction"] = "bearish"
        out["target"] = floor - height
        recent = closes[-5:]
        if any(c >= floor * 0.998 for c in recent[:-1]) and price <= floor:
            out["retest"] = True
        out["note"] = f"مستطیل نزولی — شکست کف | تارگت≈{pfmt(out['target'])}"
    else:
        out["state"] = "forming"
        out["direction"] = "range"
        out["note"] = f"مستطیل در حال تشکیل | سقف {pfmt(ceil)} کف {pfmt(floor)}"
    return out

def detect_wick_rejection(df, lookback=12, min_wicks=2):
    """
    Wick Rejection: چند شادو بلند روی حمایت/مقاومت بدون کلوز فراتر از سطح.
    """
    out = {"ok": False, "side": None, "level": None, "count": 0, "note": None}
    if df is None or len(df) < lookback + 2:
        return out
    sub = df.tail(lookback)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    support = float(sub["low"].min())
    resist = float(sub["high"].max())
    bull_wicks = 0
    bear_wicks = 0
    for i in range(len(sub)):
        o, h, l, c = float(sub["open"].iloc[i]), float(sub["high"].iloc[i]), float(sub["low"].iloc[i]), float(sub["close"].iloc[i])
        body = abs(c - o) or atr * 0.01
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        # شادو پایین بلند نزدیک حمایت + کلوز بالای حمایت
        if lower_wick >= atr * 0.45 and lower_wick >= body * 1.2 and l <= support + atr * 0.25 and c > support:
            bull_wicks += 1
        if upper_wick >= atr * 0.45 and upper_wick >= body * 1.2 and h >= resist - atr * 0.25 and c < resist:
            bear_wicks += 1
    if bull_wicks >= min_wicks:
        out.update({
            "ok": True, "side": "bullish", "level": support, "count": bull_wicks,
            "note": f"Wick Rejection صعودی ×{bull_wicks} روی حمایت {pfmt(support)}",
        })
    elif bear_wicks >= min_wicks:
        out.update({
            "ok": True, "side": "bearish", "level": resist, "count": bear_wicks,
            "note": f"Wick Rejection نزولی ×{bear_wicks} روی مقاومت {pfmt(resist)}",
        })
    return out

def detect_demand_supply_zones(df, lookback=40):
    """
    Demand/Supply + قدرت ناحیه:
    Strong = پر شدن سفارش بلافاصله بعد از تشکیل (۰–۱ سوئینگ)
    Weak = پر شدن بعد از چند سوئینگ (۱–۲+) → اعتبار کمتر
    """
    zones = []
    if df is None or len(df) < lookback:
        return zones
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return zones
    n = len(sub)
    for i in range(2, n - 2):
        o, h, l, c = [float(sub[x].iloc[i]) for x in ("open", "high", "low", "close")]
        body = abs(c - o)
        rng = h - l
        if rng <= 0 or body < atr * 0.7:
            continue
        # Demand
        if c > o and body / rng >= 0.55:
            if float(sub["low"].iloc[i + 1: i + 3].min()) >= l * 0.998:
                # شمارش لمس‌های بعدی ناحیه (قدرت)
                touches = 0
                for j in range(i + 1, n):
                    lj, hj = float(sub["low"].iloc[j]), float(sub["high"].iloc[j])
                    if lj <= max(o, c) and hj >= l:
                        touches += 1
                strength = "strong" if touches <= 1 else "weak"
                zones.append({
                    "type": "demand", "low": l, "high": max(o, c), "index": i,
                    "strength": strength, "touches": touches,
                    "note": f"Demand {'قوی' if strength == 'strong' else 'ضعیف'} (لمس {touches})",
                })
        # Supply
        if c < o and body / rng >= 0.55:
            if float(sub["high"].iloc[i + 1: i + 3].max()) <= h * 1.002:
                touches = 0
                for j in range(i + 1, n):
                    lj, hj = float(sub["low"].iloc[j]), float(sub["high"].iloc[j])
                    if hj >= min(o, c) and lj <= h:
                        touches += 1
                strength = "strong" if touches <= 1 else "weak"
                zones.append({
                    "type": "supply", "low": min(o, c), "high": h, "index": i,
                    "strength": strength, "touches": touches,
                    "note": f"Supply {'قوی' if strength == 'strong' else 'ضعیف'} (لمس {touches})",
                })
    for i in range(1, n - 1):
        h0 = float(sub["high"].iloc[i - 1])
        l0 = float(sub["low"].iloc[i - 1])
        h2 = float(sub["high"].iloc[i + 1])
        l2 = float(sub["low"].iloc[i + 1])
        if l2 > h0 and (l2 - h0) >= atr * 0.15:
            zones.append({"type": "fvg_bull", "low": h0, "high": l2, "index": i, "strength": "mid"})
        if h2 < l0 and (l0 - h2) >= atr * 0.15:
            zones.append({"type": "fvg_bear", "low": h2, "high": l0, "index": i, "strength": "mid"})
    return zones[-6:]


def detect_fake_breakout(df, lookback=30):
    """
    شکست جعلی: نفوذ کوتاه بالای مقاومت/زیر حمایت + برگشت و بسته شدن داخل رنج.
    هم‌راستا با Stop Hunt / نقدینگی.
    """
    out = {"ok": False, "type": None, "level": None, "note": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    # رنج میانی
    mid = sub.iloc[:-3]
    res = float(mid["high"].max())
    sup = float(mid["low"].min())
    last = sub.iloc[-1]
    prev = sub.iloc[-2]
    # Fake breakout بالا → برگشت نزولی
    if float(prev["high"]) > res + atr * 0.05 and float(last["close"]) < res:
        out.update({
            "ok": True, "type": "fake_up", "level": res,
            "note": f"Fake Breakout بالای {pfmt(res)} → برگشت داخل رنج (احتمال شورت)",
        })
        return out
    # Fake breakout پایین → برگشت صعودی
    if float(prev["low"]) < sup - atr * 0.05 and float(last["close"]) > sup:
        out.update({
            "ok": True, "type": "fake_down", "level": sup,
            "note": f"Fake Breakout زیر {pfmt(sup)} → برگشت داخل رنج (احتمال لانگ)",
        })
    return out


def ema_trend_alignment(df):
    """روند با EMA20/50 — روند دوست توست (فقط هم‌راستایی، نه سیگنال تنها)."""
    out = {"ok": False, "bias": None, "note": None}
    if df is None or len(df) < 55:
        return out
    last = df.iloc[-1]
    if "ema20" not in df.columns or "ema50" not in df.columns:
        return out
    e20, e50 = float(last["ema20"]), float(last["ema50"])
    px = float(last["close"])
    if e20 > e50 and px > e20:
        out.update({"ok": True, "bias": "صعودی", "note": f"EMA20>EMA50 و قیمت بالای ۲۰ (روند صعودی)"})
    elif e20 < e50 and px < e20:
        out.update({"ok": True, "bias": "نزولی", "note": f"EMA20<EMA50 و قیمت زیر ۲۰ (روند نزولی)"})
    else:
        out.update({"ok": True, "bias": "خنثی", "note": "قیمت بین/خلاف EMAها — احتیاط"})
    return out


def calc_parabolic_sar(df, af_start=0.02, af_step=0.02, af_max=0.2):
    """Parabolic SAR ساده روی کل df؛ آخرین وضعیت خرید/فروش."""
    out = {"ok": False, "sar": None, "side": None, "note": None}
    if df is None or len(df) < 10:
        return out
    highs = df["high"].astype(float).values
    lows = df["low"].astype(float).values
    closes = df["close"].astype(float).values
    n = len(df)
    sar = np.zeros(n)
    trend = 1  # 1 long, -1 short
    af = af_start
    ep = highs[0]
    sar[0] = lows[0]
    for i in range(1, n):
        prev = sar[i - 1]
        if trend == 1:
            sar[i] = prev + af * (ep - prev)
            sar[i] = min(sar[i], lows[i - 1], lows[i - 2] if i >= 2 else lows[i - 1])
            if lows[i] < sar[i]:
                trend = -1
                sar[i] = ep
                ep = lows[i]
                af = af_start
            else:
                if highs[i] > ep:
                    ep = highs[i]
                    af = min(af + af_step, af_max)
        else:
            sar[i] = prev + af * (ep - prev)
            sar[i] = max(sar[i], highs[i - 1], highs[i - 2] if i >= 2 else highs[i - 1])
            if highs[i] > sar[i]:
                trend = 1
                sar[i] = ep
                ep = highs[i]
                af = af_start
            else:
                if lows[i] < ep:
                    ep = lows[i]
                    af = min(af + af_step, af_max)
    side = "bullish" if closes[-1] > sar[-1] else "bearish"
    out.update({
        "ok": True,
        "sar": float(sar[-1]),
        "side": side,
        "note": f"PSAR {pfmt(sar[-1])} | قیمت {'بالای' if side == 'bullish' else 'زیر'} SAR → {'حمایت روند' if side == 'bullish' else 'فشار فروش'}",
    })
    return out


def detect_rbr_dbr_volume(df, lookback=50):
    """
    Rally-Base-Rally / Drop-Base-Drop با تأیید حجم:
    پایه با حجم بالا + ریتست با حجم پایین = تقاضای نهادی محتمل.
    """
    out = {"ok": False, "pattern": None, "direction": None, "zone": None, "note": None}
    if df is None or len(df) < lookback or "volume" not in df.columns:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    vol = sub["volume"].values
    closes = sub["close"].values
    highs = sub["high"].values
    lows = sub["low"].values
    n = len(sub)
    # تقسیم به سه بخش تقریبی: impulse1 | base | impulse2
    a, b = n // 3, 2 * n // 3
    seg1, base, seg2 = closes[:a], closes[a:b], closes[b:]
    vol1, vol_base, vol2 = vol[:a], vol[a:b], vol[b:]
    if len(seg1) < 5 or len(base) < 4 or len(seg2) < 5:
        return out
    move1 = float(seg1[-1] - seg1[0])
    move2 = float(seg2[-1] - seg2[0])
    base_range = float(max(highs[a:b]) - min(lows[a:b]))
    avg_vol_base = float(np.mean(vol_base)) if len(vol_base) else 0
    avg_vol1 = float(np.mean(vol1)) if len(vol1) else 1
    # ریتست: کندل‌های آخر پایه حجم کمتر از پایه اولیه
    late_base_vol = float(np.mean(vol_base[-max(2, len(vol_base)//3):])) if len(vol_base) >= 3 else avg_vol_base
    early_base_vol = float(np.mean(vol_base[:max(2, len(vol_base)//3)])) if len(vol_base) >= 3 else avg_vol_base
    zone_low = float(min(lows[a:b]))
    zone_high = float(max(highs[a:b]))
    # RBR: rally + base فشرده + rally، حجم پایه بالا و ریتست کم‌حجم
    if move1 > atr * 1.2 and move2 > atr * 0.8 and base_range < abs(move1) * 0.55:
        if early_base_vol >= avg_vol1 * 0.9 and late_base_vol <= early_base_vol * 0.85:
            out.update({
                "ok": True, "pattern": "RBR", "direction": "bullish",
                "zone": (zone_low, zone_high),
                "note": f"Rally-Base-Rally | Demand {pfmt(zone_low)}–{pfmt(zone_high)} | ریتست کم‌حجم",
            })
            return out
    # DBD
    if move1 < -atr * 1.2 and move2 < -atr * 0.8 and base_range < abs(move1) * 0.55:
        if early_base_vol >= avg_vol1 * 0.9 and late_base_vol <= early_base_vol * 0.85:
            out.update({
                "ok": True, "pattern": "DBD", "direction": "bearish",
                "zone": (zone_low, zone_high),
                "note": f"Drop-Base-Drop | Supply {pfmt(zone_low)}–{pfmt(zone_high)} | ریتست کم‌حجم",
            })
            return out
    # DBR (برگشت تقاضا)
    if move1 < -atr * 1.2 and move2 > atr * 1.0 and base_range < abs(move1) * 0.6:
        out.update({
            "ok": True, "pattern": "DBR", "direction": "bullish",
            "zone": (zone_low, zone_high),
            "note": f"Drop-Base-Rally | Demand {pfmt(zone_low)}–{pfmt(zone_high)}",
        })
        return out
    # RBD
    if move1 > atr * 1.2 and move2 < -atr * 1.0 and base_range < abs(move1) * 0.6:
        out.update({
            "ok": True, "pattern": "RBD", "direction": "bearish",
            "zone": (zone_low, zone_high),
            "note": f"Rally-Base-Drop | Supply {pfmt(zone_low)}–{pfmt(zone_high)}",
        })
    return out


def ma200_bias(df, price):
    """بایاس نسبت به SMA200 / EMA50."""
    if df is None or len(df) < 50:
        return None
    notes = []
    try:
        if "sma200" in df.columns and pd.notna(df["sma200"].iloc[-1]):
            s200 = float(df["sma200"].iloc[-1])
            if price > s200:
                notes.append(f"بالای SMA200 ({pfmt(s200)})")
            else:
                notes.append(f"زیر SMA200 ({pfmt(s200)})")
        if "ema50" in df.columns and pd.notna(df["ema50"].iloc[-1]):
            e50 = float(df["ema50"].iloc[-1])
            notes.append(f"EMA50={pfmt(e50)}")
        if "ema20" in df.columns and pd.notna(df["ema20"].iloc[-1]):
            e20 = float(df["ema20"].iloc[-1])
            notes.append(f"EMA20={pfmt(e20)}")
    except Exception:
        return None
    return " | ".join(notes) if notes else None


def detect_failed_hh_distribution(df, lookback=40):
    """
    ساختار Distribution از روی عکس آموزشی:
    HHهای متوالی → New High Fail → شکست HL → فاز رنج توزیع → حرکت نزولی محتمل.
    """
    out = {"ok": False, "note": None, "direction": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.35)
    highs = [n for n in nodes if n["type"] == "high"]
    lows = [n for n in nodes if n["type"] == "low"]
    if len(highs) < 3 or len(lows) < 2:
        return out
    h1, h2, h3 = highs[-3], highs[-2], highs[-1]
    # New high fail: h3 نتوانسته سقف h2 را حفظ کند / نزدیک و برگشت
    price = float(sub["close"].iloc[-1])
    failed_hh = h3["price"] <= h2["price"] + atr * 0.15 and h2["price"] >= h1["price"] - atr * 0.2
    # شکست آخرین HL
    last_hl = lows[-1]["price"]
    broke_hl = price < last_hl - atr * 0.1
    # رنج فشرده نزدیک سقف (توزیع)
    recent = sub.tail(12)
    rng = float(recent["high"].max() - recent["low"].min())
    consol = rng < atr * 4.5
    if failed_hh and (broke_hl or consol):
        out.update({
            "ok": True,
            "direction": "bearish",
            "note": (
                f"Distribution: شکست New-High / فشار فروش نزدیک سقف "
                f"(HH≈{pfmt(h2['price'])} | HL≈{pfmt(last_hl)})"
            ),
        })
    return out


def detect_fvg_imbalance(df, lookback=30):
    """
    Fair Value Gap ساده (۳ کندل):
    صعودی: low[i] > high[i-2] | نزولی: high[i] < low[i-2]
    """
    out = {"ok": False, "note": None, "direction": None, "zone": None}
    if df is None or len(df) < 5:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    price = float(sub["close"].iloc[-1])
    best = None
    for i in range(2, len(sub)):
        hi0 = float(sub["high"].iloc[i - 2])
        lo0 = float(sub["low"].iloc[i - 2])
        hi2 = float(sub["high"].iloc[i])
        lo2 = float(sub["low"].iloc[i])
        # bullish FVG
        if lo2 > hi0 and (lo2 - hi0) >= atr * 0.15:
            zone = (hi0, lo2)
            if zone[0] <= price <= zone[1] * 1.002 or abs(price - zone[0]) / max(price, 1e-9) < 0.012:
                best = ("صعودی", zone, f"FVG صعودی {pfmt(zone[0])}–{pfmt(zone[1])}")
        # bearish FVG
        if hi2 < lo0 and (lo0 - hi2) >= atr * 0.15:
            zone = (hi2, lo0)
            if zone[0] * 0.998 <= price <= zone[1] or abs(price - zone[1]) / max(price, 1e-9) < 0.012:
                best = ("نزولی", zone, f"FVG نزولی {pfmt(zone[0])}–{pfmt(zone[1])}")
    if best:
        out.update({"ok": True, "direction": best[0], "zone": best[1], "note": best[2]})
    return out


def detect_wyckoff_spring(df, lookback=40):
    """
    Spring ساده: شکست جعلی زیر حمایت رنج + برگشت سریع داخل رنج (LPS).
    """
    out = {"ok": False, "note": None, "direction": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    body = sub.iloc[:-3]
    if len(body) < 15:
        return out
    support = float(body["low"].quantile(0.15))
    resist = float(body["high"].quantile(0.85))
    last = sub.iloc[-1]
    wick_low = float(last["low"])
    close = float(last["close"])
    # spring: سایه زیر support و کلوز بالای support
    if wick_low < support - atr * 0.15 and close > support:
        out.update({
            "ok": True,
            "direction": "صعودی",
            "note": f"Wyckoff Spring: جاروی نقدینگی زیر {pfmt(support)} + برگشت (LPS محتمل)",
        })
    # upthrust آینه
    wick_high = float(last["high"])
    if wick_high > resist + atr * 0.15 and close < resist:
        out.update({
            "ok": True,
            "direction": "نزولی",
            "note": f"Wyckoff Upthrust: جاروی بالای {pfmt(resist)} + برگشت",
        })
    return out


def detect_head_and_shoulders(df, lookback=50):
    """سر و شانه تقریبی از سوئینگ‌ها + خط گردن."""
    out = {"ok": False, "note": None, "direction": None, "neckline": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.35)
    highs = [n for n in nodes if n["type"] == "high"]
    lows = [n for n in nodes if n["type"] == "low"]
    price = float(sub["close"].iloc[-1])
    if len(highs) >= 3 and len(lows) >= 2:
        l, h, r = highs[-3], highs[-2], highs[-1]
        if h["price"] > l["price"] + atr * 0.3 and h["price"] > r["price"] + atr * 0.3:
            if abs(l["price"] - r["price"]) <= atr * 1.2:
                neck_lows = [x for x in lows if l["index"] < x["index"] < r["index"]]
                if neck_lows:
                    neck = min(x["price"] for x in neck_lows)
                    if price < neck or abs(price - neck) / max(price, 1e-9) < 0.008:
                        out.update({
                            "ok": True, "direction": "نزولی", "neckline": neck,
                            "note": f"Head&Shoulders | گردن ≈ {pfmt(neck)} → فروش بعد از شکست/ریتست",
                        })
                        return out
    if len(lows) >= 3 and len(highs) >= 2:
        l, h, r = lows[-3], lows[-2], lows[-1]
        if h["price"] < l["price"] - atr * 0.3 and h["price"] < r["price"] - atr * 0.3:
            if abs(l["price"] - r["price"]) <= atr * 1.2:
                neck_highs = [x for x in highs if l["index"] < x["index"] < r["index"]]
                if neck_highs:
                    neck = max(x["price"] for x in neck_highs)
                    if price > neck or abs(price - neck) / max(price, 1e-9) < 0.008:
                        out.update({
                            "ok": True, "direction": "صعودی", "neckline": neck,
                            "note": f"Inverse H&S | گردن ≈ {pfmt(neck)} → خرید بعد از شکست/ریتست",
                        })
    return out


def detect_buyer_seller_power(df, lookback=6):
    """قدرت خریدار/فروشنده از بدنه و موقعیت کلوز (مقیاس ۱–۶)."""
    out = {"ok": False, "note": None, "bias": "خنثی", "level": 3}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback)
    bodies = (sub["close"] - sub["open"]).abs()
    ranges = (sub["high"] - sub["low"]).replace(0, np.nan)
    close_pos = (sub["close"] - sub["low"]) / ranges
    bull = float((sub["close"] > sub["open"]).sum())
    avg_body = float(bodies.mean())
    last_body = float(bodies.iloc[-1])
    last_cp = float(close_pos.iloc[-1]) if pd.notna(close_pos.iloc[-1]) else 0.5
    if bull >= lookback - 1 and last_body >= avg_body * 1.2 and last_cp > 0.7:
        level, bias, note = 1, "صعودی", "قدرت خریدار ۱/۶ — کنترل کامل خریداران"
    elif bull >= lookback // 2 + 1 and last_cp > 0.55:
        level, bias, note = 2, "صعودی", "قدرت خریدار ۲/۶ — خریداران هنوز قوی"
    elif last_cp >= 0.45 and last_cp <= 0.6:
        level, bias, note = 3, "خنثی", "قدرت ۳/۶ — فروشنده فشار آورد ولی خریدار کنترل دارد"
    elif last_cp < 0.45 and last_body > avg_body * 0.8:
        level, bias, note = 5, "نزولی", "قدرت ۵/۶ — فروشنده فعال‌تر"
    elif last_cp < 0.35:
        level, bias, note = 6, "نزولی", "قدرت ۶/۶ — فروشنده غالب / خریدار ضعیف"
    else:
        level, bias, note = 4, "خنثی", "قدرت ۴/۶ — تعادل نسبی با تمایل فروش"
    out.update({"ok": True, "level": level, "bias": bias, "note": note})
    return out


def compute_volume_profile(df, lookback=80, bins=24):
    """
    Volume Profile تقریبی روی کندل‌های اخیر:
    POC (بیشترین حجم قیمتی)، HVN/LVN، شکل D/P/b/Thin.
    """
    out = {
        "ok": False, "poc": None, "vah": None, "val": None,
        "shape": None, "bias": "خنثی", "note": None,
        "role": None,  # support / resistance
    }
    if df is None or len(df) < 25:
        return out
    sub = df.tail(lookback).copy()
    lo = float(sub["low"].min())
    hi = float(sub["high"].max())
    if hi <= lo:
        return out
    edges = np.linspace(lo, hi, bins + 1)
    vol_bins = np.zeros(bins)
    for _, row in sub.iterrows():
        # توزیع حجم روی بازه high-low کندل
        c_lo, c_hi = float(row["low"]), float(row["high"])
        v = float(row.get("volume") or 0)
        if v <= 0 or c_hi <= c_lo:
            continue
        for i in range(bins):
            b0, b1 = edges[i], edges[i + 1]
            overlap = max(0.0, min(c_hi, b1) - max(c_lo, b0))
            if overlap > 0:
                vol_bins[i] += v * (overlap / (c_hi - c_lo))
    if vol_bins.sum() <= 0:
        return out
    poc_i = int(np.argmax(vol_bins))
    poc = float((edges[poc_i] + edges[poc_i + 1]) / 2)
    # Value Area ~70% volume حول POC
    order = list(np.argsort(vol_bins)[::-1])
    target = vol_bins.sum() * 0.7
    acc = 0.0
    selected = set()
    for i in order:
        selected.add(int(i))
        acc += vol_bins[i]
        if acc >= target:
            break
    sel = sorted(selected)
    val = float(edges[sel[0]])
    vah = float(edges[sel[-1] + 1])
    # شکل پروفایل
    mid = bins // 2
    upper = vol_bins[mid:].sum()
    lower = vol_bins[:mid].sum()
    total = upper + lower + 1e-12
    peak_pos = poc_i / max(bins - 1, 1)
    thin = (vol_bins.max() / (vol_bins.mean() + 1e-12)) > 3.2 and (vol_bins > vol_bins.max() * 0.35).sum() <= 3
    if thin:
        shape, bias = "Thin", "روندی"
    elif peak_pos > 0.62 and upper > lower * 1.15:
        shape, bias = "P-Shape", "صعودی"
    elif peak_pos < 0.38 and lower > upper * 1.15:
        shape, bias = "b-Shape", "نزولی"
    else:
        shape, bias = "D-Shape", "خنثی/بالانس"
    price = float(sub["close"].iloc[-1])
    role = None
    if price > poc * 1.001:
        role = "POC به‌عنوان حمایت (قیمت بالای POC)"
    elif price < poc * 0.999:
        role = "POC به‌عنوان مقاومت (قیمت زیر POC)"
    else:
        role = "قیمت نزدیک POC — تعادل"
    note = f"VP {shape} | POC {pfmt(poc)} | VA {pfmt(val)}–{pfmt(vah)} | {role}"
    out.update({
        "ok": True, "poc": poc, "vah": vah, "val": val,
        "shape": shape, "bias": bias, "role": role, "note": note,
    })
    return out


def classify_ma_trend_strength(df):
    """
    قدرت روند با MA20/MA50 (از راهنمای Strongly/Weakly Trending).
    """
    out = {"ok": False, "state": "نامشخص", "bias": "خنثی", "note": None}
    if df is None or len(df) < 55:
        return out
    if "sma20" not in df.columns or "sma50" not in df.columns:
        return out
    s20 = df["sma20"].dropna()
    s50 = df["sma50"].dropna()
    if len(s20) < 8 or len(s50) < 8:
        return out
    a20, b20 = float(s20.iloc[-1]), float(s20.iloc[-6])
    a50, b50 = float(s50.iloc[-1]), float(s50.iloc[-6])
    price = float(df["close"].iloc[-1])
    gap = abs(a20 - a50) / max(price, 1e-9) * 100
    gap_prev = abs(float(s20.iloc[-6]) - float(s50.iloc[-6])) / max(price, 1e-9) * 100
    widening = gap > gap_prev * 1.05
    if a20 > a50 and a20 > b20 and a50 >= b50 * 0.998:
        if widening and gap > 0.35:
            state, bias = "صعودی قوی", "صعودی"
        else:
            state, bias = "صعودی ضعیف", "صعودی"
    elif a20 < a50 and a20 < b20 and a50 <= b50 * 1.002:
        if widening and gap > 0.35:
            state, bias = "نزولی قوی", "نزولی"
        else:
            state, bias = "نزولی ضعیف", "نزولی"
    else:
        state, bias = "بدون روند واضح", "خنثی"
    out.update({
        "ok": True, "state": state, "bias": bias,
        "note": f"MA20/50: {state} (فاصله ≈ {gap:.2f}%)",
        "gap_pct": gap,
    })
    return out


def detect_trendline_break(df, lookback=40):
    """
    شکست خط اکشن ساده (۲–۳ تاچ):
    صعودی: خط اتصال کف‌ها شکسته شود → سیگنال نزولی
    نزولی: خط اتصال سقف‌ها شکسته شود → سیگنال صعودی
    """
    out = {"ok": False, "note": None, "direction": None, "risk": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.3)
    lows = [n for n in nodes if n["type"] == "low"]
    highs = [n for n in nodes if n["type"] == "high"]
    price = float(sub["close"].iloc[-1])
    n = len(sub) - 1
    # upward action line from last 2-3 lows
    if len(lows) >= 2:
        pts = lows[-3:] if len(lows) >= 3 else lows[-2:]
        x1, y1 = pts[0]["index"], pts[0]["price"]
        x2, y2 = pts[-1]["index"], pts[-1]["price"]
        if x2 > x1 and y2 >= y1 - atr * 0.2:
            slope = (y2 - y1) / (x2 - x1)
            line_now = y2 + slope * (n - x2)
            # safety line از سقف‌های اخیر
            risk = "بالا"
            if len(highs) >= 2:
                sh = highs[-2:]
                sx1, sy1 = sh[0]["index"], sh[0]["price"]
                sx2, sy2 = sh[-1]["index"], sh[-1]["price"]
                if sx2 > sx1:
                    sslope = (sy2 - sy1) / (sx2 - sx1)
                    safety = sy2 + sslope * (n - sx2)
                    if abs(price - safety) < atr * 1.2:
                        risk = "پایین"
            if price < line_now - atr * 0.15:
                out.update({
                    "ok": True, "direction": "نزولی", "risk": risk,
                    "note": f"شکست خط اکشن صعودی ({len(pts)} تاچ) | ریسک {risk}",
                })
                return out
    if len(highs) >= 2:
        pts = highs[-3:] if len(highs) >= 3 else highs[-2:]
        x1, y1 = pts[0]["index"], pts[0]["price"]
        x2, y2 = pts[-1]["index"], pts[-1]["price"]
        if x2 > x1 and y2 <= y1 + atr * 0.2:
            slope = (y2 - y1) / (x2 - x1)
            line_now = y2 + slope * (n - x2)
            risk = "بالا"
            if price > line_now + atr * 0.15:
                out.update({
                    "ok": True, "direction": "صعودی", "risk": risk,
                    "note": f"شکست خط اکشن نزولی ({len(pts)} تاچ) | ریسک {risk}",
                })
    return out


def refresh_live_market(symbol):
    """
    استعلام لحظه‌ای بدون اتکا به کش محلی:
    قیمت توافقی + فاندینگ واقعی.
    """
    out = {"price": None, "funding": None, "funding_info": {}, "ts": datetime.now(timezone.utc).isoformat()}
    try:
        multi = get_multi_exchange_prices(symbol)
        out["price"] = multi.get("consensus")
    except Exception as e:
        print("refresh price:", e)
    try:
        fi = get_funding_info(symbol)
        out["funding_info"] = fi
        out["funding"] = fi.get("rate")
    except Exception as e:
        print("refresh funding:", e)
    return out


def detect_wyckoff_phase(df, lookback=50):
    """
    برچسب فاز وایکوف ساده: Accumulation / Markup / Distribution / Markdown / Re-*.
    فازها: Accumulation → Realization/Markup → Distribution (چرخه سه‌مرحله‌ای).
    """
    out = {"phase": None, "note": None, "ok": False}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback)
    closes = sub["close"].values
    price = float(closes[-1])
    mid = float(np.mean(closes))
    hi = float(sub["high"].max())
    lo = float(sub["low"].min())
    span = hi - lo
    if span <= 0:
        return out
    pos = (price - lo) / span  # 0=کف 1=سقف
    # شیب تقریبی
    s = closes[-min(15, len(closes)):]
    slope = (s[-1] - s[0]) / s[0] * 100 if s[0] else 0
    atr_pct = float(calc_atr(df).iloc[-1] or 0) / price * 100 if price else 0
    # رنج فشرده در کف → انباشت
    if pos < 0.35 and abs(slope) < 1.2 and atr_pct < 2.0:
        out.update({"phase": "accumulation", "note": "فاز انباشت (Accumulation) نزدیک کف", "ok": True})
    elif pos > 0.65 and abs(slope) < 1.2 and atr_pct < 2.0:
        out.update({"phase": "distribution", "note": "فاز توزیع (Distribution) نزدیک سقف", "ok": True})
    elif slope >= 1.5 and pos > 0.4:
        if abs(slope) < 3 and atr_pct < 1.8:
            out.update({"phase": "re_accumulation", "note": "باز‌انباشت در روند صعودی (Re-accumulation)", "ok": True})
        else:
            out.update({"phase": "markup", "note": "فاز صعود (Markup)", "ok": True})
    elif slope <= -1.5 and pos < 0.6:
        if abs(slope) < 3 and atr_pct < 1.8:
            out.update({"phase": "re_distribution", "note": "باز‌توزیع در روند نزولی (Re-distribution)", "ok": True})
        else:
            out.update({"phase": "markdown", "note": "فاز نزول (Markdown)", "ok": True})
    else:
        out.update({"phase": "transition", "note": "فاز انتقالی / نامشخص", "ok": False})
    return out

def format_levels_block(price, df, fibs, geo, stop_hunt=None, harmonic=None, eq_levels=None, corrective=None, liquidity=None,
                        rectangle=None, wick_rej=None, demand_zones=None, wyckoff=None, pitchfork=None, fib_ctx=None):
    lines = ["📐 <b>سطوح پیش‌رو (۴H بسته‌شده)</b>"]
    last = df.iloc[-1]
    for name, key in [("SMA20", "sma20"), ("SMA50", "sma50"), ("SMA200", "sma200"),
                      ("EMA20", "ema20"), ("EMA50", "ema50")]:
        if key in df.columns and pd.notna(last.get(key)):
            v = float(last[key])
            dist = (price - v) / price * 100
            side = "بالای" if price > v else "زیر"
            lines.append(f"• {name}: <code>{pfmt(v)}</code> ({side} | {dist:+.2f}%)")
    if "bb_upper" in df.columns and pd.notna(last.get("bb_upper")):
        up, mid, lo = float(last["bb_upper"]), float(last["bb_mid"]), float(last["bb_lower"])
        lines.append(f"• BB U <code>{pfmt(up)}</code> | M <code>{pfmt(mid)}</code> | L <code>{pfmt(lo)}</code>")
        if up > lo:
            lines.append(f"• داخل باند: <code>{(price - lo) / (up - lo) * 100:.0f}%</code>")
    if fibs:
        below = sorted([(k, v) for k, v in fibs.items() if v < price], key=lambda x: -x[1])[:2]
        above = sorted([(k, v) for k, v in fibs.items() if v > price], key=lambda x: x[1])[:2]
        for k, v in above:
            lines.append(f"• فیبو↑ {k}: <code>{pfmt(v)}</code> ({(v - price) / price * 100:+.2f}%)")
        for k, v in below:
            lines.append(f"• فیبو↓ {k}: <code>{pfmt(v)}</code> ({(v - price) / price * 100:+.2f}%)")
    if fib_ctx and fib_ctx.get("note"):
        lines.append(f"• 📊 تفسیر فیبو: {esc(fib_ctx['note'])}")
    if pitchfork and pitchfork.get("ok"):
        lines.append(f"\n🍴 <b>Pitchfork</b>: {pitchfork.get('note')}")
    if geo.get("level_864"):
        lv = float(geo["level_864"])
        lines.append(f"• ۸۶٫۴٪: <code>{pfmt(lv)}</code> ({(lv - price) / price * 100:+.2f}%)")
    # Stop Hunt / نقدینگی
    if stop_hunt and stop_hunt.get("ok"):
        lines.append(f"\n🎯 <b>Stop Hunt</b>: {esc(stop_hunt.get('note'))}")
        if stop_hunt.get("extreme") is not None:
            lines.append(f"• اکستریم جاروب: <code>{pfmt(stop_hunt['extreme'])}</code> (SL باید پشت این باشد)")
        if stop_hunt.get("level") is not None:
            lines.append(f"• سطح جاروب‌شده: <code>{pfmt(stop_hunt['level'])}</code>")
    if eq_levels:
        if eq_levels.get("eq_highs"):
            lines.append("• Equal Highs: " + " | ".join(f"<code>{pfmt(v)}</code>" for v in eq_levels["eq_highs"][:3]))
        if eq_levels.get("eq_lows"):
            lines.append("• Equal Lows: " + " | ".join(f"<code>{pfmt(v)}</code>" for v in eq_levels["eq_lows"][:3]))
    # BSL / SSL + External
    if liquidity and liquidity.get("ok"):
        lines.append("\n💧 <b>نقدینگی (BSL / SSL)</b>")
        if liquidity.get("nearest_bsl") is not None:
            lines.append(f"• نزدیک‌ترین <b>BSL</b> (بالای سقف): <code>{pfmt(liquidity['nearest_bsl'])}</code>")
        if liquidity.get("nearest_ssl") is not None:
            lines.append(f"• نزدیک‌ترین <b>SSL</b> (زیر کف): <code>{pfmt(liquidity['nearest_ssl'])}</code>")
        if liquidity.get("pdh") is not None:
            lines.append(f"• PDH: <code>{pfmt(liquidity['pdh'])}</code> | PDL: <code>{pfmt(liquidity.get('pdl'))}</code>")
        if liquidity.get("pwh") is not None:
            lines.append(f"• PWH: <code>{pfmt(liquidity['pwh'])}</code> | PWL: <code>{pfmt(liquidity.get('pwl'))}</code>")
        if liquidity.get("external_high") is not None:
            lines.append(
                f"• External Range: <code>{pfmt(liquidity['external_low'])}</code> – <code>{pfmt(liquidity['external_high'])}</code>"
            )
        if liquidity.get("bias_hint") == "near_bsl_sweep":
            lines.append("• ⚠️ قیمت نزدیک جاروب BSL است")
        elif liquidity.get("bias_hint") == "near_ssl_sweep":
            lines.append("• ⚠️ قیمت نزدیک جاروب SSL است")
        lines.append("• تارگت اول: Internal (FVG/OB) | نهایی: External مخالف")
    # هارمونیک
    if harmonic and harmonic.get("ok"):
        lines.append(f"\n🦋 <b>هارمونیک</b>: {esc(harmonic.get('pattern'))}")
        if harmonic.get("d_level") is not None:
            lines.append(f"• سطح D: <code>{pfmt(harmonic['d_level'])}</code>")
        for i, t in enumerate(harmonic.get("targets") or [], 1):
            lines.append(f"• تارگت هارمونیک {i}: <code>{pfmt(t)}</code>")
        if harmonic.get("note"):
            lines.append(f"• {esc(harmonic['note'])}")
    # موج اصلاحی الیوت (Zigzag/Flat/Triangle)
    if corrective and corrective.get("ok"):
        corr = corrective.get("correction") or "—"
        fam = corrective.get("family") or "—"
        sub = corrective.get("subtype") or "—"
        lines.append(f"\n🌊 <b>موج اصلاحی</b>: {esc(fam)} / {esc(sub)}")
        lines.append(f"• نوع: <b>{'تیز (Sharp)' if corr == 'sharp' else 'افقی (Sideway)' if corr == 'sideway' else esc(corr)}</b>")
        if corrective.get("depth_pct") is not None:
            lines.append(f"• عمق تقریبی: <code>{corrective['depth_pct']}%</code>")
        if corrective.get("note"):
            lines.append(f"• {esc(corrective['note'])}")
    # مستطیل ادامه
    if rectangle and rectangle.get("ok"):
        lines.append(f"\n▭ <b>مستطیل</b>: {esc(rectangle.get('state'))}")
        if rectangle.get("ceil") is not None:
            lines.append(f"• سقف <code>{pfmt(rectangle['ceil'])}</code> | کف <code>{pfmt(rectangle['floor'])}</code>")
        if rectangle.get("target") is not None:
            lines.append(f"• تارگت اندازه‌گیری: <code>{pfmt(rectangle['target'])}</code>")
        if rectangle.get("retest"):
            lines.append("• ریتست سقف/کف شکسته تأیید شد")
        if rectangle.get("note"):
            lines.append(f"• {esc(rectangle['note'])}")
    # Wick Rejection
    if wick_rej and wick_rej.get("ok"):
        lines.append(f"\n🕯️ <b>Wick Rejection</b>: {esc(wick_rej.get('note'))}")
    # Demand / FVG
    if demand_zones:
        dem = [z for z in demand_zones if z.get("type") in ("demand", "fvg_bull")][-2:]
        sup = [z for z in demand_zones if z.get("type") in ("supply", "fvg_bear")][-2:]
        if dem or sup:
            lines.append("\n📦 <b>Demand / Supply / FVG</b>")
            for z in dem:
                lines.append(f"• {esc(z['type'])}: <code>{pfmt(z['low'])}</code>–<code>{pfmt(z['high'])}</code>")
            for z in sup:
                lines.append(f"• {esc(z['type'])}: <code>{pfmt(z['low'])}</code>–<code>{pfmt(z['high'])}</code>")
    # Wyckoff
    if wyckoff and wyckoff.get("ok"):
        lines.append(f"\n🏗 <b>وایکوف</b>: {esc(wyckoff.get('note'))}")
    return "\n".join(lines)

def format_monte_carlo_block(price, mean_path, sims, tf_label="۴H"):
    """متن پیش‌بینی مونت‌کارلو برای پاسخ ربات."""
    if mean_path is None or len(mean_path) == 0 or price is None:
        return "🎲 <b>مونت‌کارلو</b>\n• داده کافی نیست"
    try:
        final = float(mean_path[-1])
        move = (final - price) / price * 100
        finals = [float(s[-1]) for s in sims] if sims is not None and len(sims) else [final]
        p25 = float(np.percentile(finals, 25))
        p75 = float(np.percentile(finals, 75))
        direction = "صعودی محتمل" if move > 0.05 else "نزولی محتمل" if move < -0.05 else "خنثی/رنج"
        return (
            f"🎲 <b>مونت‌کارلو</b> (افق کوتاه {esc(tf_label)})\n"
            f"• مسیر میانگین: <code>{pfmt(final)}</code> ({move:+.2f}%)\n"
            f"• بازه محتمل ۲۵–۷۵٪: <code>{pfmt(p25)}</code> – <code>{pfmt(p75)}</code>\n"
            f"• بایاس مسیر: <b>{direction}</b>\n"
            f"• فقط راهنماست؛ سیگنال از NDS + هم‌راستایی می‌آید."
        )
    except Exception:
        return "🎲 <b>مونت‌کارلو</b>\n• محاسبه ناموفق"

def classify_market_regime(df):
    if df is None or len(df) < 30:
        return {"regime": "نامشخص", "atr_pct": None, "vol_ratio": 1.0}
    close = float(df["close"].iloc[-1])
    atr = float(calc_atr(df).iloc[-1] or 0)
    atr_pct = (atr / close * 100) if close else 0
    mid = float(df["close"].rolling(20).mean().iloc[-1] or close)
    std = float(df["close"].rolling(20).std().iloc[-1] or 0)
    bb_width = (4 * std / mid * 100) if mid else 0
    vol_ma = float(df["volume"].tail(20).mean() or 1)
    vol_ratio = float(df["volume"].iloc[-1] / vol_ma) if vol_ma > 0 else 1.0
    sma50 = df["close"].rolling(50).mean()
    slope = 0.0
    if len(sma50.dropna()) >= 10:
        s = sma50.dropna().tail(10).values
        slope = (s[-1] - s[0]) / s[0] * 100 if s[0] else 0
    if atr_pct >= 2.2 or bb_width >= 8:
        regime = "پرنوسان"
    elif abs(slope) >= 1.2 and atr_pct >= 0.6:
        regime = "رونددار"
    else:
        regime = "رنج"
    return {"regime": regime, "atr_pct": round(atr_pct, 2), "vol_ratio": round(vol_ratio, 2)}

def count_tf_alignment(nds_results):
    ok = [r for r in nds_results if r.get("ok")]
    bull = sum(1 for r in ok if r.get("bias") == "صعودی")
    bear = sum(1 for r in ok if r.get("bias") == "نزولی")
    higher = [r for r in ok if r.get("interval") in ("1d", "12h")]
    higher_bull = sum(1 for r in higher if r.get("bias") == "صعودی")
    higher_bear = sum(1 for r in higher if r.get("bias") == "نزولی")
    higher_bias = "صعودی" if higher_bull > higher_bear else "نزولی" if higher_bear > higher_bull else "خنثی"
    return {
        "bull": bull, "bear": bear, "higher_bias": higher_bias,
        "align_long_ok": bull >= MIN_TF_ALIGN and higher_bias != "نزولی",
        "align_short_ok": bear >= MIN_TF_ALIGN and higher_bias != "صعودی",
    }

def get_btc_structure_bias():
    try:
        df_4h = fetch_klines("BTCUSDT", "4h", 120)
        df_1d = fetch_klines("BTCUSDT", "1d", 80)
        if df_4h is None or len(df_4h) < 50:
            return {"bias": "خنثی", "detail": "—"}
        g4 = analyze_nds(closed_klines(df_4h))
        gd = analyze_nds(closed_klines(df_1d)) if df_1d is not None and len(df_1d) >= 40 else {"bias": "خنثی"}
        bias = gd["bias"] if gd.get("bias") in ("صعودی", "نزولی") else g4.get("bias", "خنثی")
        return {"bias": bias, "detail": f"1D:{gd.get('bias')} 4H:{g4.get('bias')}"}
    except Exception as e:
        print("BTC structure:", e)
        return {"bias": "خنثی", "detail": "خطا"}

# ===================== NDS =====================

def detect_swing_nodes(df, lb=3, atr_mult=0.75):
    if df is None or len(df) < lb * 4 + 10:
        return []
    atr = calc_atr(df).bfill()
    hs, ls = df["high"].values, df["low"].values
    nodes = []
    for i in range(lb, len(df) - lb):
        if hs[i] == max(hs[i - lb: i + lb + 1]) and (hs[i] - min(ls[i - lb: i + 1])) > float(atr.iloc[i]) * atr_mult:
            nodes.append({"type": "high", "price": float(hs[i]), "index": i})
        if ls[i] == min(ls[i - lb: i + lb + 1]) and (max(hs[i - lb: i + 1]) - ls[i]) > float(atr.iloc[i]) * atr_mult:
            nodes.append({"type": "low", "price": float(ls[i]), "index": i})
    nodes.sort(key=lambda x: x["index"])
    return nodes

def level_864(start_price, end_price):
    return end_price + NDS_86 * (start_price - end_price)

def count_hh_ll(nodes):
    highs = [n for n in nodes if n["type"] == "high"]
    lows = [n for n in nodes if n["type"] == "low"]
    hh = hl = lh = ll = 0
    for i in range(1, len(highs)):
        hh += 1 if highs[i]["price"] > highs[i - 1]["price"] else 0
        lh += 0 if highs[i]["price"] > highs[i - 1]["price"] else 1
    for i in range(1, len(lows)):
        hl += 1 if lows[i]["price"] > lows[i - 1]["price"] else 0
        ll += 0 if lows[i]["price"] > lows[i - 1]["price"] else 1
    return hh, hl, lh, ll, highs, lows

def detect_open_nodes_direction(nodes):
    if len(nodes) < 4:
        return "خنثی", None, None
    highs = [n for n in nodes if n["type"] == "high"]
    lows = [n for n in nodes if n["type"] == "low"]
    if len(highs) >= 2 and len(lows) >= 2:
        n1h, n2h, n1l, n2l = highs[-2], highs[-1], lows[-2], lows[-1]
        if n2h["price"] > n1h["price"] and n2l["price"] > n1l["price"]:
            return "صعودی", n1h, n2h
        if n2h["price"] < n1h["price"] and n2l["price"] < n1l["price"]:
            return "نزولی", n1l, n2l
    return "خنثی", None, None

def detect_hook_structure(nodes):
    if len(nodes) < 4:
        return []
    hooks, h_i, l_i = [], 0, 0
    for n in nodes[-12:]:
        if n["type"] == "high":
            h_i += 1
            if h_i <= 3:
                hooks.append({**n, "label": f"H{h_i}", "kind": "hook"})
        else:
            l_i += 1
            if l_i <= 3:
                hooks.append({**n, "label": f"F{l_i}", "kind": "flag"})
    return hooks

def find_123_pattern(df, direction_bias, lookback=50):
    if df is None or len(df) < lookback:
        return None
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.55)
    if len(nodes) < 3:
        return None
    n1, n2, n3 = nodes[-3], nodes[-2], nodes[-1]
    if direction_bias == "صعودی" and n1["type"] == "low" and n2["type"] == "high" and n3["type"] == "low":
        if n3["price"] > n1["price"] and n2["price"] > n3["price"]:
            return {"ok": True, "kind": "123_bull", "p1": n1["price"], "p2": n2["price"], "p3": n3["price"]}
    if direction_bias == "نزولی" and n1["type"] == "high" and n2["type"] == "low" and n3["type"] == "high":
        if n3["price"] < n1["price"] and n2["price"] < n3["price"]:
            return {"ok": True, "kind": "123_bear", "p1": n1["price"], "p2": n2["price"], "p3": n3["price"]}
    return None

def analyze_nds_official(df_htf, df_ltf=None, price=None):
    result = {
        "bias": "خنثی", "cycle": "—", "trade_allowed": False, "reason": "جهت نامشخص",
        "last_high": None, "last_low": None, "nodes": [], "hooks": [], "level_864": None,
        "pattern_123": None, "n1": None, "n2": None, "entry_zone": None,
        "tf_low": None, "tf_high": None, "sl_hint": None, "tp_hint": None, "expected_move_pct": 0.0,
    }
    if df_htf is None or len(df_htf) < 40:
        result["reason"] = "داده ناکافی"
        return result
    price = float(price if price is not None else df_htf["close"].iloc[-1])
    result["tf_low"] = float(df_htf["low"].tail(80).min())
    result["tf_high"] = float(df_htf["high"].tail(80).max())
    nodes = detect_swing_nodes(df_htf, lb=3, atr_mult=0.85)
    result["nodes"], result["hooks"] = nodes, detect_hook_structure(nodes)
    hh, hl, lh, ll, highs, lows = count_hh_ll(nodes)
    bias, n1, n2 = detect_open_nodes_direction(nodes)
    result["bias"] = bias
    result["n1"] = n1["price"] if n1 else None
    result["n2"] = n2["price"] if n2 else None
    if highs:
        result["last_high"] = highs[-1]["price"]
    if lows:
        result["last_low"] = lows[-1]["price"]
    result["cycle"] = "HH+HL" if bias == "صعودی" else "LH+LL" if bias == "نزولی" else "رنج"
    level = None
    if len(nodes) >= 2:
        a, b = nodes[-2], nodes[-1]
        if a["type"] != b["type"]:
            level = level_864(a["price"], b["price"])
    result["level_864"] = level
    target_ref = level or (result["last_high"] if bias == "صعودی" else result["last_low"])
    if target_ref and price > 0:
        result["expected_move_pct"] = abs(target_ref - price) / price * 100
    pattern = None
    if df_ltf is not None and len(df_ltf) >= 40 and bias in ("صعودی", "نزولی"):
        pattern = find_123_pattern(df_ltf, bias, lookback=50)
        result["pattern_123"] = pattern
    near_864 = level is not None and price > 0 and abs(price - level) / price <= 0.018
    if bias not in ("صعودی", "نزولی"):
        result["reason"] = "دو Node باز واضح نیست"
        return result
    if bias == "صعودی" and (near_864 or (pattern and pattern.get("kind") == "123_bull")):
        if result["expected_move_pct"] < MIN_RANGE_MOVE_PCT and not (pattern and near_864):
            result["reason"] = f"صعودی اما حرکت ضعیف ({result['expected_move_pct']:.1f}%)"
        else:
            result["trade_allowed"] = True
            result["reason"] = "صعودی + ۱۲۳/۸۶٫۴٪"
            if pattern:
                result["sl_hint"] = pattern["p3"] * 0.997
                result["tp_hint"] = result["n2"] or result["last_high"]
    elif bias == "نزولی" and (near_864 or (pattern and pattern.get("kind") == "123_bear")):
        if result["expected_move_pct"] < MIN_RANGE_MOVE_PCT and not (pattern and near_864):
            result["reason"] = f"نزولی اما حرکت ضعیف ({result['expected_move_pct']:.1f}%)"
        else:
            result["trade_allowed"] = True
            result["reason"] = "نزولی + ۱۲۳/۸۶٫۴٪"
            if pattern:
                result["sl_hint"] = pattern["p3"] * 1.003
                result["tp_hint"] = result["n2"] or result["last_low"]
    else:
        result["reason"] = f"جهت {bias}؛ ۱۲۳/۸۶٫۴٪ کامل نیست"
    return result

def analyze_nds(df):
    geo = analyze_nds_official(df, None, float(df["close"].iloc[-1]) if df is not None and len(df) else None)
    return {
        "bias": geo["bias"], "cycle": geo["cycle"], "last_high": geo["last_high"], "last_low": geo["last_low"],
        "nodes": geo["nodes"], "hooks": geo["hooks"], "tf_low": geo["tf_low"], "tf_high": geo["tf_high"],
        "level_864": geo["level_864"], "trade_allowed": geo["trade_allowed"], "reason": geo["reason"],
        "pattern_123": geo.get("pattern_123"), "n1": geo.get("n1"), "n2": geo.get("n2"),
    }

def analyze_nds_multi(symbol, current_price=None):
    results = []
    for interval, label in NDS_INTERVALS:
        df = fetch_klines(symbol, interval, 200 if interval == "1d" else 150)
        if df is None or len(df) < 50:
            results.append({"interval": interval, "label": label, "bias": "—", "ok": False})
            continue
        df_c = closed_klines(df) if interval in ("4h", "1d", "12h", "8h") else df
        info = analyze_nds(df_c if df_c is not None and len(df_c) >= 40 else df)
        dist_pct = None
        if info.get("tf_low") is not None and current_price:
            dist_pct = (current_price - info["tf_low"]) / current_price * 100
        results.append({
            "interval": interval, "label": label, "bias": info["bias"], "cycle": info["cycle"],
            "tf_low": info.get("tf_low"), "dist_pct": dist_pct, "ok": True,
        })
    return results

def detect_order_blocks(df, lookback=40):
    """
    Order Block با قدرت:
    +++ قوی (ایمپالس بزرگ + مومنتوم قوی)
    ++ نرمال
    + ضعیف (کندل کوچک / بدون مومنتوم — ترجیحاً اجتناب)
    """
    if df is None or len(df) < lookback + 5:
        return []
    sub = df.tail(lookback).copy().reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return []
    blocks = []
    for i in range(2, len(sub) - 3):
        o = float(sub["open"].iloc[i])
        h = float(sub["high"].iloc[i])
        l = float(sub["low"].iloc[i])
        c = float(sub["close"].iloc[i])
        body = abs(c - o)
        rng = h - l
        if rng <= 0 or body < atr * 0.45:
            continue
        body_ratio = body / rng
        # قدرت ایمپالس کندل‌های بعدی (۲–۴ کندل بعد)
        future_move = 0.0
        if c > o:
            future_move = float(sub["high"].iloc[i + 1: i + 4].max()) - c
        else:
            future_move = c - float(sub["low"].iloc[i + 1: i + 4].min())
        impulse_atr = future_move / atr
        # امتیاز قدرت
        if body >= atr * 1.35 and body_ratio >= 0.65 and impulse_atr >= 1.2:
            strength, stars = "strong", "+++"
        elif body >= atr * 0.85 and body_ratio >= 0.55 and impulse_atr >= 0.6:
            strength, stars = "normal", "++"
        else:
            strength, stars = "weak", "+"
        if c > o and float(sub["low"].iloc[i + 1: i + 3].min()) >= l * 0.998:
            # Demand / Bullish OB — پایه قبل از حرکت صعودی
            blocks.append({
                "type": "bullish_ob",
                "low": l, "high": max(o, c),
                "strength": strength, "stars": stars,
                "note": f"Demand OB {stars}",
            })
        if c < o and float(sub["high"].iloc[i + 1: i + 3].max()) <= h * 1.002:
            blocks.append({
                "type": "bearish_ob",
                "low": min(o, c), "high": h,
                "strength": strength, "stars": stars,
                "note": f"Supply OB {stars}",
            })
    # قوی‌ها را اول نگه دار
    blocks.sort(key=lambda b: {"strong": 0, "normal": 1, "weak": 2}.get(b.get("strength"), 3))
    return blocks[:4]


def detect_breaker_block(df, lookback=45):
    """
    Breaker Block: Order Block که شکسته می‌شود و از سمت مخالف ریتست می‌شود
    (نقش حمایت ↔ مقاومت عوض می‌شود) — ناحیه واکنش با احتمال بالا.
    """
    out = {"ok": False, "type": None, "low": None, "high": None, "note": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    price = float(sub["close"].iloc[-1])
    n = len(sub)
    # پیدا کردن OB کاندید در نیمه اول و شکست+ریتست در نیمه دوم
    for i in range(2, n // 2):
        o, h, l, c = [float(sub[x].iloc[i]) for x in ("open", "high", "low", "close")]
        body = abs(c - o)
        if body < atr * 0.5:
            continue
        # Bullish OB که بعداً از بالا شکسته شده و از پایین ریتست شده → Breaker نزولی (مقاومت)
        if c > o:
            zone_lo, zone_hi = l, max(o, c)
            # شکست به پایین بعد از OB
            broken = False
            retest = False
            for j in range(i + 2, n):
                cj = float(sub["close"].iloc[j])
                hj = float(sub["high"].iloc[j])
                lj = float(sub["low"].iloc[j])
                if not broken and cj < zone_lo - atr * 0.05:
                    broken = True
                    continue
                if broken and lj <= zone_hi and hj >= zone_lo:
                    retest = True
                    break
            if broken and retest and price <= zone_hi + atr * 0.3:
                out.update({
                    "ok": True, "type": "bearish_breaker",
                    "low": zone_lo, "high": zone_hi,
                    "note": f"Breaker Block نزولی (OB شکسته→مقاومت) {pfmt(zone_lo)}–{pfmt(zone_hi)}",
                })
                return out
        # Bearish OB که بعداً از پایین شکسته و از بالا ریتست → Breaker صعودی
        if c < o:
            zone_lo, zone_hi = min(o, c), h
            broken = False
            retest = False
            for j in range(i + 2, n):
                cj = float(sub["close"].iloc[j])
                hj = float(sub["high"].iloc[j])
                lj = float(sub["low"].iloc[j])
                if not broken and cj > zone_hi + atr * 0.05:
                    broken = True
                    continue
                if broken and hj >= zone_lo and lj <= zone_hi:
                    retest = True
                    break
            if broken and retest and price >= zone_lo - atr * 0.3:
                out.update({
                    "ok": True, "type": "bullish_breaker",
                    "low": zone_lo, "high": zone_hi,
                    "note": f"Breaker Block صعودی (OB شکسته→حمایت) {pfmt(zone_lo)}–{pfmt(zone_hi)}",
                })
                return out
    return out


def volume_delta_proxy(df, lookback=12):
    """
    تقریب Footprint/Delta از کندل بایننس:
    taker_base ≈ حجم خرید تهاجمی؛ sell ≈ volume - taker_base
    (جایگزین کامل footprint نیست؛ فقط فشار خرید/فروش نسبی)
    """
    out = {"ok": False, "delta": None, "bias": None, "note": None, "buy_share": None}
    if df is None or len(df) < 3:
        return out
    if "taker_base" not in df.columns or "volume" not in df.columns:
        return out
    sub = df.tail(lookback)
    vol = sub["volume"].astype(float)
    buy = sub["taker_base"].astype(float).clip(lower=0)
    # گاهی taker_base > volume به خاطر ناهماهنگی — محدود کن
    buy = buy.where(buy <= vol, vol)
    sell = (vol - buy).clip(lower=0)
    total_vol = float(vol.sum())
    if total_vol <= 0:
        return out
    total_buy = float(buy.sum())
    total_sell = float(sell.sum())
    delta = total_buy - total_sell
    buy_share = total_buy / total_vol
    if buy_share >= 0.55:
        bias = "صعودی"
        note = f"Delta تقریبی مثبت ({delta:,.0f}) | سهم خرید ≈ {buy_share*100:.0f}% → فشار خریدار"
    elif buy_share <= 0.45:
        bias = "نزولی"
        note = f"Delta تقریبی منفی ({delta:,.0f}) | سهم خرید ≈ {buy_share*100:.0f}% → فشار فروشنده"
    else:
        bias = "خنثی"
        note = f"Delta متعادل ({delta:,.0f}) | سهم خرید ≈ {buy_share*100:.0f}%"
    out.update({"ok": True, "delta": delta, "bias": bias, "note": note, "buy_share": buy_share})
    return out


def detect_price_gaps(df, lookback=20):
    """
    گپ قیمتی بین کلوز کندل قبلی و اوپن کندل فعلی (در کریپتو کمتر از سهام، اما روی ۴H/روزانه دیده می‌شود).
    """
    out = {"ok": False, "gaps": [], "note": None}
    if df is None or len(df) < 5:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    gaps = []
    for i in range(1, len(sub)):
        prev_c = float(sub["close"].iloc[i - 1])
        cur_o = float(sub["open"].iloc[i])
        gap = cur_o - prev_c
        if abs(gap) >= atr * 0.25:
            kind = "gap_up" if gap > 0 else "gap_down"
            gaps.append({
                "type": kind,
                "from": prev_c,
                "to": cur_o,
                "size": abs(gap),
            })
    if not gaps:
        return out
    last = gaps[-1]
    out.update({
        "ok": True,
        "gaps": gaps[-3:],
        "note": (
            f"{'Gap Up' if last['type'] == 'gap_up' else 'Gap Down'} "
            f"{pfmt(last['from'])}→{pfmt(last['to'])} (اندازه {pfmt(last['size'])})"
        ),
    })
    return out


def calc_cci(df, period=20):
    """Commodity Channel Index — تغییر روند نسبت به میانگین."""
    if df is None or len(df) < period + 2:
        return None
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    sma = tp.rolling(period).mean()
    mad = tp.rolling(period).apply(lambda x: np.mean(np.abs(x - np.mean(x))), raw=True)
    cci = (tp - sma) / (0.015 * mad.replace(0, np.nan))
    return cci


def cci_signal(df, period=20):
    """
    CCI برای هم‌راستایی (نه سیگنال تنها):
    عبور از −100 به بالا ≈ شروع مومنتوم صعودی
    عبور از +100 به پایین ≈ شروع مومنتوم نزولی
    """
    out = {"ok": False, "value": None, "bias": None, "note": None}
    series = calc_cci(df, period=period)
    if series is None or len(series) < 3:
        return out
    v = float(series.iloc[-1])
    prev = float(series.iloc[-2])
    if np.isnan(v) or np.isnan(prev):
        return out
    bias, note = "خنثی", f"CCI {v:.0f}"
    if prev <= -100 and v > -100:
        bias, note = "صعودی", f"CCI عبور از −100 → {v:.0f} (احتمال شروع مومنتوم صعودی)"
    elif prev >= 100 and v < 100:
        bias, note = "نزولی", f"CCI عبور از +100 → {v:.0f} (احتمال شروع مومنتوم نزولی)"
    elif v > 100:
        bias, note = "صعودی", f"CCI {v:.0f} ناحیه صعودی"
    elif v < -100:
        bias, note = "نزولی", f"CCI {v:.0f} ناحیه نزولی"
    out.update({"ok": True, "value": v, "bias": bias, "note": note})
    return out


def detect_double_bottom_top(df, lookback=50):
    """
    Double Bottom / Double Top برای تأیید شروع روند جدید:
    دو کف نزدیک + شکست سقف میانی = تأیید صعود
    دو سقف نزدیک + شکست کف میانی = تأیید نزول
    """
    out = {"ok": False, "pattern": None, "direction": None, "note": None, "neckline": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.4)
    if len(nodes) < 4:
        return out
    price = float(sub["close"].iloc[-1])
    lows = [n for n in nodes if n["type"] == "low"]
    highs = [n for n in nodes if n["type"] == "high"]
    # Double Bottom: دو کف نزدیک
    if len(lows) >= 2 and len(highs) >= 1:
        l1, l2 = lows[-2], lows[-1]
        if abs(l1["price"] - l2["price"]) <= atr * 0.6 and l2["index"] > l1["index"]:
            # گردن: بالاترین سقف بین دو کف
            mid_highs = [h for h in highs if l1["index"] < h["index"] < l2["index"]]
            if not mid_highs:
                mid_highs = [h for h in highs if h["index"] > l1["index"]]
            if mid_highs:
                neck = max(h["price"] for h in mid_highs)
                if price > neck:
                    out.update({
                        "ok": True, "pattern": "double_bottom", "direction": "bullish",
                        "neckline": neck,
                        "note": f"Double Bottom تأیید + شکست سقف میانی {pfmt(neck)} → روند جدید صعودی محتمل",
                    })
                    return out
                elif abs(price - neck) / price < 0.015:
                    out.update({
                        "ok": True, "pattern": "double_bottom_forming", "direction": "bullish",
                        "neckline": neck,
                        "note": f"Double Bottom در حال تشکیل — نزدیک گردن {pfmt(neck)}",
                    })
                    return out
    # Double Top
    if len(highs) >= 2 and len(lows) >= 1:
        h1, h2 = highs[-2], highs[-1]
        if abs(h1["price"] - h2["price"]) <= atr * 0.6 and h2["index"] > h1["index"]:
            mid_lows = [l for l in lows if h1["index"] < l["index"] < h2["index"]]
            if not mid_lows:
                mid_lows = [l for l in lows if l["index"] > h1["index"]]
            if mid_lows:
                neck = min(l["price"] for l in mid_lows)
                if price < neck:
                    out.update({
                        "ok": True, "pattern": "double_top", "direction": "bearish",
                        "neckline": neck,
                        "note": f"Double Top تأیید + شکست کف میانی {pfmt(neck)} → روند جدید نزولی محتمل",
                    })
                    return out
                elif abs(price - neck) / price < 0.015:
                    out.update({
                        "ok": True, "pattern": "double_top_forming", "direction": "bearish",
                        "neckline": neck,
                        "note": f"Double Top در حال تشکیل — نزدیک گردن {pfmt(neck)}",
                    })
                    return out
    return out


def detect_retest_patterns(df, lookback=50):
    """
    الگوهای شکست+ریتست (مثلث، وج، پرچم) — تشخیص تقریبی هندسی.
    خروجی: نوع، جهت، entry/sl/tp پیشنهادی در صورت تأیید ریتست.
    """
    out = {"ok": False, "pattern": None, "direction": None, "note": None,
           "entry": None, "sl": None, "tp": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    highs = sub["high"].values
    lows = sub["low"].values
    closes = sub["close"].values
    n = len(sub)
    price = float(closes[-1])
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out

    # سوئینگ‌های ساده
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.45)
    if len(nodes) < 4:
        return out
    pts = nodes[-6:]
    # کانال/پرچم: دو سقف نزولی و دو کف صعودی یا برعکس
    hi_pts = [p for p in pts if p["type"] == "high"]
    lo_pts = [p for p in pts if p["type"] == "low"]

    # Bullish Flag تقریبی: بعد از صعود، کانال نزولی کوتاه سپس شکست بالا
    span = float(max(highs) - min(lows))
    if span <= 0:
        return out
    last_third = sub.tail(max(8, n // 3))
    first_third = sub.head(max(8, n // 3))
    up_impulse = float(first_third["close"].iloc[-1] - first_third["close"].iloc[0])
    down_impulse = float(first_third["close"].iloc[0] - first_third["close"].iloc[-1])

    # Falling wedge / bullish: کف‌ها بالاتر، سقف‌ها پایین‌تر، فشردگی
    if len(lo_pts) >= 2 and len(hi_pts) >= 2:
        lo_slope = lo_pts[-1]["price"] - lo_pts[0]["price"]
        hi_slope = hi_pts[-1]["price"] - hi_pts[0]["price"]
        # Falling wedge (صعودی)
        if lo_slope > 0 and hi_slope < 0 and abs(hi_slope) > atr * 0.2:
            ceil = hi_pts[-1]["price"]
            floor = lo_pts[-1]["price"]
            height = abs(hi_pts[0]["price"] - lo_pts[0]["price"])
            if price > ceil:
                out.update({
                    "ok": True, "pattern": "falling_wedge", "direction": "bullish",
                    "entry": price, "sl": floor - atr * 0.3,
                    "tp": price + max(height, atr * 1.5),
                    "note": "Falling Wedge — شکست بالا؛ SL زیر ریتست کف",
                })
                return out
        # Rising wedge (نزولی)
        if lo_slope < 0 and hi_slope > 0 and abs(lo_slope) > atr * 0.2:
            ceil = hi_pts[-1]["price"]
            floor = lo_pts[-1]["price"]
            height = abs(hi_pts[0]["price"] - lo_pts[0]["price"])
            if price < floor:
                out.update({
                    "ok": True, "pattern": "rising_wedge", "direction": "bearish",
                    "entry": price, "sl": ceil + atr * 0.3,
                    "tp": price - max(height, atr * 1.5),
                    "note": "Rising Wedge — شکست پایین؛ SL بالای ریتست",
                })
                return out

    # Bullish flag: ایمپالس صعودی + کانال اصلاحی سپس شکست
    if up_impulse > atr * 1.5:
        flag_high = float(last_third["high"].max())
        flag_low = float(last_third["low"].min())
        if price > flag_high and (flag_high - flag_low) < up_impulse * 0.7:
            out.update({
                "ok": True, "pattern": "bullish_flag", "direction": "bullish",
                "entry": price, "sl": flag_low - atr * 0.25,
                "tp": price + up_impulse,
                "note": "Bullish Flag — TP≈طول میله پرچم؛ SL زیر ریتست",
            })
            return out
    if down_impulse > atr * 1.5:
        flag_high = float(last_third["high"].max())
        flag_low = float(last_third["low"].min())
        if price < flag_low and (flag_high - flag_low) < down_impulse * 0.7:
            out.update({
                "ok": True, "pattern": "bearish_flag", "direction": "bearish",
                "entry": price, "sl": flag_high + atr * 0.25,
                "tp": price - down_impulse,
                "note": "Bearish Flag — TP≈طول میله؛ SL بالای ریتست",
            })
            return out
    return out


def detect_wolfe_hint(df, lookback=40):
    """
    اشاره ساده Wolfe Wave: ۵ نقطه سوئینگ با خط ۱-۳-۵ و هدف از ۲-۴.
    فقط هم‌راستایی؛ شمارش کامل ذهنی است.
    """
    out = {"ok": False, "direction": None, "note": None, "target": None}
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.5)
    if len(nodes) < 5:
        return out
    pts = nodes[-5:]
    types = [p["type"] for p in pts]
    prices = [p["price"] for p in pts]
    # الگوی صعودی تقریبی: L H L H L  یا شروع با high برای نزولی
    if types == ["low", "high", "low", "high", "low"]:
        # موج ۵ کف؛ هدف از امتداد ۱-۴
        p1, p2, p3, p4, p5 = prices
        # هدف تقریبی: خط ۲-۴ امتداد
        target = p4 + (p4 - p2)
        if p5 < p3 and p3 < p1:
            out.update({
                "ok": True, "direction": "bullish", "target": target,
                "note": f"Wolfe صعودی محتمل | هدف≈{pfmt(target)}",
            })
    elif types == ["high", "low", "high", "low", "high"]:
        p1, p2, p3, p4, p5 = prices
        target = p4 - (p2 - p4)
        if p5 > p3 and p3 > p1:
            out.update({
                "ok": True, "direction": "bearish", "target": target,
                "note": f"Wolfe نزولی محتمل | هدف≈{pfmt(target)}",
            })
    return out


def detect_hidden_divergence(df, lookback=40):
    """
    واگرایی مخفی (Hidden Divergence) = ادامه روند:
    - Bullish Hidden: قیمت HL، RSI = LL  → ادامه صعود
    - Bearish Hidden: قیمت LH، RSI = HH  → ادامه نزول
    واگرایی معمولی (regular) فقط به‌عنوان هشدار برگشت ذکر می‌شود.
    """
    out = {
        "ok": False, "type": None, "direction": None,
        "note": None, "regular": None,
    }
    if df is None or len(df) < lookback or "rsi" not in df.columns:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.45)
    if len(nodes) < 4:
        return out
    # دو کف / دو سقف آخر قیمت
    lows = [n for n in nodes if n["type"] == "low"]
    highs = [n for n in nodes if n["type"] == "high"]
    rsi_vals = sub["rsi"].values

    def rsi_at(idx):
        i = int(max(0, min(len(rsi_vals) - 1, idx)))
        v = rsi_vals[i]
        return float(v) if v == v else None

    # Hidden Bullish: قیمت Higher Low، RSI Lower Low
    if len(lows) >= 2:
        l1, l2 = lows[-2], lows[-1]
        r1, r2 = rsi_at(l1["index"]), rsi_at(l2["index"])
        if r1 is not None and r2 is not None:
            if l2["price"] > l1["price"] and r2 < r1:
                out.update({
                    "ok": True, "type": "hidden_bullish", "direction": "bullish",
                    "note": f"واگرایی مخفی صعودی (قیمت HL / RSI LL) → ادامه روند صعودی",
                })
                return out
            # Regular bearish warning: price LL, RSI HL
            if l2["price"] < l1["price"] and r2 > r1:
                out["regular"] = "واگرایی معمولی نزولی محتمل (هشدار برگشت)"

    # Hidden Bearish: قیمت Lower High، RSI Higher High
    if len(highs) >= 2:
        h1, h2 = highs[-2], highs[-1]
        r1, r2 = rsi_at(h1["index"]), rsi_at(h2["index"])
        if r1 is not None and r2 is not None:
            if h2["price"] < h1["price"] and r2 > r1:
                out.update({
                    "ok": True, "type": "hidden_bearish", "direction": "bearish",
                    "note": f"واگرایی مخفی نزولی (قیمت LH / RSI HH) → ادامه روند نزولی",
                })
                return out
            if h2["price"] > h1["price"] and r2 < r1:
                out["regular"] = "واگرایی معمولی صعودی محتمل (هشدار برگشت)"
    if out.get("regular") and not out["ok"]:
        out["note"] = out["regular"]
    return out


def detect_bos_choch(df, lookback=40):
    """
    BOS (Break of Structure) و CHoCH (Change of Character) ساده.
    BOS = ادامه شکست ساختار هم‌جهت | CHoCH = شکست خلاف روند قبلی.
    """
    out = {
        "ok": False, "event": None, "direction": None,
        "level": None, "note": None,
    }
    if df is None or len(df) < lookback:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    nodes = detect_swing_nodes(sub, lb=2, atr_mult=0.5)
    if len(nodes) < 4:
        return out
    price = float(sub["close"].iloc[-1])
    atr = float(calc_atr(df).iloc[-1] or 0)
    # روند اخیر از سوئینگ‌ها
    highs = [n for n in nodes if n["type"] == "high"]
    lows = [n for n in nodes if n["type"] == "low"]
    if len(highs) < 2 or len(lows) < 2:
        return out
    last_h, prev_h = highs[-1], highs[-2]
    last_l, prev_l = lows[-1], lows[-2]
    # ساختار صعودی: HH + HL
    bull_struct = last_h["price"] > prev_h["price"] and last_l["price"] > prev_l["price"]
    bear_struct = last_h["price"] < prev_h["price"] and last_l["price"] < prev_l["price"]

    # BOS صعودی: شکست سقف آخر
    if price > last_h["price"] + atr * 0.05:
        if bull_struct or last_l["price"] > prev_l["price"]:
            out.update({
                "ok": True, "event": "BOS", "direction": "bullish",
                "level": last_h["price"],
                "note": f"BOS صعودی بالای {pfmt(last_h['price'])} — ادامه ساختار",
            })
        else:
            out.update({
                "ok": True, "event": "CHoCH", "direction": "bullish",
                "level": last_h["price"],
                "note": f"CHoCH صعودی (تغییر کاراکتر) بالای {pfmt(last_h['price'])}",
            })
        return out
    # BOS نزولی: شکست کف آخر
    if price < last_l["price"] - atr * 0.05:
        if bear_struct or last_h["price"] < prev_h["price"]:
            out.update({
                "ok": True, "event": "BOS", "direction": "bearish",
                "level": last_l["price"],
                "note": f"BOS نزولی زیر {pfmt(last_l['price'])} — ادامه ساختار",
            })
        else:
            out.update({
                "ok": True, "event": "CHoCH", "direction": "bearish",
                "level": last_l["price"],
                "note": f"CHoCH نزولی (تغییر کاراکتر) زیر {pfmt(last_l['price'])}",
            })
        return out
    # ساختار بدون شکست تازه
    if bull_struct:
        out.update({
            "ok": True, "event": "structure", "direction": "bullish",
            "level": last_l["price"],
            "note": f"ساختار HH+HL فعال | حمایت {pfmt(last_l['price'])}",
        })
    elif bear_struct:
        out.update({
            "ok": True, "event": "structure", "direction": "bearish",
            "level": last_h["price"],
            "note": f"ساختار LH+LL فعال | مقاومت {pfmt(last_h['price'])}",
        })
    return out


def detect_pa_trigger(df, lookback=8):
    """
    تریگر پرایس‌اکشن ساده روی کندل‌های اخیر:
    Pin Bar / Engulfing / Marubozu — برای تأیید ورود (نه سیگنال تنها).
    """
    out = {"ok": False, "pattern": None, "direction": None, "note": None}
    if df is None or len(df) < lookback + 2:
        return out
    sub = df.tail(lookback).reset_index(drop=True)
    atr = float(calc_atr(df).iloc[-1] or 0)
    if atr <= 0:
        return out
    i = len(sub) - 1
    o, h, l, c = [float(sub[x].iloc[i]) for x in ("open", "high", "low", "close")]
    body = abs(c - o)
    rng = h - l
    if rng <= 0:
        return out
    upper = h - max(o, c)
    lower = min(o, c) - l
    # Pin bar صعودی
    if lower >= body * 2 and lower >= atr * 0.4 and upper <= body * 0.6 and c >= o:
        out.update({
            "ok": True, "pattern": "pin_bar", "direction": "bullish",
            "note": "Pin Bar صعودی (شادو پایین بلند)",
        })
        return out
    # Pin bar نزولی
    if upper >= body * 2 and upper >= atr * 0.4 and lower <= body * 0.6 and c <= o:
        out.update({
            "ok": True, "pattern": "pin_bar", "direction": "bearish",
            "note": "Pin Bar نزولی (شادو بالا بلند)",
        })
        return out
    # Engulfing
    if i >= 1:
        o1, c1 = float(sub["open"].iloc[i - 1]), float(sub["close"].iloc[i - 1])
        if c > o and c1 < o1 and c >= o1 and o <= c1 and body >= atr * 0.5:
            out.update({
                "ok": True, "pattern": "engulfing", "direction": "bullish",
                "note": "Engulfing صعودی",
            })
            return out
        if c < o and c1 > o1 and c <= o1 and o >= c1 and body >= atr * 0.5:
            out.update({
                "ok": True, "pattern": "engulfing", "direction": "bearish",
                "note": "Engulfing نزولی",
            })
            return out
    # Marubozu
    if body / rng >= 0.85 and body >= atr * 0.7:
        if c > o:
            out.update({
                "ok": True, "pattern": "marubozu", "direction": "bullish",
                "note": "Marubozu صعودی (بدنه قوی)",
            })
        else:
            out.update({
                "ok": True, "pattern": "marubozu", "direction": "bearish",
                "note": "Marubozu نزولی (بدنه قوی)",
            })
    return out


def calculate_signal_score(
    nds_results, rsi, funding, volume_ratio, higher_bias,
    macd_hist=None, geo=None, regime_info=None, tf_align=None,
    btc_bias=None, is_alt=False, session=None,
    stop_hunt=None, harmonic=None, corrective=None,
):
    score, reasons, risks = 50.0, [], []
    if session:
        reasons.append(f"سشن: {session['name']} UTC{session['utc_hour']:02d} | {session['quality']}")
        score += float(session.get("score_boost", 0))
        if session["quality"] == "low":
            risks.append(session["note"])
    if geo and geo.get("trade_allowed"):
        score += 18
        reasons.append(f"NDS: {geo.get('reason')}")
        higher_bias = geo.get("bias") or higher_bias
    elif geo:
        score -= 6
        risks.append(geo.get("reason") or "NDS ناکافی")
    if tf_align:
        reasons.append(
            f"TF ↑{tf_align.get('bull', 0)} ↓{tf_align.get('bear', 0)} "
            f"بالاتر:{tf_align.get('higher_bias', '—')}"
        )
        if higher_bias == "صعودی":
            if tf_align.get("align_long_ok"):
                score += 12
            else:
                score -= 10
                risks.append("هم‌راستایی LONG ناکافی")
        elif higher_bias == "نزولی":
            if tf_align.get("align_short_ok"):
                score += 12
            else:
                score -= 10
                risks.append("هم‌راستایی SHORT ناکافی")
    if regime_info:
        reg = regime_info.get("regime", "—")
        reasons.append(f"رژیم {reg} ATR {regime_info.get('atr_pct')}% Vol {regime_info.get('vol_ratio')}x")
        if reg == "رنج" and volume_ratio is not None and volume_ratio < 1.15:
            score -= 8
            risks.append("رنج+حجم ضعیف")
        elif reg == "رونددار":
            score += 4
        elif reg == "پرنوسان":
            score -= 4
            risks.append("پرنوسان")
    if is_alt and btc_bias:
        bb = btc_bias.get("bias", "خنثی")
        reasons.append(f"BTC: {bb}")
        if bb == "نزولی" and higher_bias == "صعودی":
            score -= 12
            risks.append("BTC نزولی")
    # Stop Hunt هم‌راستا با جهت
    if stop_hunt and stop_hunt.get("ok"):
        ht = stop_hunt.get("type")
        if higher_bias == "صعودی" and ht == "bullish_sweep":
            score += 8
            reasons.append(stop_hunt.get("note") or "Stop Hunt لانگ تأیید شد")
        elif higher_bias == "نزولی" and ht == "bearish_sweep":
            score += 8
            reasons.append(stop_hunt.get("note") or "Stop Hunt شورت تأیید شد")
        elif ht:
            score -= 3
            risks.append("جاروب نقدینگی خلاف جهت غالب")
    # هارمونیک فقط هم‌راستایی
    if harmonic and harmonic.get("ok"):
        pat = (harmonic.get("pattern") or "")
        if higher_bias == "صعودی" and "صعودی" in pat:
            score += 4
            reasons.append(harmonic.get("note") or pat)
        elif higher_bias == "نزولی" and "نزولی" in pat:
            score += 4
            reasons.append(harmonic.get("note") or pat)
        else:
            reasons.append(f"هارمونیک: {pat} (فقط مشاهده)")
    # موج اصلاحی: بعد از Sharp احتمال ادامه روند؛ Sideway = صبر بیشتر
    if corrective and corrective.get("ok"):
        corr = corrective.get("correction")
        note = corrective.get("note") or corrective.get("subtype") or ""
        if corr == "sharp" and higher_bias in ("صعودی", "نزولی"):
            score += 3
            reasons.append(f"اصلاح تیز تکمیل‌شونده: {note}")
        elif corr == "sideway":
            if regime_info and regime_info.get("regime") == "رنج":
                score -= 2
                risks.append(f"اصلاح افقی/مثلثی: {note}")
            else:
                reasons.append(f"اصلاح افقی: {note} — ترجیح ورود بعد از شکست")
    if 40 <= rsi <= 60:
        score += 4
        reasons.append(f"RSI {rsi:.1f}")
    elif rsi > 72:
        score -= 8
        risks.append(f"RSI اشباع {rsi:.1f}")
    elif rsi < 28:
        score -= 8
        risks.append(f"RSI اشباع {rsi:.1f}")
    if funding is not None:
        if abs(funding) > 0.08:
            score -= 3
            risks.append(f"فاندینگ {funding:.4f}%")
        else:
            reasons.append(f"فاندینگ {funding:.4f}%")
    if volume_ratio is not None:
        if volume_ratio >= 1.15:
            score += 3
        elif volume_ratio < 0.55:
            score -= 3
            risks.append(f"حجم {volume_ratio:.2f}x")
    if macd_hist is not None and higher_bias in ("صعودی", "نزولی"):
        if (higher_bias == "صعودی" and macd_hist > 0) or (higher_bias == "نزولی" and macd_hist < 0):
            score += 4
            reasons.append("MACD هم‌راستا")
        else:
            score -= 2
            risks.append("MACD خلاف")
    reasons.append("مبنای سیگنال: کندل بسته‌شده (نه باز)")
    return max(0, min(100, round(score, 1))), unique_lines(reasons), unique_lines(risks), higher_bias


def run_analysis_council(
    geo=None, bos_choch=None, stop_hunt=None, liquidity=None,
    regime_info=None, vol_ratio=None, rsi=None, macd_hist=None,
    hidden_div=None, fib_ctx=None, pitchfork=None, rbr=None,
    pa_trigger=None, session=None, btc_bias=None, onchain=None,
    higher_bias=None, score=50.0, open_pos=False, is_alt=False,
    hyperdash=None,
):
    """
    شورای تحلیلی آزمایشی — هر عامل رأی LONG / SHORT / صبر می‌دهد.
    Risk Gate حق وتو دارد. ورود خودکار ندارد.
    """
    votes = []  # {name, vote, weight, note}

    def add(name, vote, weight, note=""):
        votes.append({"name": name, "vote": vote, "weight": weight, "note": note or ""})

    # ۱) NDS Judge
    if geo and geo.get("trade_allowed") and geo.get("bias") in ("صعودی", "نزولی"):
        add("NDS", "LONG" if geo["bias"] == "صعودی" else "SHORT", 3.0, geo.get("reason") or "")
    elif geo:
        add("NDS", "صبر", 3.0, geo.get("reason") or "مجوز ناکافی")
    else:
        add("NDS", "صبر", 3.0, "داده نیست")

    # ۲) Structure BOS/CHoCH
    if bos_choch and bos_choch.get("ok") and bos_choch.get("direction") in ("bullish", "bearish"):
        add(
            "Structure",
            "LONG" if bos_choch["direction"] == "bullish" else "SHORT",
            2.0,
            bos_choch.get("note") or bos_choch.get("event") or "",
        )
    else:
        add("Structure", "صبر", 1.5, "ساختار مبهم")

    # ۳) Liquidity Hunter
    if stop_hunt and stop_hunt.get("ok"):
        ht = stop_hunt.get("type")
        if ht == "bullish_sweep":
            add("Liquidity", "LONG", 2.0, stop_hunt.get("note") or "bullish sweep")
        elif ht == "bearish_sweep":
            add("Liquidity", "SHORT", 2.0, stop_hunt.get("note") or "bearish sweep")
        else:
            add("Liquidity", "صبر", 1.5, stop_hunt.get("note") or "")
    elif liquidity and liquidity.get("ok"):
        add("Liquidity", "صبر", 1.5, "نقشه نقدینگی بدون جاروب تازه")
    else:
        add("Liquidity", "صبر", 1.0, "—")

    # ۴) Volume & Regime
    reg = (regime_info or {}).get("regime", "—")
    vr = vol_ratio if vol_ratio is not None else 0
    if reg == "رونددار" and vr >= 1.1:
        # جهت از higher_bias
        if higher_bias == "صعودی":
            add("Volume", "LONG", 1.5, f"{reg} vol={vr:.2f}x")
        elif higher_bias == "نزولی":
            add("Volume", "SHORT", 1.5, f"{reg} vol={vr:.2f}x")
        else:
            add("Volume", "صبر", 1.5, f"{reg}")
    elif reg == "رنج":
        add("Volume", "صبر", 1.5, f"رنج vol={vr:.2f}x")
    else:
        add("Volume", "صبر", 1.0, f"{reg} vol={vr:.2f}x")

    # ۵) Momentum RSI/MACD/Hidden
    mom_vote, mom_note = "صبر", ""
    if hidden_div and hidden_div.get("ok"):
        if hidden_div.get("direction") == "bullish":
            mom_vote, mom_note = "LONG", hidden_div.get("note") or "hidden bull"
        elif hidden_div.get("direction") == "bearish":
            mom_vote, mom_note = "SHORT", hidden_div.get("note") or "hidden bear"
    elif rsi is not None:
        if rsi >= 70:
            mom_vote, mom_note = "صبر", f"RSI اشباع {rsi:.1f}"
        elif rsi <= 30:
            mom_vote, mom_note = "صبر", f"RSI اشباع {rsi:.1f}"
        elif higher_bias == "صعودی" and 40 <= rsi <= 60 and macd_hist is not None and macd_hist > 0:
            mom_vote, mom_note = "LONG", f"RSI {rsi:.1f} + MACD+"
        elif higher_bias == "نزولی" and 40 <= rsi <= 60 and macd_hist is not None and macd_hist < 0:
            mom_vote, mom_note = "SHORT", f"RSI {rsi:.1f} + MACD-"
        else:
            mom_note = f"RSI {rsi:.1f}"
    add("Momentum", mom_vote, 1.5, mom_note)

    # ۶) Fib / Pitchfork
    if fib_ctx and fib_ctx.get("level") in ("0.382", "0.5"):
        if higher_bias == "صعودی":
            add("Fib/PF", "LONG", 1.0, fib_ctx.get("note") or "")
        elif higher_bias == "نزولی":
            add("Fib/PF", "SHORT", 1.0, fib_ctx.get("note") or "")
        else:
            add("Fib/PF", "صبر", 1.0, fib_ctx.get("note") or "")
    elif fib_ctx and fib_ctx.get("level") in ("0.618", "0.786", "1.0"):
        add("Fib/PF", "صبر", 1.0, fib_ctx.get("note") or "اصلاح عمیق")
    elif pitchfork and pitchfork.get("ok"):
        add("Fib/PF", "صبر", 1.0, "Pitchfork فعال")
    else:
        add("Fib/PF", "صبر", 0.8, "—")

    # ۷) Demand flow RBR/PA
    if rbr and rbr.get("ok") and rbr.get("direction") in ("bullish", "bearish"):
        add("DemandFlow", "LONG" if rbr["direction"] == "bullish" else "SHORT", 1.5, rbr.get("note") or "")
    elif pa_trigger and pa_trigger.get("ok"):
        add(
            "DemandFlow",
            "LONG" if pa_trigger.get("direction") == "bullish" else "SHORT" if pa_trigger.get("direction") == "bearish" else "صبر",
            1.0,
            pa_trigger.get("note") or "",
        )
    else:
        add("DemandFlow", "صبر", 1.0, "—")

    # ۸) Session & BTC
    sess_q = (session or {}).get("quality", "medium")
    if is_alt and btc_bias and btc_bias.get("bias") == "نزولی" and higher_bias == "صعودی":
        add("SessionBTC", "صبر", 2.0, "BTC نزولی علیه آلت لانگ")
    elif sess_q == "low":
        add("SessionBTC", "صبر", 1.5, f"سشن ضعیف {(session or {}).get('name', '')}")
    elif higher_bias in ("صعودی", "نزولی") and sess_q in ("high", "medium"):
        add("SessionBTC", "LONG" if higher_bias == "صعودی" else "SHORT", 1.2, (session or {}).get("name", ""))
    else:
        add("SessionBTC", "صبر", 1.0, (session or {}).get("name", "—"))

    # ۹) Smart money on-chain (BTC)
    if onchain and onchain.get("ok"):
        if onchain.get("lth_mvrv") is not None and onchain["lth_mvrv"] < 1.05:
            add("SmartMoney", "LONG", 1.5, f"LTH MVRV {onchain['lth_mvrv']}")
        elif onchain.get("lth_mvrv") is not None and onchain["lth_mvrv"] > 2.5:
            add("SmartMoney", "صبر", 1.5, f"LTH داغ {onchain['lth_mvrv']}")
        else:
            add("SmartMoney", "صبر", 1.0, "آن‌چین خنثی")
    else:
        add("SmartMoney", "صبر", 0.5, "فقط BTC" if is_alt else "—")

    # ۱۰) HyperDash / Hyperliquid (متقاطع — اختیاری)
    if hyperdash and hyperdash.get("ok"):
        fr = hyperdash.get("funding")
        note = hyperdash.get("note") or ""
        if fr is not None and abs(fr) > 0.05:
            # فاندینگ خیلی مثبت → فشار شورت‌پردازی / احتیاط لانگ
            if fr > 0.08 and higher_bias == "صعودی":
                add("HyperDash", "صبر", 1.5, f"فاندینگ HL بالا {fr:.4f}%")
            elif fr < -0.05 and higher_bias == "نزولی":
                add("HyperDash", "صبر", 1.5, f"فاندینگ HL منفی قوی {fr:.4f}%")
            elif fr < -0.03 and higher_bias == "صعودی":
                add("HyperDash", "LONG", 1.2, f"فاندینگ HL حمایتی {fr:.4f}%")
            elif fr > 0.05 and higher_bias == "نزولی":
                add("HyperDash", "SHORT", 1.2, f"فاندینگ HL هم‌جهت شورت {fr:.4f}%")
            else:
                add("HyperDash", "صبر", 1.0, note)
        else:
            add("HyperDash", "صبر", 0.8, note or "HL خنثی")
    else:
        add("HyperDash", "صبر", 0.3, (hyperdash or {}).get("note") or "کلید اختیاری")

    # جمع‌بندی وزن‌دار
    long_w = sum(v["weight"] for v in votes if v["vote"] == "LONG")
    short_w = sum(v["weight"] for v in votes if v["vote"] == "SHORT")
    wait_w = sum(v["weight"] for v in votes if v["vote"] == "صبر")
    total_w = long_w + short_w + wait_w or 1.0

    if long_w > short_w and long_w >= wait_w * 0.85:
        consensus = "LONG"
    elif short_w > long_w and short_w >= wait_w * 0.85:
        consensus = "SHORT"
    else:
        consensus = "صبر"

    # ۱۰) Risk Gate — وتو مطلق
    gate_ok = True
    gate_reasons = []
    if open_pos:
        gate_ok = False
        gate_reasons.append("پوزیشن باز — سیگنال جدید قفل")
    if score < 68:
        gate_ok = False
        gate_reasons.append(f"امتیاز {score} < 68")
    if not geo or not geo.get("trade_allowed"):
        gate_ok = False
        gate_reasons.append("NDS مجوز نداده")
    if sess_q == "low" and score < 78:
        gate_ok = False
        gate_reasons.append("سشن ضعیف + امتیاز ناکافی")
    if consensus == "صبر":
        gate_ok = False
        gate_reasons.append("اجماع شورا: صبر")
    if consensus == "LONG" and higher_bias == "نزولی":
        gate_ok = False
        gate_reasons.append("اجماع LONG خلاف بایاس بالاتر")
    if consensus == "SHORT" and higher_bias == "صعودی":
        gate_ok = False
        gate_reasons.append("اجماع SHORT خلاف بایاس بالاتر")

    return {
        "votes": votes,
        "long_w": round(long_w, 2),
        "short_w": round(short_w, 2),
        "wait_w": round(wait_w, 2),
        "consensus": consensus,
        "gate_ok": gate_ok,
        "gate_reasons": gate_reasons,
        "long_pct": round(100 * long_w / total_w, 1),
        "short_pct": round(100 * short_w / total_w, 1),
    }


def format_council_html(council):
    if not council:
        return ""
    lines = [
        "🏛 <b>شورای تحلیل (آزمایشی)</b>",
        f"اجماع وزن‌دار: <b>{esc(council.get('consensus'))}</b> | "
        f"L {council.get('long_pct')}% · S {council.get('short_pct')}% · "
        f"W {round(100 - council.get('long_pct', 0) - council.get('short_pct', 0), 1)}%",
        f"Risk Gate: {'✅ باز' if council.get('gate_ok') else '🚫 وتو'}",
    ]
    if council.get("gate_reasons"):
        for r in council["gate_reasons"][:4]:
            lines.append(f"• ⛔ {esc(r)}")
    lines.append("")
    for v in council.get("votes") or []:
        icon = "🟢" if v["vote"] == "LONG" else "🔴" if v["vote"] == "SHORT" else "⚪"
        note = f" — {esc(v['note'][:60])}" if v.get("note") else ""
        lines.append(f"{icon} <b>{esc(v['name'])}</b> ({v['weight']}): {esc(v['vote'])}{note}")
    lines.append("\n⛔ ورود خودکار نیست — فقط رأی آزمایشی")
    return "\n".join(lines)


def calculate_dollar_sl_tp(
    entry, direction, atr, margin=5.0, leverage=8, risk_dollar=0.5,
    structure_low=None, structure_high=None, sl_hint=None, tp_hint=None, min_rr=MIN_RR,
    hunt_extreme=None,
):
    """
    SL پشت استخر نقدینگی (Stop Hunt): اگر hunt_extreme داده شود،
    استاپ را آن‌سوی اکستریم جاروب می‌گذاریم نه روی سطح واضح.
    """
    position_size = margin * leverage
    price_risk = (risk_dollar / position_size) * entry
    final_distance = max(price_risk, atr * 1.5 * 0.85)
    buf = max(atr * 0.15, entry * 0.0008)
    if direction == "LONG":
        sl = entry - final_distance
        if hunt_extreme is not None and hunt_extreme < entry:
            # SL پشت اکستریم جاروب (مدل Stop Hunt)
            sl = min(sl, float(hunt_extreme) - buf)
        if sl_hint and sl_hint < entry:
            sl = min(sl, sl_hint)
        if structure_low and structure_low < entry:
            # نه دقیقاً روی سوئینگ — کمی پایین‌تر
            sl = min(sl, structure_low - buf)
        risk_dist = entry - sl
        tp = entry + risk_dist * min_rr
        if tp_hint and tp_hint > entry:
            tp = max(tp, tp_hint)
    else:
        sl = entry + final_distance
        if hunt_extreme is not None and hunt_extreme > entry:
            sl = max(sl, float(hunt_extreme) + buf)
        if sl_hint and sl_hint > entry:
            sl = max(sl, sl_hint)
        if structure_high and structure_high > entry:
            sl = max(sl, structure_high + buf)
        risk_dist = sl - entry
        tp = entry - risk_dist * min_rr
        if tp_hint and tp_hint < entry:
            tp = min(tp, tp_hint)
    if abs(entry) >= 100:
        return round(sl, 1), round(tp, 1)
    if abs(entry) >= 10:
        return round(sl, 2), round(tp, 2)
    return round(sl, 4), round(tp, 4)

# -------------------- نمودارها --------------------

CHART_BG = "#0d1117"
CHART_PANEL = "#0d1117"
CHART_GRID = "#2a2f3a"
CHART_SPINE = "#3d4450"
CHART_TICK = "#c9d1d9"


def draw_candles(ax, df, width=0.55):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    for i in range(len(df)):
        color = "#26a69a" if c[i] >= o[i] else "#ef5350"
        ax.plot([i, i], [l[i], h[i]], color=color, lw=0.9, zorder=3, solid_capstyle="round")
        bottom = min(o[i], c[i])
        height = abs(c[i] - o[i]) or (h[i] - l[i]) * 0.02 or 1e-8
        ax.add_patch(Rectangle((i - width / 2, bottom), width, height, facecolor=color, edgecolor=color, lw=0.3, zorder=4))


def draw_hook_marker(ax, x, y, label, is_high=True):
    color = "#ef5350" if is_high else "#26a69a"
    size = max(abs(y) * 0.008, 0.8)
    ax.scatter([x], [y], s=55, c=color, marker="s", zorder=15, edgecolors="white", linewidths=0.6)
    ty = y + size * 3.5 if is_high else y - size * 3.5
    ax.annotate(label, xy=(x, y), xytext=(x, ty), fontsize=7.5, ha="center", va="center",
                color=color, fontweight="bold", zorder=16,
                arrowprops=dict(arrowstyle="-", color=color, lw=0.8, alpha=0.7))


def _price_formatter(price_sample):
    """فرمت محور قیمت بر اساس اندازه عدد."""
    av = abs(float(price_sample or 1))
    if av >= 1000:
        return FormatStrFormatter("%.1f")
    if av >= 10:
        return FormatStrFormatter("%.2f")
    return FormatStrFormatter("%.4f")


def _style_price_axis_right(ax):
    """ستون قیمت همیشه سمت راست."""
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    ax.spines["left"].set_visible(False)
    ax.spines["right"].set_color(CHART_SPINE)
    ax.spines["top"].set_color(CHART_SPINE)
    ax.spines["bottom"].set_color(CHART_SPINE)
    ax.tick_params(axis="y", colors=CHART_TICK, labelsize=7, pad=2)


def _chart_time_axis(ax, df, max_ticks=8, show_labels=True):
    """
    محور افقی با زمان واقعی کندل (از open_time میلی‌ثانیه UTC).
    """
    n = len(df)
    if n <= 0:
        return
    times = None
    if "open_time" in df.columns:
        try:
            ot = df["open_time"]
            if not pd.api.types.is_datetime64_any_dtype(ot):
                times = pd.to_datetime(ot, unit="ms", utc=True)
            else:
                times = pd.to_datetime(ot, utc=True)
        except Exception:
            times = None
    step = max(1, n // max_ticks)
    idxs = list(range(0, n, step))
    if idxs[-1] != n - 1:
        idxs.append(n - 1)
    ax.set_xticks(idxs)
    if not show_labels:
        ax.set_xticklabels([])
        return
    if times is not None and len(times) == n:
        try:
            span_h = max((times.iloc[-1] - times.iloc[0]).total_seconds() / 3600.0, 0.01)
        except Exception:
            span_h = 24
        labels = []
        for i in idxs:
            t = times.iloc[i]
            if span_h <= 36:
                labels.append(t.strftime("%d %H:%M"))
            elif span_h <= 24 * 16:
                labels.append(t.strftime("%m-%d %H:%M"))
            else:
                labels.append(t.strftime("%Y-%m-%d"))
        ax.set_xticklabels(labels, rotation=22, ha="right", fontsize=6.4, color=CHART_TICK)
    else:
        ax.set_xticklabels([str(i) for i in idxs], fontsize=6.2, color=CHART_TICK)
    ax.tick_params(axis="x", colors=CHART_TICK)

def create_pro_chart(
    df, title, fibs=None, entry=None, sl=None, tp=None,
    sims=None, mean_path=None, level_864=None, show_nds_hooks=False, nds_info=None,
    pullback_zone=None, max_bars=100,
):
    plot_df = df.tail(max_bars).copy().reset_index(drop=True)
    n = len(plot_df)
    price_sample = float(plot_df["close"].iloc[-1])
    fig = plt.figure(figsize=(14, 8.6), facecolor=CHART_BG)
    gs = GridSpec(4, 1, height_ratios=[3.7, 0.68, 0.68, 0.02], hspace=0.06)
    ax = fig.add_subplot(gs[0])
    ax_macd = fig.add_subplot(gs[1], sharex=ax)
    ax_rsi = fig.add_subplot(gs[2], sharex=ax)
    for a in [ax, ax_macd, ax_rsi]:
        a.set_facecolor(CHART_PANEL)
        a.tick_params(colors=CHART_TICK, labelsize=6.4)
        for spine in a.spines.values():
            spine.set_color(CHART_SPINE)
        _style_price_axis_right(a)
        a.grid(True, alpha=0.14, color=CHART_GRID)
    draw_candles(ax, plot_df)
    ax.plot(plot_df["sma20"].values, color="#c39bd3", lw=0.9, label="MA20", alpha=0.85)
    ax.plot(plot_df["sma50"].values, color="#f39c12", lw=1.15, label="MA50")
    if "sma200" in plot_df.columns and plot_df["sma200"].notna().sum() > 10:
        ax.plot(plot_df["sma200"].values, color="#3498db", lw=1.25, label="MA200", alpha=0.9)
    ax.plot(plot_df["ema20"].values, color="#2ecc71", lw=0.85, label="EMA20", alpha=0.8)
    ax.plot(plot_df["ema50"].values, color="#e74c3c", lw=0.95, label="EMA50", alpha=0.8)
    if "atr_upper" in plot_df.columns:
        ax.plot(plot_df["atr_upper"].values, color="#95a5a6", lw=0.8, ls=":", alpha=0.7, label="ATR+")
        ax.plot(plot_df["atr_lower"].values, color="#95a5a6", lw=0.8, ls=":", alpha=0.7, label="ATR-")
    if "senkou_a" in plot_df.columns:
        ax.fill_between(range(n), plot_df["senkou_a"].values, plot_df["senkou_b"].values,
                        where=plot_df["senkou_a"] >= plot_df["senkou_b"], color="#00ff7f", alpha=0.08)
        ax.fill_between(range(n), plot_df["senkou_a"].values, plot_df["senkou_b"].values,
                        where=plot_df["senkou_a"] < plot_df["senkou_b"], color="#ff69b4", alpha=0.08)
    if fibs:
        colors = {"0.0": "#ecf0f1", "0.236": "#e74c3c", "0.382": "#e67e22", "0.5": "#f1c40f",
                  "0.618": "#2ecc71", "0.786": "#3498db", "1.0": "#9b59b6"}
        for k, v in fibs.items():
            c = colors.get(k, "#aaaaaa")
            ax.axhline(v, color=c, ls=":", lw=0.75, alpha=0.7)
            ax.text(n + 0.6, v, f"{k} {pfmt(v)}", fontsize=5.8, va="center", color=c)
    if level_864 is not None:
        ax.axhline(level_864, color="#f1c40f", lw=1.4, ls="-.", alpha=0.95, label="86.4%")
        ax.text(n + 0.6, level_864, f"86.4% {pfmt(level_864)}", fontsize=6.5, va="center", color="#f1c40f", fontweight="bold")
    if pullback_zone:
        zlo, zhi = pullback_zone
        ax.axhspan(zlo, zhi, color="#3498db", alpha=0.15, label="Pullback Zone")
    if entry is not None:
        ax.axhline(entry, color="#2980b9", lw=1.2, label="Entry")
    if sl is not None:
        ax.axhline(sl, color="#c0392b", lw=1.2, label="SL")
    if tp is not None:
        ax.axhline(tp, color="#27ae60", lw=1.2, label="TP")
    if sims is not None and mean_path is not None:
        last, horizon = n - 1, len(mean_path)
        for s in sims[::3]:
            ax.plot(range(last, last + horizon), s[:horizon], color="#ffffff", alpha=0.12, lw=0.6)
        ax.plot(range(last, last + horizon), mean_path, color="#ffffff", lw=1.5, label="Pred", zorder=6)
    if show_nds_hooks and nds_info:
        offset = len(df) - n
        for node in (nds_info.get("hooks") or []):
            x = node["index"] - offset
            if 0 <= x < n:
                draw_hook_marker(ax, x, node["price"], node.get("label", "?"), is_high=(node.get("type") == "high"))
    now_lbl = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ax.set_title(f"{title}  ·  {now_lbl}", color="white", fontsize=10.8, pad=7, fontweight="bold")
    ax.legend(loc="upper left", fontsize=5.5, facecolor="#161b22", edgecolor=CHART_SPINE, labelcolor="white", ncol=4)
    ax.yaxis.set_major_formatter(_price_formatter(price_sample))
    ax.set_xlim(-1, n + 10)
    plt.setp(ax.get_xticklabels(), visible=False)
    if "macd" in plot_df.columns:
        hist = plot_df["macd_hist"].values
        ax_macd.bar(range(n), hist, color=["#26a69a" if v >= 0 else "#ef5350" for v in hist], alpha=0.65, width=0.6)
        ax_macd.plot(plot_df["macd"].values, color="#00bfff", lw=0.9)
        ax_macd.plot(plot_df["macd_signal"].values, color="#f39c12", lw=0.85)
        ax_macd.axhline(0, color="#555", lw=0.5, alpha=0.5)
    ax_macd.set_ylabel("MACD", color="#8b949e", fontsize=6.2)
    ax_macd.tick_params(labelbottom=False)
    ax_rsi.plot(plot_df["rsi"].values, color="#e056fd", lw=0.9)
    ax_rsi.axhline(70, color="#e74c3c", ls="--", lw=0.55, alpha=0.5)
    ax_rsi.axhline(30, color="#2ecc71", ls="--", lw=0.55, alpha=0.5)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.set_ylabel("RSI", color="#8b949e", fontsize=6.2)
    # زمان واقعی فقط روی پنل پایین
    _chart_time_axis(ax_rsi, plot_df, max_ticks=8, show_labels=True)
    plt.setp(ax_macd.get_xticklabels(), visible=False)
    fig.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format="png", bbox_inches="tight", dpi=155, facecolor=CHART_BG)
    buf.seek(0)
    plt.close()
    return buf

def create_entry_signal_chart(df, symbol, direction, entry, sl, tp, fibs=None, level_864=None, pullback_zone=None, max_bars=80):
    """
    نمودار سیگنال قطعی — همان استایل شیک سشن:
    قیمت راست، زمان واقعی UTC، Entry/SL/TP، EMA20/50، ATR، فیبو.
    """
    plot_df = df.tail(max_bars).copy().reset_index(drop=True)
    n = len(plot_df)
    price_sample = float(plot_df["close"].iloc[-1])
    fig = plt.figure(figsize=(13.8, 7.4), facecolor=CHART_BG)
    ax = fig.add_subplot(111)
    ax.set_facecolor(CHART_PANEL)
    ax.tick_params(colors=CHART_TICK, labelsize=7)
    for spine in ax.spines.values():
        spine.set_color(CHART_SPINE)
    _style_price_axis_right(ax)
    ax.grid(True, alpha=0.14, color=CHART_GRID)

    draw_candles(ax, plot_df, width=0.58)

    if "ema20" in plot_df.columns:
        ax.plot(plot_df["ema20"].values, color="#2ecc71", lw=1.35, label="EMA20", zorder=5)
    if "ema50" in plot_df.columns:
        ax.plot(plot_df["ema50"].values, color="#e74c3c", lw=1.4, label="EMA50", zorder=5)
    if "atr_upper" in plot_df.columns:
        ax.plot(plot_df["atr_upper"].values, color="#95a5a6", lw=0.95, ls=":", alpha=0.85, label="ATR+")
        ax.plot(plot_df["atr_lower"].values, color="#95a5a6", lw=0.95, ls=":", alpha=0.85, label="ATR-")

    near = nearby_fibs(fibs, entry or price_sample, max_n=5) if fibs else {}
    fib_colors = {"0.0": "#ecf0f1", "0.236": "#e74c3c", "0.382": "#e67e22", "0.5": "#f1c40f",
                  "0.618": "#2ecc71", "0.786": "#3498db", "1.0": "#9b59b6"}
    for k, v in near.items():
        c = fib_colors.get(k, "#aaaaaa")
        ax.axhline(v, color=c, ls="--", lw=0.9, alpha=0.8)
        ax.text(n + 0.7, v, f"Fib {k}  {pfmt(v)}", fontsize=6.8, va="center", color=c, fontweight="bold")

    if level_864 is not None:
        ax.axhline(level_864, color="#f1c40f", lw=1.5, ls="-.", alpha=0.95)
        ax.text(n + 0.7, level_864, f"86.4%  {pfmt(level_864)}", fontsize=7.2, va="center",
                color="#f1c40f", fontweight="bold")

    if pullback_zone:
        zlo, zhi = pullback_zone
        ax.axhspan(zlo, zhi, color="#3498db", alpha=0.16, label="Pullback Zone")

    if entry is not None:
        ax.axhline(entry, color="#2980b9", lw=2.0, zorder=8)
        ax.annotate(
            f"ENTRY  {pfmt(entry)}",
            xy=(n - 1, entry), xytext=(max(n * 0.5, 2), entry),
            fontsize=9, color="#5dade2", fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#5dade2", lw=1.2),
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#161b22", edgecolor="#2980b9", alpha=0.92),
            zorder=12,
        )
    if sl is not None:
        ax.axhline(sl, color="#c0392b", lw=1.8, zorder=8)
        ax.annotate(
            f"SL  {pfmt(sl)}",
            xy=(n - 1, sl), xytext=(max(n * 0.32, 1), sl),
            fontsize=8.5, color="#e74c3c", fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#e74c3c", lw=1.1),
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#161b22", edgecolor="#c0392b", alpha=0.92),
            zorder=12,
        )
    if tp is not None:
        ax.axhline(tp, color="#27ae60", lw=1.8, zorder=8)
        ax.annotate(
            f"TP  {pfmt(tp)}",
            xy=(n - 1, tp), xytext=(max(n * 0.32, 1), tp),
            fontsize=8.5, color="#2ecc71", fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#2ecc71", lw=1.1),
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#161b22", edgecolor="#27ae60", alpha=0.92),
            zorder=12,
        )

    dir_emoji = "🟢 LONG" if direction == "LONG" else "🔴 SHORT"
    now_lbl = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ax.set_title(f"سیگنال قطعی | {symbol} | 4H | {dir_emoji}  ·  {now_lbl}",
                 color="white", fontsize=11.5, pad=8, fontweight="bold")
    ax.legend(loc="upper left", fontsize=6.4, facecolor="#161b22", edgecolor=CHART_SPINE,
              labelcolor="white", ncol=3)
    ax.yaxis.set_major_formatter(_price_formatter(price_sample))
    ax.set_xlim(-1, n + 14)
    _chart_time_axis(ax, plot_df, max_ticks=9, show_labels=True)

    ys = [y for y in [entry, sl, tp, level_864] if y is not None]
    if near:
        ys.extend(list(near.values()))
    ys.extend([float(plot_df["low"].min()), float(plot_df["high"].max())])
    if ys:
        ymin, ymax = min(ys), max(ys)
        pad = (ymax - ymin) * 0.10 or price_sample * 0.008
        ax.set_ylim(ymin - pad, ymax + pad)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=160, facecolor=CHART_BG)
    buf.seek(0)
    plt.close(fig)
    return buf

def create_nds_weekly_chart(df, title, geo):
    return create_pro_chart(
        df, title, fibs=calc_fib(df, lookback=min(80, len(df))),
        level_864=geo.get("level_864"), show_nds_hooks=True, nds_info=geo, max_bars=min(150, len(df)),
    )

# ===================== دستورات =====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    sess = get_market_session()
    await update.message.reply_text(
        "🤖 <b>𓄂 ηοsτrαμεhrδαδ𓆃 | Kronos Stable</b>\n\n"
        f"🕒 سشن: <b>{esc(sess['name'])}</b> (UTC {sess['utc_hour']:02d})\n"
        f"جفت‌های پیش‌فرض: <code>{'</code> · <code>'.join(DEFAULT_SYMBOLS)}</code>\n\n"
        "⛔ <b>ورود خودکار هرگز انجام نمی‌شود.</b>\n"
        "• سوئینگ (روزها/هفته‌ها): <code>/predict</code> روی ۴H\n"
        "• اسکالپ (دقایق): <code>/scalp</code> روی ۵/۱۵/۳۰m\n"
        "• سطوح سشن ادمین (صبح خودکار + دستی): <code>/sessions</code>\n"
        "• هشدار خودکار جفت‌های پیش‌فرض حتی با اپ بسته\n"
        "• ژورنال: <code>/confirm</code>\n\n"
        "📋 <b>دستورات اصلی</b>\n"
        "<code>/predict</code> — سوئینگ / تحلیل کامل + شورا + نمودار\n"
        "<code>/scalp</code> — اسکالپ کوتاه‌مدت (جفت + تایم‌فریم)\n"
        "<code>/sessions</code> — سطوح لندن/NY/خط ۰۸:۳۰ ایران (ادمین)\n"
        "<code>/nds</code> — ساختار NDS\n"
        "<code>/councilstats</code> — آمار دقت شورا\n"
        "<code>/confirm</code> — ثبت ژورنال پوزیشن\n"
        "<code>/position</code> — وضعیت پوزیشن باز\n"
        "<code>/close</code> — بستن ثبت + ژورنال\n"
        "<code>/performance</code> — عملکرد ژورنال\n"
        "<code>/log</code> — ثبت دستی معامله\n"
        "<code>/onchain</code> — آن‌چین BTC\n"
        "<code>/market</code> — نمای بازار واچ‌لیست\n"
        "<code>/watch</code> <code>/unwatch</code> <code>/watchlist</code>\n"
        "<code>/alert</code> — هشدار قیمت\n"
        "<code>/status</code> <code>/buy</code> <code>/tools</code>\n\n"
        "🔔 نوتیف سشن برای ادمین هر روز صبح (و جبران تا شب) ارسال می‌شود.",
        parse_mode="HTML",
    )

async def buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    await update.message.reply_text(
        f"💳 اشتراک ۳۰ روزه\n{SUBSCRIPTION_PRICE} USDT TRC20\n<code>{USDT_WALLET}</code>",
        parse_mode="HTML",
    )

async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if is_subscribed(uid):
        await update.message.reply_text(f"✅ فعال — {remaining_days(uid)} روز", parse_mode="HTML")
    else:
        await update.message.reply_text("❌ اشتراک فعال نیست.")

async def tools(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    await update.message.reply_text(
        '🛠 <a href="https://www.coinglass.com">Coinglass</a> | '
        '<a href="https://charts.explore21.com/bitcoin-realized-price">Explore21</a> | '
        '<a href="https://www.lookonchain.com">Lookonchain</a>',
        parse_mode="HTML", disable_web_page_preview=True,
    )


async def sessions_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ارسال فوری سطوح سشن + نمودار — فقط ادمین (تست / جبران پیام صبح)."""
    if not is_private(update):
        return
    uid = update.effective_user.id
    # اگر ADMIN_IDS در env ست شده ولی لیست خالی مانده، دوباره بخوان
    global ADMIN_IDS
    if not ADMIN_IDS:
        ADMIN_IDS = load_admin_ids()
    if not is_admin(uid):
        await update.message.reply_text(
            f"❌ فقط ادمین.\nUID تو: <code>{uid}</code>\nADMIN_IDS فعلی: <code>{ADMIN_IDS}</code>",
            parse_mode="HTML",
        )
        return
    status = await update.message.reply_text("⏳ در حال محاسبه سطوح سشن + نمودار…")
    try:
        symbol = "BTCUSDT"
        args = context.args or []
        if args:
            symbol = args[0].upper().replace("/", "").replace("-", "")
            if not symbol.endswith("USDT"):
                symbol += "USDT"
        levels = refresh_symbol_session_levels(symbol)
        if not levels:
            await status.edit_text("❌ دریافت کندل ناموفق. چند دقیقه بعد دوباره /sessions")
            return
        msg = format_session_levels_message(symbol, levels)
        chart = plot_session_levels_chart(symbol, levels)
        try:
            await status.delete()
        except Exception:
            pass
        if chart:
            await update.message.reply_photo(photo=chart, caption=msg, parse_mode="HTML")
        else:
            await update.message.reply_text(msg, parse_mode="HTML")
        # تست مسیر نوتیف HTTP مستقیم هم
        ok_http = safe_send_message(None, uid, "✅ تست نوتیف HTTP — اگر این را دیدی مسیر هشدار خودکار سالم است.", important=True)
        if not ok_http:
            await update.message.reply_text("⚠️ مسیر HTTP نوتیف ناموفق بود — BOT_TOKEN را در لاگ رندر چک کن.")
    except Exception as e:
        await update.message.reply_text(f"❌ {esc(str(e)[:200])}")


async def news_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    await update.message.reply_text(
        '📰 <a href="https://www.coinglass.com">Coinglass</a> | <a href="https://www.lookonchain.com">Lookonchain</a>',
        parse_mode="HTML", disable_web_page_preview=True,
    )

async def onchain_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not check_rate(uid):
        await update.message.reply_text("⏳ صبر کنید.")
        return
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    status = await update.message.reply_text("⏳ ...")
    try:
        multi = get_multi_exchange_prices("BTCUSDT")
        oc = get_btc_onchain_realized(live_price=multi["consensus"] or multi["binance"])
        await status.edit_text(format_onchain_html(oc) + "\n" + format_price_sources(multi), parse_mode="HTML")
    except Exception as e:
        await status.edit_text(f"❌ {esc(str(e)[:100])}")

async def alert_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    if len(context.args) < 3:
        await update.message.reply_text("<code>/alert نماد قیمت above|below</code>", parse_mode="HTML")
        return
    try:
        symbol, target, condition = context.args[0].upper(), float(context.args[1]), context.args[2].lower()
        if condition not in ("above", "below"):
            await update.message.reply_text("above یا below")
            return
        a = add_price_alert(uid, symbol, target, condition)
        await update.message.reply_text(f"✅ <code>{a['id']}</code> | {esc(symbol)} {condition} {pfmt(target)}", parse_mode="HTML")
    except Exception as e:
        await update.message.reply_text(f"خطا: {esc(str(e)[:80])}")

async def alerts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    alerts = get_user_price_alerts(uid)
    if not alerts:
        await update.message.reply_text("هشداری نیست.")
        return
    lines = ["🚨 هشدارها"] + [f"• <code>{a['id']}</code> {esc(a['symbol'])} {a['condition']} {pfmt(a['target'])}" for a in alerts]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")

async def removealert_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    if not context.args:
        await update.message.reply_text("<code>/removealert ID</code>", parse_mode="HTML")
        return
    n = remove_price_alert(uid, context.args[0])
    await update.message.reply_text("✅" if n else "پیدا نشد")

async def watch_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    if not context.args:
        await update.message.reply_text("<code>/watch BTCUSDT</code>", parse_mode="HTML")
        return
    result = add_to_watchlist(uid, [s.upper() for s in context.args])
    await update.message.reply_text("✅ " + ", ".join(result))

async def unwatch_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        return
    if context.args:
        remove_from_watchlist(uid, [s.upper() for s in context.args])
    await update.message.reply_text("✅")

async def watchlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    wl = get_watchlist(uid)
    if not wl:
        await update.message.reply_text("واچ‌لیست خالی.")
        return
    status = await update.message.reply_text("⏳ ...")
    lines = ["👀 واچ‌لیست"]
    for symbol in wl:
        try:
            df_4h = fetch_klines(symbol, "4h", 100)
            df_1d = fetch_klines(symbol, "1d", 80)
            if df_4h is None:
                lines.append(f"• {symbol}: —")
                continue
            nds_d = analyze_nds(closed_klines(df_1d)) if df_1d is not None else {"bias": "—"}
            nds_4h = analyze_nds(closed_klines(df_4h))
            higher = nds_d["bias"] if nds_d.get("bias") != "خنثی" else nds_4h["bias"]
            price = float(df_4h["close"].iloc[-1])
            emoji = "🟢" if higher == "صعودی" else "🔴" if higher == "نزولی" else "⚪️"
            lines.append(f"{emoji} <code>{esc(symbol)}</code> {esc(higher)} <code>{pfmt(price)}</code>")
        except Exception:
            lines.append(f"• {symbol}: خطا")
    await status.edit_text("\n".join(lines), parse_mode="HTML")

async def confirm_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    pending = get_pending_signal(uid)
    if not pending:
        await update.message.reply_text("معلقی نیست. اول <code>/predict</code>", parse_mode="HTML")
        return
    if get_open_position(uid):
        await update.message.reply_text("پوزیشن باز دارید.")
        return
    meta = pending.get("meta") or {}
    set_open_position(
        uid, pending["symbol"], pending["direction"], pending["entry"], pending["sl"], pending["tp"],
        meta=meta,
    )
    clear_pending_signal(uid)
    clear_pullback_zone(uid, pending["symbol"])
    record_council_event(uid, {
        "type": "confirmed",
        "symbol": pending["symbol"],
        "direction": pending["direction"],
        "consensus": meta.get("consensus"),
        "score": meta.get("score"),
        "gate_ok": meta.get("gate_ok"),
    })
    await update.message.reply_text(
        f"✅ ثبت دستی\n<code>{esc(pending['symbol'])}</code> {esc(pending['direction'])}\n"
        f"ورود {pfmt(pending['entry'])} | SL {pfmt(pending['sl'])} | TP {pfmt(pending['tp'])}\n"
        f"سفارش صرافی با خودتان است.\n"
        f"با رسیدن به SL/TP ژورنال خودکار می‌شود.",
        parse_mode="HTML",
    )

async def adduser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update) or not is_admin(update.effective_user.id) or not context.args:
        return
    try:
        uid = str(int(context.args[0]))
        days = int(context.args[1]) if len(context.args) > 1 else SUBSCRIPTION_DAYS
        users = load_json(USERS_FILE)
        users[uid] = {"expiry": (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()}
        save_json(USERS_FILE, users)
        await update.message.reply_text(f"✅ {uid} — {days}d")
    except Exception as e:
        await update.message.reply_text(str(e))

async def removeuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update) or not is_admin(update.effective_user.id) or not context.args:
        return
    users = load_json(USERS_FILE)
    uid = str(context.args[0])
    if uid in users:
        del users[uid]
        save_json(USERS_FILE, users)
    await update.message.reply_text("حذف شد.")

async def listusers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update) or not is_admin(update.effective_user.id):
        return
    users = load_json(USERS_FILE)
    if not users:
        await update.message.reply_text("خالی")
        return
    await update.message.reply_text("\n".join([f"<code>{u}</code> {remaining_days(int(u))}d" for u in users]), parse_mode="HTML")

async def log_trade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    if len(context.args) < 4:
        await update.message.reply_text("<code>/log نماد جهت ورود خروج [pnl]</code>", parse_mode="HTML")
        return
    try:
        symbol, direction = context.args[0].upper(), context.args[1].upper()
        entry, exit_p = float(context.args[2]), float(context.args[3])
        pnl = float(context.args[4]) if len(context.args) >= 5 else 0.0
        journal = load_json(JOURNAL_FILE)
        trades = journal.get(str(uid), [])
        note = " ".join(context.args[5:]) if len(context.args) > 5 else "manual_log"
        pos = get_open_position(uid)
        meta = (pos or {}).get("meta") if pos else None
        append_journal_trade(uid, symbol, direction, entry, exit_p, pnl, note=note, meta=meta)
        if pos:
            record_council_event(uid, {
                "type": "outcome",
                "symbol": symbol,
                "direction": direction,
                "result": "win" if float(pnl) > 0 else "loss",
                "reason": "manual_log",
                "pnl_pct": float(pnl),
                "consensus": (meta or {}).get("consensus"),
                "score": (meta or {}).get("score"),
            })
        close_position(uid)
        clear_pending_signal(uid)
        clear_signal_lock(uid, symbol)
        clear_pullback_zone(uid, symbol)
        await update.message.reply_text(f"✅ PnL {pnl} | ژورنال ثبت شد")
    except Exception as e:
        await update.message.reply_text(f"خطا: {esc(str(e)[:80])}")

async def performance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    trades = load_json(JOURNAL_FILE).get(str(uid), [])
    if not trades:
        await update.message.reply_text("معامله‌ای نیست.")
        return
    pnls = [float(t.get("pnl", 0)) for t in trades]
    wins = [p for p in pnls if p > 0]
    wr = len(wins) / len(trades) * 100 if trades else 0
    await update.message.reply_text(f"📊 {len(trades)} | برد {len(wins)} | {wr:.1f}% | PnL {sum(pnls):.2f}")

async def position_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    pos = get_open_position(uid)
    if not pos:
        await update.message.reply_text("📭 پوزیشن باز نیست.")
        return
    multi = get_multi_exchange_prices(pos["symbol"])
    price = multi["consensus"] or multi["binance"]
    text = f"📌 <code>{esc(pos['symbol'])}</code> {esc(pos['direction'])}\nورود {pfmt(pos['entry'])} SL {pfmt(pos['sl'])} TP {pfmt(pos['tp'])}\n"
    if price:
        pnl_pct = ((price - pos["entry"]) / pos["entry"] * 100) if pos["direction"] == "LONG" else ((pos["entry"] - price) / pos["entry"] * 100)
        text += f"قیمت {pfmt(price)} | PnL {pnl_pct:.2f}%\n{format_price_sources(multi)}"
    await update.message.reply_text(text, parse_mode="HTML")

async def close_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    pos = get_open_position(uid)
    if not pos:
        await update.message.reply_text("📭 نیست.")
        return
    px = get_current_price(pos.get("symbol")) or float(pos.get("entry") or 0)
    outcome = finalize_position_outcome(uid, pos, px, "manual_close")
    close_position(uid)
    clear_pending_signal(uid)
    clear_signal_lock(uid, pos.get("symbol"))
    clear_pullback_zone(uid, pos.get("symbol"))
    pnl_txt = f" | PnL {outcome['pnl_pct']:+.2f}%" if outcome else ""
    await update.message.reply_text(f"✅ بسته شد{pnl_txt}\nژورنال + آمار شورا ثبت شد.")


async def councilstats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """آمار دقت شورای تحلیل از روی رویدادهای ثبت‌شده."""
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    events = load_json(COUNCIL_STATS_FILE).get(str(uid), [])
    if not events:
        await update.message.reply_text(
            "📊 هنوز آمار شورا نیست.\n"
            "با <code>/predict</code> رویداد ثبت می‌شود؛ بعد از SL/TP یا <code>/confirm</code> نتیجه کامل‌تر می‌شود.",
            parse_mode="HTML",
        )
        return
    signals = [e for e in events if e.get("type") == "signal"]
    vetos = [e for e in events if e.get("type") == "veto_or_wait"]
    outcomes = [e for e in events if e.get("type") == "outcome"]
    confirmed = [e for e in events if e.get("type") == "confirmed"]
    wins = [e for e in outcomes if e.get("result") == "win"]
    losses = [e for e in outcomes if e.get("result") == "loss"]
    wr = (len(wins) / len(outcomes) * 100) if outcomes else 0.0
    avg_pnl = (sum(float(e.get("pnl_pct") or 0) for e in outcomes) / len(outcomes)) if outcomes else 0.0

    # دقت تقریبی رأی هر عامل روی outcomeهایی که votes_summary دارند
    agent_stats = {}
    for e in outcomes:
        direction = e.get("direction")
        vs = e.get("votes_summary") or {}
        # اگر در meta outcome نبود، از events signal هم‌نماد پیدا نمی‌کنیم — ساده
        if not vs and e.get("consensus"):
            continue
        res_win = e.get("result") == "win"
        for name, vote in vs.items():
            st = agent_stats.setdefault(name, {"agree_win": 0, "agree_loss": 0, "n": 0})
            if vote in ("LONG", "SHORT") and vote == direction:
                st["n"] += 1
                if res_win:
                    st["agree_win"] += 1
                else:
                    st["agree_loss"] += 1

    lines = [
        "🏛 <b>آمار شورای تحلیل</b>",
        f"• سیگنال قطعی ثبت‌شده: <code>{len(signals)}</code>",
        f"• وتو/صبر: <code>{len(vetos)}</code>",
        f"• تأیید دستی (/confirm): <code>{len(confirmed)}</code>",
        f"• نتیجه بسته‌شده: <code>{len(outcomes)}</code> (برد {len(wins)} / باخت {len(losses)})",
        f"• وین‌ریت نتایج: <code>{wr:.1f}%</code>",
        f"• میانگین PnL٪: <code>{avg_pnl:+.2f}%</code>",
    ]
    if agent_stats:
        lines.append("\n<b>عوامل (هم‌رأی با جهت نهایی)</b>")
        for name, st in sorted(agent_stats.items(), key=lambda x: -x[1]["n"]):
            if st["n"] <= 0:
                continue
            aw = st["agree_win"] / st["n"] * 100
            lines.append(f"• {esc(name)}: n={st['n']} | وقتی هم‌جهت بود برد {aw:.0f}%")
    lines.append("\n⚠️ آمار آزمایشی است — تا نمونه کافی نرسد به اتومات اعتماد نکن.")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def market_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not check_rate(uid):
        await update.message.reply_text("⏳ صبر کنید.")
        return
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    wl = get_watchlist(uid)
    if not wl:
        await update.message.reply_text("واچ‌لیست خالی.")
        return
    status = await update.message.reply_text("⏳ ...")
    lines = [f"🌐 {esc(get_market_session()['name'])}"]
    for symbol in wl:
        try:
            df_4h = fetch_klines(symbol, "4h", 100)
            df_1d = fetch_klines(symbol, "1d", 80)
            if df_4h is None:
                lines.append(f"• {symbol}: —")
                continue
            nds_d = analyze_nds(closed_klines(df_1d)) if df_1d is not None else {"bias": "—"}
            nds_4h = analyze_nds(closed_klines(df_4h))
            higher = nds_d["bias"] if nds_d.get("bias") != "خنثی" else nds_4h["bias"]
            emoji = "🟢" if higher == "صعودی" else "🔴" if higher == "نزولی" else "⚪️"
            lines.append(f"{emoji} <code>{esc(symbol)}</code> {esc(higher)} <code>{pfmt(df_4h['close'].iloc[-1])}</code>")
        except Exception:
            lines.append(f"• {symbol}: خطا")
    await status.edit_text("\n".join(lines), parse_mode="HTML")

async def nds_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not check_rate(uid):
        await update.message.reply_text("⏳ صبر کنید.")
        return
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return
    # بدون آرگومان → پرسش پیش‌فرض
    if not context.args:
        await update.message.reply_text(
            "کدام جفت‌ارز پیش‌فرض را برای NDS تحلیل کنم؟\n"
            + " · ".join(f"<code>{s}</code>" for s in DEFAULT_SYMBOLS),
            reply_markup=default_symbol_keyboard("nds"),
            parse_mode="HTML",
        )
        return
    symbol = context.args[0].upper()
    await _run_nds(update, symbol)

async def _run_nds(update: Update, symbol: str):
    status = await update.message.reply_text(f"⏳ NDS {esc(symbol)}", parse_mode="HTML")
    try:
        df_1w = fetch_klines(symbol, "1w", 150)
        df_15m = fetch_klines(symbol, "15m", 200)
        if df_1w is None or len(df_1w) < 30:
            await status.edit_text("❌ داده ناکافی.")
            return
        df_1w = add_indicators(df_1w)
        multi = get_multi_exchange_prices(symbol)
        price = multi["consensus"] or float(df_1w["close"].iloc[-1])
        geo = analyze_nds_official(df_1w, df_ltf=df_15m, price=price)
        buf = create_nds_weekly_chart(df_1w, f"NDS | {symbol} | 1W", geo)
        caption = clip_caption(
            f"🧬 <b>{esc(symbol)}</b> | {esc(geo['bias'])} | {esc(geo['cycle'])}\n"
            f"مجاز: {'✅' if geo['trade_allowed'] else '❌'} | {esc(geo['reason'])}\n"
            f"مقاومت {pfmt(geo.get('last_high'))} | حمایت {pfmt(geo.get('last_low'))}\n"
            f"۸۶٫۴٪ {pfmt(geo.get('level_864'))} | قیمت {pfmt(price)}"
        )
        await update.message.reply_photo(photo=buf, caption=caption, parse_mode="HTML")
        multi_nds = analyze_nds_multi(symbol, current_price=price)
        lines = ["📊 NDS تایم‌فریم‌ها"]
        for r in multi_nds:
            if not r["ok"]:
                lines.append(f"• {r['label']}: —")
                continue
            emoji = "🟢" if r["bias"] == "صعودی" else "🔴" if r["bias"] == "نزولی" else "⚪️"
            lines.append(f"{emoji} {esc(r['label'])}: <b>{esc(r['bias'])}</b>")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ {esc(str(e)[:120])}")

async def predict_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not check_rate(uid):
        await update.message.reply_text("⏳ صبر کنید.")
        return
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید.")
        return

    args = context.args
    # بدون نماد → پرسش پیش‌فرض‌ها
    if not args:
        await update.message.reply_text(
            "کدام جفت‌ارز پیش‌فرض را تحلیل کنم؟\n"
            + " · ".join(f"<code>{s}</code>" for s in DEFAULT_SYMBOLS)
            + "\n(یا بنویس: <code>/predict SYMBOL</code>)",
            reply_markup=default_symbol_keyboard("predict"),
            parse_mode="HTML",
        )
        return

    symbol = args[0].upper()
    try:
        margin = float(args[1]) if len(args) > 1 else DEFAULT_MARGIN
        lev = float(args[2]) if len(args) > 2 else DEFAULT_LEVERAGE
    except Exception:
        margin, lev = DEFAULT_MARGIN, DEFAULT_LEVERAGE

    await _run_predict(update, uid, symbol, margin, lev)

async def symbol_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاسخ به دکمه‌های پیش‌فرض BTC / QNT برای /predict و /nds."""
    query = update.callback_query
    if not query:
        return
    await query.answer()
    data = (query.data or "").strip()
    if ":" not in data:
        return
    action, symbol = data.split(":", 1)
    symbol = symbol.upper()
    uid = query.from_user.id
    if not is_subscribed(uid) and not is_admin(uid):
        await query.edit_message_text("❌ دسترسی ندارید.")
        return
    # برای پیام‌های callback، update.message ممکن است None باشد؛ از query.message استفاده می‌کنیم
    class _FakeUpdate:
        def __init__(self, message, effective_user, effective_chat):
            self.message = message
            self.effective_user = effective_user
            self.effective_chat = effective_chat
    fake = _FakeUpdate(query.message, query.from_user, query.message.chat if query.message else None)
    if action == "predict":
        await query.edit_message_text(f"⏳ در حال تحلیل <code>{esc(symbol)}</code> ...", parse_mode="HTML")
        await _run_predict(fake, uid, symbol, DEFAULT_MARGIN, DEFAULT_LEVERAGE)
    elif action == "nds":
        await query.edit_message_text(f"⏳ NDS <code>{esc(symbol)}</code> ...", parse_mode="HTML")
        await _run_nds(fake, symbol)

async def _run_predict(update: Update, uid: int, symbol: str, margin: float, lev: float):
    open_pos = get_open_position(uid)
    status = await update.message.reply_text(f"⏳ {esc(symbol)} (۴H بسته) ...", parse_mode="HTML")
    try:
        session = get_market_session()
        min_score_now = effective_min_score(session)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        df_4h_full = fetch_klines(symbol, "4h", 250)
        df_15m = fetch_klines(symbol, "15m", 200)
        if df_4h_full is None or len(df_4h_full) < 80:
            await status.edit_text("❌ خطا در داده.")
            return
        df_4h = closed_klines(df_4h_full)
        if df_4h is None or len(df_4h) < 80:
            await status.edit_text("❌ کندل بسته ناکافی.")
            return
        candle_close_ts = last_closed_candle_ts(df_4h_full)
        df_4h = add_indicators(df_4h)
        df_15m_c = closed_klines(df_15m) if df_15m is not None else None

        multi = get_multi_exchange_prices(symbol)
        live_price = multi["consensus"] or float(df_4h_full["close"].iloc[-1])
        signal_price = float(df_4h["close"].iloc[-1])
        price = live_price

        rsi = float(df_4h["rsi"].iloc[-1])
        atr = float(calc_atr(df_4h).iloc[-1])
        vol_ratio = float(df_4h["volume"].iloc[-1] / df_4h["volume"].tail(20).mean()) if df_4h["volume"].tail(20).mean() > 0 else 1.0
        macd_hist = float(df_4h["macd_hist"].iloc[-1]) if "macd_hist" in df_4h.columns else None
        funding_info = get_funding_info(symbol)
        funding = funding_info["rate"]
        hd_ctx = get_hyperdash_market_context(symbol)
        # اگر فاندینگ بایننس نبود، از HL پر کن
        if funding is None and hd_ctx.get("ok") and hd_ctx.get("funding") is not None:
            funding = hd_ctx["funding"]
            funding_info["rate"] = funding
            funding_info["source"] = "Hyperdash/HL"


        geo = analyze_nds_official(df_4h, df_ltf=df_15m_c, price=signal_price)
        multi_nds = analyze_nds_multi(symbol, current_price=signal_price)
        tf_align = count_tf_alignment(multi_nds)
        regime_info = classify_market_regime(df_4h)
        is_alt = symbol not in ("BTCUSDT", "BTCUSD", "BTC")
        btc_bias = get_btc_structure_bias() if is_alt else None

        # Stop Hunt + Equal + هارمونیک + اصلاحی + BSL/SSL + مستطیل + Wick + Demand + Wyckoff
        stop_hunt = detect_stop_hunt(df_4h, lookback=28)
        eq_levels = detect_equal_levels(df_4h, lookback=40, tol_pct=0.12)
        harmonic = detect_harmonic_confluence(df_4h, lookback=60)
        corrective = detect_corrective_wave(df_4h, lookback=50)
        df_1d_liq = fetch_klines(symbol, "1d", 30)
        liquidity = detect_liquidity_map(df_4h, df_1d=df_1d_liq, lookback=40)
        rectangle = detect_rectangle_pattern(df_4h, lookback=36)
        wick_rej = detect_wick_rejection(df_4h, lookback=12)
        demand_zones = detect_demand_supply_zones(df_4h, lookback=40)
        wyckoff = detect_wyckoff_phase(df_4h, lookback=50)
        dist_struct = detect_failed_hh_distribution(df_4h, lookback=45)
        fvg_ctx = detect_fvg_imbalance(df_4h, lookback=28)
        spring_ctx = detect_wyckoff_spring(df_4h, lookback=40)
        hs_ctx = detect_head_and_shoulders(df_4h, lookback=50)
        power_ctx = detect_buyer_seller_power(df_4h, lookback=6)
        vol_profile = compute_volume_profile(df_4h, lookback=80, bins=24)
        ma_strength = classify_ma_trend_strength(df_4h)
        tl_break = detect_trendline_break(df_4h, lookback=40)
        # تازه کردن قیمت/فاندینگ لحظه‌ای در انتهای محاسبات سنگین
        live_snap = refresh_live_market(symbol)
        if live_snap.get("price"):
            live_price = float(live_snap["price"])
            price = live_price
        if live_snap.get("funding") is not None:
            funding = live_snap["funding"]
            funding_info = live_snap.get("funding_info") or funding_info
        retest_pat = detect_retest_patterns(df_4h, lookback=50)
        wolfe = detect_wolfe_hint(df_4h, lookback=40)
        obs = detect_order_blocks(df_4h)
        breaker = detect_breaker_block(df_4h, lookback=45)
        gaps = detect_price_gaps(df_4h, lookback=24)
        vdelta = volume_delta_proxy(df_4h, lookback=12)
        cci_ctx = cci_signal(df_4h, period=20)
        dbl = detect_double_bottom_top(df_4h, lookback=50)
        hidden_div = detect_hidden_divergence(df_4h, lookback=40)
        bos_choch = detect_bos_choch(df_4h, lookback=40)
        pa_trigger = detect_pa_trigger(df_4h, lookback=8)
        rbr = detect_rbr_dbr_volume(df_4h, lookback=50)
        ma_note = ma200_bias(df_4h, float(df_4h["close"].iloc[-1]))
        fake_bo = detect_fake_breakout(df_4h, lookback=30)
        ema_align = ema_trend_alignment(df_4h)
        psar = calc_parabolic_sar(df_4h)
        # فیبو/چنگال زودتر برای شورا
        _fibs_early = calc_fib(df_4h)
        fib_ctx = fib_retracement_context(float(df_4h["close"].iloc[-2] if len(df_4h) > 2 else df_4h["close"].iloc[-1]), _fibs_early)
        pitchfork = detect_pitchfork(df_4h, lookback=60)

        rets = np.diff(np.log(df_4h["close"].values[-80:]))
        mu, sigma = float(np.mean(rets)), float(np.std(rets))
        rng = np.random.default_rng(int(abs(signal_price) * 100) % 10_000_007)
        sims = np.array([signal_price * np.exp(np.cumsum(rng.normal(mu, sigma, 2))) for _ in range(24)])
        mean_path = np.mean(sims, axis=0)

        score, reasons, risks, higher = calculate_signal_score(
            multi_nds, rsi, funding, vol_ratio, geo["bias"],
            macd_hist, geo, regime_info, tf_align, btc_bias, is_alt, session,
            stop_hunt=stop_hunt, harmonic=harmonic, corrective=corrective,
        )
        # نقدینگی: نزدیک BSL در بایاس نزولی / نزدیک SSL در بایاس صعودی
        if liquidity and liquidity.get("ok"):
            if higher == "نزولی" and liquidity.get("bias_hint") == "near_bsl_sweep":
                score = min(100, score + 4)
                reasons.append("نزدیک جاروب BSL (هم‌راستا با نزولی)")
            elif higher == "صعودی" and liquidity.get("bias_hint") == "near_ssl_sweep":
                score = min(100, score + 4)
                reasons.append("نزدیک جاروب SSL (هم‌راستا با صعودی)")
            elif liquidity.get("nearest_bsl"):
                reasons.append(f"BSL پیش‌رو: {pfmt(liquidity['nearest_bsl'])}")
            if liquidity.get("nearest_ssl"):
                reasons.append(f"SSL پیش‌رو: {pfmt(liquidity['nearest_ssl'])}")
        # مستطیل ادامه
        if rectangle and rectangle.get("ok"):
            if rectangle.get("state") == "breakout_up" and higher == "صعودی":
                score = min(100, score + 5)
                reasons.append(rectangle.get("note") or "شکست مستطیل صعودی")
                if rectangle.get("retest"):
                    score = min(100, score + 2)
                    reasons.append("ریتست مستطیل تأیید شد")
            elif rectangle.get("state") == "breakout_down" and higher == "نزولی":
                score = min(100, score + 5)
                reasons.append(rectangle.get("note") or "شکست مستطیل نزولی")
                if rectangle.get("retest"):
                    score = min(100, score + 2)
                    reasons.append("ریتست مستطیل تأیید شد")
            elif rectangle.get("state") == "forming":
                reasons.append(rectangle.get("note") or "مستطیل در حال تشکیل")
        # Wick Rejection
        if wick_rej and wick_rej.get("ok"):
            if wick_rej.get("side") == "bullish" and higher == "صعودی":
                score = min(100, score + 4)
                reasons.append(wick_rej.get("note"))
            elif wick_rej.get("side") == "bearish" and higher == "نزولی":
                score = min(100, score + 4)
                reasons.append(wick_rej.get("note"))
            else:
                reasons.append(wick_rej.get("note") or "Wick Rejection")
        # Wyckoff
        if wyckoff and wyckoff.get("ok"):
            ph = wyckoff.get("phase")
            if ph in ("accumulation", "re_accumulation", "markup") and higher == "صعودی":
                score = min(100, score + 3)
                reasons.append(wyckoff.get("note"))
            elif ph in ("distribution", "re_distribution", "markdown") and higher == "نزولی":
                score = min(100, score + 3)
                reasons.append(wyckoff.get("note"))
            else:
                reasons.append(wyckoff.get("note") or ph)
        if dist_struct and dist_struct.get("ok"):
            if higher == "نزولی":
                score = min(100, score + 4)
            reasons.append(dist_struct.get("note"))
        if fvg_ctx and fvg_ctx.get("ok"):
            if fvg_ctx.get("direction") == higher:
                score = min(100, score + 3)
            reasons.append(fvg_ctx.get("note"))
        if spring_ctx and spring_ctx.get("ok"):
            if spring_ctx.get("direction") == higher:
                score = min(100, score + 4)
            reasons.append(spring_ctx.get("note"))
        if hs_ctx and hs_ctx.get("ok"):
            if hs_ctx.get("direction") == higher:
                score = min(100, score + 4)
            reasons.append(hs_ctx.get("note"))
        if power_ctx and power_ctx.get("ok"):
            if power_ctx.get("bias") == higher:
                score = min(100, score + 2)
            reasons.append(power_ctx.get("note"))
        if vol_profile and vol_profile.get("ok"):
            if vol_profile.get("bias") in ("صعودی", "نزولی") and vol_profile.get("bias") == higher:
                score = min(100, score + 3)
            elif vol_profile.get("shape") == "D-Shape" and higher in ("صعودی", "نزولی"):
                score = max(0, score - 2)  # بالانس → احتیاط
            reasons.append(vol_profile.get("note"))
        if ma_strength and ma_strength.get("ok"):
            if ma_strength.get("bias") == higher:
                score = min(100, score + (4 if "قوی" in (ma_strength.get("state") or "") else 2))
            reasons.append(ma_strength.get("note"))
        if tl_break and tl_break.get("ok"):
            if tl_break.get("direction") == higher:
                score = min(100, score + (5 if tl_break.get("risk") == "پایین" else 3))
            reasons.append(tl_break.get("note"))
        # Retest patterns (پرچم/وج/مثلث)
        if retest_pat and retest_pat.get("ok"):
            if retest_pat.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 5)
                reasons.append(retest_pat.get("note"))
            elif retest_pat.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 5)
                reasons.append(retest_pat.get("note"))
            else:
                reasons.append(retest_pat.get("note") or retest_pat.get("pattern"))
        # Wolfe hint
        if wolfe and wolfe.get("ok"):
            if wolfe.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 3)
                reasons.append(wolfe.get("note"))
            elif wolfe.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 3)
                reasons.append(wolfe.get("note"))
            else:
                reasons.append(wolfe.get("note") or "Wolfe")
        # Order Block قدرت
        for o in obs:
            if o.get("strength") == "strong":
                if o.get("type") == "bullish_ob" and higher == "صعودی":
                    score = min(100, score + 3)
                    reasons.append(o.get("note") or "Demand OB +++")
                elif o.get("type") == "bearish_ob" and higher == "نزولی":
                    score = min(100, score + 3)
                    reasons.append(o.get("note") or "Supply OB +++")
            elif o.get("strength") == "weak":
                risks.append(f"OB ضعیف {o.get('stars', '+')} — ترجیح اجتناب")
        # واگرایی مخفی (ادامه روند)
        if hidden_div and hidden_div.get("ok"):
            if hidden_div.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 6)
                reasons.append(hidden_div.get("note"))
            elif hidden_div.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 6)
                reasons.append(hidden_div.get("note"))
            else:
                reasons.append(hidden_div.get("note") or "Hidden Div")
        elif hidden_div and hidden_div.get("regular"):
            risks.append(hidden_div["regular"])
        # BOS / CHoCH
        if bos_choch and bos_choch.get("ok"):
            ev = bos_choch.get("event")
            if bos_choch.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + (5 if ev == "BOS" else 4 if ev == "CHoCH" else 2))
                reasons.append(bos_choch.get("note"))
            elif bos_choch.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + (5 if ev == "BOS" else 4 if ev == "CHoCH" else 2))
                reasons.append(bos_choch.get("note"))
            else:
                reasons.append(bos_choch.get("note") or ev)
        # تریگر PA
        if pa_trigger and pa_trigger.get("ok"):
            if pa_trigger.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 3)
                reasons.append(pa_trigger.get("note"))
            elif pa_trigger.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 3)
                reasons.append(pa_trigger.get("note"))
            else:
                reasons.append(pa_trigger.get("note") or pa_trigger.get("pattern"))
        # RBR/DBR + حجم
        if rbr and rbr.get("ok"):
            if rbr.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 5)
                reasons.append(rbr.get("note"))
            elif rbr.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 5)
                reasons.append(rbr.get("note"))
            else:
                reasons.append(rbr.get("note") or rbr.get("pattern"))
        if ma_note:
            reasons.append(f"MA: {ma_note}")
        # Fake Breakout
        if fake_bo and fake_bo.get("ok"):
            if fake_bo.get("type") == "fake_down" and higher == "صعودی":
                score = min(100, score + 5)
                reasons.append(fake_bo.get("note"))
            elif fake_bo.get("type") == "fake_up" and higher == "نزولی":
                score = min(100, score + 5)
                reasons.append(fake_bo.get("note"))
            else:
                reasons.append(fake_bo.get("note") or "Fake BO")
        # EMA trend alignment
        if ema_align and ema_align.get("ok"):
            if ema_align.get("bias") == higher:
                score = min(100, score + 3)
                reasons.append(ema_align.get("note"))
            elif ema_align.get("bias") in ("صعودی", "نزولی") and higher in ("صعودی", "نزولی") and ema_align.get("bias") != higher:
                score = max(0, score - 2)
                risks.append(f"EMA خلاف بایاس: {ema_align.get('note')}")
            else:
                reasons.append(ema_align.get("note") or "EMA")
        # Parabolic SAR
        if psar and psar.get("ok"):
            if psar.get("side") == "bullish" and higher == "صعودی":
                score = min(100, score + 2)
                reasons.append(psar.get("note"))
            elif psar.get("side") == "bearish" and higher == "نزولی":
                score = min(100, score + 2)
                reasons.append(psar.get("note"))
            elif psar.get("side") == "bullish" and higher == "نزولی":
                risks.append(psar.get("note") or "PSAR خلاف")
            elif psar.get("side") == "bearish" and higher == "صعودی":
                risks.append(psar.get("note") or "PSAR خلاف")
        # Demand/Supply قدرت
        for z in (demand_zones or [])[-3:]:
            if z.get("note"):
                reasons.append(z["note"])
        # Breaker Block
        if breaker and breaker.get("ok"):
            if breaker.get("type") == "bullish_breaker" and higher == "صعودی":
                score = min(100, score + 5)
                reasons.append(breaker.get("note"))
            elif breaker.get("type") == "bearish_breaker" and higher == "نزولی":
                score = min(100, score + 5)
                reasons.append(breaker.get("note"))
            else:
                reasons.append(breaker.get("note") or "Breaker")
        # Gap
        if gaps and gaps.get("ok"):
            reasons.append(gaps.get("note") or "Gap")
        # Volume Delta (تقریب footprint)
        if vdelta and vdelta.get("ok"):
            if vdelta.get("bias") == higher:
                score = min(100, score + 3)
                reasons.append(vdelta.get("note"))
            elif vdelta.get("bias") in ("صعودی", "نزولی") and higher in ("صعودی", "نزولی") and vdelta.get("bias") != higher:
                score = max(0, score - 2)
                risks.append(f"Delta خلاف: {vdelta.get('note')}")
            else:
                reasons.append(vdelta.get("note") or "Delta")
        # CCI
        if cci_ctx and cci_ctx.get("ok"):
            if cci_ctx.get("bias") == higher:
                score = min(100, score + 3)
                reasons.append(cci_ctx.get("note"))
            elif cci_ctx.get("bias") in ("صعودی", "نزولی") and higher in ("صعودی", "نزولی") and cci_ctx.get("bias") != higher:
                score = max(0, score - 2)
                risks.append(f"CCI خلاف: {cci_ctx.get('note')}")
            else:
                reasons.append(cci_ctx.get("note") or "CCI")
        # Double Bottom / Top — تأیید روند جدید
        if dbl and dbl.get("ok"):
            if dbl.get("direction") == "bullish" and higher == "صعودی":
                score = min(100, score + 6)
                reasons.append(dbl.get("note"))
            elif dbl.get("direction") == "bearish" and higher == "نزولی":
                score = min(100, score + 6)
                reasons.append(dbl.get("note"))
            else:
                reasons.append(dbl.get("note") or "Double pattern")

        onchain = None
        if symbol in ("BTCUSDT", "BTCUSD", "BTC"):
            onchain = get_btc_onchain_realized(live_price=price)
            if onchain and onchain.get("ok"):
                if onchain.get("sth_mvrv") is not None and onchain["sth_mvrv"] < 0.92:
                    risks.append(f"STH MVRV {onchain['sth_mvrv']}")
                    score = max(0, score - 3)
                if onchain.get("lth_mvrv") is not None and onchain["lth_mvrv"] < 1.02:
                    score = min(100, score + 4)
                if onchain.get("lth_mvrv") is not None and onchain["lth_mvrv"] > 2.8:
                    score = max(0, score - 5)

        direction, signal, is_strong, locked = None, "⚪️ صبر", False, False
        entry = sl = tp = None
        lock = get_signal_lock(uid, symbol)

        if lock and lock.get("direction") in ("LONG", "SHORT"):
            locked_dir = lock["direction"]
            invalidated = (locked_dir == "LONG" and price <= float(lock["sl"])) or (locked_dir == "SHORT" and price >= float(lock["sl"]))
            if not invalidated:
                direction, signal, is_strong, locked = locked_dir, f"{'🟢 LONG' if locked_dir == 'LONG' else '🔴 SHORT'} (قفل)", True, True
                entry, sl, tp = float(lock["entry"]), float(lock["sl"]), float(lock["tp"])
                reasons.insert(0, "قفل ۳س")
            else:
                clear_signal_lock(uid, symbol)
                clear_pullback_zone(uid, symbol)

        # شورای تحلیل (قبل از صدور سیگنال قطعی)
        council = run_analysis_council(
            geo=geo, bos_choch=bos_choch, stop_hunt=stop_hunt, liquidity=liquidity,
            regime_info=regime_info, vol_ratio=vol_ratio, rsi=rsi, macd_hist=macd_hist,
            hidden_div=hidden_div, fib_ctx=fib_ctx, pitchfork=pitchfork, rbr=rbr,
            pa_trigger=pa_trigger, session=session, btc_bias=btc_bias, onchain=onchain,
            higher_bias=higher, score=score, open_pos=bool(open_pos), is_alt=is_alt,
            hyperdash=hd_ctx,
        )

        if not locked:
            allow = geo.get("trade_allowed") and higher in ("صعودی", "نزولی") and score >= min_score_now
            if session["quality"] == "low" and score < min_score_now + 2:
                allow = False
                risks.append("سشن کم‌نقدینگی")
            if allow and higher == "صعودی" and tf_align.get("align_long_ok"):
                if is_alt and btc_bias and btc_bias.get("bias") == "نزولی" and score < ALT_BTC_BLOCK_SCORE:
                    risks.append("لانگ آلت بلاک")
                elif regime_info.get("regime") == "رنج" and vol_ratio < 1.15:
                    risks.append("رنج+حجم ضعیف")
                else:
                    direction, signal, is_strong = "LONG", "🟢 LONG", True
            elif allow and higher == "نزولی" and tf_align.get("align_short_ok"):
                if regime_info.get("regime") == "رنج" and vol_ratio < 1.15:
                    risks.append("رنج+حجم ضعیف")
                else:
                    direction, signal, is_strong = "SHORT", "🔴 SHORT", True
            else:
                if not geo.get("trade_allowed"):
                    risks.append(geo.get("reason") or "NDS")
                elif score < min_score_now:
                    risks.append(f"امتیاز {score} < {min_score_now}")

            # Risk Gate شورا — وتو سیگنال قطعی (قفل قبلی دست نخورده)
            if is_strong and direction:
                if not council.get("gate_ok"):
                    is_strong = False
                    signal = f"⚪️ صبر (وتوی شورا)"
                    for gr in (council.get("gate_reasons") or [])[:3]:
                        risks.append(f"شورا: {gr}")
                    direction = None
                elif council.get("consensus") in ("LONG", "SHORT") and council["consensus"] != direction:
                    is_strong = False
                    signal = "⚪️ صبر (عدم‌اجماع شورا)"
                    risks.append(f"شورا={council['consensus']} ≠ سیگنال اولیه")
                    direction = None

            if direction:
                # دقت ورود بر اساس اندازه قیمت
                if abs(price) >= 100:
                    entry = round(price, 1)
                elif abs(price) >= 10:
                    entry = round(price, 2)
                else:
                    entry = round(price, 4)
                hunt_ext = None
                if stop_hunt and stop_hunt.get("ok"):
                    if direction == "LONG" and stop_hunt.get("type") == "bullish_sweep":
                        hunt_ext = stop_hunt.get("extreme")
                    elif direction == "SHORT" and stop_hunt.get("type") == "bearish_sweep":
                        hunt_ext = stop_hunt.get("extreme")
                # تارگت هارمونیک در صورت هم‌راستایی
                harm_tp = None
                if harmonic and harmonic.get("ok") and harmonic.get("targets"):
                    if direction == "LONG":
                        cands = [t for t in harmonic["targets"] if t > entry]
                        if cands:
                            harm_tp = min(cands)
                    else:
                        cands = [t for t in harmonic["targets"] if t < entry]
                        if cands:
                            harm_tp = max(cands)
                tp_hint_use = geo.get("tp_hint")
                if harm_tp is not None:
                    tp_hint_use = harm_tp if tp_hint_use is None else (
                        max(tp_hint_use, harm_tp) if direction == "LONG" else min(tp_hint_use, harm_tp)
                    )
                sl, tp = calculate_dollar_sl_tp(
                    entry, direction, atr, margin, lev, RISK_PER_TRADE,
                    structure_low=geo.get("last_low"), structure_high=geo.get("last_high"),
                    sl_hint=geo.get("sl_hint"), tp_hint=tp_hint_use, min_rr=MIN_RR,
                    hunt_extreme=hunt_ext,
                )
                set_signal_lock(uid, symbol, direction, entry, sl, tp, score, geo.get("reason") or "", session["name"], candle_close_ts)
                zlo, zhi = compute_pullback_zone(direction, entry, atr, geo, price)
                set_pullback_zone(uid, symbol, direction, zlo, zhi, entry, sl, tp, score)
            else:
                if abs(price) >= 100:
                    entry = round(price, 1)
                elif abs(price) >= 10:
                    entry = round(price, 2)
                else:
                    entry = round(price, 4)
                sl = round(price - atr * 1.6, 4 if abs(price) < 10 else 2 if abs(price) < 100 else 1)
                tp = round(price + atr * 1.6 * MIN_RR, 4 if abs(price) < 10 else 2 if abs(price) < 100 else 1)

        # Pre-Alert دستی در /predict فقط اگر صریحاً فعال باشد (پیش‌فرض خاموش)
        pre_sent = False
        if (PRE_ALERT_AUTO_ENABLED and not is_strong and not open_pos
                and score >= PRE_ALERT_SCORE_MIN and score < min_score_now
                and can_send_pre_alert(uid, symbol)):
            note = f"امتیاز {score} نزدیک آستانه {min_score_now}"
            mark_pre_alert(uid, symbol, score, note)
            pre_sent = True
            try:
                await update.message.reply_text(
                    f"🔔 <b>Pre-Alert</b>\n"
                    f"<code>{esc(symbol)}</code> | امتیاز <code>{score}</code> / آستانه <code>{min_score_now}</code>\n"
                    f"{esc(note)}\n"
                    f"هنوز ورود مجاز نیست.",
                    parse_mode="HTML",
                )
            except Exception:
                pass

        risk_usd = abs(entry - sl) / entry * margin * lev if entry and sl else 0
        reward_usd = abs(tp - entry) / entry * margin * lev if entry and tp else 0
        rr = reward_usd / risk_usd if risk_usd > 0 else 0
        fibs = _fibs_early
        fib_ctx = fib_retracement_context(signal_price, fibs)
        if fib_ctx:
            if fib_ctx.get("level") in ("0.382", "0.5") and higher == "صعودی":
                reasons.append(fib_ctx["note"])
            elif fib_ctx.get("level") in ("0.382", "0.5") and higher == "نزولی":
                reasons.append(fib_ctx["note"])
            elif fib_ctx.get("level") in ("0.618", "0.786", "1.0"):
                risks.append(fib_ctx["note"])
        if pitchfork and pitchfork.get("ok"):
            reasons.append(f"Pitchfork میانه {pfmt(pitchfork['median'])}")

        pb_zone = None
        if is_strong and direction:
            z = get_pullback_zone(uid, symbol)
            if z:
                pb_zone = (float(z["zone_low"]), float(z["zone_high"]))

        # نمودار اصلی تحلیل
        buf = create_pro_chart(
            df_4h, f"{symbol} | 4H closed | {higher}",
            fibs=fibs,
            entry=entry if is_strong else None,
            sl=sl if is_strong else None,
            tp=tp if is_strong else None,
            sims=sims, mean_path=mean_path,
            level_864=geo.get("level_864"),
            pullback_zone=pb_zone,
            max_bars=100,
        )

        q = "🟢" if session["quality"] == "high" else "🟡" if session["quality"] == "medium" else "🔴"
        nds_note = ""
        if geo.get("bias") == "صعودی" and not geo.get("trade_allowed"):
            nds_note = "ساختار محلی صعودی ولی تریگر ۱۲۳/۸۶٫۴٪ ناقص"
        elif geo.get("bias") == "نزولی" and not geo.get("trade_allowed"):
            nds_note = "ساختار محلی نزولی ولی تریگر ۱۲۳/۸۶٫۴٪ ناقص"
        elif geo.get("trade_allowed"):
            nds_note = geo.get("reason") or "تریگر کامل"

        if is_strong and direction:
            caption = clip_caption(
                f"📋 <b>{esc(symbol)}</b> | {now_utc}\n"
                f"{q} {esc(session['name'])} | ۴H بسته close <code>{pfmt(signal_price)}</code>\n"
                f"سیگنال: <b>{signal}</b> | امتیاز <code>{score}</code>/{min_score_now}\n"
                f"ورود <code>{pfmt(entry)}</code> | SL <code>{pfmt(sl)}</code> | TP <code>{pfmt(tp)}</code>\n"
                f"R:R 1:{rr:.1f} | NDS {esc(higher)}\n"
                f"📍 منطقه پولبک فعال — ⛔ ورود خودکار نیست"
            )
        else:
            caption = clip_caption(
                f"📋 <b>{esc(symbol)}</b> | {now_utc}\n"
                f"{q} {esc(session['name'])} | ۴H بسته close <code>{pfmt(signal_price)}</code>\n"
                f"سیگنال: <b>{signal}</b> | امتیاز <code>{score}</code>/{min_score_now}\n"
                f"NDS محلی: <b>{esc(geo.get('bias'))}</b> | بالاتر: <b>{esc(higher)}</b>\n"
                f"{esc(nds_note)}\n"
                f"⛔ ورود مجاز نیست"
            )
        await update.message.reply_photo(photo=buf, caption=caption, parse_mode="HTML")

        # ---------- نمودار جداگانه فقط برای سیگنال قطعی ----------
        if is_strong and direction and entry is not None and sl is not None and tp is not None:
            try:
                entry_buf = create_entry_signal_chart(
                    df_4h, symbol, direction, entry, sl, tp,
                    fibs=fibs, level_864=geo.get("level_864"),
                    pullback_zone=pb_zone, max_bars=80,
                )
                entry_caption = clip_caption(
                    f"🎯 <b>نمودار سیگنال قطعی | {esc(symbol)} | 4H</b>\n"
                    f"{'🟢 LONG' if direction == 'LONG' else '🔴 SHORT'}\n"
                    f"ENTRY <code>{pfmt(entry)}</code>\n"
                    f"SL <code>{pfmt(sl)}</code>  |  TP <code>{pfmt(tp)}</code>\n"
                    f"R:R 1:{rr:.1f} | امتیاز {score}\n"
                    f"EMA20 · EMA50 · ATR · فیبو نزدیک\n"
                    f"⛔ ورود خودکار نیست — سفارش روی XT.com با خودت"
                )
                await update.message.reply_photo(photo=entry_buf, caption=entry_caption, parse_mode="HTML")
            except Exception as e:
                print("Entry chart error:", e)

        detail1 = (
            f"<b>NDS</b>\n• مجوز {'✅' if geo.get('trade_allowed') else '❌'} | {esc(geo.get('reason'))}\n"
            f"• مقاومت <code>{pfmt(geo.get('last_high'))}</code> | حمایت <code>{pfmt(geo.get('last_low'))}</code>\n\n"
            + format_levels_block(
                signal_price, df_4h, fibs, geo,
                stop_hunt=stop_hunt, harmonic=harmonic, eq_levels=eq_levels,
                corrective=corrective, liquidity=liquidity,
                rectangle=rectangle, wick_rej=wick_rej,
                demand_zones=demand_zones, wyckoff=wyckoff,
                pitchfork=pitchfork, fib_ctx=fib_ctx,
            )
        )
        if is_strong and pb_zone:
            detail1 += (
                f"\n\n📍 <b>منطقه ورود ترجیحی (پولبک)</b>\n"
                f"• <code>{pfmt(pb_zone[0])}</code> – <code>{pfmt(pb_zone[1])}</code>\n"
                f"• وقتی قیمت وارد این بازه شد نوتیف می‌گیری."
            )
        elif not is_strong:
            detail1 += (
                f"\n\n📌 <b>سطوح فرضی (ورود مجاز نیست)</b>\n"
                f"• فرضی Entry <code>{pfmt(entry)}</code> | SL <code>{pfmt(sl)}</code> | TP <code>{pfmt(tp)}</code>"
            )
        await update.message.reply_text(detail1, parse_mode="HTML")

        detail2 = (
            f"<b>فیلتر</b>\n"
            f"• رژیم {esc(regime_info.get('regime'))} | ATR {regime_info.get('atr_pct')}% | Vol {regime_info.get('vol_ratio')}x\n"
            f"• TF ↑{tf_align['bull']} ↓{tf_align['bear']} بالاتر {esc(tf_align['higher_bias'])}\n"
        )
        if is_alt and btc_bias:
            detail2 += f"• BTC {esc(btc_bias.get('bias'))}\n"
        if funding is not None:
            detail2 += f"• فاندینگ <code>{funding:.4f}%</code>"
            if funding_info.get("source"):
                detail2 += f" ({esc(funding_info['source'])})"
            detail2 += "\n"
        detail2 += f"📡 {format_price_sources(multi)}"
        try:
            detail2 += "\n\n" + format_hyperdash_html(hd_ctx)
        except Exception:
            pass
        if onchain and onchain.get("ok"):
            detail2 += "\n\n" + format_onchain_html(onchain)
        if obs:
            detail2 += "\n\n<b>Order Block (قدرت)</b>\n" + "\n".join(
                [
                    f"• {'↑Demand' if o['type']=='bullish_ob' else '↓Supply'} "
                    f"{esc(o.get('stars', '+'))} "
                    f"<code>{pfmt(o['low'])}</code>–<code>{pfmt(o['high'])}</code>"
                    + (f" | ضعیف—اجتناب" if o.get("strength") == "weak" else "")
                    for o in obs
                ]
            )
        if breaker and breaker.get("ok"):
            detail2 += f"\n\n🧱 <b>Breaker Block</b>: {esc(breaker.get('note'))}"
        if gaps and gaps.get("ok"):
            detail2 += f"\n📭 <b>Gap</b>: {esc(gaps.get('note'))}"
        if vdelta and vdelta.get("ok"):
            detail2 += f"\n📈 <b>Volume Delta</b>: {esc(vdelta.get('note'))}"
        if cci_ctx and cci_ctx.get("ok"):
            detail2 += f"\n📊 <b>CCI</b>: {esc(cci_ctx.get('note'))}"
        if dbl and dbl.get("ok"):
            detail2 += f"\n🔁 <b>روند جدید</b>: {esc(dbl.get('note'))}"
        if hidden_div and (hidden_div.get("ok") or hidden_div.get("note")):
            detail2 += f"\n\n📉 <b>واگرایی</b>: {esc(hidden_div.get('note'))}"
        if bos_choch and bos_choch.get("ok"):
            detail2 += f"\n🏗 <b>BOS/CHoCH</b>: {esc(bos_choch.get('note'))}"
        if pa_trigger and pa_trigger.get("ok"):
            detail2 += f"\n🕯 <b>تریگر PA</b>: {esc(pa_trigger.get('note'))}"
        if retest_pat and retest_pat.get("ok"):
            detail2 += f"\n📐 <b>ریتست</b>: {esc(retest_pat.get('note'))}"
        if wolfe and wolfe.get("ok"):
            detail2 += f"\n🌊 <b>Wolfe</b>: {esc(wolfe.get('note'))}"
        if rbr and rbr.get("ok"):
            detail2 += f"\n📦 <b>RBR/DBR</b>: {esc(rbr.get('note'))}"
        if ma_note:
            detail2 += f"\n📏 <b>MA</b>: {esc(ma_note)}"
        await update.message.reply_text(detail2, parse_mode="HTML")

        # مونت‌کارلو در متن پاسخ
        try:
            mc_txt = format_monte_carlo_block(signal_price, mean_path, sims, tf_label="۴–۸H روی ۴H")
            await update.message.reply_text(mc_txt, parse_mode="HTML")
        except Exception:
            pass

        reason_text = "📌 <b>دلیل</b>\n" + "\n".join([f"• {esc(r)}" for r in reasons[:12]])
        reason_text += "\n\n⚠️ <b>ریسک</b>\n" + ("\n".join([f"• {esc(r)}" for r in risks[:10]]) if risks else "• —")
        await update.message.reply_text(reason_text, parse_mode="HTML")

        try:
            await update.message.reply_text(format_council_html(council), parse_mode="HTML")
        except Exception as e:
            print("council msg:", e)

        # خلاصه رأی‌ها برای آمار
        votes_summary = {
            v["name"]: v["vote"] for v in (council.get("votes") or [])
        } if council else {}
        council_meta = {
            "consensus": (council or {}).get("consensus"),
            "gate_ok": (council or {}).get("gate_ok"),
            "score": score,
            "long_pct": (council or {}).get("long_pct"),
            "short_pct": (council or {}).get("short_pct"),
            "votes_summary": votes_summary,
            "session": (session or {}).get("name"),
        }

        if is_strong and direction and not open_pos:
            pend = {
                "symbol": symbol, "direction": direction, "entry": entry, "sl": sl, "tp": tp,
                "candle_close_ts": candle_close_ts, "meta": council_meta,
            }
            set_pending_signal(uid, pend)
            record_council_event(uid, {
                "type": "signal",
                "symbol": symbol,
                "direction": direction,
                "score": score,
                "consensus": council_meta.get("consensus"),
                "gate_ok": True,
                "votes_summary": votes_summary,
            })
            if candle_close_ts and not was_notified(uid, symbol, candle_close_ts):
                mark_notified(uid, symbol, candle_close_ts)
            ztxt = ""
            if pb_zone:
                ztxt = f"\n📍 منطقه پولبک: <code>{pfmt(pb_zone[0])}</code>–<code>{pfmt(pb_zone[1])}</code>\n(وقتی قیمت رسید نوتیف جدا می‌آید)"
            await update.message.reply_text(
                f"🔔 نوتیف سیگنال (۴H بسته)\n{esc(direction)} | <code>{esc(symbol)}</code>\n"
                f"ورود {pfmt(entry)} | SL {pfmt(sl)} | TP {pfmt(tp)} | R:R 1:{rr:.1f}"
                f"{ztxt}\n"
                f"⛔ سفارش صرافی خودکار نیست.\n<code>/confirm</code> فقط ثبت ژورنال\n\n"
                f"✅ <b>چک‌لیست قبل ورود</b>\n"
                f"• دلیل واضح؟ (شورا + NDS)\n"
                f"• SL و TP مشخص؟\n"
                f"• ریسک ≤ حد مجاز؟\n"
                f"• پوزیشن دیگر باز نیست؟\n"
                f"• سشن مناسب است؟",
                parse_mode="HTML",
            )
        elif open_pos:
            await update.message.reply_text("ℹ️ پوزیشن باز — فقط تحلیل.")
        else:
            # وتو / صبر — برای آمار شورا
            try:
                record_council_event(uid, {
                    "type": "veto_or_wait",
                    "symbol": symbol,
                    "direction": None,
                    "score": score,
                    "consensus": council_meta.get("consensus"),
                    "gate_ok": council_meta.get("gate_ok"),
                    "votes_summary": votes_summary,
                    "risks": (risks or [])[:5],
                })
            except Exception:
                pass
            msg = "⏸ ورود پیشنهادی نیست."
            if pre_sent:
                msg += "\n(Pre-Alert ارسال شد)"
            await update.message.reply_text(msg, parse_mode="HTML")

        # جمع‌بندی مبتدی — همیشه یک پیام جدا
        try:
            beginner_msg = build_beginner_action_card(
                symbol=symbol,
                signal=signal,
                direction=direction,
                is_strong=bool(is_strong and direction),
                score=score,
                min_score=min_score_now,
                entry=entry,
                sl=sl,
                tp=tp,
                rr=rr if is_strong else None,
                higher_bias=higher,
                session=session,
                open_pos=bool(open_pos),
                risks=risks,
                reasons=reasons,
                mode="swing",
            )
            await update.message.reply_text(beginner_msg, parse_mode="HTML")
        except Exception as e:
            print("Beginner card error:", e)

        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ {esc(str(e)[:120])}")

# ===================== SCALP (کوتاه‌مدت 5m/15m/30m) =====================
def normalize_scalp_tf(raw: str) -> str | None:
    if not raw:
        return None
    t = raw.strip().lower().replace(" ", "")
    aliases = {
        "5": "5m", "5m": "5m", "5min": "5m", "۵": "5m", "۵م": "5m",
        "15": "15m", "15m": "15m", "15min": "15m", "۱۵": "15m", "۱۵م": "15m",
        "30": "30m", "30m": "30m", "30min": "30m", "۳۰": "30m", "۳۰م": "30m",
    }
    return aliases.get(t)

async def scalp_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """فرمان اسکالپ: پرسش جفت + TF در [5m,15m,30m]"""
    if not is_private(update):
        return
    uid = update.effective_user.id
    if not check_rate(uid):
        await update.message.reply_text("⏳ صبر کنید.")
        return
    if not is_subscribed(uid) and not is_admin(uid):
        await update.message.reply_text("❌ دسترسی ندارید. /buy")
        return
    ensure_default_watchlist(uid)
    args = context.args or []
    symbol = None
    tf = None
    if len(args) >= 1:
        symbol = args[0].upper().replace("/", "").replace("-", "")
        if not symbol.endswith("USDT") and not symbol.endswith("USD"):
            symbol = symbol + "USDT"
    if len(args) >= 2:
        tf = normalize_scalp_tf(args[1])
    if symbol and tf in SCALP_TF_ALLOWED:
        context.user_data.pop("scalp_wait_symbol", None)
        context.user_data.pop("scalp_wait_tf", None)
        await _run_scalp(update, uid, symbol, tf)
        return
    if not symbol:
        context.user_data["scalp_wait_symbol"] = True
        context.user_data.pop("scalp_wait_tf", None)
        row1 = [InlineKeyboardButton(s, callback_data=f"scalp_sym:{s}") for s in DEFAULT_SYMBOLS[:3]]
        row2 = [InlineKeyboardButton(s, callback_data=f"scalp_sym:{s}") for s in DEFAULT_SYMBOLS[3:]]
        kb = InlineKeyboardMarkup([row1, row2] if row2 else [row1])
        await update.message.reply_text(
            "⚡ <b>اسکالپ کوتاه‌مدت</b>\n"
            "جفت‌ارز را بفرست یا از دکمه‌ها انتخاب کن:\n"
            + " · ".join(f"<code>{s}</code>" for s in DEFAULT_SYMBOLS)
            + "\n\nسلسله‌مراتب ورود:\n"
            "• ۵m ← تحلیل ۱H (+۴H)\n"
            "• ۱۵m ← تحلیل ۴H\n"
            "• ۳۰m ← تحلیل ۴H (+۱H)\n"
            "مثال: <code>/scalp BTCUSDT 15m</code>\n"
            "⛔ ورود خودکار نیست.",
            parse_mode="HTML", reply_markup=kb,
        )
        return
    context.user_data["scalp_symbol"] = symbol
    context.user_data["scalp_wait_tf"] = True
    context.user_data.pop("scalp_wait_symbol", None)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("5m", callback_data=f"scalp_tf:{symbol}:5m"),
         InlineKeyboardButton("15m", callback_data=f"scalp_tf:{symbol}:15m"),
         InlineKeyboardButton("30m", callback_data=f"scalp_tf:{symbol}:30m")],
    ])
    await update.message.reply_text(
        f"جفت: <code>{esc(symbol)}</code>\nتایم‌فریم ورود را انتخاب کن:",
        parse_mode="HTML", reply_markup=kb,
    )

async def scalp_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاسخ متنی وقتی منتظر جفت یا TF هستیم."""
    if not is_private(update) or not update.message or not update.message.text:
        return
    uid = update.effective_user.id
    text = update.message.text.strip()
    if context.user_data.get("scalp_wait_symbol"):
        symbol = text.upper().replace("/", "").replace("-", "")
        if not symbol.endswith("USDT") and not symbol.endswith("USD"):
            symbol = symbol + "USDT"
        if len(symbol) < 5:
            await update.message.reply_text("جفت نامعتبر. مثال: BTCUSDT")
            return
        context.user_data["scalp_wait_symbol"] = False
        context.user_data["scalp_symbol"] = symbol
        context.user_data["scalp_wait_tf"] = True
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("5m", callback_data=f"scalp_tf:{symbol}:5m"),
             InlineKeyboardButton("15m", callback_data=f"scalp_tf:{symbol}:15m"),
             InlineKeyboardButton("30m", callback_data=f"scalp_tf:{symbol}:30m")],
        ])
        await update.message.reply_text(
            f"جفت: <code>{esc(symbol)}</code>\nتایم‌فریم ورود را انتخاب کن:",
            parse_mode="HTML", reply_markup=kb,
        )
        return
    if context.user_data.get("scalp_wait_tf"):
        tf = normalize_scalp_tf(text)
        symbol = context.user_data.get("scalp_symbol")
        if tf not in SCALP_TF_ALLOWED or not symbol:
            await update.message.reply_text("TF باید 5m یا 15m یا 30m باشد.")
            return
        context.user_data.pop("scalp_wait_tf", None)
        context.user_data.pop("scalp_symbol", None)
        await _run_scalp(update, uid, symbol, tf)
        return

async def scalp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    data = q.data or ""
    if data.startswith("scalp_sym:"):
        symbol = data.split(":", 1)[1]
        context.user_data["scalp_symbol"] = symbol
        context.user_data["scalp_wait_tf"] = True
        context.user_data.pop("scalp_wait_symbol", None)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("5m", callback_data=f"scalp_tf:{symbol}:5m"),
             InlineKeyboardButton("15m", callback_data=f"scalp_tf:{symbol}:15m"),
             InlineKeyboardButton("30m", callback_data=f"scalp_tf:{symbol}:30m")],
        ])
        await q.edit_message_text(
            f"جفت: <code>{esc(symbol)}</code>\nتایم‌فریم ورود را انتخاب کن:",
            parse_mode="HTML", reply_markup=kb,
        )
        return
    if data.startswith("scalp_tf:"):
        parts = data.split(":")
        if len(parts) >= 3:
            symbol, tf = parts[1], parts[2]
            context.user_data.pop("scalp_wait_tf", None)
            context.user_data.pop("scalp_symbol", None)
            # پیام موقت
            try:
                await q.edit_message_text(f"⏳ اسکالپ {esc(symbol)} | {esc(tf)} ...")
            except Exception:
                pass
            # ساخت Update-like برای reply
            class _FakeMsg:
                def __init__(self, message):
                    self.message = message
            # از callback message استفاده می‌کنیم
            fake_update = update
            await _run_scalp(fake_update, uid, symbol, tf, from_callback=True)
        return

async def _run_scalp(update: Update, uid: int, symbol: str, tf: str, from_callback: bool = False):
    """تحلیل کوتاه‌مدت روی TF ورود با فیلتر HTF طبق جدول Analysis→Entry."""
    msg = update.effective_message
    if msg is None:
        return
    status = await msg.reply_text(f"⏳ اسکالپ <code>{esc(symbol)}</code> | {esc(tf)} ...", parse_mode="HTML")
    try:
        if tf not in SCALP_TF_ALLOWED:
            await status.edit_text("❌ فقط 5m / 15m / 30m")
            return
        htf_cfg = SCALP_HTF_MAP[tf]
        session = get_market_session()
        margin, lev = 5.0, 8.0

        multi = get_multi_exchange_prices(symbol)
        price = multi.get("consensus") or multi.get("binance")
        if not price:
            await status.edit_text("❌ قیمت دریافت نشد.")
            return
        price = float(price)

        # داده LTF (ورود) — فقط کندل بسته‌شده
        df_raw = fetch_klines(symbol, tf, 180)
        if df_raw is None or len(df_raw) < 60:
            await status.edit_text("❌ داده کافی برای این TF نیست.")
            return
        df = closed_klines(df_raw)
        if df is None or len(df) < 50:
            await status.edit_text("❌ کندل بسته‌شده کافی نیست.")
            return
        df = add_indicators(df)
        signal_price = float(df["close"].iloc[-1])
        candle_close_ts = str(df.index[-1]) if hasattr(df.index[-1], "isoformat") else str(df.iloc[-1].name)

        # HTF filters
        htf_biases = {}
        primary_bias = "خنثی"
        for htf in htf_cfg["filters"]:
            d_htf = fetch_klines(symbol, htf, 120)
            d_c = closed_klines(d_htf) if d_htf is not None else None
            if d_c is not None and len(d_c) >= 40:
                g = analyze_nds_official(d_c, price=float(d_c["close"].iloc[-1]))
                htf_biases[htf] = g.get("bias") or "خنثی"
                if htf == htf_cfg["primary"]:
                    primary_bias = htf_biases[htf]
            else:
                htf_biases[htf] = "—"

        # تحلیل LTF
        geo = analyze_nds_official(df, price=signal_price)
        rsi = float(df["rsi"].iloc[-1]) if "rsi" in df.columns else 50.0
        atr = float(calc_atr(df).iloc[-1] or signal_price * 0.005)
        vol_ratio = float(df["volume"].iloc[-1] / df["volume"].tail(20).mean()) if df["volume"].tail(20).mean() > 0 else 1.0
        macd_hist = float(df["macd_hist"].iloc[-1]) if "macd_hist" in df.columns else None
        funding_info = get_funding_info(symbol)
        funding = funding_info.get("rate")
        regime_info = classify_market_regime(df)
        stop_hunt = detect_stop_hunt(df, lookback=24)
        eq_levels = detect_equal_levels(df, lookback=36, tol_pct=0.15)
        harmonic = detect_harmonic_confluence(df, lookback=50)
        corrective = detect_corrective_wave(df, lookback=40)
        liquidity = detect_liquidity_map(df, df_1d=None, lookback=36)
        rectangle = detect_rectangle_pattern(df, lookback=30)
        wick_rej = detect_wick_rejection(df, lookback=10)
        demand_zones = detect_demand_supply_zones(df, lookback=36)
        wyckoff = detect_wyckoff_phase(df, lookback=40)
        retest_pat = detect_retest_patterns(df, lookback=45)
        wolfe = detect_wolfe_hint(df, lookback=36)
        fibs = calc_fib(df)
        fib_ctx = fib_retracement_context(signal_price, fibs)
        pitchfork = detect_pitchfork(df, lookback=50)
        obs = detect_order_blocks(df)
        hidden_div = detect_hidden_divergence(df, lookback=36)
        bos_choch = detect_bos_choch(df, lookback=36)
        pa_trigger = detect_pa_trigger(df, lookback=8)
        rbr = detect_rbr_dbr_volume(df, lookback=45)
        ma_note = ma200_bias(df, signal_price)
        scalp_ind = scalp_indicator_confluence(df)
        cci_s = cci_signal(df, period=20)

        # امتیاز پایه + هم‌راستایی HTF
        multi_nds = {tf: geo}
        for k, v in htf_biases.items():
            multi_nds[k] = {"bias": v}
        bull_n = sum(1 for b in htf_biases.values() if b == "صعودی")
        bear_n = sum(1 for b in htf_biases.values() if b == "نزولی")
        tf_align = {
            "bull": bull_n,
            "bear": bear_n,
            "higher_bias": primary_bias,
            # برای اسکالپ: هم‌راستایی با primary HTF کافی است
            "align_long_ok": primary_bias == "صعودی" and geo.get("bias") == "صعودی",
            "align_short_ok": primary_bias == "نزولی" and geo.get("bias") == "نزولی",
        }
        score, reasons, risks, higher = calculate_signal_score(
            multi_nds, rsi, funding, vol_ratio, primary_bias or geo.get("bias"),
            macd_hist, geo, regime_info, tf_align, None, symbol not in ("BTCUSDT", "BTC"), session,
            stop_hunt=stop_hunt, harmonic=harmonic, corrective=corrective,
        )
        # فیلتر اجباری HTF برای اسکالپ
        htf_aligned = primary_bias in ("صعودی", "نزولی") and (
            (primary_bias == "صعودی" and geo.get("bias") == "صعودی") or
            (primary_bias == "نزولی" and geo.get("bias") == "نزولی")
        )
        if not htf_aligned:
            risks.append(f"عدم هم‌راستایی با {htf_cfg['label']}: LTF={geo.get('bias')} | HTF={primary_bias}")
            score = min(score, SCALP_MIN_SCORE - 1)

        # اندیکاتورهای اسکالپ (EMA5/9 · VWAP · BB · حجم)
        if scalp_ind and scalp_ind.get("ok"):
            if scalp_ind.get("bias") == primary_bias and primary_bias in ("صعودی", "نزولی"):
                score = min(100, score + int(scalp_ind.get("score_delta") or 0))
            elif scalp_ind.get("bias") in ("صعودی", "نزولی") and primary_bias in ("صعودی", "نزولی") and scalp_ind.get("bias") != primary_bias:
                score = max(0, score - 3)
                risks.append(f"اندیکاتور اسکالپ خلاف HTF: {scalp_ind.get('bias')}")
            for n in (scalp_ind.get("notes") or [])[:4]:
                reasons.append(n)
        if cci_s and cci_s.get("ok"):
            if cci_s.get("bias") == primary_bias:
                score = min(100, score + 2)
            reasons.append(cci_s.get("note") or "CCI")

        # الگوهای شکست/ریتست + Wolfe + OB قوی
        if retest_pat and retest_pat.get("ok"):
            if retest_pat.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + 5)
                reasons.append(retest_pat.get("note"))
            elif retest_pat.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + 5)
                reasons.append(retest_pat.get("note"))
            else:
                reasons.append(retest_pat.get("note") or str(retest_pat.get("pattern")))
        if wolfe and wolfe.get("ok"):
            if wolfe.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + 3)
                reasons.append(wolfe.get("note"))
            elif wolfe.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + 3)
                reasons.append(wolfe.get("note"))
            else:
                reasons.append(wolfe.get("note") or "Wolfe")
        for o in obs:
            if o.get("strength") == "strong":
                if o.get("type") == "bullish_ob" and primary_bias == "صعودی":
                    score = min(100, score + 3)
                    reasons.append(o.get("note") or "Demand OB +++")
                elif o.get("type") == "bearish_ob" and primary_bias == "نزولی":
                    score = min(100, score + 3)
                    reasons.append(o.get("note") or "Supply OB +++")
            elif o.get("strength") == "weak":
                risks.append(f"OB ضعیف {o.get('stars', '+')} — ترجیح اجتناب")
        if hidden_div and hidden_div.get("ok"):
            if hidden_div.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + 6)
                reasons.append(hidden_div.get("note"))
            elif hidden_div.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + 6)
                reasons.append(hidden_div.get("note"))
            else:
                reasons.append(hidden_div.get("note") or "Hidden Div")
        elif hidden_div and hidden_div.get("regular"):
            risks.append(hidden_div["regular"])
        if bos_choch and bos_choch.get("ok"):
            ev = bos_choch.get("event")
            if bos_choch.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + (5 if ev == "BOS" else 4 if ev == "CHoCH" else 2))
                reasons.append(bos_choch.get("note"))
            elif bos_choch.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + (5 if ev == "BOS" else 4 if ev == "CHoCH" else 2))
                reasons.append(bos_choch.get("note"))
            else:
                reasons.append(bos_choch.get("note") or str(ev))
        if pa_trigger and pa_trigger.get("ok"):
            if pa_trigger.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + 3)
                reasons.append(pa_trigger.get("note"))
            elif pa_trigger.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + 3)
                reasons.append(pa_trigger.get("note"))
            else:
                reasons.append(pa_trigger.get("note") or pa_trigger.get("pattern"))
        if rbr and rbr.get("ok"):
            if rbr.get("direction") == "bullish" and primary_bias == "صعودی":
                score = min(100, score + 5)
                reasons.append(rbr.get("note"))
            elif rbr.get("direction") == "bearish" and primary_bias == "نزولی":
                score = min(100, score + 5)
                reasons.append(rbr.get("note"))
            else:
                reasons.append(rbr.get("note") or rbr.get("pattern"))
        if ma_note:
            reasons.append(f"MA: {ma_note}")

        # سشن ضعیف → آستانه بالاتر
        min_score_now = SCALP_MIN_SCORE
        if session.get("quality") == "low":
            min_score_now = SCALP_MIN_SCORE + 6
            risks.append(f"سشن {session['name']} ضعیف — آستانه سخت‌تر")
        elif session.get("quality") == "medium":
            min_score_now = SCALP_MIN_SCORE + 3

        # مونت‌کارلو افق کوتاه (چند کندل همان TF)
        horizon = 6 if tf == "5m" else 5 if tf == "15m" else 4
        rets = np.diff(np.log(df["close"].values[-80:]))
        mu, sigma = float(np.mean(rets)), float(np.std(rets))
        if not np.isfinite(mu):
            mu = 0.0
        if not np.isfinite(sigma) or sigma <= 0:
            sigma = 0.001
        rng = np.random.default_rng(int(abs(signal_price) * 100) % 10_000_007)
        sims = np.array([signal_price * np.exp(np.cumsum(rng.normal(mu, sigma, horizon))) for _ in range(28)])
        mean_path = np.mean(sims, axis=0)

        open_pos = get_open_position(uid)
        direction, signal, is_strong = None, "⚪️ صبر (اسکالپ)", False
        entry = sl = tp = None
        if not open_pos and score >= min_score_now and geo.get("trade_allowed") and htf_aligned:
            if primary_bias == "صعودی" and geo.get("bias") == "صعودی":
                direction, signal, is_strong = "LONG", "🟢 LONG اسکالپ", True
            elif primary_bias == "نزولی" and geo.get("bias") == "نزولی":
                direction, signal, is_strong = "SHORT", "🔴 SHORT اسکالپ", True

        if direction:
            if abs(price) >= 100:
                entry = round(signal_price, 1)
            elif abs(price) >= 10:
                entry = round(signal_price, 2)
            else:
                entry = round(signal_price, 4)
            hunt_ext = None
            if stop_hunt and stop_hunt.get("ok"):
                if direction == "LONG" and stop_hunt.get("type") == "bullish_sweep":
                    hunt_ext = stop_hunt.get("extreme")
                elif direction == "SHORT" and stop_hunt.get("type") == "bearish_sweep":
                    hunt_ext = stop_hunt.get("extreme")
            # تارگت مستطیل / ریتست / Wolfe اگر هم‌راستا
            tp_hint = geo.get("tp_hint")
            if rectangle and rectangle.get("ok") and rectangle.get("target"):
                if direction == "LONG" and rectangle.get("direction") == "bullish":
                    tp_hint = rectangle["target"]
                elif direction == "SHORT" and rectangle.get("direction") == "bearish":
                    tp_hint = rectangle["target"]
            if retest_pat and retest_pat.get("ok") and retest_pat.get("tp"):
                if direction == "LONG" and retest_pat.get("direction") == "bullish":
                    tp_hint = retest_pat["tp"]
                elif direction == "SHORT" and retest_pat.get("direction") == "bearish":
                    tp_hint = retest_pat["tp"]
            if wolfe and wolfe.get("ok") and wolfe.get("target"):
                if direction == "LONG" and wolfe.get("direction") == "bullish":
                    tp_hint = wolfe["target"]
                elif direction == "SHORT" and wolfe.get("direction") == "bearish":
                    tp_hint = wolfe["target"]
            sl, tp = calculate_dollar_sl_tp(
                entry, direction, atr, margin, lev, RISK_PER_TRADE,
                structure_low=geo.get("last_low"), structure_high=geo.get("last_high"),
                sl_hint=geo.get("sl_hint"), tp_hint=tp_hint, min_rr=MIN_RR,
                hunt_extreme=hunt_ext,
            )
            # قفل کوتاه اسکالپ
            set_signal_lock(uid, symbol, direction, entry, sl, tp, score,
                            f"SCALP {tf}", session["name"], candle_close_ts)
        else:
            entry = round(signal_price, 4 if abs(signal_price) < 10 else 2 if abs(signal_price) < 100 else 1)
            sl = round(signal_price - atr * 1.4, 4 if abs(signal_price) < 10 else 2)
            tp = round(signal_price + atr * 1.4 * MIN_RR, 4 if abs(signal_price) < 10 else 2)

        risk_usd = abs(entry - sl) / entry * margin * lev if entry and sl else 0
        reward_usd = abs(tp - entry) / entry * margin * lev if entry and tp else 0
        rr = reward_usd / risk_usd if risk_usd > 0 else 0

        # نمودار
        buf = create_pro_chart(
            df, f"{symbol} | SCALP {tf} closed | HTF {primary_bias}",
            fibs=fibs,
            entry=entry if is_strong else None,
            sl=sl if is_strong else None,
            tp=tp if is_strong else None,
            sims=sims, mean_path=mean_path,
            level_864=geo.get("level_864"),
            max_bars=90,
        )
        q = "🟢" if session["quality"] == "high" else "🟡" if session["quality"] == "medium" else "🔴"
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        caption = clip_caption(
            f"⚡ <b>SCALP {esc(symbol)}</b> | {esc(tf)} | {now_utc}\n"
            f"{q} {esc(session['name'])} | close <code>{pfmt(signal_price)}</code>\n"
            f"سیگنال: <b>{signal}</b> | امتیاز <code>{score}</code>/{min_score_now}\n"
            f"HTF: {esc(htf_cfg['label'])} → <b>{esc(primary_bias)}</b>\n"
            f"{'ورود '+pfmt(entry)+' | SL '+pfmt(sl)+' | TP '+pfmt(tp) if is_strong else '⛔ ورود مجاز نیست'}"
        )
        await msg.reply_photo(photo=buf, caption=caption, parse_mode="HTML")

        if is_strong and direction:
            try:
                entry_buf = create_entry_signal_chart(
                    df, symbol, direction, entry, sl, tp,
                    fibs=fibs, level_864=geo.get("level_864"), max_bars=70,
                )
                await msg.reply_photo(
                    photo=entry_buf,
                    caption=clip_caption(
                        f"🎯 <b>Entry اسکالپ | {esc(symbol)} | {esc(tf)}</b>\n"
                        f"{'🟢 LONG' if direction == 'LONG' else '🔴 SHORT'}\n"
                        f"ENTRY <code>{pfmt(entry)}</code> | SL <code>{pfmt(sl)}</code> | TP <code>{pfmt(tp)}</code>\n"
                        f"R:R 1:{rr:.1f} | ⛔ سفارش خودکار نیست"
                    ),
                    parse_mode="HTML",
                )
            except Exception as e:
                print("scalp entry chart:", e)

        detail1 = (
            f"<b>NDS {esc(tf)}</b>\n"
            f"• مجوز {'✅' if geo.get('trade_allowed') else '❌'} | {esc(geo.get('reason'))}\n"
            f"• مقاومت <code>{pfmt(geo.get('last_high'))}</code> | حمایت <code>{pfmt(geo.get('last_low'))}</code>\n"
            f"• HTF {esc(htf_cfg['label'])}: <b>{esc(primary_bias)}</b>\n"
            + "".join([f"\n• {k}: {esc(v)}" for k, v in htf_biases.items()])
            + "\n\n"
            + format_levels_block(
                signal_price, df, fibs, geo,
                stop_hunt=stop_hunt, harmonic=harmonic, eq_levels=eq_levels,
                corrective=corrective, liquidity=liquidity,
                rectangle=rectangle, wick_rej=wick_rej,
                demand_zones=demand_zones, wyckoff=wyckoff,
                pitchfork=pitchfork, fib_ctx=fib_ctx,
            )
        )
        await msg.reply_text(detail1, parse_mode="HTML")

        detail2 = (
            f"<b>فیلتر اسکالپ</b>\n"
            f"• رژیم {esc(regime_info.get('regime'))} | ATR% {regime_info.get('atr_pct')} | Vol {vol_ratio:.2f}x\n"
            f"• RSI {rsi:.1f} | سشن {esc(session['name'])}\n"
        )
        if funding is not None:
            detail2 += f"• فاندینگ <code>{funding:.4f}%</code>\n"
        detail2 += f"📡 {format_price_sources(multi)}"
        if obs:
            detail2 += "\n\n<b>Order Block (قدرت)</b>\n" + "\n".join(
                [
                    f"• {'↑Demand' if o['type']=='bullish_ob' else '↓Supply'} "
                    f"{esc(o.get('stars', '+'))} "
                    f"<code>{pfmt(o['low'])}</code>–<code>{pfmt(o['high'])}</code>"
                    + (" | ضعیف—اجتناب" if o.get("strength") == "weak" else "")
                    for o in obs
                ]
            )
        if retest_pat and retest_pat.get("ok"):
            detail2 += f"\n\n📐 <b>الگوی ریتست</b>: {esc(retest_pat.get('note'))}"
        if wolfe and wolfe.get("ok"):
            detail2 += f"\n🌊 <b>Wolfe</b>: {esc(wolfe.get('note'))}"
        if hidden_div and (hidden_div.get("ok") or hidden_div.get("note")):
            detail2 += f"\n📉 <b>واگرایی</b>: {esc(hidden_div.get('note'))}"
        if bos_choch and bos_choch.get("ok"):
            detail2 += f"\n🏗 <b>BOS/CHoCH</b>: {esc(bos_choch.get('note'))}"
        if pa_trigger and pa_trigger.get("ok"):
            detail2 += f"\n🕯 <b>تریگر PA</b>: {esc(pa_trigger.get('note'))}"
        if rbr and rbr.get("ok"):
            detail2 += f"\n📦 <b>RBR/DBR</b>: {esc(rbr.get('note'))}"
        if ma_note:
            detail2 += f"\n📏 <b>MA</b>: {esc(ma_note)}"
        await msg.reply_text(detail2, parse_mode="HTML")

        mc_label = {"5m": "~30–60د", "15m": "~1–2س", "30m": "~2–3س"}.get(tf, tf)
        await msg.reply_text(
            format_monte_carlo_block(signal_price, mean_path, sims, tf_label=f"{tf} | افق {mc_label}"),
            parse_mode="HTML",
        )

        reason_text = "📌 <b>دلیل</b>\n" + "\n".join([f"• {esc(r)}" for r in reasons[:12]])
        reason_text += "\n\n⚠️ <b>ریسک</b>\n" + ("\n".join([f"• {esc(r)}" for r in risks[:10]]) if risks else "• —")
        await msg.reply_text(reason_text, parse_mode="HTML")

        # طرح معامله چندسطحی فقط برای سیگنال قطعی
        if is_strong and direction and not open_pos:
            invalid_level = sl
            be_level = entry
            plan = (
                f"📑 <b>طرح معامله اسکالپ | {esc(symbol)} | {esc(tf)}</b>\n\n"
                f"۱) <b>جهت:</b> {signal}\n"
                f"۲) <b>ورود:</b> <code>{pfmt(entry)}</code>\n"
                f"   • ترجیح: نزدیک پولبک جزئی / ریتست سطح شکسته\n"
                f"۳) <b>حد ضرر:</b> <code>{pfmt(sl)}</code>\n"
                f"   • پشت ساختار / نقدینگی جاروب‌شده\n"
                f"۴) <b>حد سود:</b> <code>{pfmt(tp)}</code> (حداقل ۱:{MIN_RR})\n"
                f"۵) <b>مدیریت:</b> نزدیک TP می‌توانی بخشی را ببندی؛ SL را به نقطه سر به سر منتقل کن — بدون امید واهی.\n"
                f"۶) <b>RSI تنها کافی نیست</b>؛ فقط با NDS + ساختار + حجم معنا دارد.\n"
                f"۵) <b>ریسک دلاری تقریبی:</b> <code>{risk_usd:.2f}$</code> | سود تقریبی: <code>{reward_usd:.2f}$</code>\n"
                f"۶) <b>R:R:</b> 1:{rr:.1f}\n\n"
                f"<b>اما و اگرها</b>\n"
                f"• اگر کندل بعدی خلاف جهت، پشت <code>{pfmt(invalid_level)}</code> بسته شد → طرح باطل\n"
                f"• اگر قبل از TP1 ساختار HTF ({esc(primary_bias)}) برگردد → خارج شو / جابه‌جا نکن\n"
                f"• بعد از رسیدن به ~۱R → پیشنهاد انتقال SL به سربه‌سر (<code>{pfmt(be_level)}</code>)\n"
                f"• حجم ضعیف یا سشن {esc(session['name'])} اگر quality=low → سایز را نصف کن\n"
                f"• اسپرد/اسلیپیج XT را در نظر بگیر؛ ورود مارکت عجله‌ای نکن\n\n"
                f"⛔ ربات سفارش ثبت نمی‌کند. فقط طرح است.\n"
                f"<code>/confirm</code> فقط برای ژورنال بعد از ورود دستی."
            )
            await msg.reply_text(plan, parse_mode="HTML")
            await msg.reply_text(
                f"🔔 سیگنال اسکالپ آماده بررسی است.\n"
                f"{esc(direction)} | {esc(symbol)} | {esc(tf)}\n"
                f"قفل تقریبی {SCALP_LOCK_MINUTES} دقیقه\n"
                f"⛔ ورود خودکار نیست.",
                parse_mode="HTML",
            )
        elif open_pos:
            await msg.reply_text("ℹ️ پوزیشن باز داری — فقط تحلیل اسکالپ.")
        else:
            await msg.reply_text("⏸ ورود اسکالپ پیشنهادی نیست.", parse_mode="HTML")

        try:
            beginner_msg = build_beginner_action_card(
                symbol=symbol,
                signal=signal,
                direction=direction,
                is_strong=bool(is_strong and direction),
                score=score,
                min_score=min_score_now,
                entry=entry,
                sl=sl,
                tp=tp,
                rr=rr if is_strong else None,
                higher_bias=primary_bias,
                session=session,
                open_pos=bool(open_pos),
                risks=risks,
                reasons=reasons,
                mode="scalp",
            )
            await msg.reply_text(beginner_msg, parse_mode="HTML")
        except Exception as e:
            print("Beginner scalp card error:", e)

        try:
            await status.delete()
        except Exception:
            pass
    except Exception as e:
        err = str(e)
        # پیام تمیز برای کاربر
        if "align_short_ok" in err or "align_long_ok" in err:
            err = "خطای هم‌راستایی تایم‌فریم — نسخه جدید را دیپلوی کنید"
        await status.edit_text(f"❌ اسکالپ: {esc(err[:120])}")

def main():
    if not BOT_TOKEN:
        print("BOT_TOKEN missing")
        return
    threading.Thread(target=run_web, daemon=True).start()
    application = ApplicationBuilder().token(BOT_TOKEN).build()
    bot_for_monitor = Bot(token=BOT_TOKEN)
    threading.Thread(target=monitor_positions, args=(bot_for_monitor,), daemon=True).start()
    for cmd, handler in [
        ("start", start), ("buy", buy), ("status", status_cmd), ("tools", tools), ("news", news_command),
        ("sessions", sessions_cmd),
        ("onchain", onchain_command), ("predict", predict_command), ("nds", nds_command), ("market", market_command),
        ("scalp", scalp_command), ("short", scalp_command),
        ("alert", alert_cmd), ("alerts", alerts_cmd), ("removealert", removealert_cmd),
        ("log", log_trade), ("performance", performance), ("councilstats", councilstats_cmd),
        ("position", position_cmd), ("close", close_cmd),
        ("confirm", confirm_cmd), ("watch", watch_cmd), ("unwatch", unwatch_cmd), ("watchlist", watchlist_cmd),
        ("adduser", adduser), ("removeuser", removeuser), ("listusers", listusers),
    ]:
        application.add_handler(CommandHandler(cmd, handler))
    application.add_handler(CallbackQueryHandler(symbol_callback, pattern=r"^(predict|nds):"))
    application.add_handler(CallbackQueryHandler(scalp_callback, pattern=r"^scalp_(sym|tf):"))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, scalp_text_handler))
    print(f"Kronos Stable | ADMIN_IDS={ADMIN_IDS} | session levels auto | no auto-entry")
    if not ADMIN_IDS:
        print("WARNING: Set ADMIN_IDS or ADMIN_ID in Render Environment for session alerts")
    application.run_polling()

if __name__ == "__main__":
    main()
