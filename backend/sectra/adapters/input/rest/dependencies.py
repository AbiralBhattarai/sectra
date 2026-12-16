from fastapi import Request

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


def get_job_service(request: Request) -> JobManagementPort:
    return request.app.state.container.job_service


def get_video_library(request: Request) -> VideoLibraryPort:
    return request.app.state.container.video_library


def get_clip_editing(request: Request) -> ClipEditingPort:
    return request.app.state.container.clip_editing


def get_music_library(request: Request) -> MusicLibraryPort:
    return request.app.state.container.music_library


def get_clip_export(request: Request) -> ClipExportPort:
    return request.app.state.container.clip_export


def get_clip_tracking(request: Request) -> ClipTrackingPort:
    return request.app.state.container.clip_tracking


def get_stories(request: Request) -> StoryPort:
    return request.app.state.container.stories


def get_backgrounds(request: Request) -> BackgroundLibraryPort:
    return request.app.state.container.backgrounds


def get_projects(request: Request) -> ProjectPort:
    return request.app.state.container.projects


def get_media_library(request: Request) -> MediaLibraryPort:
    return request.app.state.container.media_library
