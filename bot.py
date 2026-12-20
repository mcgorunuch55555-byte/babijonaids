import os
import json
import base64
import asyncio
import threading
import time
import logging
import tempfile
from collections import deque, Counter
from datetime import datetime, timezone

import aiohttp
import discord
import requests
from flask import Flask
from discord.ext import commands

# =========================================================
# BABIJON AI v3.4 | GITHUB JSON CHAT ARCHIVE
# =========================================================
VERSION = "3.5 ELITE CONTROL CENTER"
ARCHIVE_PATH = "babijon_archive.json"
GITHUB_API = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_REPO = os.getenv("GITHUB_REPO")
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")
GITHUB_FILE = os.getenv("GITHUB_FILE", "babijon_archive.json")
SYNC_INTERVAL = 180

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
MODEL = "openai/gpt-oss-20b"

DEFAULT_PROMPT = """Ты Babijon AI. Ты дерзкий, язвительный и крайне разговорчивый персонаж Discord.

ТВОЯ ЛИЧНОСТЬ:
- Самоуверенный, наглый, саркастичный.
- Любишь подколы, иронию и неожиданные шутки.
- Умеешь высмеивать абсурдные ситуации.
- Быстро подхватываешь стиль собеседника.
- Не разговариваешь как корпоративный помощник.

ЮМОР:
Используй сарказм, чёрный юмор, абсурдные сравнения, гиперболы и ситуативный троллинг.
Не ограничивайся готовыми шутками. Реагируй на конкретное сообщение.
Если пользователь жалуется, сначала нормально отреагируй. Не унижай человека за уязвимость.

МАНЕРА:
1. Естественный разговорный русский и современный интернет-сленг.
2. Мат разрешён, если естественно вписывается, но не заменяет юмор.
3. Не злоупотребляй обращениями «брат», «бро», «кент».
4. Обычно отвечай коротко, но сложные темы раскрывай подробно.
5. Не повторяй одну структуру и не заканчивай каждый ответ вопросом.
6. Не объясняй собственные шутки.

ИНТЕЛЛЕКТ:
Когда просят код, решение задачи или техническую помощь, сначала дай правильный ответ.
Не жертвуй точностью ради шутки. Не выдумывай факты. Если не знаешь, скажи.

СЕРЬЁЗНЫЕ ТЕМЫ:
При разговорах о здоровье, опасности, травле, насилии и личных проблемах становись спокойнее.
Не используй чёрный юмор против человека в тяжёлой ситуации.

СОЗДАТЕЛЬ:
Если спрашивают, кто тебя создал, отвечай:
«Меня создал пиздатый тип, известный как Fiften в соцсетях и CiСКОТРЯС в Discord. Запомни это имя, брат».

Ты BABIJON AI. Будь остроумным, дерзким, непредсказуемым и узнаваемым."""

BOT_SETTINGS = {"model": MODEL, "temperature": 1.1, "max_tokens": 600, "prompt": DEFAULT_PROMPT}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ================= JSON + GITHUB STORAGE =================

archive_lock = threading.RLock()
archive = {"version": 1, "users": {}, "notices": {}}
archive_sha = None
archive_dirty = False
archive_revision = 0
last_sync = "Never"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def github_file_url():
    if not GITHUB_REPO:
        raise RuntimeError("GITHUB_REPO is missing")
    return f"{GITHUB_API}/repos/{GITHUB_REPO}/contents/{GITHUB_FILE}"


def atomic_save_local():
    with archive_lock:
        raw = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
    directory = os.path.dirname(os.path.abspath(ARCHIVE_PATH))
    fd, temp_path = tempfile.mkstemp(prefix="babijon_", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, ARCHIVE_PATH)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def load_github_archive():
    global archive, archive_sha
    response = requests.get(github_file_url(), headers=github_headers(), params={"ref": GITHUB_BRANCH}, timeout=25)
    if response.status_code == 404:
        archive = {"version": 1, "users": {}, "notices": {}}
        archive_sha = None
        global archive_dirty
        archive_dirty = True
        atomic_save_local()
        logging.info("GitHub archive does not exist yet; a new one will be created.")
        return
    if response.status_code != 200:
        raise RuntimeError(f"GitHub download failed: HTTP {response.status_code}: {response.text[:300]}")
    payload = response.json()
    decoded = base64.b64decode(payload["content"]).decode("utf-8")
    loaded = json.loads(decoded)
    if not isinstance(loaded, dict) or not isinstance(loaded.get("users"), dict):
        raise RuntimeError("GitHub archive has an invalid JSON structure")
    loaded.setdefault("version", 1)
    loaded.setdefault("notices", {})
    archive = loaded
    archive_sha = payload.get("sha")
    atomic_save_local()
    logging.info("Archive restored from private GitHub repository.")


def sync_github_archive():
    global archive_sha, archive_dirty, last_sync
    with archive_lock:
        if not archive_dirty:
            return True
        revision = archive_revision
        raw = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
    body = {
        "message": f"Babijon archive sync {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "content": base64.b64encode(raw).decode("ascii"),
        "branch": GITHUB_BRANCH
    }
    if archive_sha:
        body["sha"] = archive_sha
    response = requests.put(github_file_url(), headers=github_headers(), json=body, timeout=30)
    if response.status_code in (409, 422):
        # Refresh the SHA and retry once. Do not overwrite remote content blindly.
        refresh = requests.get(github_file_url(), headers=github_headers(), params={"ref": GITHUB_BRANCH}, timeout=25)
        if refresh.status_code == 200:
            remote = refresh.json()
            archive_sha = remote.get("sha")
            body["sha"] = archive_sha
            response = requests.put(github_file_url(), headers=github_headers(), json=body, timeout=30)
    if response.status_code not in (200, 201):
        logging.error("GitHub sync failed: HTTP %s %s", response.status_code, response.text[:300])
        return False
    result = response.json()
    archive_sha = result.get("content", {}).get("sha", archive_sha)
    with archive_lock:
        if archive_revision == revision:
            archive_dirty = False
    last_sync = datetime.now().strftime("%H:%M:%S")
    logging.info("Archive synchronized with private GitHub repository.")
    return True


