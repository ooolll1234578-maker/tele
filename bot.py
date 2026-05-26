"""
VoiseBot v2.0 — Ovoz→Matn + Fayl Konvertori
─────────────────────────────────────────────
• Vosk oflayn STT (O'zbek / Rus / Ingliz)
• Rasm konvertori (PNG ↔ JPG ↔ WEBP)
• Persistent foydalanuvchi sozlamalari
• Rate limiting
• Async audio processing (bot freeze bo'lmaydi)
• /stats buyrug'i
"""

import os
import io
import json
import wave
import logging
import zipfile
import tempfile
import asyncio
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from collections import defaultdict

import requests
from dotenv import load_dotenv
from PIL import Image
from pydub import AudioSegment
from vosk import Model, KaldiRecognizer

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

from keep_alive import keep_alive

# ── Sozlamalar ──────────────────────────────────────────────────────────────
load_dotenv()

BOT_TOKEN     = os.getenv("BOT_TOKEN")
DEFAULT_LANG  = os.getenv("VOSK_MODEL_LANG", "uz")
SETTINGS_FILE = "user_settings.json"
VERSION       = "2.0.0"

MODELS = {
    "uz": {
        "url":  "https://alphacephei.com/vosk/models/vosk-model-small-uz-0.22.zip",
        "path": "vosk-model-small-uz-0.22",
        "name": "O'zbek 🇺🇿",
    },
    "ru": {
        "url":  "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip",
        "path": "vosk-model-small-ru-0.22",
        "name": "Русский 🇷🇺",
    },
    "en": {
        "url":  "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        "path": "vosk-model-small-en-us-0.15",
        "name": "English 🇺🇸",
    },
}

IMAGE_EXTS = {".webp", ".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".gif", ".ico"}
AUDIO_EXTS = {".ogg", ".mp3", ".wav", ".m4a", ".flac", ".opus", ".aac", ".wma"}
FORMAT_MAP = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP"}

RATE_LIMIT_SECONDS = 3  # Foydalanuvchi so'rovlar orasidagi minimal vaqt

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Global state
_model_cache: dict[str, Model] = {}
_rate_limit: dict[int, float]  = defaultdict(float)
_executor = ThreadPoolExecutor(max_workers=3)

# Statistika (xotira ichida — restart qilganda nollanadi)
_stats = {
    "voice_processed":   0,
    "images_converted":  0,
    "total_users":       set(),
    "started_at":        datetime.now().isoformat(),
}


# ── Persistent foydalanuvchi sozlamalari ─────────────────────────────────────

def _load_settings() -> dict:
    try:
        if Path(SETTINGS_FILE).exists():
            with open(SETTINGS_FILE, "r") as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"Settings yuklashda xato: {e}")
    return {}


def _save_settings(settings: dict) -> None:
    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(settings, f)
    except Exception as e:
        logger.error(f"Settings saqlashda xato: {e}")


_user_settings: dict = _load_settings()


def get_user_lang(user_id: int) -> str:
    return _user_settings.get(str(user_id), {}).get("lang", DEFAULT_LANG)


def set_user_lang(user_id: int, lang: str) -> None:
    uid = str(user_id)
    _user_settings.setdefault(uid, {})["lang"] = lang
    _save_settings(_user_settings)


# ── Rate limiting ────────────────────────────────────────────────────────────

def check_rate_limit(user_id: int) -> bool:
    now = time.monotonic()
    if now - _rate_limit[user_id] < RATE_LIMIT_SECONDS:
        return False
    _rate_limit[user_id] = now
    return True


# ── Model yuklash ────────────────────────────────────────────────────────────

