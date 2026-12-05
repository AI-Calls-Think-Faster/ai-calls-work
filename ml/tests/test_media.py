"""Разбор медиа без сети и без моделей: отбор кадров, фильтр Whisper, контекст для парсера."""
import asyncio
import importlib.util
import types

import numpy as np
import pytest

from ivi_ml.llm import LLMResult
from ivi_ml.media import (
    MediaAnalyzer, MediaError, Scene, Transcript, WhisperClient, _ytdlp_error, download_link, looks_like_song, media_context,
    select_frames,
)

HAS_PIL = importlib.util.find_spec("PIL") is not None


def textured(color, seed, size=(64, 96)):
    """Кадр с деталями: цвет + шум, чтобы не считался однотонным или смазанным."""
    rng = np.random.default_rng(seed)
    base = np.zeros((*size, 3)) + np.array(color, dtype=float)
    return np.clip(base + rng.normal(0, 40, (*size, 3)), 0, 255).astype(np.uint8)


def test_select_frames_drops_dark_flat_and_color_repeats():
    black = np.zeros((64, 96, 3), np.uint8)
    grey = np.full((64, 96, 3), 128, np.uint8)
    red, red2, blue, green = (textured((200, 40, 40), 1), textured((200, 40, 40), 2),
                              textured((40, 40, 200), 3), textured((40, 200, 40), 4))
    sel = select_frames([black, red, red2, grey, blue, black, green])
    assert (sel.total, sel.dark, sel.flat, sel.color_dupes) == (7, 2, 1, 1)
    assert sorted(sel.kept) in ([1, 4, 6], [2, 4, 6])
    assert sel.for_vlm == sorted(sel.for_vlm) and not sel.embedded
    assert "тёмных −2" in sel.summary()


def test_select_frames_removes_embedding_duplicates_and_limits_vlm():
    frames = [textured(c, i) for i, c in enumerate(
        [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40), (40, 200, 200), (200, 40, 200)])]
    # Векторы: кадры 0 и 3 — одна сцена (цвет разный, смысл тот же), остальные разные.
    vecs = np.eye(6, dtype=np.float32)
    vecs[3] = vecs[0] + 0.01
    sel = select_frames(frames, lambda fs: vecs[:len(fs)], vlm=4)
    assert sel.embedded and sel.embed_dupes == 1
    assert not ({0, 3} <= set(sel.kept)) and len(sel.kept) == 5
    assert len(sel.for_vlm) == 4 and sel.for_vlm == sorted(sel.for_vlm)


def test_select_frames_falls_back_to_color_when_embedding_fails():
    frames = [textured((200, 40, 40), 1), textured((40, 40, 200), 2)]

    def broken(_):
        raise RuntimeError("нет модели")

    sel = select_frames(frames, broken)
    assert not sel.embedded and len(sel.kept) == 2


def test_whisper_drops_music_silence_and_fake_credits():
    w = WhisperClient(base_url="http://x", api_keys=["k"])
    tr = w._parse({"language": "ru", "segments": [
        {"text": "Меня зовут Декстер Морган.", "no_speech_prob": 0.05, "avg_logprob": -0.2},
        {"text": "Субтитры сделал DimaTorzok", "no_speech_prob": 0.1, "avg_logprob": -0.3},
        {"text": "ля-ля", "no_speech_prob": 0.9, "avg_logprob": -0.2},
        {"text": "ммм", "no_speech_prob": 0.1, "avg_logprob": -1.6},
    ]}, 10)
    assert tr.text == "Меня зовут Декстер Морган." and tr.dropped == 3 and not tr.song


def test_song_detected_by_chorus_or_notes():
    chorus = ["I wanna be your lover tonight", "Dancing in the moonlight", "I wanna be your lover tonight",
              "Dancing in the moonlight", "Oh oh oh baby come"]
    assert looks_like_song(chorus)
    assert looks_like_song(["one line of song"], note_marks=1)
    assert not looks_like_song(["Меня зовут Декстер Морган.", "Я криминалист, работаю с кровью.",
                                "Сегодня ночью я выйду на охоту.", "У меня есть кодекс."])


def test_song_goes_to_parser_marked_not_as_quote():
    an = MediaAnalyzer(vision=None, whisper=None)
    ctx = an._context("link", None, Transcript(text="la la love", song=True), None)
    assert ctx.extracted_text.startswith("[похоже на текст песни")


