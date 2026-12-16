from dataclasses import dataclass

from sectra.ports.input.background_library_port import BackgroundLibraryPort
from sectra.ports.input.clip_editing_port import ClipEditingPort
from sectra.ports.input.clip_export_port import ClipExportPort
from sectra.ports.input.clip_tracking_port import ClipTrackingPort
from sectra.ports.input.job_management_port import JobManagementPort
from sectra.ports.input.media_library_port import MediaLibraryPort
from sectra.ports.input.music_library_port import MusicLibraryPort
from sectra.ports.input.project_port import ProjectPort
from sectra.ports.input.story_port import StoryPort
from sectra.ports.input.video_library_port import VideoLibraryPort


@dataclass(frozen=True)
class SectraPorts:
    """The use cases the MCP tools drive: the same input ports the REST routers use."""

    videos: VideoLibraryPort
    jobs: JobManagementPort
    clips: ClipEditingPort
    exports: ClipExportPort
    tracking: ClipTrackingPort
    stories: StoryPort
    backgrounds: BackgroundLibraryPort
    music: MusicLibraryPort
    projects: ProjectPort
    media: MediaLibraryPort
