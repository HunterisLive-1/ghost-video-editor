"""Panel widgets used inside the main window."""

from .asset_library import AssetLibrary
from .audio_mixer import AudioMixerPanel
from .color_panel import ColorPanel
from .keyframe_panel import KeyframePanel
from .media_library_panel import MediaLibraryPanel
from .preview_panel import PreviewPanel
from .text_panel import TextPanel
from .timeline_panel import TimelinePanel
from .ai_sidebar import AISidebar
from .maya_chat_panel import MayaChatDock, MayaTranscribePayload

__all__ = [
    "AssetLibrary",
    "AudioMixerPanel",
    "ColorPanel",
    "KeyframePanel",
    "MediaLibraryPanel",
    "PreviewPanel",
    "TextPanel",
    "TimelinePanel",
    "AISidebar",
    "MayaChatDock",
    "MayaTranscribePayload",
]
