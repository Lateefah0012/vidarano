"""
URL Validators for VidaraBot
Validates and identifies platform URLs
"""

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Platform(Enum):
    """Supported platforms"""
    YOUTUBE = "youtube"
    TWITTER = "twitter"
    SNAPCHAT = "snapchat"
    TIKTOK = "tiktok"
    TELEGRAM = "telegram"
    UNKNOWN = "unknown"


@dataclass
class URLValidationResult:
    """Result of URL validation"""
    is_valid: bool
    platform: Platform
    url: str
    video_id: Optional[str] = None
    error_message: Optional[str] = None


class URLValidator:
    """Validates and identifies URLs by platform"""
    
    # URL patterns for each platform
    YOUTUBE_PATTERNS = [
        r'(?:https?://)?(?:www\.)?youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?(?:www\.)?youtube\.com/shorts/([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?youtu\.be/([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?(?:www\.)?youtube\.com/embed/([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?(?:www\.)?youtube\.com/v/([a-zA-Z0-9_-]{11})',
    ]
    
    TWITTER_PATTERNS = [
        r'(?:https?://)?(?:www\.)?twitter\.com/\w+/status/(\d+)',
        r'(?:https?://)?(?:www\.)?x\.com/\w+/status/(\d+)',
        r'(?:https?://)?(?:mobile\.)?twitter\.com/\w+/status/(\d+)',
        r'(?:https?://)?(?:mobile\.)?x\.com/\w+/status/(\d+)',
    ]
    
    SNAPCHAT_PATTERNS = [
        r'(?:https?://)?(?:www\.)?snapchat\.com/spotlight/([a-zA-Z0-9_-]+)',
        r'(?:https?://)?(?:www\.)?snapchat\.com/s/([a-zA-Z0-9_-]+)',
        r'(?:https?://)?(?:www\.)?snapchat\.com/add/([^?]+)',
        r'(?:https?://)?(?:www\.)?snapchat\.com/t/([a-zA-Z0-9_-]+)',
        r'(?:https?://)?story\.snapchat\.com/s/([a-zA-Z0-9_-]+)',
    ]
    
    TIKTOK_PATTERNS = [
        r'(?:https?://)?(?:www\.)?tiktok\.com/@[\w.]+/video/(\d+)',
        r'(?:https?://)?(?:www\.)?tiktok\.com/@[\w.]+/photo/(\d+)',
        r'(?:https?://)?(?:www\.)?tiktok\.com/t/([a-zA-Z0-9_-]+)',
        r'(?:https?://)?vt\.tiktok\.com/([a-zA-Z0-9_-]+)',
        r'(?:https?://)?vm\.tiktok\.com/([a-zA-Z0-9_-]+)',
    ]
    
    TELEGRAM_PATTERNS = [
        r'(?:https?://)?t\.me/([a-zA-Z0-9_]+)/(\d+)',
        r'(?:https?://)?telegram\.me/([a-zA-Z0-9_]+)/(\d+)',
        r'(?:https?://)?t\.me/c/(\d+)/(\d+)',  # Private channel
    ]
    
    @classmethod
    def validate_youtube(cls, url: str) -> URLValidationResult:
        """Validate YouTube URL"""
        for pattern in cls.YOUTUBE_PATTERNS:
            match = re.search(pattern, url)
            if match:
                return URLValidationResult(
                    is_valid=True,
                    platform=Platform.YOUTUBE,
                    url=url,
                    video_id=match.group(1)
                )
        
        return URLValidationResult(
            is_valid=False,
            platform=Platform.YOUTUBE,
            url=url,
            error_message="Invalid YouTube URL format"
        )
    
    @classmethod
    def validate_twitter(cls, url: str) -> URLValidationResult:
        """Validate Twitter/X URL"""
        for pattern in cls.TWITTER_PATTERNS:
            match = re.search(pattern, url)
            if match:
                return URLValidationResult(
                    is_valid=True,
                    platform=Platform.TWITTER,
                    url=url,
                    video_id=match.group(1)
                )
        
        return URLValidationResult(
            is_valid=False,
            platform=Platform.TWITTER,
            url=url,
            error_message="Invalid Twitter/X URL format"
        )
    
    @classmethod
    def validate_snapchat(cls, url: str) -> URLValidationResult:
        """Validate Snapchat URL"""
        for pattern in cls.SNAPCHAT_PATTERNS:
            match = re.search(pattern, url)
            if match:
                return URLValidationResult(
                    is_valid=True,
                    platform=Platform.SNAPCHAT,
                    url=url,
                    video_id=match.group(1)
                )
        
        return URLValidationResult(
            is_valid=False,
            platform=Platform.SNAPCHAT,
            url=url,
            error_message="Invalid Snapchat URL format"
        )
    
    @classmethod
    def validate_tiktok(cls, url: str) -> URLValidationResult:
        """Validate TikTok URL"""
        # Clean URL - remove query parameters
        clean_url = url.split('?')[0]
        
        for pattern in cls.TIKTOK_PATTERNS:
            match = re.search(pattern, clean_url)
            if match:
                return URLValidationResult(
                    is_valid=True,
                    platform=Platform.TIKTOK,
                    url=clean_url,
                    video_id=match.group(1)
                )
        
        return URLValidationResult(
            is_valid=False,
            platform=Platform.TIKTOK,
            url=url,
            error_message="Invalid TikTok URL format"
        )
    
    @classmethod
    def validate_telegram(cls, url: str) -> URLValidationResult:
        """Validate Telegram URL"""
        for pattern in cls.TELEGRAM_PATTERNS:
            match = re.search(pattern, url)
            if match:
                # For Telegram, video_id is channel_id/message_id
                if len(match.groups()) == 2:
                    video_id = f"{match.group(1)}/{match.group(2)}"
                else:
                    video_id = match.group(1)
                    
                return URLValidationResult(
                    is_valid=True,
                    platform=Platform.TELEGRAM,
                    url=url,
                    video_id=video_id
                )
        
        return URLValidationResult(
            is_valid=False,
            platform=Platform.TELEGRAM,
            url=url,
            error_message="Invalid Telegram URL format"
        )
    
    @classmethod
    def identify_platform(cls, url: str) -> Platform:
        """Identify which platform a URL belongs to"""
        url_lower = url.lower()
        
        if any(domain in url_lower for domain in ['youtube.com', 'youtu.be']):
            return Platform.YOUTUBE
        elif any(domain in url_lower for domain in ['twitter.com', 'x.com']):
            return Platform.TWITTER
        elif 'snapchat.com' in url_lower:
            return Platform.SNAPCHAT
        elif any(domain in url_lower for domain in ['tiktok.com', 'vt.tiktok', 'vm.tiktok']):
            return Platform.TIKTOK
        elif any(domain in url_lower for domain in ['t.me', 'telegram.me']):
            return Platform.TELEGRAM
        
        return Platform.UNKNOWN
    
    @classmethod
    def validate(cls, url: str, expected_platform: Platform | None = None) -> URLValidationResult:
        """
        Validate a URL, optionally for a specific platform.
        If no platform specified, auto-detect.
        """
        if not url:
            return URLValidationResult(
                is_valid=False,
                platform=Platform.UNKNOWN,
                url=url,
                error_message="No URL provided"
            )
        
        # Clean URL
        url = url.strip()
        
        # Determine platform
        if expected_platform:
            platform = expected_platform
        else:
            platform = cls.identify_platform(url)
        
        # Validate based on platform
        if platform == Platform.YOUTUBE:
            return cls.validate_youtube(url)
        elif platform == Platform.TWITTER:
            return cls.validate_twitter(url)
        elif platform == Platform.SNAPCHAT:
            return cls.validate_snapchat(url)
        elif platform == Platform.TIKTOK:
            return cls.validate_tiktok(url)
        elif platform == Platform.TELEGRAM:
            return cls.validate_telegram(url)
        else:
            return URLValidationResult(
                is_valid=False,
                platform=Platform.UNKNOWN,
                url=url,
                error_message="Unsupported platform. Supported: YouTube, Twitter/X, Snapchat, Telegram"
            )
    
    @classmethod
    def extract_url_from_text(cls, text: str) -> str | None:
        """Extract first URL from text"""
        url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
        match = re.search(url_pattern, text)
        return match.group(0) if match else None
