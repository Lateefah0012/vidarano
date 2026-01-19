"""
Auto Link Detection Handler for VidaraBot
Detects links in messages and offers download options
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, MessageHandler, filters

from utils.validators import URLValidator, Platform

logger = logging.getLogger(__name__)


class AutoLinkHandler:
    """Handles automatic link detection in messages"""
    
    def __init__(self):
        pass
    
    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        # Filter for messages containing URLs (not commands)
        url_filter = filters.TEXT & ~filters.COMMAND & filters.Regex(
            r'https?://[^\s<>"{}|\\^`\[\]]+'
        )
        return [
            MessageHandler(url_filter, self.handle_link),
        ]
    
    async def handle_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle messages containing links"""
        text = update.message.text
        
        # Extract URL from message
        url = URLValidator.extract_url_from_text(text)
        if not url:
            return
        
        # Identify platform
        platform = URLValidator.identify_platform(url)
        
        if platform == Platform.UNKNOWN:
            # Ignore unknown platforms
            return
        
        # Validate the URL
        validation = URLValidator.validate(url, platform)
        if not validation.is_valid:
            return
        
        # Build response based on platform
        platform_info = {
            Platform.YOUTUBE: ("📺 YouTube", "yt"),
            Platform.TWITTER: ("🐦 Twitter/X", "x"),
            Platform.SNAPCHAT: ("👻 Snapchat", "snap"),
            Platform.TIKTOK: ("🎵 TikTok", "tt"),
            Platform.TELEGRAM: ("💬 Telegram", "tg"),
        }
        
        name, cmd = platform_info.get(platform, ("Unknown", ""))
        
        # Create inline keyboard with download button
        # The callback data should match the pattern expected by the platform-specific handlers
        keyboard = [
            [InlineKeyboardButton(f"📥 Download from {name}", callback_data=f"autolink_{cmd}_{validation.video_id}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        # Store URL in user data for later retrieval
        if 'pending_autolinks' not in context.user_data:
            context.user_data['pending_autolinks'] = {}
        context.user_data['pending_autolinks'][validation.video_id] = url
        
        from html import escape
        safe_name = escape(name)
        
        await update.message.reply_text(
            f"🔗 <b>{safe_name} link detected!</b>\n\n"
            f"Tap the button below to download:",
            parse_mode="HTML",
            reply_markup=reply_markup
        )
