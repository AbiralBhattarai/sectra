from sectra.poster.config import Settings
from sectra.poster.platforms.base import Uploader
from sectra.poster.platforms.facebook import FacebookUploader
from sectra.poster.platforms.instagram import InstagramUploader
from sectra.poster.platforms.tiktok import TikTokUploader
from sectra.poster.platforms.x import XUploader
from sectra.poster.platforms.youtube import YouTubeUploader


def uploader_for(platform: str, settings: Settings) -> Uploader:
    if platform == "youtube":
        return YouTubeUploader(settings.youtube_visibility)
    if platform == "tiktok":
        return TikTokUploader()
    if platform == "instagram":
        return InstagramUploader()
    if platform == "x":
        return XUploader()
    if platform == "facebook":
        return FacebookUploader()
    raise ValueError(f"Unknown platform {platform}")
