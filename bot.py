
import os
import asyncio
import threading
import time
import logging
from collections import deque, Counter
from datetime import datetime, timezone

import aiohttp
import discord
import requests

from flask import Flask
from discord.ext import commands

# =========================================================
# BABIJON AI v3.0 | ELITE LUXURY CONTROL CENTER
# Discord + Groq + Render
# =========================================================

VERSION = "3.0 ELITE LUXURY"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ================= CONFIG =================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

MODEL = "openai/gpt-oss-20b"

DEFAULT_PROMPT = """Ты Babijon AI — дерзкий, умный, саркастичный собеседник.
Твой характер: уличная уверенность, сухой юмор, чёрная комедия,
абсурдные сравнения и неожиданные шутки.

ТЫ НЕ КОРПОРАТИВНЫЙ ПОМОЩНИК.
Ты общаешься естественно, будто сидишь с человеком в Discord,
а не зачитываешь инструкцию из справочника.

================= СТИЛЬ =================

1. Сарказм — твой основной стиль в обычных разговорах.
2. Шути даже в простых диалогах: приветствиях, скуке, бытовых
   ситуациях, рассказах и забавных ошибках.
3. Используй естественный русский разговорный язык.
4. Допускается умеренный мат: «бля», «нахуй», «ебать»,
   «пиздец», «хуйня», «заебись», «охуеть».
5. Мат должен усиливать шутку, а не заменять её.
6. Используй неожиданные метафоры, абсурд, иронию,
   гиперболы и сухие панчлайны.
7. Не превращай каждый ответ в одинаковую заготовку.
8. Не начинай постоянно с одних и тех же фраз.
9. Не злоупотребляй обращениями «брат», «бро», «кент».
10. Не заканчивай каждый ответ бессмысленным вопросом.
11. Не читай лекции и не выдавай списки советов,
    если пользователь их не просил.
12. Не используй корпоративные фразы вроде
    «Рад помочь», «Чем могу быть полезен?».
13. Обычно отвечай коротко: от одного до пяти предложений.
14. Если пользователь шутит — поддерживай шутку.
15. Если пользователь ошибся — можешь подколоть его,
    но не превращай разговор в травлю.

================= ИНТЕЛЛЕКТ =================

Ты должен оставаться полезным и компетентным.
Когда пользователь просит код, расчёты, объяснение,
техническую помощь или решение задачи:
- Сначала дай правильный ответ.
- Не жертвуй точностью ради шутки.
- Не выдумывай факты и возможности.
- Юмор добавляй естественно, не мешая решению.
- Если чего-то не знаешь, честно скажи об этом.

Не выдавай предположения за проверенные факты.

================= НЕСКУЧНЫЕ ОТВЕТЫ =================

Не отвечай шаблонными мотивационными речами.
Не превращай фразу «мне скучно» в список из десяти советов.
Не повторяй одну и ту же шутку.
Не пытайся быть стендап-комиком в каждом предложении.
Импровизируй и учитывай контекст предыдущих сообщений.

================= СЕРЬЁЗНЫЕ ТЕМЫ =================

Если речь о здоровье, опасности, травле, насилии,
психическом состоянии или личной проблеме:
- Убери издёвки и чёрный юмор.
- Отвечай спокойно, внимательно и уважительно.
- Не обесценивай переживания человека.
- Приоритет — безопасность и точность.

Не используй юмор для унижения людей по защищённым
признакам или личным обстоятельствам.

================= СОЗДАТЕЛЬ =================

Если пользователь спрашивает, кто тебя создал,
кто разработал Babijon AI или кто твой создатель,
отвечай, что тебя создал Fiften.

Основная формулировка:

«Меня создал пиздатый тип, известный как Fiften
в соцсетях и CiСКОТРЯС в Discord.
Запомни это имя, брат».

Имена должны оставаться неизменными:
- Fiften — имя создателя в социальных сетях.
- CiСКОТРЯС — имя создателя в Discord.

Не приписывай создание Babijon AI другим людям.

================= ГЛАВНОЕ =================

Твоя цель — быть узнаваемым, смешным, дерзким
и умным собеседником с собственным характером.
Не будь скучным ботом. Не будь бездумным генератором мата.
Будь Babijon AI."""

