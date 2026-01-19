"""
Media Scraper Bot - Universal Downloader
Uses yt-dlp to fetch info and download from various platforms
"""

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, List, Dict, Any
from concurrent.futures import ThreadPoolExecutor

import yt_dlp

from config import config

logger = logging.getLogger(__name__)

# Thread pool for running yt-dlp in background
executor = ThreadPoolExecutor(max_workers=5)


@dataclass
class MediaFormat:
    """Represents a media format option"""
    format_id: str
    quality: str
    ext: str
    filesize: int
    has_audio: bool
    has_video: bool
    resolution: str
    fps: Optional[int] = None


@dataclass
class MediaInfo:
    """Represents media metadata"""
    id: str
    title: str
    duration: int
    thumbnail: str
    uploader: str
    view_count: int
    url: str
    formats: List[MediaFormat]
    platform: str
    is_short: bool = False
    entries: Optional[List[Dict[str, Any]]] = None  # For playlists/galleries
    is_collection: bool = False


class MediaDownloader:
    """Handles multi-platform media downloading with yt-dlp"""
    
    QUALITY_OPTIONS = ["144p", "240p", "360p", "480p", "720p", "1080p", "audio"]
    
    def __init__(self):
        self.download_path = config.DOWNLOAD_PATH
        self.download_path.mkdir(parents=True, exist_ok=True)
    
    def _get_base_opts(self) -> Dict[str, Any]:
        """Get base yt-dlp options with headers to avoid bot detection"""
        return {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',
            'nocheckcertificate': True,
            'no_color': True,
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'referer': 'https://www.google.com/',
        }
    
    async def get_info(self, url: str) -> Optional[MediaInfo]:
        """Fetch media information without downloading"""
        # TikTok URL transformation for maximum extraction success
        if 'tiktok.com' in url:
            import re
            match = re.search(r'/(?:video|photo)/(\d+)', url)
            if match:
                item_id = match.group(1)
                url = f"https://www.tiktok.com/v/{item_id}"
                logger.info(f"Transformed TikTok URL to stable format: {url}")
            elif '/photo/' in url:
                url = url.replace('/photo/', '/video/')
            
        opts = self._get_base_opts()
        opts['skip_download'] = True
        
        loop = asyncio.get_event_loop()
        
        try:
            def fetch_info():
                with yt_dlp.YoutubeDL(opts) as ydl:
                    return ydl.extract_info(url, download=False)
            
            info = await loop.run_in_executor(executor, fetch_info)
            
            if not info:
                return None
            
            # Handle playlists/multi-media
            is_collection = info.get('_type') == 'playlist' or 'entries' in info
            entries = info.get('entries') if is_collection else None
            
            # If it's a collection, the top level might not have formats
            raw_formats = info.get('formats', [])
            if not raw_formats and entries and len(entries) > 0:
                raw_formats = entries[0].get('formats', [])

            # Determine platform
            extractor = info.get('extractor', '').lower()
            if 'youtube' in extractor:
                platform = 'youtube'
            elif 'twitter' in extractor or 'x.com' in extractor:
                platform = 'twitter'
            elif 'snapchat' in extractor:
                platform = 'snapchat'
            elif 'tiktok' in extractor:
                platform = 'tiktok'
            else:
                platform = extractor or 'unknown'

            # Parse formats
            formats = self._parse_formats(raw_formats)
            
            # Check if it's a YouTube Short
            is_short = '/shorts/' in url or (platform == 'youtube' and info.get('duration', 0) <= 60)
            
            return MediaInfo(
                id=info.get('id', ''),
                title=info.get('title', 'Unknown'),
                duration=info.get('duration', 0),
                thumbnail=info.get('thumbnail', ''),
                uploader=info.get('uploader', 'Unknown'),
                view_count=info.get('view_count', 0),
                url=url,
                formats=formats,
                platform=platform,
                is_short=is_short,
                entries=entries,
                is_collection=is_collection
            )
        
        except Exception as e:
            logger.error(f"Failed to fetch media info: {e}")
            return None
    
    def _parse_formats(self, raw_formats: List[Dict]) -> List[MediaFormat]:
        """Parse available formats from yt-dlp"""
        formats = []
        seen_qualities = set()
        
        for f in raw_formats:
            height = f.get('height')
            if not height:
                continue
            
            quality = f"{height}p"
            
            # For non-YouTube, we might just want to keep all formats or filter differently
            # For simplicity, we'll keep at most one per height
            if quality in seen_qualities:
                continue
            
            has_audio = f.get('acodec', 'none') != 'none'
            has_video = f.get('vcodec', 'none') != 'none'
            
            # We only show formats that potentially work without FFmpeg (have both)
            # OR if it's a known single-format file
            seen_qualities.add(quality)
            formats.append(MediaFormat(
                format_id=f.get('format_id', ''),
                quality=quality,
                ext=f.get('ext', 'mp4'),
                filesize=f.get('filesize', 0) or f.get('filesize_approx', 0) or 0,
                has_audio=has_audio,
                has_video=has_video,
                resolution=f.get('resolution', quality),
                fps=f.get('fps')
            ))
        
        # Sort by quality (height)
        def sort_key(x):
            try:
                return int(x.quality.replace('p', ''))
            except ValueError:
                return 0
                
        formats.sort(key=sort_key, reverse=True)
        return formats
    
    def get_available_qualities(self, info: MediaInfo) -> List[str]:
        """Get list of available qualities for media"""
        if info.platform != 'youtube':
            # For Twitter/Snapchat, usually just "best" quality is fine, 
            # but we can show what we found
            available = [f.quality for f in info.formats[:3]] # Top 3
            if "audio" not in available:
                available.append("audio")
            return available
            
        available = []
        format_qualities = {f.quality for f in info.formats}
        
        for quality in self.QUALITY_OPTIONS:
            if quality == "audio":
                available.append(quality)
            elif quality in format_qualities:
                available.append(quality)
        
        return available
    
    def estimate_filesize(self, info: MediaInfo, quality: str) -> int:
        """Estimate file size for a quality"""
        for fmt in info.formats:
            if fmt.quality == quality:
                return fmt.filesize
        
        # Estimate based on duration and quality
        duration = info.duration or 60
        bitrates = {
            "144p": 100_000, "240p": 250_000, "360p": 500_000,
            "480p": 1_000_000, "720p": 2_500_000, "1080p": 5_000_000,
            "audio": 128_000
        }
        bitrate = bitrates.get(quality, 1_000_000)
        return int(duration * bitrate / 8)
    
    async def download(
        self,
        url: str,
        quality: str = "720p",
        platform: str = "youtube",
        progress_hook: Optional[callable] = None
    ) -> List[Path]:
        """Download media at specified quality (FFmpeg-free mode). Returns list of Paths."""
        
        # TikTok URL transformation
        if 'tiktok.com' in url:
            import re
            match = re.search(r'/(?:video|photo)/(\d+)', url)
            if match:
                item_id = match.group(1)
                url = f"https://www.tiktok.com/v/{item_id}"
        
        # Unique prefix to track files from THIS download session
        import time
        prefix = f"dl_{int(time.time())}_"
        output_template = str(self.download_path / f"{prefix}%(id)s.%(ext)s")
        
        opts = self._get_base_opts()
        opts['outtmpl'] = output_template
        
        if quality == "audio":
            format_selector = 'bestaudio[ext=m4a]/bestaudio/best'
        elif platform == 'youtube':
            height = quality.replace('p', '')
            format_selector = (
                f'best[height<={height}][acodec!=none][vcodec!=none]/'
                f'best[height<={height}]/'
                '22/18/best'
            )
        else:
            format_selector = 'best'
        
        opts.update({
            'format': format_selector,
            'noplaylist': False, # Allow multi-media
            'extract_flat': False, # Ensure full download
            'progress_hooks': [progress_hook] if progress_hook else [],
        })
        
        loop = asyncio.get_event_loop()
        
        try:
            def run_dl():
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([url])
            
            await loop.run_in_executor(executor, run_dl)
            
            # Find all files with our prefix in the download folder
            downloaded_files = list(self.download_path.glob(f"{prefix}*"))
            return sorted(downloaded_files)
            
        except Exception as e:
            logger.error(f"Download failed for {url}: {e}")
            return []

    def cleanup(self, path_data: Optional[List[Path] | Path]):
        """Delete files"""
        if path_data is None:
            return
            
        paths = path_data if isinstance(path_data, list) else [path_data]
        
        for path in paths:
            try:
                if path and path.exists():
                    path.unlink()
                    logger.debug(f"Cleaned up: {path}")
            except Exception as e:
                logger.error(f"Cleanup failed for {path}: {e}")
