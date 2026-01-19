"""
VidaraBot - Telegram Media Scraper Bot
Main entry point
"""

import asyncio
import logging
from telegram import Update, BotCommand
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from config import config
from database import DatabaseManager
from handlers import StartHandler, YouTubeHandler, TwitterHandler, SnapchatHandler, TikTokHandler, TelegramHandler
from handlers.autolink import AutoLinkHandler
from handlers.channels import ChannelHandler
from utils import setup_logging, MediaDownloader


# Initialize logging
logger = setup_logging()


async def post_init(application: Application) -> None:
    """Post-initialization: set bot commands for the menu"""
    commands = [
        BotCommand("start", "🚀 Start the bot"),
        BotCommand("help", "📖 Show help guide"),
        BotCommand("yt", "📺 Download YouTube video"),
        BotCommand("x", "🐦 Download Twitter/X video"),
        BotCommand("snap", "👻 Download Snapchat video"),
        BotCommand("tt", "🎵 Download TikTok video"),
        BotCommand("channels", "📢 Manage channels"),
        BotCommand("stats", "📊 View your statistics"),
        BotCommand("cancel", "❌ Cancel current operation"),
    ]
    await application.bot.set_my_commands(commands)
    logger.info("✅ Bot commands registered")


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle errors globally"""
    logger.error(f"Exception while handling update: {context.error}")
    
    if update and update.effective_message:
        await update.effective_message.reply_text(
            "❌ An error occurred. Please try again later."
        )


def main() -> None:
    """Start the bot"""
    logger.info("=" * 50)
    logger.info(f"🚀 Starting {config.BOT_NAME} v{config.BOT_VERSION}")
    logger.info("=" * 50)
    
    # Validate configuration
    is_valid, errors = config.validate()
    if not is_valid:
        for error in errors:
            logger.error(f"❌ Config Error: {error}")
        return
    
    # Setup directories
    config.setup_directories()
    
    # Initialize database
    db = DatabaseManager()
    if not db.connect(): return
    db.create_tables()
    
    # Initialize downloader
    downloader = MediaDownloader()
    
    # Build the application
    application = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    
    # Channel management handler (needed by other handlers)
    channel_handler = ChannelHandler(db, downloader)
    
    # Register handlers
    start_handler = StartHandler(db)
    for handler in start_handler.get_handlers():
        application.add_handler(handler)
    
    # YouTube handler
    youtube_handler = YouTubeHandler(db, channel_handler)
    for handler in youtube_handler.get_handlers():
        application.add_handler(handler)
    
    # Twitter handler
    twitter_handler = TwitterHandler(db, channel_handler)
    for handler in twitter_handler.get_handlers():
        application.add_handler(handler)
    
    # Snapchat handler
    snapchat_handler = SnapchatHandler(db, channel_handler)
    for handler in snapchat_handler.get_handlers():
        application.add_handler(handler)
    
    # TikTok handler
    tiktok_handler = TikTokHandler(db, downloader, channel_handler)
    for handler in tiktok_handler.get_handlers():
        application.add_handler(handler)
    
    # Telegram handler
    telegram_handler = TelegramHandler(db, downloader, channel_handler)
    for handler in telegram_handler.get_handlers():
        application.add_handler(handler)
    
    # Register channel handler commands last
    for handler in channel_handler.get_handlers():
        application.add_handler(handler)
    
    # Auto-link detection handler
    autolink_handler = AutoLinkHandler()
    for handler in autolink_handler.get_handlers():
        application.add_handler(handler)
    
    # New user catch-all (MUST be last in Group 0)
    application.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, start_handler.interaction_handler))
    
    # Add error handler
    application.add_error_handler(error_handler)
    
    # Start the bot
    logger.info("✅ Bot is ready! Starting polling...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
