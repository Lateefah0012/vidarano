"""
Start and Help Command Handlers for VidaraBot
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, 
    CommandHandler, 
    CallbackQueryHandler,
    MessageHandler,
    filters
)
from html import escape

from config import config
from database import DatabaseManager

logger = logging.getLogger(__name__)


class StartHandler:
    """Handles /start, /help, /stats, and /cancel commands"""
    
    def __init__(self, db: DatabaseManager):
        self.db = db
    
    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        return [
            CommandHandler("start", self.start_command),
            CommandHandler("help", self.help_command),
            CommandHandler("stats", self.stats_command),
            CommandHandler("cancel", self.cancel_command),
            CommandHandler("resetstats", self.admin_reset_stats),
            CommandHandler("modifystats", self.admin_modify_stats),
            CallbackQueryHandler(self.help_callback, pattern="^help_"),
        ]
    
    async def admin_reset_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Admin command to reset user stats: /resetstats <user_id>"""
        user = update.effective_user
        if user.id != config.ADMIN_ID:
            return # Silent ignore or permission denied
            
        if not context.args:
            await update.message.reply_text("Usage: <code>/resetstats &lt;user_id&gt;</code>", parse_mode="HTML")
            return
            
        try:
            target_id = int(context.args[0])
            success = self.db.admin_reset_stats(target_id)
            if success:
                await update.message.reply_text(f"✅ Stats reset for user <code>{target_id}</code>", parse_mode="HTML")
            else:
                await update.message.reply_text(f"❌ User <code>{target_id}</code> not found.", parse_mode="HTML")
        except ValueError:
            await update.message.reply_text("❌ Invalid User ID.", parse_mode="HTML")

    async def admin_modify_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Admin command to modify user stats: /modifystats <user_id> <total> <hourly>"""
        user = update.effective_user
        if user.id != config.ADMIN_ID:
            return
            
        if len(context.args) < 3:
            await update.message.reply_text("Usage: `/modifystats <user_id> <total> <hourly>`", parse_mode="Markdown")
            return
            
        try:
            target_id = int(context.args[0])
            total = int(context.args[1])
            hourly = int(context.args[2])
            
            success = self.db.admin_modify_stats(target_id, total, hourly)
            if success:
                await update.message.reply_text(f"✅ Stats modified for `{target_id}`.\nTotal: {total}, Hourly: {hourly}")
            else:
                await update.message.reply_text(f"❌ User `{target_id}` not found.")
        except ValueError:
            await update.message.reply_text("❌ Invalid input. Use numbers.")
    
    async def interaction_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle any interaction from a new user"""
        user = update.effective_user
        if not user: return
        
        # Check if user exists
        db_user = self.db.get_user(user.id)
        if not db_user:
            logger.info(f"New user interaction from {user.id}, triggering start")
            await self.start_command(update, context)
        # For existing users, we don't do anything here so other handlers can take over

    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /start command - Welcome message"""
        user = update.effective_user
        
        # Create or update user in database
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        welcome_text = f"""
👋 <b>Welcome to VidaraBot!</b>

Hello, {escape(user.first_name)}! I'm your personal media downloader bot.

<b>What I can do:</b>
📺 Download videos from YouTube with quality selection
🐦 Download from Twitter/X
📱 Download from Snapchat
🎵 Download from TikTok
💬 Download from Telegram channels

<b>Quick Start:</b>
1️⃣ Send me a link or use a command
2️⃣ Choose quality (for YouTube)
3️⃣ Get your video!

<b>Available Commands:</b>
/yt <code>&lt;link&gt;</code> - YouTube
/x <code>&lt;link&gt;</code> - Twitter/X
/snap <code>&lt;link&gt;</code> - Snapchat
/tt <code>&lt;link&gt;</code> - TikTok
/channels - Manage channels
/stats - View stats
/help - Detailed help

⚡ <b>Rate Limit:</b> {config.MAX_DOWNLOADS_PER_HOUR} downloads per hour