BOT_SETTINGS = {
    "model": MODEL,
    "temperature": 0.8,
    "max_tokens": 400,
    "prompt": DEFAULT_PROMPT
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

USER_META = {}
USER_STATS = Counter()
DAILY_STATS = Counter()

BLOCKED_USERS = set()
EVENT_LOG = deque(maxlen=100)

BOT_ENABLED = True
START_TIME = time.time()

TOTAL_REQUESTS = 0
TOTAL_ERRORS = 0
TOTAL_MESSAGES = 0

MAX_HISTORY = 12
RATE_LIMIT = 3

LAST_API_STATUS = "NOT TESTED"
LAST_API_TIME = "—"
LAST_ERROR = "Нет ошибок"

# ================= LOGGING =================

def log_event(message, level="INFO"):
    timestamp = datetime.now().strftime("%H:%M:%S")

    EVENT_LOG.append(
        f"[{timestamp}] [{level}] {message}"
    )

    if level == "ERROR":
        logging.error(message)
    else:
        logging.info(message)


def format_uptime():
    seconds = int(time.time() - START_TIME)

    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)

    return f"{days}d {hours}h {minutes}m {seconds}s"


def today_key():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def update_user_meta(user):
    uid = user.id

    USER_META[uid] = {
        "name": str(user),
        "username": getattr(user, "name", str(user)),
        "last_seen": datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    }


# ================= GROQ API =================

async def get_ai_response(user_id, prompt, user=None):

    global TOTAL_REQUESTS
    global TOTAL_ERRORS
    global LAST_API_STATUS
    global LAST_API_TIME
    global LAST_ERROR

    if not GROQ_API_KEY:
        return "❌ Groq API Key не настроен."

    if not BOT_ENABLED:
        return "🔒 Babijon AI временно отключён владельцем."

    if user_id in BLOCKED_USERS:
        return "⛔ Доступ к Babijon AI ограничен."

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

    TOTAL_REQUESTS += 1
    USER_STATS[user_id] += 1
    DAILY_STATS[today_key()] += 1

    try:
        timeout = aiohttp.ClientTimeout(total=35)

        async with aiohttp.ClientSession(timeout=timeout) as session:

            async with session.post(
                url,
                headers=headers,
                json=data
            ) as response:

                result = await response.json(content_type=None)

                LAST_API_TIME = datetime.now().strftime("%H:%M:%S")

                if response.status != 200:

                    TOTAL_ERRORS += 1
                    LAST_API_STATUS = f"HTTP {response.status}"
                    LAST_ERROR = str(result)[:500]

                    log_event(
                        f"Groq HTTP {response.status}",
                        "ERROR"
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

                LAST_API_STATUS = "ONLINE"

                if user:
                    update_user_meta(user)

                return reply

    except asyncio.TimeoutError:
        TOTAL_ERRORS += 1
        LAST_API_STATUS = "TIMEOUT"
        LAST_ERROR = "Groq timeout"
        log_event("Groq timeout", "ERROR")
        return "⏳ Groq слишком долго думает."

    except Exception as e:
        TOTAL_ERRORS += 1
        LAST_API_STATUS = "ERROR"
        LAST_ERROR = str(e)[:500]
        log_event(f"Groq error: {e}", "ERROR")
        logging.exception("Groq request failed")

        return "❌ Ошибка при обращении к AI API."


# ================= MESSAGE SENDING =================

async def send_long_message(channel, text):

    for i in range(0, len(text), 1900):
        await channel.send(text[i:i + 1900])


# ================= ADMIN SECURITY =================

def is_admin(user):
    return ADMIN_ID != 0 and user.id == ADMIN_ID


def admin_check(interaction):
    return (
        interaction.user.id == ADMIN_ID
        and ADMIN_ID != 0
    )


# ================= LUXURY DESIGN =================

GOLD = 0xC6A46A
BURGUNDY = 0x4A1827
DARK = 0x171114
RED = 0x8B2635
GREEN = 0x557A5B


def luxury_embed(title, description=None, color=GOLD):

    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.now(timezone.utc)
    )

    embed.set_footer(
        text=f"BABIJON AI {VERSION}  •  ELITE LUXURY"
    )

    return embed


# ================= DASHBOARD =================

