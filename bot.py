import discord
from discord.ext import commands
import requests
import threading
import os
from flask import Flask

# === НАСТРОЙКИ BABIJON AI ===
# ⚠️ ТОКЕНЫ БУДУТ ВЗЯТЫ ИЗ RENDER ENVIRONMENT VARIABLES!
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0")) 

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# Глобальные настройки бота (управляются через админку)
BOT_SETTINGS = {
    "temperature": 0.8,
    "model": "llama3-8b-8192",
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

USER_HISTORIES = {}  # Хранилище диалогов {user_id: [messages]}

# === ФУНКЦИЯ ОТВЕТА ИИ ===
def get_ai_response(user_id, prompt):
    if user_id not in USER_HISTORIES:
        USER_HISTORIES[user_id] = []
    
    history = USER_HISTORIES[user_id][-6:] 
    
    messages = [{"role": "system", "content": BOT_SETTINGS["prompt"]}] + history + [{"role": "user", "content": prompt}]
    
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    data = {
        "model": BOT_SETTINGS["model"],
        "messages": messages,
        "temperature": BOT_SETTINGS["temperature"],
        "max_tokens": 300
    }
    
    try:
        resp = requests.post(url, headers=headers, json=data, timeout=15)
        result = resp.json()
        if 'error' in result:
            return "⚠️ API отвалился. Попробуй позже, бля."
        
        reply = result['choices'][0]['message']['content']
        USER_HISTORIES[user_id].append({"role": "user", "content": prompt})
        USER_HISTORIES[user_id].append({"role": "assistant", "content": reply})
        return reply
    except Exception as e:
        return f"❌ Че за хуйня: {str(e)}"

# === FLASK ДЛЯ ПИНГА (RENDER) ===
app = Flask(__name__)
@app.route('/')
def home():
    return "Babijon AI is alive 👻"

def run_flask():
    app.run(host='0.0.0.0', port=8080)

# === АДМИНКА (ТОЛЬКО ДЛЯ ТЕБЯ) ===
@bot.command(name='p')
async def admin_panel(ctx):
    if ctx.author.id != ADMIN_ID:
        await ctx.send("🚫 Ты кто такой? Вали отсюда, бля.")
        return
    
    embed = discord.Embed(title="👻 Babijon AI | Admin Panel", color=0x8A2BE2)
    embed.add_field(name="📊 Статус", value=f"Пинг: {round(bot.latency * 1000)}ms\nAPI: Online\nМодель: {BOT_SETTINGS['model']}\nTemp: {BOT_SETTINGS['temperature']}", inline=False)
    embed.add_field(name="⚙️ Управление", 
        value="`!p status` — полный статус\n"
              "`!p say [текст]` — сказать от бота\n"
              "`!p reload` — перезагрузить промпт\n"
              "`!p eval [код]` — выполнить Python\n"
              "`!p temp [0-2]` — изменить креативность\n"
              "`!p model [название]` — сменить модель\n"
              "`!p clear [id]` — очистить историю юзера\n"
              "`!p users` — список активных юзеров\n"
              "`!p help` — это меню", 
        inline=False)
    embed.set_footer(text="Babijon AI v2.0 | Owner Only")
    
    try:
        await ctx.author.send(embed=embed)
        await ctx.send("✅ Панель в ЛС.", delete_after=3)
    except:
        await ctx.send("❌ Не могу отправить в ЛС. Разрешения?")

# Обработка админ-команд в ЛС
@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
    
    # Админка только в ЛС и только для тебя
    if isinstance(message.channel, discord.DMChannel) and message.author.id == ADMIN_ID and message.content.startswith('!p '):
        args = message.content[3:].strip().split(' ', 1)
        action = args[0]
        param = args[1] if len(args) > 1 else None
        
        if action == 'status':
            await message.channel.send(f"📊 Пинг: {round(bot.latency*1000)}ms | Модель: {BOT_SETTINGS['model']} | Temp: {BOT_SETTINGS['temperature']} | Юзеров: {len(USER_HISTORIES)}")
            
        elif action == 'say' and param:
            await message.channel.send(param)
            await message.channel.send("✅ Отправлено.")
            
        elif action == 'reload':
            await message.channel.send("🔄 Промпт обновлен.")
            
        elif action == 'eval' and param:
            try:
                res = eval(param)
                await message.channel.send(f"✅ `{res}`")
            except Exception as e:
                await message.channel.send(f"❌ `{e}`")
                
        elif action == 'temp' and param:
            try:
                t = float(param)
                if 0 <= t <= 2:
                    BOT_SETTINGS["temperature"] = t
                    await message.channel.send(f"✅ Температура изменена на {t}")
                else:
                    await message.channel.send("❌ Диапазон: 0-2")
            except ValueError:
                await message.channel.send("❌ Введи число")
                
        elif action == 'model' and param:
            BOT_SETTINGS["model"] = param
            await message.channel.send(f"✅ Модель изменена на {param}")
            
        elif action == 'clear':
            if param:
                uid = int(param)
                if uid in USER_HISTORIES:
                    del USER_HISTORIES[uid]
                    await message.channel.send(f"✅ История {uid} удалена")
                else:
                    await message.channel.send("❌ Юзер не найден")
            else:
                USER_HISTORIES.clear()
                await message.channel.send("✅ Вся история очищена")
                
        elif action == 'users':
            ids = list(USER_HISTORIES.keys())
            await message.channel.send(f"👥 Активные ({len(ids)}): {ids[:10]}...")
            
        elif action == 'help':
            await message.channel.send("Используй !p без аргументов для меню")
        
        return  # Не даем ИИ отвечать на админ-команды

    # Обычные ответы всем пользователям
    if isinstance(message.channel, discord.DMChannel):
        async with message.channel.typing():
            resp = get_ai_response(message.author.id, message.content)
        await message.channel.send(resp)
        return
    
    if message.content.startswith('!ask'):
        prompt = message.content[4:].strip()
        if prompt:
            async with message.channel.typing():
                resp = get_ai_response(message.author.id, prompt)
            await message.channel.send(resp)
    
    await bot.process_commands(message)

# === ЗАПУСК ===
if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    print("👻 Babijon AI запускается...")
    bot.run(DISCORD_TOKEN)
