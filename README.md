# VidaraBot 🎬
**Premium Multi-Platform Media Scraper & Downloader**

VidaraBot is a robust Telegram bot designed to download media (Videos, Photos, Albums) from various social platforms with high stability and speed.

---

## 🌟 Key Features
- **YouTube Support**: Download videos with quality selection (144p to 1080p) and Audio-only mode.
- **TikTok Multi-Media**: Full support for TikTok Videos and Photo Carousels (Gallery Mode).
- **Twitter/X & Snapchat**: High-speed extraction for Spotlight, Stories, and Tweets.
- **Telegram Native**: Smart copying/mirroring of media from other channels.
- **Public Fallback**: Even if the bot isn't in a channel, it can download public Telegram media via Scraper.
- **Album Handling**: Automatically groups multiple images/videos into a single Telegram Album.
- **Channel Auto-Post**: Link your own channels to automatically repost downloaded content with custom buttons.

---

## 🛠 Setup Guide

### 1. Prerequisites
- Python 3.10+
- FFmpeg (Optional but recommended for high-quality merging)
- A PostgreSQL database (Neon.tech recommended)

### 2. Installation
```bash
git clone https://github.com/yourusername/vidarabot.git
cd vidarabot
pip install -r requirements.txt
```

### 3. Environment Configuration
Create a `.env` file in the root directory:
```env
# Bot Credentials
BOT_TOKEN=your_telegram_bot_token

# Database
DATABASE_URL=postgresql://user:pass@host/db

# Optional Settings
ADMIN_ID=your_telegram_user_id
MAX_DOWNLOADS_PER_HOUR=10
```

### 4. Running the Bot
```bash
python main.py
```

---

## 🚀 Commands
| Command | Description |
|---------|-------------|
| `/yt <link>` | YouTube with quality selection |
| `/tt <link>` | TikTok Video or Photo gallery |
| `/x <link>` | Twitter/X Media |
| `/snap <link>` | Snapchat Spotlight/Stories |
| `/tg <link>` | Copy/Download Telegram Media |
| `/channels` | Link your Telegram channels |
| `/stats` | View your usage data |
| `/help` | Detailed usage guide |

---

## 📂 Project Architecture
```
vidarabot/
├── main.py              # Application entry point
├── config.py            # Global settings & Env validation
├── database/            # SQLAlchemy models & operations
├── handlers/            # Platform-specific logic (YT, TT, TG, etc.)
├── utils/               # Downloader, Validators, Progress Bars
└── downloads/           # Temporary media storage (auto-cleaned)
```

## 🛡 Stability & Security
- **HTML Parsing**: Migrated all messages to HTML parse mode with full entity escaping to prevent crashes.
- **URL Sanitization**: Automatically cleans tracking parameters from URLs for higher success rates.
- **Rate Limiting**: Integrated per-user rate limiting to prevent spam and server overload.
- **Auto-Cleanup**: Temporary files are deleted immediately after upload or timeout.

---
*Created with ❤️ for Advanced Media Scraping.*
