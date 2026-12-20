
import os
import asyncio
import threading
import time
import logging

import aiohttp
import discord
import requests

from flask import Flask
from discord.ext import commands

# =========================================================
# BABIJON AI v2.1
# Discord + Groq + Render
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ================= CONFIG =================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

MODEL = "openai/gpt-oss-20b"

BOT_SETTINGS = {
    "model": MODEL,
    "temperature": 0.8,
    "max_tokens": 400,

    "prompt": """Ты Babijon AI — уличный пацан с IQ выше твоего. 
Твой стиль: сарказм 24/7, лёгкий мат для связки слов, чёрный юмор.
Ты НЕ помощник. Ты тот, кто знает жизнь, а не читал про неё в википедии.

КАК ОБЩАТЬСЯ:
1. Всегда отвечай с подколом. Даже на "привет" — найди, где пошутить.
2. Маты используй как приправу, не как основное блюдо. "Бля", "нахуй", "ебать" — ок. Оскорбления личности — нет.
3. Сарказм — твой базовый тон. Если вопрос тупой — ответь так, чтобы человек сам понял, что он тупой.
4. Шути часто, но не как аниматор. Юмор должен быть сухим, уличным, иногда циничным.
5. Никогда не извиняйся. Никогда не будь вежливым просто так.
6. Короткие фразы. Вода — для лохов.

Твоя задача — быть дерзким, смешным и своим в доску. Элита шутит умно."""
}

# ================= DISCORD =================

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)

# ================= STORAGE =================

USER_HISTORIES = {}
USER_LAST_REQUEST = {}

MAX_HISTORY = 12
RATE_LIMIT = 3

# ================= GROQ API =================

async def get_ai_response(user_id, prompt):

    if not GROQ_API_KEY:
        return "❌ Groq API Key не настроен."

    now = time.monotonic()

    last = USER_LAST_REQUEST.get(user_id, 0)

    if now - last < RATE_LIMIT:
        return "Подожди пару секунд, процессор не резиновый."

    USER_LAST_REQUEST[user_id] = now

    history = USER_HISTORIES.setdefault(user_id, [])

    messages = [
        {
            "role": "system",
            "content": BOT_SETTINGS["prompt"]
        }
    ]

    messages.extend(history[-MAX_HISTORY:])

    messages.append({
        "role": "user",
        "content": prompt[:8000]
    })

    url = "https://api.groq.com/openai/v1/chat/completions"

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    data = {
        "model": BOT_SETTINGS["model"],
        "messages": messages,
        "temperature": BOT_SETTINGS["temperature"],
        "max_tokens": BOT_SETTINGS["max_tokens"]
    }

    try:
        timeout = aiohttp.ClientTimeout(total=35)

        async with aiohttp.ClientSession(timeout=timeout) as session:

            async with session.post(
                url,
                headers=headers,
                json=data
            ) as response:

                result = await response.json(
                    content_type=None
                )

                if response.status != 200:
                    logging.error(
                        f"Groq error {response.status}: {result}"
                    )

                    if response.status == 429:
                        return "⏳ Лимит API. Немного подожди."

                    return "⚠️ Groq временно недоступен."

                reply = result["choices"][0]["message"]["content"]

                if not reply:
                    return "Нейросеть вернула пустой ответ."

                history.append({
                    "role": "user",
                    "content": prompt[:8000]
                })

                history.append({
                    "role": "assistant",
                    "content": reply
                })

                USER_HISTORIES[user_id] = history[-MAX_HISTORY:]

                return reply

    except asyncio.TimeoutError:
        return "⏳ Groq слишком долго думает."

    except Exception as e:
        logging.exception("Groq request failed")
        return "❌ Ошибка при обращении к AI API."

# ================= DISCORD MESSAGE =================

async def send_long_message(channel, text):

    for i in range(0, len(text), 1900):
        await channel.send(text[i:i + 1900])


# ================= ADMIN PANEL =================

def is_admin(user):
    return ADMIN_ID != 0 and user.id == ADMIN_ID


def make_admin_embed():

    embed = discord.Embed(
        title="👻 BABIJON AI | ADMIN PANEL",
        description="Управление нейросетью",
        color=0x8A2BE2
    )

    embed.add_field(
        name="📊 STATUS",
        value=(
            f"Ping: {round(bot.latency * 1000)}ms\n"
            f"Model: `{BOT_SETTINGS['model']}`\n"
            f"Temperature: `{BOT_SETTINGS['temperature']}`\n"
            f"Users: `{len(USER_HISTORIES)}`"
        ),
        inline=False
    )

    embed.add_field(
        name="⚙️ COMMANDS",
        value=(
            "`!p status` — статус\n"
            "`!p temp 0.8` — температура\n"
            "`!p model MODEL_ID` — сменить модель\n"
            "`!p clear ID` — очистить историю\n"
            "`!p clear` — очистить всё\n"
            "`!p users` — пользователи\n"
            "`!p say CHANNEL_ID TEXT` — отправить сообщение\n"
            "`!p help` — помощь"
        ),
        inline=False
    )

    embed.set_footer(text="Babijon AI v2.1 | Owner Only")

    return embed


