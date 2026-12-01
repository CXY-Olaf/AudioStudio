"""Story-mode JSON schema and deterministic validation.

The LLM chooses only from the catalog provided in the prompt; this module is
the non-LLM safety net that guarantees the result can be applied.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import config
from .tts_params import LANG_TO_ENGINE

MAX_BLOCKS = 400
MAX_TEXT = 2000
MAX_TITLE = 120

PAUSE_PATTERN = re.compile(
    r"(?:静音|等待|停顿|暂停|间隔|silence|pause)\s*[:：]?\s*"
    r"(\d+(?:\.\d+)?)\s*(ms|毫秒|秒|s)?", re.I)


def explicit_pause_seconds(story_text):
    values = []
    for match in PAUSE_PATTERN.finditer(story_text or ""):
        value = float(match.group(1))
        unit = (match.group(2) or "s").lower()
        milliseconds = value if unit in ("ms", "毫秒") else value * 1000
        if config.SILENCE_MIN_MS <= milliseconds <= config.SILENCE_MAX_MS:
            values.append(round(milliseconds / 1000, 2))
    return values


def missing_explicit_pauses(spec, story_text):
    expected = explicit_pause_seconds(story_text)
    if not expected:
        return []
    actual = [round((block.duration_ms or 0) / 1000, 2)
              for block in spec.blocks if block.type == "silence"]
    pool, missing = list(actual), []
    for value in expected:
        index = next((i for i, item in enumerate(pool) if abs(item - value) <= 0.16), None)
        if index is None:
            missing.append(value)
        else:
            pool.pop(index)
    return missing


class StoryCharacter(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    model: Literal["gpt", "qwen"]
    voice_id: str = Field(min_length=1, max_length=64)
    language: str = Field(min_length=1, max_length=10)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class StoryBlock(BaseModel):
    type: Literal["speech", "silence"]
    speaker: str | None = Field(default=None, max_length=40)
    text: str | None = Field(default=None, max_length=MAX_TEXT)
    duration_ms: int | None = None


class StorySpec(BaseModel):
    title: str = Field(default="", max_length=MAX_TITLE)
    characters: list[StoryCharacter] = Field(min_length=1, max_length=60)
    blocks: list[StoryBlock] = Field(min_length=1, max_length=MAX_BLOCKS)


def parse_spec(value):
    try:
        return StorySpec.model_validate(value)
    except ValidationError as exc:
        detail = []
        for error in exc.errors()[:6]:
            location = ".".join(str(part) for part in error.get("loc", ()))
            detail.append("%s: %s" % (location or "结构", error.get("msg", "无效")))
        raise ValueError("分镜 JSON 不符合格式：" + "；".join(detail)) from None


def _language_of(text):
    has_cjk = bool(re.search(r"[一-鿿]", text))
    has_kana = bool(re.search(r"[぀-ヿ]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return has_cjk, has_kana, latin


def validate_spec(spec, voices, story_text="", style="narration", allow_many_silences=False):
    """Return (errors, warnings). Errors block applying the story."""
    errors, warnings = [], []
    by_id = {voice["id"]: voice for voice in voices}
    characters = {}
    for character in spec.characters:
        if character.name in characters:
            errors.append("角色名重复：%s" % character.name)
        characters[character.name] = character
        voice = by_id.get(character.voice_id)
        if not voice:
            errors.append("角色「%s」的声音不存在" % character.name)
            continue
        if voice["model"] != character.model:
            errors.append("角色「%s」的声音不属于模型 %s" % (character.name, character.model))
        if voice["model"] == "qwen" and not (voice.get("transcript") or "").strip():
            errors.append("角色「%s」的 Qwen 声音缺少逐字转写" % character.name)
        if character.language not in LANG_TO_ENGINE[character.model]:
            errors.append("角色「%s」的语言 %s 不受模型 %s 支持"
                          % (character.name, character.language, character.model))
    if not spec.blocks:
        errors.append("分镜为空")
    speech_count = 0
    silence_count = 0
    previous_silence = False
    for index, block in enumerate(spec.blocks, start=1):
        if block.type == "speech":
            speech_count += 1
            previous_silence = False
            if not block.speaker or block.speaker not in characters:
                errors.append("第 %d 段的角色不存在或未列出" % index)
                continue
            text = (block.text or "").strip()
            if not text:
                errors.append("第 %d 段没有文本" % index)
                continue
            if len(text) > MAX_TEXT:
                errors.append("第 %d 段超过 %d 字，请拆分" % (index, MAX_TEXT))
            if len(text) > 300:
                warnings.append("第 %d 段较长（%d 字），建议拆分以提高稳定性" % (index, len(text)))
            character = characters.get(block.speaker)
            if character:
                has_cjk, has_kana, latin = _language_of(text)
                if character.language == "英文" and has_cjk:
                    errors.append("第 %d 段角色是英文，但文本包含中文" % index)
                elif character.language == "中文" and not has_cjk and latin >= 20:
                    errors.append("第 %d 段角色是中文，但文本看起来是英文" % index)
                elif character.language == "日文" and not has_kana:
                    errors.append("第 %d 段角色是日文，但文本没有日文假名" % index)
        else:
            silence_count += 1
            duration = block.duration_ms
            if duration is None:
                errors.append("第 %d 段静音缺少 duration_ms" % index)
            elif not config.SILENCE_MIN_MS <= duration <= config.SILENCE_MAX_MS:
                errors.append("第 %d 段静音时长需在 %d–%d 毫秒"
                              % (index, config.SILENCE_MIN_MS, config.SILENCE_MAX_MS))
            elif previous_silence:
                warnings.append("第 %d 段与前一段都是静音，建议合并" % index)
            previous_silence = True
    if speech_count == 0:
        errors.append("至少需要一个语音段")
    if (speech_count > 1 and silence_count >= speech_count
            and not allow_many_silences and not explicit_pause_seconds(story_text)):
        warnings.append("静音块过多（%d 个静音 / %d 个语音），建议只保留场景切换处的静音"
                        % (silence_count, speech_count))
    names = {character.name for character in spec.characters}
    if style == "narration" and "旁白" not in names:
        warnings.append("有旁白模式没有名为「旁白」的角色，请检查旁白是否遗漏")
    if style == "dialogue" and "旁白" in names:
        warnings.append("无旁白模式不应出现旁白角色")
    if story_text:
        missing = missing_explicit_pauses(spec, story_text)
        if missing:
            errors.append("剧本标注的停顿缺少对应静音块：%s 秒。请按原位置插入静音。"
                          % "、".join("%.2f" % value for value in missing))
    used = {block.speaker for block in spec.blocks if block.type == "speech"}
    for character in spec.characters:
        if character.name not in used:
            warnings.append("角色「%s」没有任何台词" % character.name)
    return errors, warnings
