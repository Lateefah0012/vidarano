"""
Database Operations for VidaraBot
Handles all database CRUD operations
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import create_engine, select, update, delete
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.exc import SQLAlchemyError

from config import config
from .models import Base, User, Channel, Download

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages all database operations"""
    
    def __init__(self, database_url: str | None = None):
        """Initialize database connection"""
        self.database_url = database_url or config.DATABASE_URL
        self.engine = None
        self.SessionLocal = None
        
    def connect(self) -> bool:
        """Establish database connection"""
        try:
            # Neon requires SSL
            connect_args = {}
            if "neon" in self.database_url or "sslmode" in self.database_url:
                connect_args["sslmode"] = "require"
            
            self.engine = create_engine(
                self.database_url,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10
            )
            self.SessionLocal = sessionmaker(bind=self.engine)
            logger.info("✅ Database connection established")
            return True
        except Exception as e:
            logger.error(f"❌ Database connection failed: {e}")
            return False
    
    def create_tables(self) -> bool:
        """Create all database tables"""
        try:
            Base.metadata.create_all(self.engine)
            logger.info("✅ Database tables created/verified")
            return True
        except Exception as e:
            logger.error(f"❌ Failed to create tables: {e}")
            return False
    
    def get_session(self) -> Session:
        """Get a new database session"""
        return self.SessionLocal()
    
    # ==================== USER OPERATIONS ====================
    
    def get_or_create_user(
        self, 
        user_id: int, 
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None
    ) -> User:
        """Get existing user or create new one"""
        with self.get_session() as session:
            user = session.get(User, user_id)
            
            if not user:
                user = User(
                    user_id=user_id,
                    username=username,
                    first_name=first_name,
                    last_name=last_name
                )
                session.add(user)
                session.commit()
                session.refresh(user)
                logger.info(f"Created new user: {user_id}")
            else:
                # Update user info if changed
                if username and user.username != username:
                    user.username = username
                if first_name and user.first_name != first_name:
                    user.first_name = first_name
                if last_name and user.last_name != last_name:
                    user.last_name = last_name
                session.commit()
                session.refresh(user)
            
            return user
    
    def get_user(self, user_id: int) -> User | None:
        """Get user by ID"""
        with self.get_session() as session:
            return session.get(User, user_id)
    
    def check_rate_limit(self, user_id: int) -> tuple[bool, int]:
        """
        Check if user is allowed to download. Does NOT increment count.
        Returns (allowed, remaining_downloads)
        """
        # Admin bypass
        if user_id == config.ADMIN_ID:
            return True, 999999
            
        with self.get_session() as session:
            user = session.get(User, user_id)
            if not user:
                return True, config.MAX_DOWNLOADS_PER_HOUR
            
            now = datetime.now(timezone.utc)
            
            # Reset hourly counter if hour has passed
            if user.last_download_reset:
                # Ensure it's aware
                reset_time = user.last_download_reset
                if reset_time.tzinfo is None:
                    reset_time = reset_time.replace(tzinfo=timezone.utc)
                
                time_diff = now - reset_time
                if time_diff >= timedelta(hours=1):
                    user.hourly_downloads = 0
                    user.last_download_reset = now
                    session.commit()
            
            remaining = max(0, config.MAX_DOWNLOADS_PER_HOUR - user.hourly_downloads)
            allowed = user.hourly_downloads < config.MAX_DOWNLOADS_PER_HOUR
            
            return allowed, remaining

    def increment_user_download_count(self, user_id: int) -> None:
        """Increment user's successful download counts"""
        with self.get_session() as session:
            user = session.get(User, user_id)
            if not user: return
            
            user.hourly_downloads += 1
            user.download_count += 1
            if not user.last_download_reset:
                user.last_download_reset = datetime.now(timezone.utc)
            session.commit()

    def admin_reset_stats(self, user_id: int) -> bool:
        """Reset a user's download statistics (total and hourly)"""
        with self.get_session() as session:
            user = session.get(User, user_id)
            if not user: return False
            user.download_count = 0
            user.hourly_downloads = 0
            user.last_download_reset = datetime.now(timezone.utc)
            session.commit()
            return True

    def admin_modify_stats(self, user_id: int, total: int = None, hourly: int = None) -> bool:
        """Modify user stats specifically"""
        with self.get_session() as session:
            user = session.get(User, user_id)
            if not user: return False
            if total is not None: user.download_count = total
            if hourly is not None: user.hourly_downloads = hourly
            session.commit()
            return True

    def get_user_stats(self, user_id: int) -> dict:
        """Get user download statistics"""
        with self.get_session() as session:
            user = session.get(User, user_id)
            if not user:
                return {}
            
            # Count downloads by platform
            downloads = session.execute(
                select(Download).where(Download.user_id == user_id, Download.status == 'completed')
            ).scalars().all()
            
            platform_counts = {}
            for dl in downloads:
                platform_counts[dl.platform] = platform_counts.get(dl.platform, 0) + 1
            
            return {
                "total_downloads": user.download_count,
                "hourly_downloads": user.hourly_downloads,
                "hourly_limit": config.MAX_DOWNLOADS_PER_HOUR,
                "remaining": max(0, config.MAX_DOWNLOADS_PER_HOUR - user.hourly_downloads),
                "by_platform": platform_counts,
                "member_since": user.created_at
            }
    
    # ==================== CHANNEL OPERATIONS ====================
    
    def add_channel(
        self, 
        user_id: int, 
        channel_id: int, 
        channel_title: str,
        channel_username: str | None = None,
        is_default: bool = False
    ) -> Channel | None:
        """Add a channel for user"""
        with self.get_session() as session:
            # Check if channel already exists for user
            existing = session.execute(
                select(Channel).where(
                    Channel.user_id == user_id,
                    Channel.channel_id == channel_id
                )
            ).scalar_one_or_none()
            
            if existing:
                return existing
            
            # If setting as default, unset other defaults
            if is_default:
                session.execute(
                    update(Channel)
                    .where(Channel.user_id == user_id)
                    .values(is_default=False)
                )
            
            channel = Channel(
                user_id=user_id,
                channel_id=channel_id,
                channel_title=channel_title,
                channel_username=channel_username,
                is_default=is_default
            )
            session.add(channel)
            
            # Also update user's default channel if setting as default
            if is_default:
                user = session.get(User, user_id)
                if user:
                    user.default_channel_id = channel_id
            
            session.commit()
            session.refresh(channel)
            logger.info(f"Added channel {channel_id} for user {user_id}")
            return channel
    
    def get_user_channels(self, user_id: int) -> list[Channel]:
        """Get all channels for a user"""
        with self.get_session() as session:
            channels = session.execute(
                select(Channel).where(Channel.user_id == user_id)
            ).scalars().all()
            return list(channels)
    
    def get_default_channel(self, user_id: int) -> Channel | None:
        """Get user's default channel"""
        with self.get_session() as session:
            return session.execute(
                select(Channel).where(
                    Channel.user_id == user_id,
                    Channel.is_default == True
                )
            ).scalar_one_or_none()
    
    def set_default_channel(self, user_id: int, channel_id: int) -> bool:
        """Set a channel as default"""
        with self.get_session() as session:
            # Unset all defaults
            session.execute(
                update(Channel)
                .where(Channel.user_id == user_id)
                .values(is_default=False)
            )
            
            # Set new default
            result = session.execute(
                update(Channel)
                .where(Channel.user_id == user_id, Channel.channel_id == channel_id)
                .values(is_default=True)
            )
            
            # Update user record
            user = session.get(User, user_id)
            if user:
                user.default_channel_id = channel_id
            
            session.commit()
            return result.rowcount > 0
    
    def remove_channel(self, user_id: int, channel_id: int) -> bool:
        """Remove a channel from user's list"""
        with self.get_session() as session:
            result = session.execute(
                delete(Channel).where(
                    Channel.user_id == user_id,
                    Channel.channel_id == channel_id
                )
            )
            
            # If removed channel was default, clear user's default
            user = session.get(User, user_id)
            if user and user.default_channel_id == channel_id:
                user.default_channel_id = None
            
            session.commit()
            return result.rowcount > 0
    
    # ==================== DOWNLOAD OPERATIONS ====================
    
    def create_download(
        self,
        user_id: int,
        platform: str,
        url: str,
        title: str | None = None,
        quality: str | None = None
    ) -> Download:
        """Create a new download record"""
        with self.get_session() as session:
            download = Download(
                user_id=user_id,
                platform=platform,
                url=url,
                title=title,
                quality=quality,
                status="pending"
            )
            session.add(download)
            session.commit()
            session.refresh(download)
            return download
    
    def update_download(
        self,
        download_id: int,
        **kwargs
    ) -> bool:
        """Update download record"""
        with self.get_session() as session:
            result = session.execute(
                update(Download)
                .where(Download.id == download_id)
                .values(**kwargs)
            )
            session.commit()
            return result.rowcount > 0
    
    def complete_download(
        self,
        download_id: int,
        file_size: int | None = None,
        duration: int | None = None,
        posted_to_channel: int | None = None,
        caption: str | None = None
    ) -> bool:
        """Mark download as completed"""
        return self.update_download(
            download_id,
            status="completed",
            file_size=file_size,
            duration=duration,
            posted_to_channel=posted_to_channel,
            caption=caption,
            completed_at=datetime.now(timezone.utc)
        )
    
    def fail_download(self, download_id: int, error_message: str) -> bool:
        """Mark download as failed"""
        return self.update_download(
            download_id,
            status="failed",
            error_message=error_message
        )
    
    def get_user_downloads(
        self, 
        user_id: int, 
        limit: int = 10
    ) -> list[Download]:
        """Get recent downloads for user"""
        with self.get_session() as session:
            downloads = session.execute(
                select(Download)
                .where(Download.user_id == user_id)
                .order_by(Download.created_at.desc())
                .limit(limit)
            ).scalars().all()
            return list(downloads)