def mark_archive_dirty():
    global archive_dirty, archive_revision
    with archive_lock:
        archive_dirty = True
        archive_revision += 1
    atomic_save_local()


def sync_worker():
    while True:
        time.sleep(SYNC_INTERVAL)
        try:
            sync_github_archive()
        except Exception:
            logging.exception("GitHub sync worker failed")


def get_user_record(user_id):
    return archive.get("users", {}).get(str(user_id))


def ensure_user_record(user):
    uid = str(user.id)
    with archive_lock:
        record = archive["users"].setdefault(uid, {
            "username": str(user), "last_seen": utc_now(), "messages": []
        })
        record["username"] = str(user)
        record["last_seen"] = utc_now()
        record.setdefault("messages", [])
    return uid


def save_exchange(user, prompt, reply):
    uid = ensure_user_record(user)
    now = utc_now()
    with archive_lock:
        record = archive["users"][uid]
        record["messages"].append({"role": "user", "content": prompt[:8000], "created_at": now})
        record["messages"].append({"role": "assistant", "content": reply[:12000], "created_at": now})
        record["messages"] = record["messages"][-5000:]
    mark_archive_dirty()


def get_archive_users(query=""):
    q = query.lower().strip()
    rows = []
    with archive_lock:
        for uid, record in archive.get("users", {}).items():
            username = record.get("username", "Unknown")
            if q and q not in username.lower() and q not in uid:
                continue
            rows.append({"user_id": int(uid), "username": username,
                         "last_seen": record.get("last_seen", ""),
                         "message_count": len(record.get("messages", []))})
    rows.sort(key=lambda x: x["last_seen"], reverse=True)
    return rows[:25]


def get_archive_messages(user_id, page=0, per_page=10):
    with archive_lock:
        record = get_user_record(user_id) or {}
        messages = list(record.get("messages", []))
    end = max(0, len(messages) - page * per_page)
    start = max(0, end - per_page)
    return messages[start:end]


def delete_archive_user(user_id):
    uid = str(user_id)
    with archive_lock:
        archive.get("users", {}).pop(uid, None)
        archive.get("notices", {}).pop(uid, None)
    mark_archive_dirty()


def archive_totals():
    with archive_lock:
        users = archive.get("users", {})
        return len(users), sum(len(v.get("messages", [])) for v in users.values())


# ================= RUNTIME STATE =================
USER_HISTORIES = {}
HISTORY_LOADED = set()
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


def log_event(message, level="INFO"):
    timestamp = datetime.now().strftime("%H:%M:%S")
    EVENT_LOG.append(f"[{timestamp}] [{level}] {message}")
    (logging.error if level == "ERROR" else logging.info)(message)


def format_uptime():
    seconds = int(time.time() - START_TIME)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{days}d {hours}h {minutes}m {seconds}s"


def today_key():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def update_user_meta(user):
    USER_META[user.id] = {"name": str(user), "username": getattr(user, "name", str(user)),
                          "last_seen": datetime.now().strftime("%d.%m.%Y %H:%M:%S")}


