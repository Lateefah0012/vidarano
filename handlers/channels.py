"""
Channel Management Handler for VidaraBot
Handles /channels command and channel selection after downloads
"""

import asyncio
import logging
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Chat
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    filters,
)
from telegram.error import BadRequest, Forbidden
from html import escape

from config import config
from database import DatabaseManager

logger = logging.getLogger(__name__)

# Conversation states
WAITING_CHANNEL = 1
WAITING_CAPTION = 2


class ChannelHandler:
    """Handles channel management and posting"""
    
    def __init__(self, db: DatabaseManager, downloader: MediaDownloader):
        self.db = db
        self.downloader = downloader
        self.pending_posts: dict = {}  # user_id -> {filepath, title, message}
    
    def get_handlers(self) -> list:
        """Return list of handlers to register"""
        return [
            CommandHandler("channels", self.channels_command),
            CallbackQueryHandler(self.channel_menu_callback, pattern="^ch_menu_"),
            CallbackQueryHandler(self.add_channel_callback, pattern="^ch_add$"),
            CallbackQueryHandler(self.remove_channel_callback, pattern="^ch_remove_"),
            CallbackQueryHandler(self.set_default_callback, pattern="^ch_default_"),
            CallbackQueryHandler(self.post_to_channel_callback, pattern="^ch_post_"),
            CallbackQueryHandler(self.post_to_me_callback, pattern="^ch_sendme$"),
            MessageHandler(
                filters.FORWARDED & ~filters.COMMAND,
                self.handle_forwarded_channel
            ),
        ]
    
    async def channels_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /channels command - Show channel management menu"""
        user = update.effective_user
        
        # Ensure user exists
        self.db.get_or_create_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        # Get user's channels
        channels = self.db.get_user_channels(user.id)
        
        if not channels:
            # No channels configured
            keyboard = [
                [InlineKeyboardButton("➕ Add Channel", callback_data="ch_add")],
            ]
            
            await update.message.reply_text(
                "📢 **Channel Management**\n\n"
                "You haven't added any channels yet.\n\n"
                "**How to add a channel:**\n"
                "1. Add me as an admin to your channel\n"
                "2. Forward any message from that channel to me\n"
                "3. I'll detect and add the channel\n\n"
                "Tap the button below to start:",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            # Show existing channels
            await self._show_channels_menu(update.message, channels)
    
    async def _show_channels_menu(self, message, channels: list) -> None:
        """Display channels menu"""
        text = "📢 <b>Your Channels</b>\n\n"
        
        for i, ch in enumerate(channels, 1):
            default_badge = "⭐ " if ch.is_default else ""
            username = f"@{escape(ch.channel_username)}" if ch.channel_username else ""
            text += f"{i}. {default_badge}<b>{escape(ch.channel_title)}</b> {username}\n"
        
        text += "\n<b>Options:</b>"
        
        keyboard = []
        
        # Channel action buttons (2 per row)
        row = []
        for ch in channels:
            label = f"{'⭐ ' if ch.is_default else ''}{ch.channel_title[:15]}"
            row.append(InlineKeyboardButton(label, callback_data=f"ch_menu_{ch.channel_id}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        
        # Add/Close buttons
        keyboard.append([
            InlineKeyboardButton("➕ Add Channel", callback_data="ch_add"),
            InlineKeyboardButton("❌ Close", callback_data="ch_menu_close"),
        ])
        
        # Check if this is a callback query message (we can edit) or a command (we must reply)
        is_callback = hasattr(message, 'edit_text') and not (hasattr(message, 'text') and message.text and message.text.startswith('/'))
        
        if is_callback:
            try:
                await message.edit_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
            except Exception as e:
                logger.debug(f"Edit failed, replying instead: {e}")
                await message.reply_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await message.reply_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
    
    async def channel_menu_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle channel selection in menu"""
        query = update.callback_query
        await query.answer()
        
        action = query.data.replace("ch_menu_", "")
        
        if action == "close":
            await query.edit_message_text("✅ Channel menu closed.")
            return
        
        if action == "back":
            channels = self.db.get_user_channels(update.effective_user.id)
            await self._show_channels_menu(query.message, channels)
            return
        
        # Show channel options
        channel_id = int(action)
        channels = self.db.get_user_channels(update.effective_user.id)
        channel = next((ch for ch in channels if ch.channel_id == channel_id), None)
        
        if not channel:
            await query.edit_message_text("❌ Channel not found.")
            return
        
        default_text = "✅ Default" if channel.is_default else "Set as Default"
        
        keyboard = [
            [InlineKeyboardButton(f"⭐ {default_text}", callback_data=f"ch_default_{channel_id}")],
            [InlineKeyboardButton("🗑 Remove Channel", callback_data=f"ch_remove_{channel_id}")],
            [InlineKeyboardButton("🔙 Back", callback_data="ch_menu_back")],
        ]
        
        await query.edit_message_text(
            f"📢 **{channel.channel_title}**\n\n"
            f"ID: `{channel.channel_id}`\n"
            f"Default: {'Yes ⭐' if channel.is_default else 'No'}\n\n"
            "Choose an action:",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    
    async def add_channel_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle add channel button"""
        query = update.callback_query
        await query.answer()
        
        keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="ch_menu_close")]]
        
        await query.edit_message_text(
            "📢 **Add a Channel**\n\n"
            "**Step 1:** Add me as an admin to your channel\n"
            "(I need permission to post messages)\n\n"
            "**Step 2:** Forward any message from that channel to me\n\n"
            "I'm waiting for your forwarded message...",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
        # Set state to waiting for channel
        context.user_data['waiting_for_channel'] = True
    
    async def handle_forwarded_channel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle forwarded messages to detect channels"""
        if not context.user_data.get('waiting_for_channel'):
            return
        
        message = update.message
        user = update.effective_user
        
        # Check if it's forwarded from a channel (PTB v20+)
        if not message.forward_origin or message.forward_origin.type != 'channel':
            await message.reply_text(
                "❌ That doesn't look like a channel message.\n"
                "Please forward a message from your channel."
            )
            return
        
        chat = message.forward_origin.chat
        
        if chat.type != Chat.CHANNEL:
            await message.reply_text(
                "❌ That's not a channel. Please forward from a channel."
            )
            return
        
        # Check if bot has access to the channel
        try:
            bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
            
            if bot_member.status not in ['administrator', 'creator']:
                await message.reply_text(
                    f"❌ I'm not an admin in **{chat.title}**.\n\n"
                    "Please add me as an admin with permission to post messages.",
                    parse_mode="Markdown"
                )
                return
        
        except (BadRequest, Forbidden) as e:
            await message.reply_text(
                f"❌ I don't have access to **{chat.title}**.\n\n"
                "Please add me as an admin first.",
                parse_mode="Markdown"
            )
            return
        
        # Add channel to database
        existing_channels = self.db.get_user_channels(user.id)
        is_first = len(existing_channels) == 0
        
        channel = self.db.add_channel(
            user_id=user.id,
            channel_id=chat.id,
            channel_title=chat.title,
            channel_username=chat.username,
            is_default=is_first  # First channel becomes default
        )
        
        if channel:
            default_text = " (set as default)" if is_first else ""
            await message.reply_text(
                f"✅ **Channel Added!**\n\n"
                f"📢 **{chat.title}**{default_text}\n\n"
                "Now when you download videos, you can post them directly to this channel!",
                parse_mode="Markdown"
            )
        else:
            await message.reply_text(
                f"ℹ️ **{chat.title}** is already in your channels.",
                parse_mode="Markdown"
            )
        
        # Clear waiting state
        context.user_data['waiting_for_channel'] = False
    
    async def remove_channel_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle remove channel"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        channel_id = int(query.data.replace("ch_remove_", ""))
        
        success = self.db.remove_channel(user.id, channel_id)
        
        if success:
            await query.edit_message_text("✅ Channel removed successfully!")
        else:
            await query.edit_message_text("❌ Failed to remove channel.")
    
    async def set_default_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle set default channel"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        channel_id = int(query.data.replace("ch_default_", ""))
        
        success = self.db.set_default_channel(user.id, channel_id)
        
        if success:
            await query.edit_message_text("⭐ Default channel updated!")
        else:
            await query.edit_message_text("❌ Failed to set default channel.")
    
    async def show_post_options(
        self,
        message,
        user_id: int,
        filepath,
        video_title: str,
        context: ContextTypes.DEFAULT_TYPE,
        user_video_msg_id: int = None
    ) -> None:
        """Show channel selection after download with 2-min timeout"""
        channels = self.db.get_user_channels(user_id)
        
        if not channels:
            # No channels, just cleanup
            self.downloader.cleanup(filepath)
            return None
        
        # Store pending post data
        self.pending_posts[user_id] = {
            'filepath': filepath,
            'title': video_title,
            'message': message,
            'user_video_msg_id': user_video_msg_id
        }
        
        # Build keyboard
        keyboard = []
        row = []
        
        for ch in channels:
            label = f"{'⭐ ' if ch.is_default else ''}📢 {ch.channel_title[:20]}"
            row.append(InlineKeyboardButton(label, callback_data=f"ch_post_{ch.channel_id}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        
        keyboard.append([
            InlineKeyboardButton("📩 Keep in Chat", callback_data="ch_sendme"),
        ])
        
        # Get default channel for timeout
        default_ch = next((ch for ch in channels if ch.is_default), channels[0])
        
        post_msg = await message.reply_text(
            "📤 **Post to Channel?**\n\n"
            f"Select a channel or it will be auto-posted to **{default_ch.channel_title}** in 2 minutes.\n\n"
            "⏱ Timeout: 2:00",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
        # Start timeout countdown
        asyncio.create_task(
            self._timeout_post(user_id, default_ch.channel_id, post_msg, context)
        )
        
        return post_msg
    
    async def _timeout_post(
        self,
        user_id: int,
        default_channel_id: int,
        message,
        context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle 2-minute timeout for channel selection"""
        # Update countdown periodically
        for remaining in [90, 60, 30, 10]:
            await asyncio.sleep(20)
            
            # Check if already processed
            if user_id not in self.pending_posts:
                return
            
            try:
                mins = remaining // 60
                secs = remaining % 60
                time_str = f"{mins}:{secs:02d}" if mins else f"0:{secs:02d}"
                
                await message.edit_text(
                    message.text.rsplit("⏱", 1)[0] + f"⏱ Timeout: {time_str}",
                    parse_mode="Markdown",
                    reply_markup=message.reply_markup
                )
            except:
                pass
        
        # Timeout reached - post to default channel
        if user_id in self.pending_posts:
            await self._post_video(user_id, default_channel_id, message, context, auto=True)
    
    async def post_to_channel_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle channel selection for posting"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        channel_id = int(query.data.replace("ch_post_", ""))
        
        await self._post_video(user.id, channel_id, query.message, context)
    
    async def post_to_me_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle 'keep in chat' selection"""
        query = update.callback_query
        await query.answer()
        
        user = update.effective_user
        
        pending = self.pending_posts.pop(user.id, None)
        if not pending:
            await query.edit_message_text("❌ Session expired.")
            return
        
        # Cleanup file, keep original msg
        self.downloader.cleanup(pending['filepath'])
        await query.edit_message_text("✅ Video kept in your chat!")
    
    async def _post_video(
        self,
        user_id: int,
        channel_id: int,
        message,
        context: ContextTypes.DEFAULT_TYPE,
        auto: bool = False
    ) -> None:
        """Post video to channel (via upload or copy) and delete original"""
        pending = self.pending_posts.pop(user_id, None)
        
        if not pending:
            try:
                if not auto:
                    await message.edit_text("❌ Session expired.")
            except:
                pass
            return
        
        filepath = pending.get('filepath')
        title = pending.get('title', 'Video')
        user_video_msg_id = pending.get('user_video_msg_id')
        source_chat_id = pending.get('source_chat_id') # If using copy_message instead of local file
        
        try:
            # Get channel info
            channels = self.db.get_user_channels(user_id)
            channel = next((ch for ch in channels if ch.channel_id == channel_id), None)
            
            if not channel:
                if not auto:
                    await message.edit_text("❌ Channel not found.")
                if filepath: self.downloader.cleanup(filepath)
                return
            
            # Post to channel
            if filepath:
                # Local file upload (YouTube, Twitter, Snap)
                await context.bot.send_video(
                    chat_id=channel_id,
                    video=filepath,
                    caption=f"📺 {title[:200]}",
                    supports_streaming=True
                )
            elif source_chat_id and user_video_msg_id:
                # Telegram copy (TG links)
                await context.bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=source_chat_id,
                    message_id=user_video_msg_id,
                    caption=f"📺 {title[:200]}"
                )
            
            # Delete original from user DM
            if user_video_msg_id:
                try:
                    await context.bot.delete_message(chat_id=user_id, message_id=user_video_msg_id)
                except Exception as de:
                    logger.warning(f"Failed to delete original msg: {de}")

            auto_text = " (auto-posted)" if auto else ""
            await message.edit_text(
                f"✅ **Posted to {channel.channel_title}!**{auto_text}\n"
                "(Original message deleted from chat)",
                parse_mode="Markdown"
            )
            
            logger.info(f"Posted video to channel {channel_id} for user {user_id}")
        
        except Exception as e:
            logger.error(f"Failed to post to channel: {e}")
            if not auto:
                await message.edit_text(
                    f"❌ Failed to post: {str(e)[:100]}",
                    parse_mode="Markdown"
                )
        finally:
            if filepath:
                self.downloader.cleanup(filepath)