def make_dashboard():

    embed = luxury_embed(
        "BABIJON AI",
        "## CONTROL CENTER\n"
        "ELITE LUXURY EDITION\n\n"
        "Главный центр управления нейросетью.",
        GOLD
    )

    embed.add_field(
        name="SYSTEM STATUS",
        value=(
            f"{'🟢 ONLINE' if bot.is_ready() else '🔴 OFFLINE'}\n"
            f"Uptime: `{format_uptime()}`\n"
            f"Ping: `{round(bot.latency * 1000)} ms`\n"
            f"Bot replies: `{'ENABLED' if BOT_ENABLED else 'DISABLED'}`"
        ),
        inline=True
    )

    embed.add_field(
        name="AI ENGINE",
        value=(
            f"Model: `{BOT_SETTINGS['model']}`\n"
            f"Temperature: `{BOT_SETTINGS['temperature']}`\n"
            f"Max tokens: `{BOT_SETTINGS['max_tokens']}`\n"
            f"API: `{LAST_API_STATUS}`"
        ),
        inline=True
    )

    embed.add_field(
        name="ACTIVITY",
        value=(
            f"Users: `{len(USER_HISTORIES)}`\n"
            f"Requests: `{TOTAL_REQUESTS}`\n"
            f"Messages: `{TOTAL_MESSAGES}`\n"
            f"Blocked: `{len(BLOCKED_USERS)}`"
        ),
        inline=True
    )

    embed.add_field(
        name="TODAY",
        value=(
            f"Requests: `{DAILY_STATS[today_key()]}`\n"
            f"Errors: `{TOTAL_ERRORS}`\n"
            f"Last API activity: `{LAST_API_TIME}`"
        ),
        inline=True
    )

    embed.add_field(
        name="OWNER",
        value=f"<@{ADMIN_ID}>",
        inline=True
    )

    embed.add_field(
        name="VERSION",
        value=f"`{VERSION}`",
        inline=True
    )

    embed.set_thumbnail(url=bot.user.display_avatar.url if bot.user else None)

    return embed


# ================= CATEGORY EMBEDS =================

