"""
VidaraBot Configuration Module
Loads and validates environment variables
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    """Bot configuration from environment variables"""
    
    # Telegram Bot
    BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    ADMIN_ID: int = int(os.getenv("ADMIN_ID", "0"))
    
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    
    # Optional Telegram API (for /tg command)
    TELEGRAM_API_ID: int | None = int(os.getenv("TELEGRAM_API_ID", 0)) or None
    TELEGRAM_API_HASH: str | None = os.getenv("TELEGRAM_API_HASH") or None
    
    # Paths
    DOWNLOAD_PATH: Path = Path(os.getenv("DOWNLOAD_PATH", "./downloads"))
    
    # Limits
    MAX_FILE_SIZE_MB: int = int(os.getenv("MAX_FILE_SIZE_MB", "2000"))
    MAX_FILE_SIZE_BYTES: int = MAX_FILE_SIZE_MB * 1024 * 1024
    DEFAULT_TIMEOUT_SECONDS: int = int(os.getenv("DEFAULT_TIMEOUT_SECONDS", "120"))
    MAX_DOWNLOADS_PER_HOUR: int = int(os.getenv("MAX_DOWNLOADS_PER_HOUR", "10"))
    
    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    
    # Bot Info
    BOT_NAME: str = "VidaraBot"
    BOT_VERSION: str = "1.0.0"
    
    @classmethod
    def validate(cls) -> tuple[bool, list[str]]:
        """Validate required configuration"""
        errors = []
        
        if not cls.BOT_TOKEN or cls.BOT_TOKEN == "your_bot_token_here":
            errors.append("TELEGRAM_BOT_TOKEN is not set")
        
        if not cls.DATABASE_URL or cls.DATABASE_URL == "your_neon_database_url_here":
            errors.append("DATABASE_URL is not set")
        
        return len(errors) == 0, errors
    
    @classmethod
    def setup_directories(cls) -> None:
        """Create required directories"""
        cls.DOWNLOAD_PATH.mkdir(parents=True, exist_ok=True)


# Validate on import
config = Config()
