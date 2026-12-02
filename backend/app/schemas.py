"""Request models for the REST API."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import config


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    model: str

    @field_validator("model")
    @classmethod
    def model_must_exist(cls, value):
        if value not in config.ENGINES:
            raise ValueError("unknown model: %s" % value)
        return value


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    pinned: bool | None = None
    model: str | None = None
    mode: Literal["normal", "story"] | None = None
    story_text: str | None = Field(default=None, max_length=20000)

    @field_validator("model")
    @classmethod
    def model_must_exist(cls, value):
        if value is not None and value not in config.ENGINES:
            raise ValueError("unknown model: %s" % value)
        return value


class TaskCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: str | None = None
    voice_id: str | None = None
    params: dict | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


class VoiceUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class VoiceTest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


class QwenVoicePreview(BaseModel):
    mode: Literal["custom", "design"]
    text: str = Field(min_length=1, max_length=1000)
    language: str = "中文"
    speaker: str | None = Field(default=None, max_length=80)
    instruct: str | None = Field(default=None, max_length=500)


class SettingsUpdate(BaseModel):
    values: dict


class SegmentCreate(BaseModel):
    kind: Literal["tts", "silence"] = "tts"
    text: str | None = Field(default=None, max_length=2000)
    language: str | None = None
    voice_id: str | None = None
    params: dict | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    duration_ms: int | None = Field(default=None, ge=config.SILENCE_MIN_MS, le=config.SILENCE_MAX_MS)


class SegmentUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    model: Literal["gpt", "qwen"] | None = None
    language: str | None = None
    voice_id: str | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    duration_ms: int | None = Field(default=None, ge=config.SILENCE_MIN_MS, le=config.SILENCE_MAX_MS)
    trim_start: float | None = Field(default=None, ge=0)
    trim_end: float | None = Field(default=None, ge=0)


class SegmentOrder(BaseModel):
    ids: list[str]


class RenderCreate(BaseModel):
    format: Literal["wav", "mp3"] = "wav"
    sample_rate: int = 32000
    normalize: bool = True

    @field_validator("sample_rate")
    @classmethod
    def sample_rate_supported(cls, value):
        if value not in config.PROJECT_SAMPLE_RATES:
            raise ValueError("unsupported sample rate: %s" % value)
        return value


class LLMConfigUpdate(BaseModel):
    base_url: str = Field(default="", max_length=2048)
    model: str = Field(default="", max_length=200)
    api_key: str = Field(default="", max_length=16000)
    clear_key: bool = False


class StorySave(BaseModel):
    story_text: str = Field(default="", max_length=20000)
    mode: Literal["normal", "story"] | None = None


class StoryGenerate(BaseModel):
    story_text: str = Field(default="", max_length=20000)
    review: bool = True
    style: Literal["narration", "dialogue"] = "narration"


class StoryApply(BaseModel):
    spec: dict
    replace: bool = True
    auto_synthesize: bool = True