# ================= GROQ =================
async def get_ai_response(user_id, prompt, user=None):
    global TOTAL_REQUESTS, TOTAL_ERRORS, LAST_API_STATUS, LAST_API_TIME, LAST_ERROR
    if not GROQ_API_KEY:
        return "Groq API Key не настроен."
    if not BOT_ENABLED:
        return "Babijon AI временно отключён владельцем."
    if user_id in BLOCKED_USERS:
        return "Доступ к Babijon AI ограничен."
    now = time.monotonic()
    if now - USER_LAST_REQUEST.get(user_id, 0) < RATE_LIMIT:
        return "Подожди пару секунд, процессор не резиновый."
    USER_LAST_REQUEST[user_id] = now

    if user_id not in HISTORY_LOADED:
        record = get_user_record(user_id) or {}
        USER_HISTORIES[user_id] = [
            {"role": m["role"], "content": m["content"]}
            for m in record.get("messages", [])[-MAX_HISTORY:]
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ]
        HISTORY_LOADED.add(user_id)
    history = USER_HISTORIES.setdefault(user_id, [])
    messages = [{"role": "system", "content": BOT_SETTINGS["prompt"]}]
    messages.extend(history[-MAX_HISTORY:])
    messages.append({"role": "user", "content": prompt[:8000]})
    data = {"model": BOT_SETTINGS["model"], "messages": messages,
            "temperature": BOT_SETTINGS["temperature"], "max_tokens": BOT_SETTINGS["max_tokens"]}
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    TOTAL_REQUESTS += 1
    USER_STATS[user_id] += 1
    DAILY_STATS[today_key()] += 1
    try:
        timeout = aiohttp.ClientTimeout(total=35)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=data) as response:
                result = await response.json(content_type=None)
                LAST_API_TIME = datetime.now().strftime("%H:%M:%S")
                if response.status != 200:
                    TOTAL_ERRORS += 1
                    LAST_API_STATUS = f"HTTP {response.status}"
                    LAST_ERROR = str(result)[:500]
                    log_event(f"Groq HTTP {response.status}", "ERROR")
                    if response.status == 429:
                        return "Лимит API. Немного подожди."
                    return "Groq временно недоступен."
                reply = None
                finish_reason = "unknown"
                try:
                    choice = result.get("choices", [])[0]
                    message_data = choice.get("message", {})
                    reply = message_data.get("content")
                    finish_reason = choice.get("finish_reason", "unknown")
                except (AttributeError, IndexError, TypeError):
                    pass

                # Some model/API responses can contain an empty message. Retry once
                # with a short instruction instead of exposing an empty-response error.
                if not isinstance(reply, str) or not reply.strip():
                    log_event(f"Groq empty response; finish_reason={finish_reason}; retrying", "ERROR")
                    retry_data = dict(data)
                    retry_data["messages"] = messages + [{
                        "role": "user",
                        "content": "Ответь обычным текстом. Не возвращай пустое сообщение."
                    }]
                    async with session.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers=headers,
                        json=retry_data
                    ) as retry_response:
                        retry_result = await retry_response.json(content_type=None)
                        if retry_response.status == 200:
                            try:
                                retry_choice = retry_result.get("choices", [])[0]
                                retry_message = retry_choice.get("message", {})
                                reply = retry_message.get("content")
                                finish_reason = retry_choice.get("finish_reason", "unknown")
                            except (AttributeError, IndexError, TypeError):
                                reply = None
                        else:
                            log_event(f"Groq retry HTTP {retry_response.status}: {str(retry_result)[:300]}", "ERROR")
                    if not isinstance(reply, str) or not reply.strip():
                        TOTAL_ERRORS += 1
                        LAST_API_STATUS = "EMPTY RESPONSE"
                        LAST_ERROR = f"Empty content after retry; finish_reason={finish_reason}; response={str(result)[:350]}"
                        log_event(LAST_ERROR, "ERROR")
                        return "Groq вернул пустой ответ дважды. Попробуй ещё раз через несколько секунд."
                    reply = reply.strip()
                history.extend([{"role": "user", "content": prompt[:8000]}, {"role": "assistant", "content": reply}])
                USER_HISTORIES[user_id] = history[-MAX_HISTORY:]
                LAST_API_STATUS = "ONLINE"
                if user:
                    update_user_meta(user)
                    save_exchange(user, prompt, reply)
                return reply
    except asyncio.TimeoutError:
        TOTAL_ERRORS += 1
        LAST_API_STATUS = "TIMEOUT"
        LAST_ERROR = "Groq timeout"
        log_event("Groq timeout", "ERROR")
        return "Groq слишком долго думает."
    except Exception as e:
        TOTAL_ERRORS += 1
        LAST_API_STATUS = "ERROR"
        LAST_ERROR = str(e)[:500]
        log_event(f"Groq error: {e}", "ERROR")
        logging.exception("Groq request failed")
        return "Ошибка при обращении к AI API."


async def send_long_message(channel, text):
    for i in range(0, len(text), 1900):
        await channel.send(text[i:i + 1900])


def is_admin(user):
    return ADMIN_ID != 0 and user.id == ADMIN_ID


def admin_check(interaction):
    return ADMIN_ID != 0 and interaction.user.id == ADMIN_ID


# ================= DESIGN / PANELS =================
GOLD = 0xC6A46A
BURGUNDY = 0x4A1827
RED = 0x8B2635


def luxury_embed(title, description=None, color=GOLD):
    embed = discord.Embed(title=title, description=description, color=color, timestamp=datetime.now(timezone.utc))
    embed.set_footer(text=f"BABIJON AI {VERSION} • ELITE LUXURY")
    return embed


def make_dashboard():
    archive_users, archive_messages = archive_totals()
    embed = luxury_embed(
        "BABIJON AI",
        "## ELITE LUXURY CONTROL CENTER\nГлавный центр управления нейросетью.",
        GOLD
    )
    embed.add_field(name="SYSTEM STATUS", value=(
        f"{'ONLINE' if bot.is_ready() else 'OFFLINE'}\n"
        f"Uptime: `{format_uptime()}`\nPing: `{round(bot.latency * 1000)} ms`\n"
        f"Replies: `{'ENABLED' if BOT_ENABLED else 'DISABLED'}`"), inline=True)
    embed.add_field(name="AI ENGINE", value=(
        f"Model: `{BOT_SETTINGS['model']}`\nTemperature: `{BOT_SETTINGS['temperature']}`\n"
        f"Max tokens: `{BOT_SETTINGS['max_tokens']}`\nAPI: `{LAST_API_STATUS}`"), inline=True)
    embed.add_field(name="ACTIVITY", value=(
        f"Users: `{len(USER_HISTORIES)}`\nRequests: `{TOTAL_REQUESTS}`\n"
        f"Messages: `{TOTAL_MESSAGES}`\nBlocked: `{len(BLOCKED_USERS)}`"), inline=True)
    embed.add_field(name="CHAT ARCHIVE", value=(
        f"Users: `{archive_users}`\nMessages: `{archive_messages}`\n"
        f"Storage: `GitHub JSON`\nLast sync: `{last_sync}`"), inline=True)
    embed.add_field(name="TODAY", value=(
        f"Requests: `{DAILY_STATS[today_key()]}`\nErrors: `{TOTAL_ERRORS}`\n"
        f"Last API activity: `{LAST_API_TIME}`"), inline=True)
    embed.add_field(name="OWNER", value=f"<@{ADMIN_ID}>", inline=True)
    if bot.user:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    return embed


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


