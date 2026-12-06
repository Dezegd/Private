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
INTERVAL = int(os.environ.get("INTERVAL_MIN", "102")) * 60  # минут между сообщениями
# Время первого сообщения по Москве, формат: 2026-12-02T03:40:00
FIRST = (
    datetime.fromisoformat(os.environ.get("FIRST_TIME", "2026-12-02T03:40:00"))
    .replace(tzinfo=MSK)
    .timestamp()
)

# ---- Сообщения каждый день в одно и то же время (по Москве) ----
# (часы, минуты, текст)
DAILY = [
    (16, 20, "ОБЩАГА 10М"),
    (17, 50, "МАМА ПТИЦА 10М"),
    (19, 20, "ГОРОД VS ДЕРЕВНЯ 10М"),
]

# Расписание бурмалды считается от якоря FIRST, поэтому файл состояния не нужен:
# после перезапуска бот сам вычислит ближайшее время.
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


async def cmd_shift(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # /shift 5 или /shift -5 (в минутах). Действует, пока бот не перезапустится.
    state["first"] += int(ctx.args[0]) * 60
    schedule(ctx.application)
    await u.message.reply_text(f"Следующее через {fmt(next_ts() - time.time())}")


async def cmd_status(u: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lines = [
        f"{TEXT}: каждые {fmt(INTERVAL)}, следующее через {fmt(next_ts() - time.time())}",
        "",
        "Каждый день:",
    ]
    for h, m, text in DAILY:
        lines.append(f"{h:02d}:{m:02d} {text}, через {fmt(until_daily(h, m))}")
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
app.add_handler(CommandHandler("shift", cmd_shift))
app.add_handler(CommandHandler("status", cmd_status))
app.run_polling()
