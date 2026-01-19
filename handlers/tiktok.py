"""
TikTok Download Handler for VidaraBot
Handles /tiktok and /tt commands
"""

import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputMediaVideo
from telegram.ext import (
    ContextTypes, 
    CommandHandler, 
    CallbackQueryHandler
)
from html import escape

from config import config
from utils import ProgressTracker, create_yt_dlp_progress_hook
from utils.validators import URLValidator, Platform

logger = logging.getLogger(__name__)


class TikTokHandler:
    """Handles TikTok video downloads"""
    
    def __init__(self, db, downloader, channel_handler=None):
        self.db = db
        self.downloader = downloader
        self.channel_handler = channel_handler

    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        return [
            CommandHandler(["tiktok", "tt"], self.tiktok_command),
            CallbackQueryHandler(self.autolink_callback, pattern="^autolink_tt_"),
        ]

    async def tiktok_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /tiktok or /tt command"""
        user = update.effective_user
        
        # Ensure user exists
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        if not context.args:
            await update.message.reply_text(
                "❌ <b>Missing URL</b>\n\nUsage: <code>/tiktok &lt;link&gt;</code>\n"
                "Example: <code>/tiktok https://vm.tiktok.com/ZM.../</code>",
                parse_mode="HTML"
            )
            return
            
        url = context.args[0]
        
        # Validate URL
        validation = URLValidator.validate(url, Platform.TIKTOK)
        if not validation.is_valid:
            await update.message.reply_text(
                f"❌ <b>Invalid URL</b>\n\n{escape(validation.error_message)}",
                parse_mode="HTML"
            )
            return
            
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await update.message.reply_text("⚠️ <b>Rate Limit Reached</b>", parse_mode="HTML")
            return
            
        loading_msg = await update.message.reply_text("🔍 <b>Extracting TikTok media...</b>", parse_mode="HTML")
        await self._process_download(user, url, loading_msg, context)

    async def autolink_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle auto-detected TikTok link download button"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        video_id = query.data.replace("autolink_tt_", "")
        
        pending = context.user_data.get('pending_autolinks', {})
        url = pending.get(video_id)
        
        if not url:
            await query.edit_message_text("❌ Link expired.", parse_mode="HTML")
            return
            
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await query.edit_message_text("⚠️ <b>Rate Limit Reached</b>", parse_mode="HTML")
            return
            
        await query.edit_message_text("🔍 <b>Extracting TikTok media...</b>", parse_mode="HTML")
        await self._process_download(user, url, query.message, context)
        
        pending.pop(video_id, None)

    async def _process_download(self, user, url, message, context):
        """Unified download processing logic for TikTok"""
        # Re-verify rate limit just before extraction
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await message.edit_text("⚠️ Rate Limit Reached.")
            return

        media_info = await self.downloader.get_info(url)
        if not media_info:
            await message.edit_text("❌ Failed to fetch TikTok media.")
            return
            
        download_record = self.db.create_download(
            user_id=user.id,
            platform="tiktok",
            url=url,
            title=media_info.title
        )
        
        tracker = ProgressTracker(message)
        loop = asyncio.get_event_loop()
        progress_hook = create_yt_dlp_progress_hook(tracker, loop)
        
        # TikTok often has multiple videos or images, best format usually works
        filepaths = await self.downloader.download(
            url=url, 
            quality="best", 
            platform="tiktok", 
            progress_hook=progress_hook
        )
        
        if not filepaths:
            await tracker.complete(success=False, message="Download failed.")
            self.db.fail_download(download_record.id, "Download failed")
            return
            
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
                sent_video_msg = await context.bot.send_video(
                    chat_id=user.id,
                    video=filepath,
                    caption=f"🎵 <b>TikTok:</b> {safe_title}",
                    parse_mode="HTML",
                    supports_streaming=True
                )
            else:
                # Multiple files - use media group (chunked by 10)
                for i in range(0, len(filepaths), 10):
                    batch = filepaths[i:i+10]
                    media = []
                    for f in batch:
                        if f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
                            media.append(InputMediaPhoto(media=open(f, 'rb'), caption=f"🎵 {safe_title}" if len(media) == 0 else "", parse_mode="HTML"))
                        else:
                            media.append(InputMediaVideo(media=open(f, 'rb'), caption=f"🎵 {safe_title}" if len(media) == 0 else "", parse_mode="HTML", supports_streaming=True))
                    
                    sent_msgs = await context.bot.send_media_group(chat_id=user.id, media=media)
                    sent_video_msg = sent_msgs[0]
            
            # Increment successful download count
            self.db.increment_user_download_count(user.id)
            
            await tracker.complete(success=True, message=f"Successfully sent {len(filepaths)} files! ✨")
            self.db.complete_download(
                download_id=download_record.id,
                file_size=total_size,
                duration=media_info.duration
            )

            # --- CHANNEL POSTING ---
            if self.channel_handler and len(filepaths) == 1:
                await self.channel_handler.show_post_options(
                    message=message,
                    user_id=user.id,
                    filepath=filepaths[0],
                    video_title=media_info.title,
                    context=context,
                    user_video_msg_id=sent_video_msg.message_id
                )
                return 
                
        except Exception as e:
            logger.error(f"TikTok upload failed: {e}")
            await tracker.complete(success=False, message=f"Upload error: {str(e)[:50]}")
            self.db.fail_download(download_record.id, str(e))
        finally:
            # Cleanup if not going to channel post options
            if not (self.channel_handler and user.id in self.channel_handler.pending_posts):
                self.downloader.cleanup(filepaths)
