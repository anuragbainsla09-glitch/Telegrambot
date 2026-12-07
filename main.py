import os
import asyncio
import tempfile
import glob
import logging
import threading
from flask import Flask

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

import yt_dlp

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

MAX_SIZE = 49 * 1024 * 1024

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- FIX 1: Ye 2 line add ki hai ---
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

# --- FIX 2: Lock ko yaha nahi banaya, baad me banega ---
download_lock = None

# --- Render FREE ke liye Web Server ---
web_app = Flask(__name__)

@web_app.route('/')
def home():
    return "Bot is Running!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)

# --- Bot Code ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("⛔ This is a private bot.")
        return
    await update.message.reply_text(
        "👋 Welcome to Private Video Downloader!\n\n"
        "📥 Send any supported video link.\n"
        "🎬 I will download and send the video here."
    )

def download_video(url, folder):
    options = {
        "format": "best[ext=mp4]/best",
        "outtmpl": os.path.join(folder, "%(title).80s-%(id)s.%(ext)s"),
        "noplaylist": True,
        "max_filesize": MAX_SIZE,
        "socket_timeout": 25,
        "retries": 2,
        "fragment_retries": 2,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
    files = [f for f in glob.glob(os.path.join(folder, "*")) if os.path.isfile(f) and not f.endswith(".part")]
    if not files:
        raise Exception("Video file not found.")
    filepath = max(files, key=os.path.getsize)
    if os.path.getsize(filepath) > MAX_SIZE:
        raise Exception("Video is larger than 49 MB.")
    return filepath, info.get("title", "Downloaded Video")

async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global download_lock
    # --- FIX 3: Lock ab yaha banega jab bot chal raha hoga ---
    if download_lock is None:
        download_lock = asyncio.Lock()
    user = update.effective_user
    message = update.message
    if user.id != OWNER_ID:
        await message.reply_text("⛔ You are not authorized.")
        return
    url = message.text.strip()
    if not url.startswith(("https://", "http://")):
        await message.reply_text("❌ Please send a valid video URL.")
        return
    if download_lock.locked():
        await message.reply_text("⏳ Another video is downloading. Please wait.")
        return
    status = await message.reply_text("⏳ Processing your video...\nPlease wait.")
    async with download_lock:
        try:
            with tempfile.TemporaryDirectory() as folder:
                filepath, title = await asyncio.to_thread(download_video, url, folder)
                await status.edit_text("📤 Download complete! Uploading to Telegram...")
                with open(filepath, "rb") as video:
                    await message.reply_video(video=video, caption=f"🎬 {title}", supports_streaming=True, read_timeout=180, write_timeout=180)
            await status.delete()
        except Exception as e:
            logger.exception("Download error")
            await status.edit_text(f"❌ Download failed.\n\nReason: {str(e)[:700]}")

def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN environment variable missing!")
    if OWNER_ID == 0:
        raise ValueError("OWNER_ID environment variable missing!")
    # Web Server chalu karo
    threading.Thread(target=run_web, daemon=True).start()
    app = (Application.builder().token(BOT_TOKEN).connect_timeout(30).read_timeout(120).write_timeout(120).build())
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_video))
    print("🤖 Private Video Downloader Bot Started!")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
