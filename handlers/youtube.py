"""
YouTube Download Handler for VidaraBot
Handles /yt command with quality selection
"""

import asyncio
import logging
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputMediaVideo
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
)
from html import escape

from config import config
from database import DatabaseManager
from utils.validators import URLValidator, Platform
from utils.downloader import MediaDownloader
from utils.progress import ProgressTracker, create_yt_dlp_progress_hook

logger = logging.getLogger(__name__)


class YouTubeHandler:
    """Handles YouTube video downloads"""
    
    def __init__(self, db: DatabaseManager, channel_handler=None):
        self.db = db
        self.downloader = MediaDownloader()
        self.channel_handler = channel_handler
        self.pending_downloads: dict = {}  # user_id -> media_info
    
    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        return [
            CommandHandler("yt", self.yt_command),
            CallbackQueryHandler(self.quality_callback, pattern="^yt_quality_"),
            CallbackQueryHandler(self.cancel_callback, pattern="^yt_cancel$"),
            CallbackQueryHandler(self.autolink_callback, pattern="^autolink_yt_"),
        ]
    
    def _format_duration(self, seconds: int) -> str:
        """Format duration to MM:SS or HH:MM:SS"""
        if seconds < 3600:
            return f"{seconds // 60}:{seconds % 60:02d}"
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"{hours}:{minutes:02d}:{secs:02d}"
    
    def _format_size(self, bytes_size: int) -> str:
        """Format bytes to human readable"""
        if bytes_size < 1024 * 1024:
            return f"{bytes_size / 1024:.1f} KB"
        elif bytes_size < 1024 * 1024 * 1024:
            return f"{bytes_size / (1024 * 1024):.1f} MB"
        return f"{bytes_size / (1024 * 1024 * 1024):.2f} GB"
    
    def _format_views(self, count: int) -> str:
        """Format view count"""
        if count < 1000:
            return str(count)
        elif count < 1_000_000:
            return f"{count / 1000:.1f}K"
        return f"{count / 1_000_000:.1f}M"
    
    async def yt_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /yt command"""
        user = update.effective_user
        
        # Ensure user exists in database
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        if not context.args:
            await update.message.reply_text(
                "❌ <b>Missing URL</b>\n\nUsage: <code>/yt &lt;youtube_link&gt;</code>",
                parse_mode="HTML"
            )
            return
        
        url = context.args[0]
        validation = URLValidator.validate(url, Platform.YOUTUBE)
        if not validation.is_valid:
            await update.message.reply_text(f"❌ <b>Invalid URL</b>\n\n{escape(validation.error_message)}", parse_mode="HTML")
            return
        
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await update.message.reply_text(f"⚠️ <b>Rate Limit Reached</b>", parse_mode="HTML")
            return
        
        loading_msg = await update.message.reply_text("🔍 <b>Fetching video information...</b>", parse_mode="HTML")
        media_info = await self.downloader.get_info(url)
        
        if not media_info:
            await loading_msg.edit_text("❌ <b>Failed to fetch video</b>", parse_mode="HTML")
            return
        
        if media_info.duration > 7200:
            await loading_msg.edit_text("❌ <b>Video Too Long</b>", parse_mode="HTML")
            return
        
        self.pending_downloads[user.id] = media_info
        keyboard = self._build_quality_keyboard(media_info)
        
        info_text = f"""
📺 <b>{escape(media_info.title[:100])}</b>

👤 {escape(media_info.uploader)}
⏱ Duration: {self._format_duration(media_info.duration)}
👁 Views: {self._format_views(media_info.view_count)}