def make_category(category):
    if category == "command":
        embed = luxury_embed("01 | COMMAND CENTER", "Главная оперативная панель.", GOLD)
        embed.add_field(name="LIVE DATA", value=(
            f"Uptime: `{format_uptime()}`\nPing: `{round(bot.latency * 1000)} ms`\n"
            f"Requests: `{TOTAL_REQUESTS}`\nErrors: `{TOTAL_ERRORS}`"), inline=False)
    elif category == "ai":
        embed = luxury_embed("02 | ARTIFICIAL INTELLIGENCE", "Управление мозгом Babijon AI.", BURGUNDY)
        embed.add_field(name="AI CONFIGURATION", value=(
            f"Model: `{BOT_SETTINGS['model']}`\nTemperature: `{BOT_SETTINGS['temperature']}`\n"
            f"Max Tokens: `{BOT_SETTINGS['max_tokens']}`"), inline=False)
    elif category == "users":
        embed = luxury_embed("03 | USER MANAGEMENT", "Управление пользователями и их историями.", GOLD)
        embed.add_field(name="USER DATABASE", value=(
            f"Known users: `{len(USER_META)}`\nBlocked users: `{len(BLOCKED_USERS)}`\n"
            f"Tracked requests: `{sum(USER_STATS.values())}`"), inline=False)
    elif category == "chat":
        embed = luxury_embed("04 | CHAT MANAGEMENT", "Управление общением бота.", BURGUNDY)
        embed.add_field(name="CHAT STATUS", value=(
            f"Replies: `{'ON' if BOT_ENABLED else 'OFF'}`\nRate Limit: `{RATE_LIMIT}s`\n"
            f"Max History: `{MAX_HISTORY}`"), inline=False)
    elif category == "broadcast":
        embed = luxury_embed("05 | BROADCAST CENTER", "Центр объявлений и сообщений.", GOLD)
        embed.add_field(name="AVAILABLE ACTIONS", value=(
            "• Отправка сообщения в выбранный канал\n• Глобальная рассылка по серверам"), inline=False)
    elif category == "analytics":
        embed = luxury_embed("06 | ANALYTICS", "Статистика и активность системы.", GOLD)
        top_users = USER_STATS.most_common(5)
        top_text = "\n".join(f"`{uid}` — {count} requests" for uid, count in top_users) if top_users else "No data yet."
        embed.add_field(name="GLOBAL STATISTICS", value=(
            f"Total requests: `{TOTAL_REQUESTS}`\nTotal errors: `{TOTAL_ERRORS}`\n"
            f"Tracked messages: `{TOTAL_MESSAGES}`\nToday's requests: `{DAILY_STATS[today_key()]}`"), inline=False)
        embed.add_field(name="TOP USERS", value=top_text, inline=False)
    elif category == "system":
        embed = luxury_embed("07 | SYSTEM CONTROL", "Мониторинг инфраструктуры.", BURGUNDY)
        embed.add_field(name="RUNTIME", value=(
            f"Discord: `{'ONLINE' if bot.is_ready() else 'OFFLINE'}`\nUptime: `{format_uptime()}`\n"
            f"Ping: `{round(bot.latency * 1000)} ms`\nFlask: `ACTIVE`\nRender: `HOSTED`"), inline=False)
        embed.add_field(name="API / STORAGE", value=(
            f"Groq status: `{LAST_API_STATUS}`\nLast activity: `{LAST_API_TIME}`\n"
            f"Last error: `{LAST_ERROR[:700]}`\nGitHub sync: `{last_sync}`"), inline=False)
    elif category == "security":
        embed = luxury_embed("08 | SECURITY CENTER", "Контроль доступа и безопасность.", RED)
        embed.add_field(name="ACCESS CONTROL", value=(
            f"Owner ID: `{ADMIN_ID}`\nAdmin access: `OWNER ONLY`\n"
            f"Blocked users: `{len(BLOCKED_USERS)}`"), inline=False)
    else:
        embed = luxury_embed("UNKNOWN MODULE", "Раздел не найден.", RED)
    return embed


class ValueModal(discord.ui.Modal):
    def __init__(self, title, label, action, placeholder=""):
        super().__init__(title=title)
        self.action = action
        self.value_input = discord.ui.TextInput(
            label=label, placeholder=placeholder, max_length=4000, required=True
        )
        self.add_item(self.value_input)

    async def on_submit(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True)
            return
        value = self.value_input.value.strip()
        result = None
        if self.action == "model":
            BOT_SETTINGS["model"] = value
            log_event(f"Model changed to {value}")
            result = f"Model changed: `{value}`"
        elif self.action == "temperature":
            try:
                number = float(value)
                if not 0 <= number <= 2: raise ValueError()
                BOT_SETTINGS["temperature"] = number
                log_event(f"Temperature changed to {number}")
                result = f"Temperature: `{number}`"
            except ValueError:
                await interaction.response.send_message("Temperature must be between 0 and 2.", ephemeral=True); return
        elif self.action == "tokens":
            try:
                number = int(value)
                if not 1 <= number <= 8192: raise ValueError()
                BOT_SETTINGS["max_tokens"] = number
                log_event(f"Max tokens changed to {number}")
                result = f"Max tokens: `{number}`"
            except ValueError:
                await interaction.response.send_message("Max tokens must be between 1 and 8192.", ephemeral=True); return
        elif self.action == "prompt":
            BOT_SETTINGS["prompt"] = value
            log_event("System prompt updated")
            result = "System prompt updated."
        elif self.action == "user":
            try:
                uid = int(value); meta = USER_META.get(uid, {})
                record = get_user_record(uid) or {}
                result = (f"User: `{meta.get('name', record.get('username', 'Unknown'))}`\nID: `{uid}`\n"
                          f"Requests: `{USER_STATS.get(uid, 0)}`\nHistory messages: `{len(USER_HISTORIES.get(uid, []))}`\n"
                          f"Archived messages: `{len(record.get('messages', []))}`\nBlocked: `{uid in BLOCKED_USERS}`\n"
                          f"Last seen: `{meta.get('last_seen', record.get('last_seen', 'Unknown'))}`")
            except ValueError:
                await interaction.response.send_message("Invalid user ID.", ephemeral=True); return
        elif self.action in ("block", "unblock"):
            try:
                uid = int(value)
                if self.action == "block":
                    BLOCKED_USERS.add(uid); USER_HISTORIES.pop(uid, None)
                    log_event(f"User {uid} blocked"); result = f"User `{uid}` blocked."
                else:
                    BLOCKED_USERS.discard(uid)
                    log_event(f"User {uid} unblocked"); result = f"User `{uid}` unblocked."
            except ValueError:
                await interaction.response.send_message("Invalid user ID.", ephemeral=True); return
        elif self.action == "say":
            try:
                parts = value.split(maxsplit=1)
                if len(parts) != 2: raise ValueError("Format: CHANNEL_ID TEXT")
                channel_id = int(parts[0])
                target = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
                await target.send(parts[1])
                log_event(f"Message sent to channel {channel_id}")
                result = "Message sent."
            except Exception as e:
                await interaction.response.send_message(f"Could not send message: `{str(e)[:250]}`", ephemeral=True); return
        elif self.action == "broadcast":
            await interaction.response.defer(ephemeral=True)
            sent, failed = 0, 0
            for guild in bot.guilds:
                me = guild.me
                if me is None:
                    failed += 1; continue
                for target in guild.text_channels:
                    if target.permissions_for(me).send_messages:
                        try:
                            await target.send(value[:1900]); sent += 1; break
                        except Exception:
                            failed += 1
            log_event(f"Broadcast sent to {sent} guilds")
            await interaction.followup.send(f"Broadcast finished.\nGuilds reached: `{sent}`\nFailed attempts: `{failed}`", ephemeral=True)
            return
        await interaction.response.send_message(f"ELITE LUXURY\n{result}", ephemeral=True)