def ensure_model(lang: str) -> str | None:
    cfg = MODELS.get(lang)
    if not cfg:
        return None

    model_path = Path(cfg["path"])
    if model_path.exists():
        return str(model_path)

    logger.info(f"[{lang}] Model yuklanmoqda: {cfg['url']}")
    zip_name = cfg["url"].split("/")[-1]

    try:
        with requests.get(cfg["url"], stream=True, timeout=300) as r:
            r.raise_for_status()
            with open(zip_name, "wb") as f:
                for chunk in r.iter_content(chunk_size=16384):
                    f.write(chunk)

        with zipfile.ZipFile(zip_name, "r") as z:
            z.extractall(".")

        os.remove(zip_name)
        logger.info(f"[{lang}] Model tayyor: {model_path}")
        return str(model_path)

    except Exception as e:
        logger.error(f"[{lang}] Model yuklanmadi: {e}")
        if Path(zip_name).exists():
            os.remove(zip_name)
        return None


def get_model(lang: str) -> Model | None:
    if lang not in _model_cache:
        path = ensure_model(lang)
        if path:
            _model_cache[lang] = Model(path)
    return _model_cache.get(lang)


# ── Ovoz → Matn (sync — executor ichida ishlaydi) ────────────────────────────

def _audio_to_text_sync(audio_path: str, lang: str) -> str:
    """CPU-heavy operatsiya, ThreadPoolExecutor'da bajariladi."""
    model = get_model(lang)
    if not model:
        return "❌ Model topilmadi. /lang buyrug'i bilan tilni tekshiring."

    audio = AudioSegment.from_file(audio_path)
    audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)

    wav_path = audio_path + "_conv.wav"
    audio.export(wav_path, format="wav")

    try:
        wf  = wave.open(wav_path, "rb")
        rec = KaldiRecognizer(model, wf.getframerate())
        rec.SetWords(True)

        parts: list[str] = []
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                res = json.loads(rec.Result())
                if res.get("text"):
                    parts.append(res["text"])

        final = json.loads(rec.FinalResult())
        if final.get("text"):
            parts.append(final["text"])

        wf.close()
        return (" ".join(parts).strip()
                if parts
                else "❌ Matn aniqlanmadi (ovoz juda qisqa yoki shovqinli)")
    finally:
        if Path(wav_path).exists():
            os.remove(wav_path)


