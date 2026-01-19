"""
Telegram Download Handler for VidaraBot
Handles /tg and /telegram commands
"""

import asyncio
import logging
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
)
from telegram.error import BadRequest, Forbidden
from html import escape
from utils import ProgressTracker, create_yt_dlp_progress_hook

from config import config
from database import DatabaseManager
from utils.validators import URLValidator, Platform

logger = logging.getLogger(__name__)


class TelegramHandler:
    """Handles Telegram media downloads/copies"""
    
    def __init__(self, db: DatabaseManager, downloader, channel_handler=None):
        self.db = db
        self.downloader = downloader
        self.channel_handler = channel_handler
    
    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        return [
            CommandHandler(["tg", "telegram"], self.tg_command),
            CallbackQueryHandler(self.autolink_callback, pattern="^autolink_tg_"),
        ]
    
    async def tg_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /tg or /telegram command"""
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
                "❌ <b>Missing URL</b>\n\nUsage: <code>/tg &lt;link&gt;</code>\n"
                "Example: <code>/tg https://t.me/channel/123</code>",
                parse_mode="HTML"
            )
            return
            
        url = context.args[0]
        
        # Validate URL
        validation = URLValidator.validate(url, Platform.TELEGRAM)
        if not validation.is_valid:
            await update.message.reply_text(
                f"❌ <b>Invalid URL</b>\n\n{escape(validation.error_message)}",
                parse_mode="HTML"
            )
            return
            
        await self._process_tg_link(user, url, update.message, context)

    async def autolink_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle auto-detected Telegram link download button"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        video_id = query.data.replace("autolink_tg_", "")
        
        pending = context.user_data.get('pending_autolinks', {})
        url = pending.get(video_id)
        
        if not url:
            await query.edit_message_text("❌ Link expired.", parse_mode="HTML")
            return
            
        # Ensure user exists
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        await query.edit_message_text("🔍 <b>Processing Telegram link...</b>", parse_mode="HTML")
        await self._process_tg_link(user, url, query.message, context)
        
        pending.pop(video_id, None)

    async def _process_tg_link(self, user, url, message, context):
        """Logic to fetch media from a Telegram link"""
        # Parse channel and message ID
        # Patterns: t.me/channel/123 or t.me/c/123/456
        import re
        
        # Public channel pattern: t.me/username/123
        public_match = re.search(r't\.me/([a-zA-Z0-9_]+)/(\d+)', url)
        # Private channel pattern: t.me/c/123/456
        private_match = re.search(r't\.me/c/(\d+)/(\d+)', url)
        
        chat_id = None
        msg_id = None
        
        if public_match:
            chat_id = f"@{public_match.group(1)}"
            msg_id = int(public_match.group(2))
        elif private_match:
            # For private links, chat_id is -100 + id
            chat_id = int(f"-100{private_match.group(1)}")
            msg_id = int(private_match.group(2))
        
        if not chat_id or not msg_id:
            await message.edit_text("❌ Could not parse Telegram link.")
            return

        # Check rate limit
        allowed, _ = self.db.check_rate_limit(user.id)
        if not allowed:
            await message.edit_text("⚠️ <b>Rate Limit Reached</b>", parse_mode="HTML")
            return

        try:
            # Bots can use copy_message if they have access to the source message
            sent_msg = await context.bot.copy_message(
                chat_id=user.id,
                from_chat_id=chat_id,
                message_id=msg_id,
                caption=f"💬 Shared from Telegram\n🔗 {escape(url)}",
                parse_mode="HTML"
            )
            
            # --- SUCCESS! INCREMENT COUNT ---
            self.db.increment_user_download_count(user.id)
            
            # Create download record
            download_record = self.db.create_download(
                user_id=user.id,
                platform="telegram",
                url=url,
                title=f"Telegram msg {msg_id}"
            )
            
            # Mark as completed
            self.db.complete_download(
                download_id=download_record.id,
            )
            
            # --- CHANNEL POSTING ---
            if self.channel_handler:
                post_msg = await self.channel_handler.show_post_options(
                    message=message,
                    user_id=user.id,
                    filepath=None, # No local file
                    video_title=f"Telegram msg {msg_id}",
                    context=context,
                    user_video_msg_id=sent_msg.message_id
                )
                if post_msg:
                    # Add source chat for copy logic
                    self.channel_handler.pending_posts[user.id]['source_chat_id'] = user.id
                    return

            await message.edit_text("✅ Media copied successfully! ✨")

        except (Forbidden, BadRequest) as e:
            error_msg = str(e).lower()
            if "forbidden" in error_msg or "chat not found" in error_msg or "access denied" in error_msg:
                # Try downloading as fallback for public channels
                await self._download_tg_media(user, url, message, context)
            else:
                await message.edit_text(f"❌ Error: {str(e)[:50]}")
        except Exception as e:
            logger.error(f"Telegram copy failed: {e}")
            await message.edit_text(f"❌ Failed to copy media: {str(e)[:50]}")

    async def _download_tg_media(self, user, url, message, context):
        """Fallback to download media via yt-dlp if copy_message fails"""
        await message.edit_text("📥 <b>Bot not in chat. Attempting to download public media...</b>", parse_mode="HTML")
        
        media_info = await self.downloader.get_info(url)
        if not media_info:
            await message.edit_text("❌ Could not access link. Bot might need to be a member of the source chat.")
            return

        tracker = ProgressTracker(message)
        loop = asyncio.get_event_loop()
        progress_hook = create_yt_dlp_progress_hook(tracker, loop)

        filepaths = await self.downloader.download(
            url=url, 
            quality="best", 
            platform="telegram", 
            progress_hook=progress_hook
        )
        
        if not filepaths:
            await tracker.complete(success=False, message="Download failed. Access might be restricted.")
            return

        await tracker.set_uploading()
        try:
            from telegram import InputMediaPhoto, InputMediaVideo
            sent_msg = None
            safe_caption = f"💬 Shared from Telegram\n🔗 {escape(url)}"
            
            if len(filepaths) == 1:
                filepath = filepaths[0]
                ext = filepath.suffix.lower()
                if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                    sent_msg = await context.bot.send_photo(
                        chat_id=user.id,
                        photo=open(filepath, 'rb'),
                        caption=safe_caption,
                        parse_mode="HTML"
                    )
                else:
                    sent_msg = await context.bot.send_video(
                        chat_id=user.id,
                        video=open(filepath, 'rb'),
                        caption=safe_caption,
                        parse_mode="HTML",
                        supports_streaming=True
                    )
            else:
                # Media group support
                for i in range(0, len(filepaths), 10):
                    batch = filepaths[i:i+10]
                    media = []
                    for f in batch:
                        is_photo = f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']
                        caption = safe_caption if len(media) == 0 else ""
                        if is_photo:
                            media.append(InputMediaPhoto(open(f, 'rb'), caption=caption, parse_mode="HTML"))
                        else:
                            media.append(InputMediaVideo(open(f, 'rb'), caption=caption, parse_mode="HTML", supports_streaming=True))
                    
                    sent_msgs = await context.bot.send_media_group(chat_id=user.id, media=media)
                    sent_msg = sent_msgs[0]

            self.db.increment_user_download_count(user.id)
            await tracker.complete(success=True, message="Successfully downloaded public media! ✨")

            # Create download record
            self.db.create_download(user_id=user.id, platform="telegram", url=url, title=media_info.title)

            # Channel posting
            if self.channel_handler and len(filepaths) == 1:
                await self.channel_handler.show_post_options(
                    message=message,
                    user_id=user.id,
                    filepath=filepaths[0],
                    video_title=media_info.title,
                    context=context,
                    user_video_msg_id=sent_msg.message_id
                )
                return

        except Exception as e:
            logger.error(f"TG download fallback failed: {e}")
            await tracker.complete(success=False, message=f"Upload error: {str(e)[:50]}")
        finally:
            if not (self.channel_handler and user.id in self.channel_handler.pending_posts):
                self.downloader.cleanup(filepaths)
