import math
import os
import threading
import time
from datetime import datetime, timedelta, time as dtime
from http.server import BaseHTTPRequestHandler, HTTPServer
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

MSK = ZoneInfo("Europe/Moscow")

# ---- Все личное берется из переменных окружения (Environment на Render) ----
TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
TEXT = os.environ.get("MESSAGE_TEXT", "БУРМАЛДА 10М")
INTERVAL = int(os.environ.get("INTERVAL_MIN", "110")) * 60  # минут между сообщениями

# Точка отсчета: первое сообщение в 22:29 по Москве.
# Дальше бот сам шлет каждые 110 минут (1ч50м): 22:29, 00:19, 02:09, 03:59 и так далее.
FIRST = datetime(2026, 12, 15, 22, 29, tzinfo=MSK).timestamp()

# ---- Сообщения каждый день в одно и то же время (по Москве) ----
# (часы, минуты, текст)
DAILY = [
    (16, 20, "ОБЩАГА 10М"),
    (17, 50, "МАМА ПТИЦА 10М"),
    (19, 20, "ГОРОД VS ДЕРЕВНЯ 10М"),
]

# Расписание считается от якоря FIRST, поэтому файл состояния не нужен.
# Сдвиг командами /plus, /minus, /shift живет, пока бот не перезапустится.
state = {"first": FIRST}


def next_ts():
    now = time.time() + 30
    if now <= state["first"]:
        return state["first"]
    k = math.ceil((now - state["first"]) / INTERVAL)
    return state["first"] + k * INTERVAL


def until_daily(h, m):
    now = datetime.now(MSK)
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    return (t - now).total_seconds()


def fmt(sec):
    sec = max(0, int(sec))
    return f"{sec // 3600}ч {sec % 3600 // 60}м"


def schedule(app):
    for j in app.job_queue.get_jobs_by_name("tick"):
        j.schedule_removal()
    app.job_queue.run_once(tick, max(1, next_ts() - time.time()), name="tick")


async def tick(ctx: ContextTypes.DEFAULT_TYPE):
    await ctx.bot.send_message(CHAT_ID, TEXT)
    schedule(ctx.application)


async def daily(ctx: ContextTypes.DEFAULT_TYPE):
    await ctx.bot.send_message(CHAT_ID, ctx.job.data)


async def shift_by(u: Update, ctx: ContextTypes.DEFAULT_TYPE, minutes: int):
    state["first"] += minutes * 60
    schedule(ctx.application)
    if minutes >= 0:
        what = f"на {minutes}м позже"
    else:
        what = f"на {-minutes}м раньше"
    await u.message.reply_text(
        f"Сдвинул {what}. Следующее через {fmt(next_ts() - time.time())}"
    )


def parse_minutes(ctx: ContextTypes.DEFAULT_TYPE, default=None):
    if not ctx.args:
        return default
    try:
        return abs(int(ctx.args[0]))
    except ValueError:
        return None


async def cmd_plus(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # /plus или /plus 3 (по умолчанию 5 минут позже)
    m = parse_minutes(ctx, default=5)
    if m is None:
        await u.message.reply_text("Пример: /plus или /plus 3")
        return
    await shift_by(u, ctx, m)


async def cmd_minus(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # /minus или /minus 3 (по умолчанию 5 минут раньше)
    m = parse_minutes(ctx, default=5)
    if m is None:
        await u.message.reply_text("Пример: /minus или /minus 3")
        return
    await shift_by(u, ctx, -m)


async def cmd_shift(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # /shift 5 (позже) или /shift -5 (раньше)
    try:
        minutes = int(ctx.args[0])
    except (IndexError, ValueError):
        await u.message.reply_text("Пример: /shift 5 или /shift -5")
        return
    await shift_by(u, ctx, minutes)


async def cmd_status(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lines = [
        f"{TEXT}: каждые {fmt(INTERVAL)}, следующее через {fmt(next_ts() - time.time())}",
        "",
        "Каждый день:",
    ]
    for h, m, text in DAILY:
        lines.append(f"{h:02d}:{m:02d} {text}, через {fmt(until_daily(h, m))}")
    lines += ["", "Сдвиг: /plus, /minus (по 5м) или /plus 3, /shift -2"]
    await u.message.reply_text("\n".join(lines))


async def post_init(app):
    schedule(app)
    for h, m, text in DAILY:
        app.job_queue.run_daily(
            daily, time=dtime(h, m, tzinfo=MSK), data=text, name=f"daily-{h}-{m}"
        )


# ---- Мини-сервер, чтобы Render видел открытый порт и UptimeRobot мог пинговать ----
class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def run_server():
    port = int(os.environ.get("PORT", "10000"))
    HTTPServer(("0.0.0.0", port), Health).serve_forever()


threading.Thread(target=run_server, daemon=True).start()

app = Application.builder().token(TOKEN).post_init(post_init).build()
app.add_handler(CommandHandler("plus", cmd_plus))
app.add_handler(CommandHandler("minus", cmd_minus))
app.add_handler(CommandHandler("shift", cmd_shift))
app.add_handler(CommandHandler("status", cmd_status))
app.run_polling()