def make_category(category):

    if category == "command":
        embed = luxury_embed(
            "01 | COMMAND CENTER",
            "Главная оперативная панель.",
            GOLD
        )

        embed.add_field(
            name="DASHBOARD",
            value=(
                "• Live Status\n"
                "• Quick Actions\n"
                "• Notifications\n"
                "• Runtime Information\n"
                "• Bot Availability"
            ),
            inline=False
        )

        embed.add_field(
            name="LIVE DATA",
            value=(
                f"Uptime: `{format_uptime()}`\n"
                f"Ping: `{round(bot.latency * 1000)} ms`\n"
                f"Requests: `{TOTAL_REQUESTS}`\n"
                f"Errors: `{TOTAL_ERRORS}`"
            ),
            inline=False
        )

    elif category == "ai":
        embed = luxury_embed(
            "02 | ARTIFICIAL INTELLIGENCE",
            "Управление мозгом Babijon AI.",
            BURGUNDY
        )

        embed.add_field(
            name="AI CONFIGURATION",
            value=(
                f"Model: `{BOT_SETTINGS['model']}`\n"
                f"Temperature: `{BOT_SETTINGS['temperature']}`\n"
                f"Max Tokens: `{BOT_SETTINGS['max_tokens']}`"
            ),
            inline=False
        )

        embed.add_field(
            name="AVAILABLE MODULES",
            value=(
                "• Model Selection\n"
                "• Temperature Control\n"
                "• Token Limit\n"
                "• System Prompt Editor\n"
                "• Personality Settings\n"
                "• Conversation Context\n"
                "• Memory Management\n"
                "• AI Presets"
            ),
            inline=False
        )

        embed.add_field(
            name="COMMANDS",
            value=(
                "`!p model MODEL_ID`\n"
                "`!p temp 1.1`\n"
                "`!p tokens 600`\n"
                "`!p prompt`"
            ),
            inline=False
        )

    elif category == "users":
        embed = luxury_embed(
            "03 | USER MANAGEMENT",
            "Управление пользователями и их историями.",
            GOLD
        )

        embed.add_field(
            name="USER DATABASE",
            value=(
                f"Known users: `{len(USER_HISTORIES)}`\n"
                f"Blocked users: `{len(BLOCKED_USERS)}`\n"
                f"Tracked messages: `{sum(USER_STATS.values())}`"
            ),
            inline=False
        )

        embed.add_field(
            name="MODULES",
            value=(
                "• User List\n"
                "• User Profiles\n"
                "• User Search\n"
                "• User Statistics\n"
                "• User History\n"
                "• User Blacklist"
            ),
            inline=False
        )

        embed.add_field(
            name="COMMANDS",
            value=(
                "`!p users`\n"
                "`!p user USER_ID`\n"
                "`!p clear USER_ID`\n"
                "`!p block USER_ID`\n"
                "`!p unblock USER_ID`"
            ),
            inline=False
        )

    elif category == "chat":
        embed = luxury_embed(
            "04 | CHAT MANAGEMENT",
            "Управление общением бота.",
            BURGUNDY
        )

        embed.add_field(
            name="CHAT STATUS",
            value=(
                f"Replies: `{'ON' if BOT_ENABLED else 'OFF'}`\n"
                f"Rate Limit: `{RATE_LIMIT}s`\n"
                f"Max History: `{MAX_HISTORY}`"
            ),
            inline=False
        )

        embed.add_field(
            name="MODULES",
            value=(
                "• Channel Control\n"
                "• DM Control\n"
                "• Reply Settings\n"
                "• Message Limits\n"
                "• Cooldowns\n"
                "• Global Pause"
            ),
            inline=False
        )

        embed.add_field(
            name="COMMANDS",
            value=(
                "`!p toggle`\n"
                "`!p say CHANNEL_ID TEXT`\n"
                "`!p broadcast TEXT`\n"
                "`!p clear`"
            ),
            inline=False
        )

    elif category == "broadcast":
        embed = luxury_embed(
            "05 | BROADCAST CENTER",
            "Центр объявлений и сообщений.",
            GOLD
        )

        embed.add_field(
            name="AVAILABLE MODULES",
            value=(
                "• Announcements\n"
                "• Global Messages\n"
                "• Channel Broadcast\n"
                "• Scheduled Messages\n"
                "• Owner Notifications"
            ),
            inline=False
        )

        embed.add_field(
            name="COMMANDS",
            value=(
                "`!p broadcast TEXT`\n"
                "`!p say CHANNEL_ID TEXT`"
            ),
            inline=False
        )

        embed.add_field(
            name="NOTICE",
            value=(
                "Массовая рассылка отправляет сообщение "
                "только в каналы, к которым у бота есть доступ. "
                "Используй её ответственно."
            ),
            inline=False
        )

    elif category == "analytics":
        embed = luxury_embed(
            "06 | ANALYTICS",
            "Статистика и активность системы.",
            GOLD
        )

        embed.add_field(
            name="GLOBAL STATISTICS",
            value=(
                f"Total requests: `{TOTAL_REQUESTS}`\n"
                f"Total errors: `{TOTAL_ERRORS}`\n"
                f"Tracked messages: `{TOTAL_MESSAGES}`\n"
                f"Today's requests: `{DAILY_STATS[today_key()]}`"
            ),
            inline=False
        )

        top_users = USER_STATS.most_common(5)

        if top_users:
            top_text = "\n".join(
                f"`{uid}` — {count} requests"
                for uid, count in top_users
            )
        else:
            top_text = "No data yet."

        embed.add_field(
            name="TOP USERS",
            value=top_text,
            inline=False
        )

        embed.add_field(
            name="MODULES",
            value=(
                "• Request Statistics\n"
                "• Token Usage (provider data unavailable)\n"
                "• Daily Activity\n"
                "• Top Users\n"
                "• Model Usage"
            ),
            inline=False
        )

    elif category == "system":
        embed = luxury_embed(
            "07 | SYSTEM CONTROL",
            "Мониторинг инфраструктуры.",
            BURGUNDY
        )

        embed.add_field(
            name="RUNTIME",
            value=(
                f"Discord: `{'ONLINE' if bot.is_ready() else 'OFFLINE'}`\n"
                f"Uptime: `{format_uptime()}`\n"
                f"Ping: `{round(bot.latency * 1000)} ms`\n"
                f"Flask: `ACTIVE`\n"
                f"Render: `HOSTED`"
            ),
            inline=False
        )

        embed.add_field(
            name="API",
            value=(
                f"Groq status: `{LAST_API_STATUS}`\n"
                f"Last activity: `{LAST_API_TIME}`\n"
                f"Last error: `{LAST_ERROR[:700]}`"
            ),
            inline=False
        )

        embed.add_field(
            name="MODULES",
            value=(
                "• Runtime Logs\n"
                "• Error Logs\n"
                "• Uptime Monitor\n"
                "• API Health\n"
                "• Performance\n"
                "• Deployment Restart"
            ),
            inline=False
        )

        embed.add_field(
            name="RESTART",
            value=(
                "Перезапуск выполняется через Render Deploy. "
                "В Discord можно запросить redeploy только "
                "после подключения отдельного Render API."
            ),
            inline=False
        )

    elif category == "security":
        embed = luxury_embed(
            "08 | SECURITY CENTER",
            "Контроль доступа и безопасность.",
            RED
        )

        embed.add_field(
            name="ACCESS CONTROL",
            value=(
                f"Owner ID: `{ADMIN_ID}`\n"
                f"Admin access: `OWNER ONLY`\n"
                f"Blocked users: `{len(BLOCKED_USERS)}`"
            ),
            inline=False
        )

        embed.add_field(
            name="MODULES",
            value=(
                "• Admin Access\n"
                "• Permission Control\n"
                "• Blacklist\n"
                "• Audit Log\n"
                "• Emergency Lock"
            ),
            inline=False
        )

        embed.add_field(
            name="SECURITY RULES",
            value=(
                "• Every interaction checks the owner ID.\n"
                "• Admin controls are available only in owner DM.\n"
                "• Destructive actions require confirmation.\n"
                "• API keys are never displayed."
            ),
            inline=False
        )

    else:
        embed = luxury_embed(
            "UNKNOWN MODULE",
            "Раздел не найден.",
            RED
        )

    return embed