async def audio_to_text(audio_path: str, lang: str) -> str:
    """Async wrapper — event loop'ni bloklashdan saqlaydi."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, _audio_to_text_sync, audio_path, lang)


# ── Rasm konvertori ──────────────────────────────────────────────────────────

def _convert_image_sync(src_path: str, target_fmt: str) -> io.BytesIO:
    img = Image.open(src_path)

    if getattr(img, "is_animated", False):
        img.seek(0)

    if target_fmt == "jpg" and img.mode in ("RGBA", "P", "LA"):
        if img.mode == "P":
            img = img.convert("RGBA")
        bg   = Image.new("RGB", img.size, (255, 255, 255))
        mask = img.split()[-1] if img.mode in ("RGBA", "LA") else None
        bg.paste(img, mask=mask)
        img  = bg
    elif img.mode == "P":
        img = img.convert("RGBA")

    buf = io.BytesIO()
    img.save(buf, format=FORMAT_MAP[target_fmt], quality=95)
    buf.seek(0)
    return buf


async def convert_image(src_path: str, target_fmt: str) -> io.BytesIO:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, _convert_image_sync, src_path, target_fmt)


# ── Inline tugmalar ──────────────────────────────────────────────────────────

def img_keyboard(file_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🖼 PNG",  callback_data=f"cv:{file_id}:png"),
        InlineKeyboardButton("📷 JPG",  callback_data=f"cv:{file_id}:jpg"),
        InlineKeyboardButton("🌐 WEBP", callback_data=f"cv:{file_id}:webp"),
    ]])


def lang_keyboard(current: str = "") -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(
            f"✅ {v['name']}" if k == current else v["name"],
            callback_data=f"lang:{k}",
        )
        for k, v in MODELS.items()
    ]
    return InlineKeyboardMarkup([buttons])


def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🌐 Tilni o'zgartirish", callback_data="menu:lang"),
            InlineKeyboardButton("📊 Statistika",         callback_data="menu:stats"),
        ],
        [InlineKeyboardButton("❓ Yordam", callback_data="menu:help")],
    ])


# ── Yordamchi ────────────────────────────────────────────────────────────────

def _uptime_str() -> str:
    started = datetime.fromisoformat(_stats["started_at"])
    return str(datetime.now() - started).split(".")[0]


def _stats_text() -> str:
    return (
        "📊 *Bot Statistikasi*\n\n"
        f"🎙 Qayta ishlangan ovozlar: *{_stats['voice_processed']}*\n"
        f"🖼 Konvertatsiya qilingan rasmlar: *{_stats['images_converted']}*\n"
        f"👥 Jami foydalanuvchilar: *{len(_stats['total_users'])}*\n"
        f"⏱ Ishlash vaqti: *{_uptime_str()}*\n"
        f"🧠 Yuklangan modellar: *{', '.join(_model_cache.keys()) or 'Yuklanmoqda...'}*\n"
        f"🤖 Versiya: *v{VERSION}*"
    )


# ── Handlers ─────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    _stats["total_users"].add(user.id)
    lang      = get_user_lang(user.id)
    lang_name = MODELS[lang]["name"]

    await update.message.reply_text(
        f"👋 *Salom, {user.first_name}!*\n\n"
        f"🤖 *VoiseBot v{VERSION}* — Ko'p vazifali bot\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🎙 *Ovoz → Matn*\n"
        "Ovozli xabar yoki audio fayl yuboring\n\n"
        "🖼 *Fayl Konvertori*\n"
        "Stiker / rasm → PNG · JPG · WEBP\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🌐 Hozirgi til: *{lang_name}*\n\n"
        "⚙️ Buyruqlar: /lang · /help · /stats",
        parse_mode="Markdown",
        reply_markup=main_keyboard(),
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id   = update.effective_user.id
    lang      = get_user_lang(user_id)
    lang_name = MODELS[lang]["name"]

    await update.message.reply_text(
        f"📖 *Qo'llanma — VoiseBot v{VERSION}*\n\n"
        "*🎙 Ovoz → Matn:*\n"
        "• Ovozli xabar yuboring (bot avtomatik aniqlaydi)\n"
        "• Boshqa chatdan forward qiling\n"
        "• Audio: `.ogg .mp3 .m4a .wav .flac .opus`\n"
        f"• Hozirgi til: *{lang_name}* — /lang bilan o'zgartiring\n\n"
        "*🖼 Fayl Konvertori:*\n"
        "• Stiker (`.webp`) → PNG yoki JPG\n"
        "• Rasm → boshqa formatga\n"
        "• Hujjat sifatida yuborilgan rasmlar ham ishlaydi\n\n"
        "*Buyruqlar:*\n"
        "/start — Bosh menyu\n"
        "/lang  — Tilni o'zgartirish\n"
        "/stats — Bot statistikasi\n"
        "/help  — Ushbu qo'llanma\n\n"
        "*Qo'llab-quvvatlanadigan formatlar:*\n"
        "Kiruvchi: `webp png jpg bmp tiff gif`\n"
        "Chiquvchi: PNG · JPG · WEBP",
        parse_mode="Markdown",
    )


async def cmd_lang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lang    = get_user_lang(user_id)

    await update.message.reply_text(
        f"🌐 Hozirgi til: *{MODELS[lang]['name']}*\n\nYangi tilni tanlang:",
        reply_markup=lang_keyboard(current=lang),
        parse_mode="Markdown",
    )


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(_stats_text(), parse_mode="Markdown")


# ── Callback handlers ─────────────────────────────────────────────────────────

async def cb_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bosh menyu tugmalari."""
    query  = update.callback_query
    action = query.data.split(":")[1]
    await query.answer()

    if action == "lang":
        user_id = update.effective_user.id
        lang    = get_user_lang(user_id)
        await query.message.reply_text(
            f"🌐 Hozirgi til: *{MODELS[lang]['name']}*\n\nYangi tilni tanlang:",
            reply_markup=lang_keyboard(current=lang),
            parse_mode="Markdown",
        )

    elif action == "stats":
        await query.message.reply_text(_stats_text(), parse_mode="Markdown")

    elif action == "help":
        user_id   = update.effective_user.id
        lang      = get_user_lang(user_id)
        lang_name = MODELS[lang]["name"]
        await query.message.reply_text(
            f"📖 *Qo'llanma*\n\n"
            "🎙 Ovozli xabar → matn\n"
            "🖼 Stiker / rasm → PNG · JPG · WEBP\n\n"
            f"Hozirgi til: *{lang_name}* — /lang",
            parse_mode="Markdown",
        )


