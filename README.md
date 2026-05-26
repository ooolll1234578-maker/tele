# 🤖 VoiseBot v2.0 — Ovoz→Matn + Fayl Konvertori

Telegram boti. Ovozli xabarlarni matnga o'giradi va rasmlarni konvertatsiya qiladi.  
Vosk yordamida **100% oflayn** va **bepul** ishlaydi. Flask + UptimeRobot bilan **24/7** aktiv.

---

## ⚡ Yangi imkoniyatlar (v2.0)

| Yangilik | Tafsilot |
|---|---|
| 🔄 Async audio | Bot audio qayta ishlash paytida freeze bo'lmaydi |
| 💾 Persistent sozlamalar | Foydalanuvchi tili restart'dan keyin ham saqlanadi |
| 🛡 Rate limiting | Spam so'rovlar avtomatik bloklanadi |
| 📊 /stats | Bot statistikasi (ovozlar, rasmlar, foydalanuvchilar) |
| 🏥 /health endpoint | UptimeRobot va Render healthcheck uchun |
| 🌐 /ping endpoint | Oddiy tiriklik tekshiruvi |
| 📋 Bosh menyu | Inline tugmalar bilan qulay navigatsiya |
| ✅ Aktiv til belgisi | Til tanlashda hozirgi til ✅ bilan ko'rsatiladi |

---

## 📦 Fayl tuzilishi

```
voisebot/
├── bot.py              # Asosiy bot kodi (v2.0)
├── keep_alive.py       # Flask server (UptimeRobot uchun)
├── requirements.txt    # Python kutubxonalar
├── Dockerfile          # Docker image (healthcheck bilan)
├── render.yaml         # Render Blueprint deploy
├── railway.toml        # Railway deploy
├── Procfile            # Heroku/Railway Procfile
├── .env.example        # Lokal muhit namunasi
├── .gitignore
└── README.md
```

---

## 🚀 Deploy: GitHub + Render (bepul, tavsiya etiladi)

### 1-qadam: GitHub'ga yuklash

```bash
git init
git add .
git commit -m "VoiseBot v2.0"
git branch -M main
git remote add origin https://github.com/SIZNING_USERNAME/voisebot.git
git push -u origin main
```

### 2-qadam: Bot token olish

1. [@BotFather](https://t.me/BotFather) ga `/newbot` yozing
2. Nom va username bering
3. Tokenni nusxalang: `123456789:ABC-DEF...`

### 3-qadam: Render'da deploy

1. [render.com](https://render.com) → **New → Blueprint**
2. GitHub repo'ingizni ulang
3. `render.yaml` topiladi → **Apply**
4. **Environment** bo'limiga o'ting:
   - `BOT_TOKEN` = BotFather'dan olgan tokeningiz
5. **Deploy** bosing

> ⏳ Birinchi deploy ~5-10 daqiqa. Vosk modeli avtomatik yuklanadi.

---

## 📡 UptimeRobot bilan 24/7 (Render bepul rejasi uchun muhim!)

Render bepul rejasida service 15 daqiqa so'rov bo'lmasa uxlab qoladi.  
**UptimeRobot** har 5 daqiqada ping yuborib, botni uyg'oq tutadi.

### UptimeRobot sozlash (bepul):

1. [uptimerobot.com](https://uptimerobot.com) → ro'yxatdan o'ting
2. **Add New Monitor** bosing
3. Sozlamalar:
   - **Monitor Type:** `HTTP(s)`
   - **Friendly Name:** `VoiseBot`
   - **URL:** `https://SIZNING-RENDER-URL.onrender.com/health`
   - **Monitoring Interval:** `5 minutes`
4. **Create Monitor** bosing

✅ Endi bot 24/7 aktiv!

### Mavjud endpointlar:

| URL | Vazifa |
|---|---|
| `/` | Oddiy status sahifa |
| `/health` | JSON healthcheck (UptimeRobot uchun) |
| `/ping` | Oddiy "pong" javobi |

---

## 🚂 Alternativa: Railway deploy

```bash
# Railway CLI orqali
npm install -g @railway/cli
railway login
railway init
railway up
```

Yoki [railway.app](https://railway.app) → **New Project → GitHub Repo** orqali.

`railway.toml` faylida barcha sozlamalar tayyor.

---

## 🛠 Lokal ishlatish

```bash
# 1. Nusxalash
git clone https://github.com/SIZNING_USERNAME/voisebot.git
cd voisebot

# 2. ffmpeg o'rnatish (bir marta)
# Ubuntu/Debian:
sudo apt install ffmpeg
# macOS:
brew install ffmpeg

# 3. Python muhit
python -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 4. .env fayl
cp .env.example .env
# .env faylini oching, BOT_TOKEN kiritng

# 5. Ishga tushirish
python bot.py
```

---

## 📱 Bot buyruqlari

| Buyruq | Vazifa |
|---|---|
| `/start` | Bosh menyu |
| `/lang` | Ovoz tilini o'zgartirish |
| `/stats` | Bot statistikasi |
| `/help` | Batafsil qo'llanma |

---

## 🌐 Vosk modellari

| Til | Hajm | Model |
|---|---|---|
| `uz` — O'zbek 🇺🇿 | ~39 MB | vosk-model-small-uz-0.22 |
| `ru` — Rus 🇷🇺 | ~45 MB | vosk-model-small-ru-0.22 |
| `en` — Ingliz 🇺🇸 | ~40 MB | vosk-model-small-en-us-0.15 |

---

## 🔧 Muammolar

**"ffmpeg not found":**  
`sudo apt install ffmpeg` yoki `brew install ffmpeg`

**Bot javob bermayapti:**  
`BOT_TOKEN` to'g'riligini tekshiring

**Render'da uxlab qolmoqda:**  
UptimeRobot sozlanganini tekshiring (`/health` endpoint'ga ping)

**Model yuklanmayapti:**  
Internet ulanishini tekshiring. Render'da birinchi deploy'da ~5-10 daqiqa ketadi.