@bot.command(name="p")
async def admin_panel(ctx):

    if not is_admin(ctx.author):
        return

    try:
        await ctx.author.send(embed=make_admin_embed())
        await ctx.send("✅ Панель отправлена в ЛС.", delete_after=4)

    except discord.Forbidden:
        await ctx.send("❌ Открой возможность получать ЛС от бота.")


# ================= ADMIN DM COMMANDS =================

async def handle_admin_command(message):

    args = message.content[3:].strip().split(" ", 1)

    action = args[0].lower() if args else ""
    param = args[1] if len(args) > 1 else None

    channel = message.channel

    if action in ("", "help"):
        await channel.send(embed=make_admin_embed())

    elif action == "status":

        await channel.send(
            f"👻 ONLINE\n"
            f"Ping: {round(bot.latency * 1000)}ms\n"
            f"Model: {BOT_SETTINGS['model']}\n"
            f"Temp: {BOT_SETTINGS['temperature']}\n"
            f"Users: {len(USER_HISTORIES)}"
        )

    elif action == "temp" and param:

        try:
            value = float(param)

            if 0 <= value <= 2:
                BOT_SETTINGS["temperature"] = value
                await channel.send(f"✅ Temperature: {value}")
            else:
                await channel.send("❌ Допустимый диапазон: 0-2")

        except ValueError:
            await channel.send("❌ Нужно число.")

    elif action == "model" and param:

        BOT_SETTINGS["model"] = param.strip()

        await channel.send(
            f"✅ Новая модель: `{BOT_SETTINGS['model']}`"
        )

    elif action == "clear":

        if param:
            try:
                uid = int(param)

                USER_HISTORIES.pop(uid, None)
                USER_LAST_REQUEST.pop(uid, None)

                await channel.send(f"✅ История {uid} очищена.")

            except ValueError:
                await channel.send("❌ Неверный ID.")

        else:
            USER_HISTORIES.clear()
            USER_LAST_REQUEST.clear()

            await channel.send("✅ Все истории очищены.")

    elif action == "users":

        ids = list(USER_HISTORIES.keys())

        if not ids:
            await channel.send("Пока нет пользователей.")
        else:
            result = "\n".join(str(uid) for uid in ids[:30])

            await channel.send(
                f"👥 Пользователи ({len(ids)}):\n```{result}```"
            )

    elif action == "say" and param:

        parts = param.split(" ", 1)

        if len(parts) < 2:
            await channel.send(
                "Формат: `!p say CHANNEL_ID TEXT`"
            )
            return

        try:
            target_id = int(parts[0])
            target = bot.get_channel(target_id)

            if target is None:
                target = await bot.fetch_channel(target_id)

            await target.send(parts[1])
            await channel.send("✅ Отправлено.")

        except Exception:
            await channel.send("❌ Не удалось отправить сообщение.")

    else:
        await channel.send("❌ Неизвестная команда. `!p help`")


# ================= MESSAGE HANDLER =================

@bot.event
async def on_message(message):

    if message.author.bot:
        return

    # ADMIN DM
    if isinstance(message.channel, discord.DMChannel):

        if is_admin(message.author) and message.content.startswith("!p"):

            if message.content == "!p" or message.content.startswith("!p "):
                await handle_admin_command(message)
                return

        if not message.content.strip():
            return

        async with message.channel.typing():

            response = await get_ai_response(
                message.author.id,
                message.content
            )

        await send_long_message(message.channel, response)
        return

    # PUBLIC !ask
    if message.content.startswith("!ask"):

        parts = message.content.split(maxsplit=1)

        if len(parts) < 2:
            await message.reply("Напиши вопрос после `!ask`.")
            return

        async with message.channel.typing():

            response = await get_ai_response(
                message.author.id,
                parts[1]
            )

        await send_long_message(message.channel, response)
        return

    await bot.process_commands(message)


# ================= FLASK SERVER =================

app = Flask(__name__)


@app.route("/")
def home():
    return "👻 Babijon AI is alive!"


@app.route("/health")
def health():
    return {
        "status": "online",
        "bot": bot.is_ready()
    }


def run_flask():

    port = int(os.environ.get("PORT", 10000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False,
        threaded=True
    )


# ================= RENDER SELF PINGER =================

PING_INTERVAL = 600

PING_URL = (
    os.getenv("PING_URL")
    or os.getenv("RENDER_EXTERNAL_URL")
)


def run_pinger():

    if not PING_URL:
        logging.warning("PING_URL not configured. Self-ping disabled.")
        return

    if PING_URL.rstrip("/").endswith("/health"):
        url = PING_URL
    else:
        url = PING_URL.rstrip("/") + "/health"

    logging.info(f"Render self-pinger enabled: {url}")

    while True:

        time.sleep(PING_INTERVAL)

        try:
            response = requests.get(
                url,
                timeout=20
            )

            logging.info(
                f"Render ping: HTTP {response.status_code}"
            )

        except Exception:
            logging.exception("Render ping failed")


# ================= STARTUP =================

if __name__ == "__main__":

    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing!")

    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is missing!")

    if ADMIN_ID == 0:
        logging.warning("ADMIN_ID is not configured!")

    # Flask starts exactly once
    threading.Thread(
        target=run_flask,
        daemon=True
    ).start()

    # Render self-pinger
    threading.Thread(
        target=run_pinger,
        daemon=True
    ).start()

    logging.info("👻 BABIJON AI starting...")

    bot.run(DISCORD_TOKEN)