Let's get started! Send me a video link 🚀
"""
        
        keyboard = [
            [
                InlineKeyboardButton("📖 How to Use", callback_data="help_howto"),
                InlineKeyboardButton("📊 My Stats", callback_data="help_stats"),
            ],
            [
                InlineKeyboardButton("📺 YouTube Help", callback_data="help_youtube"),
                InlineKeyboardButton("🐦 Twitter Help", callback_data="help_twitter"),
            ],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            welcome_text.strip(),
            parse_mode="HTML",
            reply_markup=reply_markup
        )
        
        logger.info(f"User {user.id} started the bot")
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /help command - Detailed instructions"""
        help_text = """
📖 **VidaraBot Help Guide**

━━━━━━━━━━━━━━━━━━━━━━
**📺 YouTube Downloads**
━━━━━━━━━━━━━━━━━━━━━━
Command: `/yt <youtube_link>`

Example:
`/yt https://youtube.com/watch?v=xxxxx`

• Supports all YouTube videos
• Choose from multiple quality options
• Shows video info and file sizes
• Supports YouTube Shorts

━━━━━━━━━━━━━━━━━━━━━━
**🐦 Twitter/X Downloads**
━━━━━━━━━━━━━━━━━━━━━━
Command: `/x <twitter_link>` or `/twitter <link>`

Example:
`/x https://x.com/user/status/xxxxx`

• Downloads highest quality automatically
• Supports both twitter.com and x.com
• Converts GIFs to MP4

━━━━━━━━━━━━━━━━━━━━━━
**📱 Snapchat Downloads**
━━━━━━━━━━━━━━━━━━━━━━
Command: `/snap <snapchat_link>`

Example:
`/snap https://snapchat.com/spotlight/xxxxx`

━━━━━━━━━━━━━━━━━━━━━━
**📢 Channel Management**
━━━━━━━━━━━━━━━━━━━━━━
Command: `/channels`

• Add channels to post videos directly
• Set a default channel
• Auto-post after 2 minutes if no selection

━━━━━━━━━━━━━━━━━━━━━━
**📊 Other Commands**
━━━━━━━━━━━━━━━━━━━━━━
`/stats` - View download statistics
`/cancel` - Cancel current operation
`/settings` - Adjust bot settings

Need more help? Contact support!
"""
        
        keyboard = [
            [
                InlineKeyboardButton("🏠 Back to Start", callback_data="help_start"),
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            help_text,
            parse_mode="Markdown",
            reply_markup=reply_markup
        )
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /stats command - Show user statistics"""
        user = update.effective_user
        stats = self.db.get_user_stats(user.id)
        
        if not stats:
            await update.message.reply_text(
                "📊 No statistics available yet. Start downloading to see your stats!"
            )
            return
        
        # Format platform stats
        platform_text = ""
        if stats.get("by_platform"):
            for platform, count in stats["by_platform"].items():
                emoji = {
                    "youtube": "📺",
                    "twitter": "🐦",
                    "snapchat": "👻",
                    "telegram": "💬"
                }.get(platform, "📁")
                platform_text += f"\n  {emoji} {platform.title()}: {count}"
        else:
            platform_text = "\n  No downloads yet"
        
        stats_text = f"""
📊 **Your Download Statistics**

━━━━━━━━━━━━━━━━━━━━━━
📥 **Total Downloads:** {stats.get('total_downloads', 0)}

⏱  **This Hour:** {stats.get('hourly_downloads', 0)} / {stats.get('hourly_limit', config.MAX_DOWNLOADS_PER_HOUR)}
💫 **Remaining:** {stats.get('remaining', 0)} downloads

**By Platform:**{platform_text}

📅 **Member Since:** {stats.get('member_since', 'Unknown')}
━━━━━━━━━━━━━━━━━━━━━━
"""
        
        await update.message.reply_text(stats_text, parse_mode="Markdown")
    
    async def cancel_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /cancel command - Cancel current operation"""
        # Clear any user data
        context.user_data.clear()
        
        await update.message.reply_text(
            "❌ **Operation cancelled.**\n\nSend a new command to start again.",
            parse_mode="Markdown"
        )
    
    async def help_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle help-related inline button callbacks"""
        query = update.callback_query
        await query.answer()
        
        action = query.data.replace("help_", "")
        
        if action == "howto":
            text = """
📖 **How to Use VidaraBot**

**Step 1:** Copy a video link
Copy the URL of the video you want to download.

**Step 2:** Send the command
Use the appropriate command:
• `/yt <link>` for YouTube
• `/x <link>` for Twitter/X
• `/snap <link>` for Snapchat

**Step 3:** Choose quality (YouTube only)
For YouTube videos, tap on your preferred quality option.

**Step 4:** Wait for download
I'll show you a progress bar while downloading.

**Step 5:** Choose destination
Select where to send the video:
• Send to your chat
• Post to a channel

**That's it!** 🎉
"""
        
        elif action == "youtube":
            text = """
📺 **YouTube Download Guide**

**Command:** `/yt <youtube_link>`

**Supported:**
✅ Regular videos
✅ YouTube Shorts
✅ Playlists (first video)
✅ Age-restricted videos

**Quality Options:**
• 144p - Smallest size
• 240p - Low quality
• 360p - Standard
• 480p - Good quality
• 720p - HD
• 1080p - Full HD
• Audio only - MP3

**Example:**
`/yt https://www.youtube.com/watch?v=dQw4w9WgXcQ`
"""
        
        elif action == "twitter":
            text = """
🐦 **Twitter/X Download Guide**

**Commands:**
• `/x <link>` 
• `/twitter <link>`

**Supported:**
✅ Videos in tweets
✅ GIFs (converted to MP4)
✅ Multiple videos in one tweet
✅ twitter.com and x.com links

**Example:**
`/x https://x.com/user/status/1234567890`
"""
        
        elif action == "stats":
            # Redirect to stats command
            user = update.effective_user
            stats = self.db.get_user_stats(user.id)
            text = f"📊 **Quick Stats**\n\nTotal: {stats.get('total_downloads', 0)} downloads\nRemaining this hour: {stats.get('remaining', config.MAX_DOWNLOADS_PER_HOUR)}"
        
        elif action == "start":
            # Remove the inline keyboard message and start fresh
            await query.message.delete()
            # Manually trigger start command
            await self.start_command(update, context)
            return
        
        else:
            text = "Unknown help topic"
        
        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="help_start")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            text,
            parse_mode="Markdown",
            reply_markup=reply_markup
        )