def test_scene_context_keeps_guess_as_candidate():
    scene = Scene({"summary": "Мужчина в лаборатории рассматривает брызги крови.",
                   "setting": ["лаборатория"], "objects": ["кровь", "пробирки"],
                   "guess_titles": ["Декстер"]}, "itmai:qwen3.8-27b", 900)
    text = scene.context()
    assert "Описание кадров: Мужчина" in text and "Предметы: кровь, пробирки" in text
    assert "предполагает тайтл: Декстер" in text and "Похоже на: Декстер" in scene.short()


def test_caption_is_hint_and_generic_caption_dropped():
    scene = Scene({"summary": "Ночная набережная."}, "m", 1)
    text = media_context(scene, "Он  знал правду #декстер #сериал")
    assert text.startswith("Описание кадров") and "Подпись автора ролика (может быть неточной): Он знал правду #декстер" in text
    assert media_context(None, "Clip by @kinom") is None
    assert media_context(None, "Видео") is None


def test_empty_media_asks_for_words():
    an = MediaAnalyzer(vision=None, whisper=None)
    with pytest.raises(MediaError):
        an._context("video", None, Transcript(text=""), None)


def test_youtube_bot_check_explained():
    for text in ("ERROR: [youtube] x: Sign in to confirm you’re not a bot.",
                 "ERROR: [youtube] x: Sign in to confirm you're human. Use --cookies"):
        err = _ytdlp_error(text)
        assert "YouTube" in str(err) and err.status == 502


def fake_ytdlp(seen):
    """yt_dlp без сети: запоминает опции и «скачивает» файл по outtmpl; cookies дописывает, как настоящий."""
    class DownloadError(Exception):
        pass

    class YoutubeDL:
        def __init__(self, opts):
            self.opts = opts
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            if self.opts.get("cookiefile"):
                with open(self.opts["cookiefile"], "a", encoding="utf-8") as jar:
                    jar.write("# rotated\n")

        def extract_info(self, url, download):
            if download:
                with open(self.opts["outtmpl"].replace("%(ext)s", "mp4"), "wb") as f:
                    f.write(b"x")
            return {"title": "Shorts", "duration": 30, "extractor_key": "Youtube", "acodec": "mp4a"}

    return types.SimpleNamespace(YoutubeDL=YoutubeDL, utils=types.SimpleNamespace(DownloadError=DownloadError))


def test_download_uses_copy_of_cookies(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setitem(__import__("sys").modules, "yt_dlp", fake_ytdlp(seen))
    cookies = tmp_path / "ytdlp-cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    work = tmp_path / "req"
    work.mkdir()
    dl = download_link("https://youtube.com/shorts/x", work, cookies=cookies)
    assert dl.video.name == "video.mp4" and dl.audio is None
    assert {o["cookiefile"] for o in seen} == {str(work / "cookies.txt")}
    assert cookies.read_text(encoding="utf-8") == "# Netscape HTTP Cookie File\n"  # исходник не тронут

    seen.clear()
    other = tmp_path / "req2"
    other.mkdir()
    download_link("https://vt.tiktok.com/x", other, cookies=tmp_path / "missing.txt")
    assert all("cookiefile" not in o for o in seen)


@pytest.mark.skipif(not HAS_PIL, reason="нет Pillow")
def test_image_goes_through_vision_to_context():
    import io

    from PIL import Image

    class Vision:
        seen = None

        async def complete_json(self, messages, max_tokens):
            Vision.seen = messages[0]["content"][1]["image_url"]["url"]
            return LLMResult(data={"summary": "Ночной город, мужчина с ножом.", "guess_titles": []},
                             model="itmai:qwen3.8-27b", cached=False)

    buf = io.BytesIO()
    Image.fromarray(textured((120, 90, 60), 7)).save(buf, "PNG")
    stages = []
    result = asyncio.run(MediaAnalyzer(vision=Vision(), whisper=None).analyze_image(
        buf.getvalue(), query="что за фильм", progress=lambda stage, data: stages.append((stage, data))))
    assert stages == [("media", {"steps": result.steps})]
    assert Vision.seen.startswith("data:image/jpeg;base64,")
    assert result.ctx.input_type == "image" and "Ночной город" in result.ctx.media_context
    assert result.models == {"vision": "itmai:qwen3.8-27b"} and result.steps[-1]["status"] == "done"


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-q"]))