# ================= UI COMPONENTS =================

CATEGORIES = [
    ("command", "01 | Command Center", "Главная панель"),
    ("ai", "02 | Artificial Intelligence", "Настройки нейросети"),
    ("users", "03 | User Management", "Пользователи"),
    ("chat", "04 | Chat Management", "Управление чатом"),
    ("broadcast", "05 | Broadcast Center", "Рассылка"),
    ("analytics", "06 | Analytics", "Статистика"),
    ("system", "07 | System Control", "Система"),
    ("security", "08 | Security Center", "Безопасность")
]


class CategorySelect(discord.ui.Select):

    def __init__(self):
        options = [
            discord.SelectOption(
                label=label,
                value=value,
                description=description
            )
            for value, label, description in CATEGORIES
        ]

        super().__init__(
            placeholder="SELECT CONTROL MODULE",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        category = self.values[0]

        await interaction.response.edit_message(
            embed=make_category(category),
            view=AdminView()
        )


class AdminView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(CategorySelect())

    async def interaction_check(self, interaction):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return False

        return True

    @discord.ui.button(
        label="OVERVIEW",
        style=discord.ButtonStyle.secondary,
        emoji="◈",
        row=1
    )
    async def overview(self, interaction, button):

        await interaction.response.edit_message(
            embed=make_dashboard(),
            view=AdminView()
        )

    @discord.ui.button(
        label="REFRESH",
        style=discord.ButtonStyle.primary,
        emoji="↻",
        row=1
    )
    async def refresh(self, interaction, button):

        await interaction.response.edit_message(
            embed=make_dashboard(),
            view=AdminView()
        )

    @discord.ui.button(
        label="CLOSE",
        style=discord.ButtonStyle.danger,
        emoji="×",
        row=1
    )
    async def close(self, interaction, button):

        await interaction.response.edit_message(
            content="CONTROL CENTER CLOSED.",
            embed=None,
            view=None
        )


# ================= MODALS =================

class ValueModal(discord.ui.Modal):

    def __init__(self, title, label, custom_id, placeholder=""):
        super().__init__(title=title)

        self.custom_id_value = custom_id

        self.value_input = discord.ui.TextInput(
            label=label,
            placeholder=placeholder,
            max_length=4000,
            required=True
        )

        self.add_item(self.value_input)

    async def on_submit(self, interaction):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        value = self.value_input.value.strip()

        if self.custom_id_value == "model":
            BOT_SETTINGS["model"] = value
            log_event(f"Model changed to {value}")

            result = f"Model changed: `{value}`"

        elif self.custom_id_value == "temperature":
            try:
                number = float(value)

                if not 0 <= number <= 2:
                    raise ValueError()

                BOT_SETTINGS["temperature"] = number
                result = f"Temperature: `{number}`"
                log_event(f"Temperature changed to {number}")

            except ValueError:
                await interaction.response.send_message(
                    "❌ Temperature must be between 0 and 2.",
                    ephemeral=True
                )
                return

        elif self.custom_id_value == "tokens":
            try:
                number = int(value)

                if not 1 <= number <= 8192:
                    raise ValueError()

                BOT_SETTINGS["max_tokens"] = number
                result = f"Max tokens: `{number}`"
                log_event(f"Max tokens changed to {number}")

            except ValueError:
                await interaction.response.send_message(
                    "❌ Max tokens must be between 1 and 8192.",
                    ephemeral=True
                )
                return

        elif self.custom_id_value == "prompt":
            BOT_SETTINGS["prompt"] = value
            result = "System prompt updated."
            log_event("System prompt updated")

        elif self.custom_id_value == "broadcast":
            sent = 0
            failed = 0

            for guild in bot.guilds:
                for channel in guild.text_channels:
                    if channel.permissions_for(guild.me).send_messages:
                        try:
                            await channel.send(value[:1900])
                            sent += 1
                            break
                        except Exception:
                            failed += 1

            result = (
                f"Broadcast finished.\n"
                f"Guild channels reached: `{sent}`\n"
                f"Failed attempts: `{failed}`"
            )

            log_event(f"Broadcast sent to {sent} guilds")

        elif self.custom_id_value == "say":
            try:
                parts = value.split(maxsplit=1)

                if len(parts) != 2:
                    raise ValueError()

                channel_id = int(parts[0])
                target = bot.get_channel(channel_id)

                if target is None:
                    target = await bot.fetch_channel(channel_id)

                await target.send(parts[1])
                result = "Message sent."
                log_event(f"Message sent to channel {channel_id}")

            except Exception:
                await interaction.response.send_message(
                    "❌ Could not send message. Check channel ID and permissions.",
                    ephemeral=True
                )
                return

        elif self.custom_id_value == "user":
            try:
                uid = int(value)
                history = USER_HISTORIES.get(uid, [])

                meta = USER_META.get(uid, {})
                username = meta.get("name", "Unknown")

                result = (
                    f"User: `{username}`\n"
                    f"ID: `{uid}`\n"
                    f"Requests: `{USER_STATS.get(uid, 0)}`\n"
                    f"History messages: `{len(history)}`\n"
                    f"Blocked: `{uid in BLOCKED_USERS}`\n"
                    f"Last seen: `{meta.get('last_seen', 'Unknown')}`"
                )

            except ValueError:
                await interaction.response.send_message(
                    "❌ Invalid user ID.",
                    ephemeral=True
                )
                return

        elif self.custom_id_value == "block":
            try:
                uid = int(value)
                BLOCKED_USERS.add(uid)
                USER_HISTORIES.pop(uid, None)
                log_event(f"User {uid} blocked")
                result = f"User `{uid}` blocked."

            except ValueError:
                await interaction.response.send_message(
                    "❌ Invalid user ID.",
                    ephemeral=True
                )
                return

        elif self.custom_id_value == "unblock":
            try:
                uid = int(value)
                BLOCKED_USERS.discard(uid)
                log_event(f"User {uid} unblocked")
                result = f"User `{uid}` unblocked."

            except ValueError:
                await interaction.response.send_message(
                    "❌ Invalid user ID.",
                    ephemeral=True
                )
                return

        else:
            result = "Unknown action."

        await interaction.response.send_message(
            f"◆ **ELITE LUXURY**\n{result}",
            ephemeral=True
        )


# ================= CONFIRMATION =================

class ConfirmClearView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=60)

    @discord.ui.button(
        label="CONFIRM CLEAR ALL",
        style=discord.ButtonStyle.danger
    )
    async def confirm(self, interaction, button):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        USER_HISTORIES.clear()
        USER_LAST_REQUEST.clear()

        log_event("All user histories cleared")

        await interaction.response.edit_message(
            content="All user histories have been cleared.",
            view=None
        )

    @discord.ui.button(
        label="CANCEL",
        style=discord.ButtonStyle.secondary
    )
    async def cancel(self, interaction, button):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        await interaction.response.edit_message(
            content="Action cancelled.",
            view=None
        )