async def cb_lang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Til tanlash callback."""
    query = update.callback_query
    await query.answer()

    lang = query.data.split(":")[1]
    if lang not in MODELS:
        await query.edit_message_text("❌ Noma'lum til.")
        return

    user_id = update.effective_user.id
    set_user_lang(user_id, lang)

    await query.edit_message_text(
        f"✅ Til o'zgartirildi: *{MODELS[lang]['name']}*\n"
        "⏳ Model yuklanmoqda (birinchi marta biroz vaqt ketadi)...",
        parse_mode="Markdown",
    )

    # Modelli background'da yuklaymiz
    loop  = asyncio.get_event_loop()
    model = await loop.run_in_executor(_executor, get_model, lang)

    if model:
        await query.edit_message_text(
            f"✅ *{MODELS[lang]['name']}* tili tayyor!\n"
            "Endi ovozli xabar yuboring.",
            parse_mode="Markdown",
        )
    else:
        await query.edit_message_text("❌ Model yuklanmadi. Keyinroq urinib ko'ring.")


async def cb_convert(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Rasm konvertatsiya callback."""
    query = update.callback_query
    await query.answer()

    parts = query.data.split(":")
    if len(parts) != 3:
        return

    _, file_id, target_fmt = parts
    if target_fmt not in FORMAT_MAP:
        await query.edit_message_text("❌ Noma'lum format.")
        return

    await query.edit_message_text(f"🔄 {target_fmt.upper()} formatiga o'tkazilmoqda…")

    try:
        tg_file = await context.bot.get_file(file_id)
        with tempfile.NamedTemporaryFile(suffix=".src", delete=False) as tmp:
            tmp_path = tmp.name
        await tg_file.download_to_drive(tmp_path)

        buf      = await convert_image(tmp_path, target_fmt)
        filename = f"converted.{target_fmt}"

        try:
            os.remove(tmp_path)
        except OSError:
            pass

        _stats["images_converted"] += 1

        await query.message.reply_document(
            document=buf,
            filename=filename,
            caption=f"✅ `{filename}` tayyor!",
            parse_mode="Markdown",
        )
        await query.edit_message_text(
            f"✅ {target_fmt.upper()} ga muvaffaqiyatli o'tkazildi!"
        )

    except Exception as e:
        logger.error(f"Convert callback: {e}", exc_info=True)
        await query.edit_message_text(
            "❌ Konvertatsiyada xatolik. Fayl buzilgan bo'lishi mumkin."
        )