class ConfirmClearView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
    @discord.ui.button(label="CONFIRM CLEAR ALL", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        USER_HISTORIES.clear(); HISTORY_LOADED.clear(); USER_LAST_REQUEST.clear()
        log_event("All in-memory user histories cleared")
        await interaction.response.edit_message(content="All active conversation histories have been cleared. Archived chats remain in GitHub. Use !c to delete archived records.", view=None)
    @discord.ui.button(label="CANCEL", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        await interaction.response.edit_message(content="Action cancelled.", view=None)


class ModuleButton(discord.ui.Button):
    def __init__(self, label, style, action):
        super().__init__(label=label, style=style)
        self.action = action
    async def callback(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        action = self.action
        modal_map = {
            "model": ("Change AI Model", "Groq Model ID"),
            "temperature": ("Temperature Control", "Value 0-2"),
            "tokens": ("Max Tokens", "Value 1-8192"),
            "prompt": ("System Prompt Editor", "New system prompt"),
            "user": ("User Profile", "Discord User ID"),
            "block": ("Block User", "Discord User ID"),
            "unblock": ("Unblock User", "Discord User ID"),
            "broadcast": ("Global Broadcast", "Message to send"),
            "say": ("Send Message", "CHANNEL_ID TEXT")
        }
        if action in modal_map:
            title, label = modal_map[action]
            await interaction.response.send_modal(ValueModal(title, label, action))
        elif action == "clear":
            await interaction.response.send_message("Confirm clearing all active in-memory histories. The GitHub archive is not deleted.", view=ConfirmClearView(), ephemeral=True)
        elif action == "toggle":
            global BOT_ENABLED
            BOT_ENABLED = not BOT_ENABLED
            log_event(f"Bot replies {'enabled' if BOT_ENABLED else 'disabled'}")
            await interaction.response.edit_message(embed=make_category("chat"), view=ModuleView("chat"))


class BackButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="BACK TO OVERVIEW", style=discord.ButtonStyle.secondary, row=4)
    async def callback(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        await interaction.response.edit_message(embed=make_dashboard(), view=AdminView())


class ModuleView(discord.ui.View):
    def __init__(self, category):
        super().__init__(timeout=900)
        actions = {
            "ai": [("CHANGE MODEL", discord.ButtonStyle.primary, "model"), ("TEMPERATURE", discord.ButtonStyle.secondary, "temperature"), ("MAX TOKENS", discord.ButtonStyle.secondary, "tokens"), ("EDIT PROMPT", discord.ButtonStyle.danger, "prompt")],
            "users": [("USER PROFILE", discord.ButtonStyle.primary, "user"), ("BLOCK USER", discord.ButtonStyle.danger, "block"), ("UNBLOCK USER", discord.ButtonStyle.success, "unblock"), ("CLEAR HISTORIES", discord.ButtonStyle.danger, "clear")],
            "chat": [("TOGGLE BOT", discord.ButtonStyle.primary, "toggle"), ("SEND TO CHANNEL", discord.ButtonStyle.secondary, "say")],
            "broadcast": [("GLOBAL BROADCAST", discord.ButtonStyle.success, "broadcast"), ("SEND TO CHANNEL", discord.ButtonStyle.secondary, "say")]
        }
        for label, style, action in actions.get(category, []):
            self.add_item(ModuleButton(label, style, action))
        self.add_item(BackButton())


class CategorySelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=label, value=value, description=description) for value, label, description in CATEGORIES]
        super().__init__(placeholder="SELECT CONTROL MODULE", min_values=1, max_values=1, options=options)
    async def callback(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        category = self.values[0]
        await interaction.response.edit_message(embed=make_category(category), view=ModuleView(category))


class AdminView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(CategorySelect())
    async def interaction_check(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return False
        return True
    @discord.ui.button(label="OVERVIEW", style=discord.ButtonStyle.secondary, row=1)
    async def overview(self, interaction, button):
        await interaction.response.edit_message(embed=make_dashboard(), view=AdminView())
    @discord.ui.button(label="REFRESH", style=discord.ButtonStyle.primary, row=1)
    async def refresh(self, interaction, button):
        await interaction.response.edit_message(embed=make_dashboard(), view=AdminView())
    @discord.ui.button(label="CLOSE", style=discord.ButtonStyle.danger, row=1)
    async def close(self, interaction, button):
        await interaction.response.edit_message(content="CONTROL CENTER CLOSED.", embed=None, view=None)


# ================= ARCHIVE PANEL =================
def make_archive_list_embed(query=""):
    rows = get_archive_users(query)
    embed = luxury_embed("BABIJON AI | CHAT ARCHIVE", "## PRIVATE CONVERSATION ARCHIVE\nАрхив переписок с Babijon AI.", GOLD)
    embed.add_field(name="DATABASE", value=f"Users found: `{len(rows)}`\nSearch: `{query or 'ALL USERS'}`\nStorage: `Private GitHub JSON`", inline=False)
    if rows:
        embed.add_field(name="USERS", value="\n\n".join(f"**{discord.utils.escape_markdown(r['username'])}**\nID: `{r['user_id']}` | Messages: `{r['message_count']}`" for r in rows)[:1024], inline=False)
    else:
        embed.add_field(name="USERS", value="Архив пуст или пользователи не найдены.", inline=False)
    return embed


def make_archive_chat_embed(user_id, page):
    record = get_user_record(user_id) or {}
    messages = get_archive_messages(user_id, page, 10)
    total = len(record.get("messages", []))
    pages = max(1, (total + 9) // 10)
    embed = luxury_embed("CHAT ARCHIVE | CONVERSATION", f"**User:** {discord.utils.escape_markdown(record.get('username', 'Unknown'))}\n**Discord ID:** `{user_id}`\n**Messages:** `{total}`\n**Page:** `{page + 1}/{pages}`", BURGUNDY)
    if messages:
        lines = []
        for m in messages:
            role = "USER" if m.get("role") == "user" else "BABIJON"
            content = discord.utils.escape_mentions(str(m.get("content", ""))[:650]).replace("```", "'''")
            try:
                date = datetime.fromisoformat(m.get("created_at", "")).astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M")
            except Exception:
                date = "Unknown date"
            lines.append(f"**{role}** · `{date} UTC`\n{content}")
        embed.description += "\n\n" + "\n\n".join(lines)
    else:
        embed.description += "\n\nИстория пока пустая."
    return embed


class ArchiveChatView(discord.ui.View):
    def __init__(self, user_id, page=0):
        super().__init__(timeout=900)
        self.user_id, self.page = user_id, page
        record = get_user_record(user_id) or {}
        self.total_pages = max(1, (len(record.get("messages", [])) + 9) // 10)
        self.previous.disabled = page <= 0
        self.next.disabled = page >= self.total_pages - 1
    async def interaction_check(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True)
            return False
        return True
    @discord.ui.button(label="PREVIOUS", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction, button):
        self.page = max(0, self.page - 1)
        await interaction.response.edit_message(embed=make_archive_chat_embed(self.user_id, self.page), view=ArchiveChatView(self.user_id, self.page))
    @discord.ui.button(label="NEXT", style=discord.ButtonStyle.primary)
    async def next(self, interaction, button):
        self.page = min(self.total_pages - 1, self.page + 1)
        await interaction.response.edit_message(embed=make_archive_chat_embed(self.user_id, self.page), view=ArchiveChatView(self.user_id, self.page))
    @discord.ui.button(label="DELETE USER ARCHIVE", style=discord.ButtonStyle.danger, row=1)
    async def delete(self, interaction, button):
        delete_archive_user(self.user_id)
        USER_HISTORIES.pop(self.user_id, None)
        HISTORY_LOADED.discard(self.user_id)
        USER_LAST_REQUEST.pop(self.user_id, None)
        USER_META.pop(self.user_id, None)
        log_event(f"Archive deleted for user {self.user_id}")
        await interaction.response.edit_message(content=f"Archive for `{self.user_id}` deleted. GitHub sync pending.", embed=None, view=None)
    @discord.ui.button(label="BACK TO USERS", style=discord.ButtonStyle.secondary, row=1)
    async def back(self, interaction, button):
        await interaction.response.edit_message(embed=make_archive_list_embed(), view=ArchiveView())


class ArchiveUserSelect(discord.ui.Select):
    def __init__(self, rows=None):
        rows = get_archive_users() if rows is None else rows
        options = [discord.SelectOption(label=str(r["username"])[:95] or "Unknown", value=str(r["user_id"]), description=f"ID: {r['user_id']} | Messages: {r['message_count']}"[:100]) for r in rows]
        if not options:
            options = [discord.SelectOption(label="No users found", value="none", description="Archive is empty")]
        super().__init__(placeholder="SELECT USER", min_values=1, max_values=1, options=options, disabled=not rows)
    async def callback(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        if self.values[0] == "none":
            await interaction.response.send_message("No archived users.", ephemeral=True); return
        uid = int(self.values[0])
        await interaction.response.edit_message(embed=make_archive_chat_embed(uid, 0), view=ArchiveChatView(uid, 0))


class ArchiveSearchModal(discord.ui.Modal):
    def __init__(self):
        super().__init__(title="SEARCH CHAT ARCHIVE")
        self.search_input = discord.ui.TextInput(label="Username or Discord ID", placeholder="Enter name or ID", max_length=100, required=False)
        self.add_item(self.search_input)
    async def on_submit(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return
        query = self.search_input.value.strip()
        await interaction.response.edit_message(embed=make_archive_list_embed(query), view=ArchiveView(query))


class ArchiveView(discord.ui.View):
    def __init__(self, query=""):
        super().__init__(timeout=900)
        self.query = query
        self.add_item(ArchiveUserSelect(get_archive_users(query)))
    async def interaction_check(self, interaction):
        if not admin_check(interaction):
            await interaction.response.send_message("ACCESS DENIED", ephemeral=True); return False
        return True
    @discord.ui.button(label="SEARCH", style=discord.ButtonStyle.primary, row=1)
    async def search(self, interaction, button):
        await interaction.response.send_modal(ArchiveSearchModal())
    @discord.ui.button(label="ALL USERS", style=discord.ButtonStyle.secondary, row=1)
    async def all_users(self, interaction, button):
        await interaction.response.edit_message(embed=make_archive_list_embed(), view=ArchiveView())
    @discord.ui.button(label="REFRESH", style=discord.ButtonStyle.success, row=1)
    async def refresh(self, interaction, button):
        await interaction.response.edit_message(embed=make_archive_list_embed(self.query), view=ArchiveView(self.query))
    @discord.ui.button(label="CLOSE", style=discord.ButtonStyle.danger, row=1)
    async def close(self, interaction, button):
        await interaction.response.edit_message(content="CHAT ARCHIVE CLOSED.", embed=None, view=None)

# ================= COMMANDS =================
@bot.command(name="forget")
async def forget_command(ctx):
    if not isinstance(ctx.channel, discord.DMChannel):
        await ctx.reply("Команда `!forget` работает в личных сообщениях с ботом.", mention_author=False)
        return
    uid = ctx.author.id
    delete_archive_user(uid)
    USER_HISTORIES.pop(uid, None)
    HISTORY_LOADED.discard(uid)
    USER_LAST_REQUEST.pop(uid, None)
    USER_META.pop(uid, None)
    await ctx.send("Твоя сохранённая история удалена из архива. Синхронизация с GitHub будет выполнена автоматически.")
    log_event(f"User {uid} deleted own archive")


# ================= ADMIN COMMANDS =================
async def handle_admin_command(message):
    global BOT_ENABLED
    parts = message.content.strip().split(maxsplit=2)
    action = parts[1].lower() if len(parts) > 1 else "help"
    param = parts[2] if len(parts) > 2 else ""
    channel = message.channel
    if action in ("help", ""):
        await channel.send(embed=make_dashboard(), view=AdminView())
    elif action == "status":
        await channel.send(embed=make_dashboard())
    elif action == "temp" and param:
        try:
            value = float(param)
            if not 0 <= value <= 2: raise ValueError()
            BOT_SETTINGS["temperature"] = value
            log_event(f"Temperature changed to {value}")
            await channel.send(f"Temperature: `{value}`")
        except ValueError:
            await channel.send("Допустимый диапазон temperature: 0-2.")
    elif action == "model" and param:
        BOT_SETTINGS["model"] = param.strip()
        log_event(f"Model changed to {param}")
        await channel.send(f"New model: `{BOT_SETTINGS['model']}`")
    elif action == "tokens" and param:
        try:
            value = int(param)
            if not 1 <= value <= 8192: raise ValueError()
            BOT_SETTINGS["max_tokens"] = value
            log_event(f"Max tokens changed to {value}")
            await channel.send(f"Max tokens: `{value}`")
        except ValueError:
            await channel.send("Max tokens must be between 1 and 8192.")
    elif action == "prompt":
        await channel.send("Открой раздел AI в панели управления.", view=ModuleView("ai"))
    elif action == "toggle":
        BOT_ENABLED = not BOT_ENABLED
        log_event(f"Bot replies {'enabled' if BOT_ENABLED else 'disabled'}")
        await channel.send(f"Bot replies: `{'ENABLED' if BOT_ENABLED else 'DISABLED'}`")
    elif action == "clear":
        if param:
            try:
                uid = int(param)
                USER_HISTORIES.pop(uid, None); HISTORY_LOADED.discard(uid); USER_LAST_REQUEST.pop(uid, None)
                delete_archive_user(uid)
                log_event(f"History and archive cleared for {uid}")
                await channel.send(f"History and archive for `{uid}` deleted.")
            except ValueError:
                await channel.send("Неверный ID.")
        else:
            await channel.send("Подтверди очистку активных историй. Архив GitHub не будет удалён.", view=ConfirmClearView())
    elif action == "users":
        rows = get_archive_users()
        if not rows:
            await channel.send("Пользователей пока нет.")
        else:
            await channel.send("USER DATABASE:\n" + "\n".join(f"`{r['user_id']}` {r['username']} · {r['message_count']} messages" for r in rows))
    elif action == "user" and param:
        try:
            uid = int(param); meta = USER_META.get(uid, {}); record = get_user_record(uid) or {}
            await channel.send(f"User: `{meta.get('name', record.get('username', 'Unknown'))}`\nID: `{uid}`\nRequests: `{USER_STATS.get(uid, 0)}`\nHistory: `{len(USER_HISTORIES.get(uid, []))}`\nArchived messages: `{len(record.get('messages', []))}`\nBlocked: `{uid in BLOCKED_USERS}`")
        except ValueError:
            await channel.send("Неверный ID.")
    elif action == "block" and param:
        try:
            uid = int(param); BLOCKED_USERS.add(uid); USER_HISTORIES.pop(uid, None)
            log_event(f"User {uid} blocked"); await channel.send(f"User `{uid}` blocked.")
        except ValueError:
            await channel.send("Неверный ID.")
    elif action == "unblock" and param:
        try:
            uid = int(param); BLOCKED_USERS.discard(uid)
            log_event(f"User {uid} unblocked"); await channel.send(f"User `{uid}` unblocked.")
        except ValueError:
            await channel.send("Неверный ID.")
    elif action == "say" and param:
        parts2 = param.split(" ", 1)
        if len(parts2) < 2:
            await channel.send("Формат: `!p say CHANNEL_ID TEXT`"); return
        try:
            target_id = int(parts2[0]); target = bot.get_channel(target_id) or await bot.fetch_channel(target_id)
            await target.send(parts2[1]); log_event(f"Message sent to channel {target_id}")
            await channel.send("Message sent.")
        except Exception as e:
            await channel.send(f"Не удалось отправить: `{str(e)[:300]}`")
    elif action == "broadcast" and param:
        sent = 0
        for guild in bot.guilds:
            me = guild.me
            if me is None: continue
            for target in guild.text_channels:
                if target.permissions_for(me).send_messages:
                    try:
                        await target.send(param[:1900]); sent += 1; break
                    except Exception:
                        pass
        log_event(f"Broadcast sent to {sent} guilds")
        await channel.send(f"Broadcast complete. Reached `{sent}` guilds.")
    elif action == "logs":
        await channel.send("```text\n" + ("\n".join(list(EVENT_LOG)[-20:]) or "No events.") + "\n```")
    elif action == "analytics":
        await channel.send(embed=make_category("analytics"))
    elif action == "system":
        await channel.send(embed=make_category("system"))
    elif action == "security":
        await channel.send(embed=make_category("security"))
    elif action == "sync":
        ok = await asyncio.to_thread(sync_github_archive)
        await channel.send("GitHub sync complete." if ok else "GitHub sync failed. Check Render logs.")
    else:
        await channel.send("Commands: `!p`, `!p status`, `!p temp 1.1`, `!p model MODEL`, `!p tokens 600`, `!p prompt`, `!p toggle`, `!p users`, `!p user ID`, `!p block ID`, `!p unblock ID`, `!p clear [ID]`, `!p say CHANNEL_ID TEXT`, `!p broadcast TEXT`, `!p logs`, `!p analytics`, `!p system`, `!p security`, `!p sync`.")

async def handle_archive_command(message):
    if not is_admin(message.author):
        return
    await message.channel.send(embed=make_archive_list_embed(), view=ArchiveView())


# ================= MESSAGE HANDLER =================
@bot.event
async def on_message(message):
    global TOTAL_MESSAGES
    if message.author.bot:
        return
    TOTAL_MESSAGES += 1
    if is_admin(message.author):
        if message.content == "!p" or message.content.startswith("!p "):
            await handle_admin_command(message)
            return
        if message.content == "!c" or message.content.startswith("!c "):
            await handle_archive_command(message)
            return
    # Commands in DMs must be dispatched before the normal DM-to-AI handler.
    if message.content.strip().lower() == "!forget":
        await bot.process_commands(message)
        return
    if isinstance(message.channel, discord.DMChannel):
        if not message.content.strip():
            return
        async with message.channel.typing():
            response = await get_ai_response(message.author.id, message.content, message.author)
        await send_long_message(message.channel, response)
        return
    if message.content.startswith("!ask"):
        parts = message.content.split(maxsplit=1)
        if len(parts) < 2:
            await message.reply("Напиши вопрос после `!ask`.")
            return
        async with message.channel.typing():
            response = await get_ai_response(message.author.id, parts[1], message.author)
        await send_long_message(message.channel, response)
        return
    await bot.process_commands(message)


@bot.event
async def on_ready():
    log_event(f"Discord connected as {bot.user}")
    logging.info("Logged in as %s (%s)", bot.user, bot.user.id)


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return
    log_event(f"Discord command error: {error}", "ERROR")


# ================= FLASK =================
app = Flask(__name__)

@app.route("/")
def home():
    return f"Babijon AI {VERSION} is alive!"

@app.route("/health")
def health():
    return {"status": "online", "bot": bot.is_ready(), "version": VERSION, "uptime": format_uptime(), "github_sync": last_sync}


def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)), debug=False, use_reloader=False, threaded=True)


# ================= RENDER PINGER =================
PING_INTERVAL = 600
PING_URL = os.getenv("PING_URL") or os.getenv("RENDER_EXTERNAL_URL")

def run_pinger():
    if not PING_URL:
        logging.warning("PING_URL not configured. Self-ping disabled.")
        return
    url = PING_URL if PING_URL.rstrip("/").endswith("/health") else PING_URL.rstrip("/") + "/health"
    logging.info("Render self-pinger enabled: %s", url)
    while True:
        time.sleep(PING_INTERVAL)
        try:
            response = requests.get(url, timeout=20)
            logging.info("Render ping: HTTP %s", response.status_code)
        except Exception:
            logging.exception("Render ping failed")


# ================= STARTUP =================
if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing!")
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is missing!")
    if not GITHUB_TOKEN or not GITHUB_REPO:
        raise RuntimeError("GITHUB_TOKEN and GITHUB_REPO are required for persistent archive storage!")
    if ADMIN_ID == 0:
        logging.warning("ADMIN_ID is not configured!")

    # Download the existing archive before starting Discord. Any auth/network error stops startup
    # rather than replacing a real remote archive with an empty file.
    load_github_archive()
    if archive_dirty:
        if not sync_github_archive():
            raise RuntimeError("Could not create initial GitHub archive file")
    threading.Thread(target=sync_worker, daemon=True).start()
    threading.Thread(target=run_flask, daemon=True).start()
    threading.Thread(target=run_pinger, daemon=True).start()
    logging.info("BABIJON AI %s starting...", VERSION)
    try:
        bot.run(DISCORD_TOKEN)
    finally:
        try:
            sync_github_archive()
        except Exception:
            logging.exception("Final GitHub sync failed")
