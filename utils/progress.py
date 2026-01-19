"""
Progress Tracker for VidaraBot
Handles download progress display with visual progress bars
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from telegram import Message
from telegram.error import BadRequest, RetryAfter

logger = logging.getLogger(__name__)


@dataclass
class DownloadProgress:
    """Track download progress state"""
    total_bytes: int = 0
    downloaded_bytes: int = 0
    speed: float = 0.0  # bytes per second
    eta: int = 0  # seconds
    percentage: float = 0.0
    status: str = "starting"
    filename: str = ""
    start_time: datetime = field(default_factory=datetime.now)


class ProgressTracker:
    """
    Manages download progress display with Telegram message updates.
    Uses throttling to avoid rate limits.
    """
    
    # Unicode progress bar characters
    FILLED_CHAR = "▓"
    EMPTY_CHAR = "░"
    BAR_LENGTH = 15
    
    # Update throttling
    MIN_UPDATE_INTERVAL = 2.0  # seconds between updates
    
    def __init__(self, message: Message):
        """Initialize progress tracker with a Telegram message to update"""
        self.message = message
        self.progress = DownloadProgress()
        self.last_update_time: float = 0
        self._update_lock = asyncio.Lock()
    
    def _format_size(self, bytes_size: int) -> str:
        """Format bytes to human readable size"""
        for unit in ['B', 'KB', 'MB', 'GB']:
            if bytes_size < 1024:
                return f"{bytes_size:.1f} {unit}"
            bytes_size /= 1024
        return f"{bytes_size:.1f} TB"
    
    def _format_speed(self, bytes_per_sec: float) -> str:
        """Format download speed"""
        if bytes_per_sec < 1024:
            return f"{bytes_per_sec:.0f} B/s"
        elif bytes_per_sec < 1024 * 1024:
            return f"{bytes_per_sec / 1024:.1f} KB/s"
        else:
            return f"{bytes_per_sec / (1024 * 1024):.1f} MB/s"
    
    def _format_eta(self, seconds: int) -> str:
        """Format ETA to readable format"""
        if seconds < 0 or seconds > 86400:  # More than a day
            return "Unknown"
        
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            minutes = seconds // 60
            secs = seconds % 60
            return f"{minutes}m {secs}s"
        else:
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            return f"{hours}h {minutes}m"
    
    def _create_progress_bar(self, percentage: float) -> str:
        """Create a visual progress bar"""
        filled = int(percentage / 100 * self.BAR_LENGTH)
        empty = self.BAR_LENGTH - filled
        return self.FILLED_CHAR * filled + self.EMPTY_CHAR * empty
    
    def _format_progress_message(self) -> str:
        """Format the complete progress message using HTML to avoid parsing errors"""
        bar = self._create_progress_bar(self.progress.percentage)
        
        # Status emoji based on progress
        if self.progress.status == "starting":
            emoji = "🔄"
        elif self.progress.status == "downloading":
            emoji = "📥"
        elif self.progress.status == "processing":
            emoji = "⚙️"
        elif self.progress.status == "uploading":
            emoji = "📤"
        elif self.progress.status == "completed":
            emoji = "✅"
        elif self.progress.status == "failed":
            emoji = "❌"
        else:
            emoji = "📥"
        
        import html
        safe_filename = html.escape(self.progress.filename[:40])
        if len(self.progress.filename) > 40:
            safe_filename += "..."
            
        message = (
            f"<b>{emoji} Downloading...</b>\n\n"
            f"<code>{bar}</code> {self.progress.percentage:.1f}%\n\n"
            f"📁 {safe_filename}\n\n"
            f"📊 {self._format_size(self.progress.downloaded_bytes)} / {self._format_size(self.progress.total_bytes)}\n"
            f"⚡ {self._format_speed(self.progress.speed)}\n"
            f"⏱ ETA: {self._format_eta(self.progress.eta)}"
        )
        return message.strip()
    
    async def update(
        self,
        downloaded: int,
        total: int,
        speed: float = 0,
        eta: int = 0,
        status: str = "downloading",
        filename: str = "",
        force: bool = False
    ) -> None:
        """
        Update progress and optionally update the Telegram message.
        Uses throttling to avoid rate limits.
        """
        # Update progress data
        self.progress.downloaded_bytes = downloaded
        self.progress.total_bytes = total
        self.progress.speed = speed
        self.progress.eta = eta
        self.progress.status = status
        if filename:
            self.progress.filename = filename
        
        # Calculate percentage
        if total > 0:
            self.progress.percentage = (downloaded / total) * 100
        
        # Check if we should update the message (throttling)
        current_time = asyncio.get_event_loop().time()
        time_since_update = current_time - self.last_update_time
        
        # Only update if enough time has passed or forced
        if not force and time_since_update < self.MIN_UPDATE_INTERVAL:
            return
        
        async with self._update_lock:
            try:
                await self.message.edit_text(
                    self._format_progress_message(),
                    parse_mode="HTML"
                )
                self.last_update_time = current_time
            except RetryAfter as e:
                # Rate limited, wait and retry
                logger.warning(f"Rate limited, waiting {e.retry_after}s")
                await asyncio.sleep(e.retry_after)
            except BadRequest as e:
                # Message not modified or other issue
                if "Message is not modified" not in str(e):
                    logger.warning(f"Failed to update progress: {e}")
            except Exception as e:
                logger.error(f"Progress update error: {e}")
    
    async def complete(self, success: bool = True, message: str = "") -> None:
        """Mark download as complete and update message"""
        from html import escape
        if success:
            self.progress.status = "completed"
            self.progress.percentage = 100
            
            final_message = (
                f"✅ <b>Download Complete!</b>\n\n"
                f"📁 {escape(self.progress.filename)}\n"
                f"📊 Size: {self._format_size(self.progress.total_bytes)}\n\n"
                f"{escape(message)}"
            )
        else:
            self.progress.status = "failed"
            final_message = (
                f"❌ <b>Download Failed</b>\n\n"
                f"{escape(message)}"
            )
        
        try:
            await self.message.edit_text(final_message.strip(), parse_mode="HTML")
        except Exception as e:
            logger.error(f"Failed to send completion message: {e}")
    
    async def set_uploading(self) -> None:
        """Set status to uploading"""
        self.progress.status = "uploading"
        
        from html import escape
        message = (
            f"📤 <b>Uploading to Telegram...</b>\n\n"
            f"📁 {escape(self.progress.filename)}\n"
            f"📊 Size: {self._format_size(self.progress.total_bytes)}\n\n"
            f"Please wait..."
        )
        
        try:
            await self.message.edit_text(message.strip(), parse_mode="HTML")
        except Exception as e:
            logger.error(f"Failed to update uploading status: {e}")


def create_yt_dlp_progress_hook(tracker: ProgressTracker, loop: asyncio.AbstractEventLoop):
    """
    Create a progress hook for yt-dlp that updates our ProgressTracker.
    Since yt-dlp callbacks are synchronous, we need to schedule async updates.
    """
    def hook(d: dict) -> None:
        if d['status'] == 'downloading':
            downloaded = d.get('downloaded_bytes', 0)
            total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
            speed = d.get('speed', 0) or 0
            eta = d.get('eta', 0) or 0
            filename = d.get('filename', '').split('/')[-1].split('\\')[-1]
            
            # Schedule async update
            asyncio.run_coroutine_threadsafe(
                tracker.update(
                    downloaded=downloaded,
                    total=total,
                    speed=speed,
                    eta=eta,
                    status="downloading",
                    filename=filename
                ),
                loop
            )
        
        elif d['status'] == 'finished':
            filename = d.get('filename', '').split('/')[-1].split('\\')[-1]
            total = d.get('total_bytes', 0)
            
            asyncio.run_coroutine_threadsafe(
                tracker.update(
                    downloaded=total,
                    total=total,
                    status="processing",
                    filename=filename,
                    force=True
                ),
                loop
            )
    
    return hook