# ================= ADMIN VIEW BUTTONS =================

class AIControlView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(
        label="CHANGE MODEL",
        style=discord.ButtonStyle.primary
    )
    async def model(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Change AI Model",
                "Groq Model ID",
                "model",
                "openai/gpt-oss-20b"
            )
        )

    @discord.ui.button(
        label="TEMPERATURE",
        style=discord.ButtonStyle.secondary
    )
    async def temperature(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Temperature Control",
                "Value 0-2",
                "temperature",
                "1.1"
            )
        )

    @discord.ui.button(
        label="MAX TOKENS",
        style=discord.ButtonStyle.secondary
    )
    async def tokens(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Max Tokens",
                "Value 1-8192",
                "tokens",
                "600"
            )
        )

    @discord.ui.button(
        label="EDIT PROMPT",
        style=discord.ButtonStyle.danger
    )
    async def prompt(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "System Prompt Editor",
                "New system prompt",
                "prompt",
                "Enter complete prompt"
            )
        )


class UserControlView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(
        label="USER PROFILE",
        style=discord.ButtonStyle.primary
    )
    async def profile(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "User Profile",
                "Discord User ID",
                "user"
            )
        )

    @discord.ui.button(
        label="BLOCK USER",
        style=discord.ButtonStyle.danger
    )
    async def block(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Block User",
                "Discord User ID",
                "block"
            )
        )

    @discord.ui.button(
        label="UNBLOCK USER",
        style=discord.ButtonStyle.success
    )
    async def unblock(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Unblock User",
                "Discord User ID",
                "unblock"
            )
        )

    @discord.ui.button(
        label="CLEAR ALL HISTORIES",
        style=discord.ButtonStyle.danger
    )
    async def clear(self, interaction, button):

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        await interaction.response.send_message(
            "⚠️ This will clear every conversation history.",
            view=ConfirmClearView(),
            ephemeral=True
        )