# ── Message handlers ─────────────────────────────────────────────────────────

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ovozli xabar yoki audio faylni qayta ishlash."""
    user  = update.effective_user
    voice = update.message.voice or update.message.audio
    if not voice:
        return

    _stats["total_users"].add(user.id)

    if not check_rate_limit(user.id):
        await update.message.reply_text("⏳ Iltimos, bir necha soniya kuting...")
        return

    lang   = get_user_lang(user.id)
    status = await update.message.reply_text("🔄 Ovoz tahlil qilinmoqda…")

    suffix = ".ogg"
    if hasattr(voice, "file_name") and voice.file_name:
        suffix = Path(voice.file_name).suffix or ".ogg"

    tmp_path = None
    try:
        tg_file = await context.bot.get_file(voice.file_id)
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp_path = tmp.name
        await tg_file.download_to_drive(tmp_path)

        text = await audio_to_text(tmp_path, lang)
        _stats["voice_processed"] += 1

        duration = getattr(voice, "duration", 0)
        dur_str  = f" | ⏱ {duration}s" if duration else ""

        await status.edit_text(
            f"🎙 *Ovoz → Matn* [{MODELS[lang]['name']}{dur_str}]\n\n{text}",
            parse_mode="Markdown",
        )
    except Exception as e:
        logger.error(f"Voice handler: {e}", exc_info=True)
        await status.edit_text(
            "❌ Xatolik yuz berdi. Ovoz fayli to'g'ri ekanini tekshiring."
        )
    finally:
        if tmp_path and Path(tmp_path).exists():
            try:
                os.remove(tmp_path)
            except OSError:
                pass


async def handle_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user    = update.effective_user
    _stats["total_users"].add(user.id)
    sticker = update.message.sticker
    emoji   = sticker.emoji or "🖼"

    await update.message.reply_text(
        f"{emoji} Stiker qabul qilindi! Formatni tanlang:",
        reply_markup=img_keyboard(sticker.file_id),
    )


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user  = update.effective_user
    _stats["total_users"].add(user.id)
    photo = update.message.photo[-1]  # eng yuqori sifatli

    await update.message.reply_text(
        "🖼 Rasm qabul qilindi! Formatni tanlang:",
        reply_markup=img_keyboard(photo.file_id),
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    _stats["total_users"].add(user.id)

    doc  = update.message.document
    mime = doc.mime_type or ""
    ext  = Path(doc.file_name or "").suffix.lower()

    if ext in IMAGE_EXTS or mime.startswith("image/"):
        await update.message.reply_text(
            f"🖼 `{doc.file_name}` qabul qilindi! Formatni tanlang:",
            reply_markup=img_keyboard(doc.file_id),
            parse_mode="Markdown",
        )

    elif ext in AUDIO_EXTS or mime.startswith("audio/"):
        if not check_rate_limit(user.id):
            await update.message.reply_text("⏳ Iltimos, biroz kuting...")
            return

        lang   = get_user_lang(user.id)
        status = await update.message.reply_text("🔄 Audio tahlil qilinmoqda…")
        tmp_path = None
        try:
            tg_file = await context.bot.get_file(doc.file_id)
            with tempfile.NamedTemporaryFile(suffix=ext or ".audio", delete=False) as tmp:
                tmp_path = tmp.name
            await tg_file.download_to_drive(tmp_path)

            text = await audio_to_text(tmp_path, lang)
            _stats["voice_processed"] += 1

            await status.edit_text(
                f"🎙 *Ovoz → Matn* [{MODELS[lang]['name']}]\n\n{text}",
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Audio doc: {e}", exc_info=True)
            await status.edit_text("❌ Xatolik yuz berdi.")
        finally:
            if tmp_path and Path(tmp_path).exists():
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    else:
        await update.message.reply_text(
            "❓ Bu fayl turi qo'llab-quvvatlanmaydi.\n"
            "🎙 Audio yoki 🖼 rasm fayl yuboring."
        )


async def unknown_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❓ Tushunmadim.\n\n"
        "🎙 Ovozli xabar yuboring → matn olasiz\n"
        "🖼 Rasm / stiker yuboring → konvertatsiya\n\n"
        "/help — batafsil qo'llanma"
    )


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    if not BOT_TOKEN:
        raise RuntimeError("❌ BOT_TOKEN muhit o'zgaruvchisi topilmadi!")

    # Default modelni yuklab olamiz
    logger.info(f"📦 Default model ({DEFAULT_LANG}) yuklanmoqda…")
    get_model(DEFAULT_LANG)

    # Flask keep-alive serverni ishga tushiramiz
    keep_alive()

    app = Application.builder().token(BOT_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help",  cmd_help))
    app.add_handler(CommandHandler("lang",  cmd_lang))
    app.add_handler(CommandHandler("stats", cmd_stats))

    # Messages
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))
    app.add_handler(MessageHandler(filters.Sticker.ALL,            handle_sticker))
    app.add_handler(MessageHandler(filters.PHOTO,                  handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL,           handle_document))
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND, unknown_message
    ))

    # Callbacks
    app.add_handler(CallbackQueryHandler(cb_menu,    pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(cb_lang,    pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(cb_convert, pattern=r"^cv:"))

    logger.info(f"✅ VoiseBot v{VERSION} ishga tushdi!")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
