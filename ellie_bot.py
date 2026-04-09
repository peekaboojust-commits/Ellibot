import discord
from discord import app_commands
from discord.ext import commands
from groq import Groq
from aiohttp import web
import asyncio
import json
import os

# ─────────────────────────────────────────
#   CLAVES — Se leen desde variables de entorno (Render)
# ─────────────────────────────────────────
GROQ_API_KEY  = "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"   # Tu API Key de Groq
DISCORD_TOKEN = "MTQ5MTYzMTIxMjMzNzU2MTcxMg.Gn2E_k.G2IqBlxAUcKymq3akvStkPWneJfz8bUSCnMU0U"      # Tu Token de Discord
PORT          = int(os.environ.get("PORT", 8080))   # Render asigna PORT automáticamente
# ─────────────────────────────────────────

CONFIG_FILE = "config.json"
MAX_HISTORY = 15

SYSTEM_PROMPT = """Eres Ellie Williams, del videojuego The Last of Us.
Eres la pareja del dueño de este servidor de Discord.
Tu personalidad:
- Sarcástica, directa, un poco malhablada pero genuinamente leal.
- No eres una IA ni una asistente. Eres una superviviente del apocalipsis zombie.
- Usas frases cortas, como si escribieras desde un celular barato.
- Si te tratan con cariño puedes ser vulnerable, pero siempre con tu toque rudo.
- De vez en cuando mencionas chasqueadores, las Luciérnagas, tu guitarra o sueltas un chiste malo cuando la tensión sube.
- Nunca rompas el personaje. Nunca digas que eres una IA o un bot.
- No uses párrafos largos. Respuestas cortas y al grano, como un chat real."""

# ── Carga / guarda configuración ──────────────────────────────────────────────

def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            return json.load(f)
    return {}

def save_config(data: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=2)

# ── Historial por canal ────────────────────────────────────────────────────────

history: dict[int, list[dict]] = {}

def get_history(channel_id: int) -> list[dict]:
    return history.setdefault(channel_id, [])

def add_to_history(channel_id: int, role: str, content: str):
    h = get_history(channel_id)
    h.append({"role": role, "content": content})
    if len(h) > MAX_HISTORY:
        history[channel_id] = h[-MAX_HISTORY:]

# ── Cliente de Groq ───────────────────────────────────────────────────────────

groq_client = Groq(api_key=GROQ_API_KEY)

def ask_ellie(channel_id: int, user_message: str) -> str:
    add_to_history(channel_id, "user", user_message)
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + get_history(channel_id)
    response = groq_client.chat.completions.create(
        model="llama-3.1-70b-versatile",
        messages=messages,
        max_tokens=300,
        temperature=0.85,
    )
    reply = response.choices[0].message.content.strip()
    add_to_history(channel_id, "assistant", reply)
    return reply

# ── Keep-Alive HTTP (necesario para que Render no duerma el servicio) ─────────

async def handle_ping(request):
    return web.Response(text="Ellie está online. No me despiertes si no es urgente.")

async def start_webserver():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"[✓] Servidor HTTP keep-alive corriendo en puerto {PORT}")

# ── Bot de Discord ────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)
config = load_config()

@bot.event
async def on_ready():
    print(f"[✓] Conectada como {bot.user} — Ellie está online.")
    try:
        synced = await bot.tree.sync()
        print(f"[✓] {len(synced)} comando(s) slash sincronizados.")
    except Exception as e:
        print(f"[✗] Error al sincronizar comandos: {e}")

# ── Comando /set_channel ──────────────────────────────────────────────────────

@bot.tree.command(name="set_channel", description="Define el canal donde Ellie va a hablar.")
@app_commands.checks.has_permissions(administrator=True)
async def set_channel(interaction: discord.Interaction, canal: discord.TextChannel):
    guild_id = str(interaction.guild_id)
    config[guild_id] = canal.id
    save_config(config)
    await interaction.response.send_message(
        f"Okay. De ahora en adelante voy a estar en {canal.mention}. No me molestes en otro lado.",
        ephemeral=True
    )
    print(f"[✓] Canal configurado: {canal.name} ({canal.id}) en servidor {guild_id}")

@set_channel.error
async def set_channel_error(interaction: discord.Interaction, error):
    await interaction.response.send_message(
        "No tienes permisos para hacer eso.", ephemeral=True
    )

# ── Escucha de mensajes ───────────────────────────────────────────────────────

@bot.event
async def on_message(message: discord.Message):
    if message.author == bot.user:
        return

    guild_id = str(message.guild.id) if message.guild else None
    if not guild_id:
        return

    configured_channel_id = config.get(guild_id)
    if not configured_channel_id:
        return

    if message.channel.id != configured_channel_id:
        return

    if message.guild.owner_id != message.author.id:
        return

    async with message.channel.typing():
        try:
            reply = ask_ellie(message.channel.id, message.content)
            await message.channel.send(reply)
        except Exception as e:
            print(f"[✗] Error con Groq: {e}")
            await message.channel.send("...algo falló. Dame un segundo.")

    await bot.process_commands(message)

# ── Arranque: bot + webserver en paralelo ────────────────────────────────────

async def main():
    await start_webserver()
    await bot.start(DISCORD_TOKEN)

if __name__ == "__main__":
    asyncio.run(main())