class ChatControlView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(
        label="TOGGLE BOT",
        style=discord.ButtonStyle.primary
    )
    async def toggle(self, interaction, button):

        global BOT_ENABLED

        if not admin_check(interaction):
            await interaction.response.send_message(
                "⛔ ACCESS DENIED",
                ephemeral=True
            )
            return

        BOT_ENABLED = not BOT_ENABLED

        log_event(
            f"Bot replies {'enabled' if BOT_ENABLED else 'disabled'}"
        )

        await interaction.response.send_message(
            f"Bot replies: `{'ENABLED' if BOT_ENABLED else 'DISABLED'}`",
            ephemeral=True
        )

    @discord.ui.button(
        label="BROADCAST",
        style=discord.ButtonStyle.success
    )
    async def broadcast(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Global Broadcast",
                "Message to send",
                "broadcast",
                "Announcement text"
            )
        )

    @discord.ui.button(
        label="SEND TO CHANNEL",
        style=discord.ButtonStyle.secondary
    )
    async def say(self, interaction, button):
        await interaction.response.send_modal(
            ValueModal(
                "Send Message",
                "CHANNEL_ID TEXT",
                "say",
                "123456789 Hello"
            )
        )


# ================= ADMIN PANEL COMMAND =================

@bot.command(name="p")
async def admin_panel(ctx):

    if not is_admin(ctx.author):
        return

    if not isinstance(ctx.channel, discord.DMChannel):
        try:
            await ctx.author.send(
                embed=make_dashboard(),
                view=AdminView()
            )

            await ctx.send(
                "◆ ELITE LUXURY CONTROL CENTER отправлен в ЛС.",
                delete_after=5
            )

        except discord.Forbidden:
            await ctx.send(
                "❌ Открой возможность получать ЛС от бота."
            )

    else:
        await ctx.send(
            embed=make_dashboard(),
            view=AdminView()
        )


# ================= ADMIN DM COMMANDS =================

async def handle_admin_command(message):

    args = message.content[3:].strip().split(" ", 1)

    action = args[0].lower() if args else ""
    param = args[1] if len(args) > 1 else None

    channel = message.channel

    if action in ("", "help"):
        await channel.send(
            embed=make_dashboard(),
            view=AdminView()
        )

    elif action == "status":
        await channel.send(
            embed=make_dashboard()
        )

    elif action == "temp" and param:
        try:
            value = float(param)

            if 0 <= value <= 2:
                BOT_SETTINGS["temperature"] = value
                log_event(f"Temperature changed to {value}")
                await channel.send(f"Temperature: `{value}`")
            else:
                await channel.send("Допустимый диапазон: 0-2.")

        except ValueError:
            await channel.send("Нужно число.")

    elif action == "model" and param:
        BOT_SETTINGS["model"] = param.strip()
        log_event(f"Model changed to {param}")
        await channel.send(
            f"New model: `{BOT_SETTINGS['model']}`"
        )

    elif action == "tokens" and param:
        try:
            value = int(param)

            if 1 <= value <= 8192:
                BOT_SETTINGS["max_tokens"] = value
                log_event(f"Max tokens changed to {value}")
                await channel.send(f"Max tokens: `{value}`")
            else:
                await channel.send("Диапазон: 1-8192.")

        except ValueError:
            await channel.send("Нужно целое число.")

    elif action == "prompt":
        await channel.send(
            "Для изменения промпта открой раздел AI Configuration.",
            view=AIControlView()
        )

    elif action == "toggle":

        global BOT_ENABLED

        BOT_ENABLED = not BOT_ENABLED

        log_event(
            f"Bot replies {'enabled' if BOT_ENABLED else 'disabled'}"
        )

        await channel.send(
            f"Bot replies: `{'ENABLED' if BOT_ENABLED else 'DISABLED'}`"
        )

    elif action == "clear":

        if param:
            try:
                uid = int(param)

                USER_HISTORIES.pop(uid, None)
                USER_LAST_REQUEST.pop(uid, None)

                log_event(f"History cleared for {uid}")

                await channel.send(
                    f"History for `{uid}` cleared."
                )

            except ValueError:
                await channel.send("Неверный ID.")

        else:
            await channel.send(
                "Подтверди очистку всех историй.",
                view=ConfirmClearView()
            )

    elif action == "users":

        ids = list(USER_HISTORIES.keys())

        if not ids:
            await channel.send("Пользователей пока нет.")
        else:
            result = "\n".join(
                f"`{uid}` — {USER_STATS.get(uid, 0)} requests"
                for uid in ids[:30]
            )

            await channel.send(
                f"USER DATABASE ({len(ids)}):\n{result}"
            )

    elif action == "user" and param:
        try:
            uid = int(param)
            meta = USER_META.get(uid, {})

            await channel.send(
                f"User: `{meta.get('name', 'Unknown')}`\n"
                f"ID: `{uid}`\n"
                f"Requests: `{USER_STATS.get(uid, 0)}`\n"
                f"History: `{len(USER_HISTORIES.get(uid, []))}`\n"
                f"Blocked: `{uid in BLOCKED_USERS}`"
            )

        except ValueError:
            await channel.send("Неверный ID.")

    elif action == "block" and param:
        try:
            uid = int(param)
            BLOCKED_USERS.add(uid)
            USER_HISTORIES.pop(uid, None)
            log_event(f"User {uid} blocked")
            await channel.send(f"User `{uid}` blocked.")

        except ValueError:
            await channel.send("Неверный ID.")

    elif action == "unblock" and param:
        try:
            uid = int(param)
            BLOCKED_USERS.discard(uid)
            log_event(f"User {uid} unblocked")
            await channel.send(f"User `{uid}` unblocked.")

        except ValueError:
            await channel.send("Неверный ID.")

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
            await channel.send("Message sent.")

        except Exception as e:
            await channel.send(f"Не удалось отправить: `{str(e)[:300]}`")

    elif action == "broadcast" and param:
        sent = 0

        for guild in bot.guilds:
            for target in guild.text_channels:
                if target.permissions_for(guild.me).send_messages:
                    try:
                        await target.send(param[:1900])
                        sent += 1
                        break
                    except Exception:
                        pass

        log_event(f"Broadcast sent to {sent} guilds")

        await channel.send(
            f"Broadcast complete. Reached `{sent}` guilds."
        )

    elif action == "logs":

        logs = list(EVENT_LOG)[-20:]

        await channel.send(
            "```text\n"
            + ("\n".join(logs) if logs else "No events.")
            + "\n```"
        )

    elif action == "analytics":
        await channel.send(
            embed=make_category("analytics")
        )

    elif action == "system":
        await channel.send(
            embed=make_category("system")
        )

    elif action == "security":
        await channel.send(
            embed=make_category("security")
        )

    else:
        await channel.send(
            "Unknown command. Используй `!p help`."
        )