<b>Select Quality:</b>
"""
        await loading_msg.edit_text(info_text, parse_mode="HTML", reply_markup=keyboard)
    
    def _build_quality_keyboard(self, media_info) -> InlineKeyboardMarkup:
        """Build quality selection keyboard"""
        available = self.downloader.get_available_qualities(media_info)
        buttons = []
        row = []
        
        quality_emojis = {"144p": "📱", "240p": "📱", "360p": "📺", "480p": "📺", "720p": "🎬", "1080p": "🎥", "audio": "🎵"}
        
        for quality in available:
            size = self.downloader.estimate_filesize(media_info, quality)
            label = f"{quality_emojis.get(quality, '📁')} {quality} ({self._format_size(size)})"
            row.append(InlineKeyboardButton(label, callback_data=f"yt_quality_{quality}"))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row: buttons.append(row)
        buttons.append([InlineKeyboardButton("❌ Cancel", callback_data="yt_cancel")])
        return InlineKeyboardMarkup(buttons)
    
    async def quality_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle quality selection"""
        query = update.callback_query
        await query.answer()
        user = update.effective_user
        quality = query.data.replace("yt_quality_", "")
        
        media_info = self.pending_downloads.get(user.id)
        if not media_info:
            await query.edit_message_text("❌ Session expired.")
            return
        
        # Check rate limit again just before download
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await query.edit_message_text("⚠️ Rate Limit Reached.")
            return

        download_record = self.db.create_download(user_id=user.id, platform="youtube", url=media_info.url, title=media_info.title, quality=quality)
        await query.edit_message_text(f"📥 <b>Starting Download...</b>\n\n📁 {escape(media_info.title[:50])}...\n🎯 Quality: {quality}", parse_mode="HTML")
        
        tracker = ProgressTracker(query.message)
        loop = asyncio.get_event_loop()
        progress_hook = create_yt_dlp_progress_hook(tracker, loop)
        
        filepaths = await self.downloader.download(url=media_info.url, quality=quality, platform="youtube", progress_hook=progress_hook)
        
        if not filepaths:
            await tracker.complete(success=False, message="Download failed.")
            self.db.fail_download(download_record.id, "Download failed")
            return
        
        # Calculate total size
        total_size = sum(f.stat().st_size for f in filepaths)
        if total_size > config.MAX_FILE_SIZE_BYTES:
            await tracker.complete(success=False, message="Total files too large.")
            self.downloader.cleanup(filepaths)
            self.db.fail_download(download_record.id, "Total files too large")
            return
        
        await tracker.set_uploading()
        try:
            sent_video_msg = None
            safe_title = escape(media_info.title[:200])
            if len(filepaths) == 1:
                filepath = filepaths[0]
                if quality == "audio":
                    sent_video_msg = await context.bot.send_audio(chat_id=user.id, audio=filepath, title=media_info.title[:60], performer=media_info.uploader, caption=f"🎵 {safe_title}", parse_mode="HTML")
                else:
                    sent_video_msg = await context.bot.send_video(chat_id=user.id, video=filepath, caption=f"📺 {safe_title}", parse_mode="HTML", supports_streaming=True)
            else:
                # Multiple files - use media group (chunked by 10)
                for i in range(0, len(filepaths), 10):
                    batch = filepaths[i:i+10]
                    media = []
                    for f in batch:
                        # Simple extension based check
                        if f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
                            media.append(InputMediaPhoto(media=open(f, 'rb'), caption=f"📺 {safe_title}" if len(media) == 0 else "", parse_mode="HTML"))
                        else:
                            media.append(InputMediaVideo(media=open(f, 'rb'), caption=f"📺 {safe_title}" if len(media) == 0 else "", parse_mode="HTML", supports_streaming=True))
                    
                    sent_msgs = await context.bot.send_media_group(chat_id=user.id, media=media)
                    sent_video_msg = sent_msgs[0]
            
            # --- SUCCESS! INCREMENT COUNT ---
            self.db.increment_user_download_count(user.id)
            
            await tracker.complete(success=True, message=f"Successfully sent {len(filepaths)} files! ✨")
            self.db.complete_download(download_id=download_record.id, file_size=total_size, duration=media_info.duration)

            # --- CHANNEL POSTING (Only first one for now or rethink) ---
            if quality != "audio" and self.channel_handler and len(filepaths) == 1:
                post_msg = await self.channel_handler.show_post_options(
                    message=query.message,
                    user_id=user.id,
                    filepath=filepaths[0],
                    video_title=media_info.title,
                    context=context,
                    user_video_msg_id=sent_video_msg.message_id if sent_video_msg else None
                )
                if post_msg:
                    self.pending_downloads.pop(user.id, None)
                    return
            
        except Exception as e:
            logger.error(f"Upload failed: {e}")
            await tracker.complete(success=False, message=f"Upload failed: {str(e)[:50]}")
            self.db.fail_download(download_record.id, str(e))
        finally:
            # Only cleanup if we didn't go into channel post flow for a single file
            if not (self.channel_handler and user.id in self.channel_handler.pending_posts):
                self.downloader.cleanup(filepaths)
            self.pending_downloads.pop(user.id, None)

    async def cancel_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle cancel button"""
        query = update.callback_query
        await query.answer("Cancelled")
        user = update.effective_user
        self.pending_downloads.pop(user.id, None)
        await query.edit_message_text("❌ **Download Cancelled**", parse_mode="Markdown")

    async def autolink_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle auto-detected YouTube link download button"""
        query = update.callback_query
        await query.answer()
        user = update.effective_user
        video_id = query.data.replace("autolink_yt_", "")
        pending = context.user_data.get('pending_autolinks', {})
        url = pending.get(video_id)
        if not url:
            await query.edit_message_text("❌ Link expired.", parse_mode="Markdown")
            return
        self.db.get_or_create_user(user_id=user.id, username=user.username, first_name=user.first_name, last_name=user.last_name)
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await query.edit_message_text("⚠️ Rate Limit Reached.", parse_mode="Markdown")
            return
        await query.edit_message_text("🔍 **Fetching video information...**", parse_mode="Markdown")
        media_info = await self.downloader.get_info(url)
        if not media_info:
            await query.edit_message_text("❌ Failed to fetch video", parse_mode="Markdown")
            return
        self.pending_downloads[user.id] = media_info
        keyboard = self._build_quality_keyboard(media_info)
        await query.edit_message_text(f"📺 **{media_info.title[:100]}**\n\n👤 {media_info.uploader}\n\n**Select Quality:**", parse_mode="Markdown", reply_markup=keyboard)
        pending.pop(video_id, None)