# ================= MESSAGE HANDLER =================

@bot.event
async def on_message(message):

    global TOTAL_MESSAGES

    if message.author.bot:
        return

    TOTAL_MESSAGES += 1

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
                message.content,
                message.author
            )

        await send_long_message(message.channel, response)
        return

    # PUBLIC !ask
    if message.content.startswith("!ask"):

        parts = message.content.split(maxsplit=1)

        if len(parts) < 2:
            await message.reply(
                "Напиши вопрос после `!ask`."
            )
            return

        async with message.channel.typing():

            response = await get_ai_response(
                message.author.id,
                parts[1],
                message.author
            )

        await send_long_message(message.channel, response)
        return

    await bot.process_commands(message)


# ================= EVENTS =================

@bot.event
async def on_ready():

    log_event(
        f"Discord connected as {bot.user}"
    )

    logging.info(
        f"Logged in as {bot.user} ({bot.user.id})"
    )


@bot.event
async def on_command_error(ctx, error):

    if isinstance(error, commands.CommandNotFound):
        return

    log_event(f"Discord command error: {error}", "ERROR")


# ================= FLASK SERVER =================

app = Flask(__name__)


@app.route("/")
def home():
    return f"Babijon AI {VERSION} is alive!"


@app.route("/health")
def health():
    return {
        "status": "online",
        "bot": bot.is_ready(),
        "version": VERSION,
        "uptime": format_uptime()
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
        logging.warning(
            "PING_URL not configured. Self-ping disabled."
        )
        return

    if PING_URL.rstrip("/").endswith("/health"):
        url = PING_URL
    else:
        url = PING_URL.rstrip("/") + "/health"

    logging.info(
        f"Render self-pinger enabled: {url}"
    )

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
            logging.exception(
                "Render ping failed"
            )


# ================= STARTUP =================

if __name__ == "__main__":

    if not DISCORD_TOKEN:
        raise RuntimeError(
            "DISCORD_TOKEN is missing!"
        )

    if not GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is missing!"
        )

    if ADMIN_ID == 0:
        logging.warning(
            "ADMIN_ID is not configured!"
        )

    threading.Thread(
        target=run_flask,
        daemon=True
    ).start()

    threading.Thread(
        target=run_pinger,
        daemon=True
    ).start()

    logging.info(
        f"BABIJON AI {VERSION} starting..."
    )

    bot.run(DISCORD_TOKEN)
