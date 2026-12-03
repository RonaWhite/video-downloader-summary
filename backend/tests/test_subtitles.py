"""Offline regression: subtitle provenance, validation and bounded extraction."""
import json
from pathlib import Path

import pytest

from app.subtitles import ASR_SOURCE, parse_cues, probe_subtitles, select_subtitles


def sample(duration=60):
    return {"kind": "subtitle", "label": "平台自动字幕", "language": "ai-zh", "subtitle_type": "automatic",
            "timing_source": "platform_subtitle", "video_id": "BVtest",
            "segments": parse_cues(json.dumps({"body": [
                {"from": 1.25, "to": 28.75, "content": "学习需要练习。反馈非常重要。"},
                {"from": 32, "to": duration - .5, "content": "通过练习检查理解。"}]}), "json", duration)}


@pytest.mark.parametrize("ext,data", [
    ("srt", "1\n00:00:01,250 --> 00:00:59,500\n学习需要练习。反馈非常重要。\n"),
    ("vtt", "WEBVTT\n\n00:01.250 --> 00:59.500\n学习需要练习。反馈非常重要。\n"),
])
def test_library_parses_times_without_splitting_or_guessing(ext, data):
    cues = parse_cues(data, ext, 60)
    assert len(cues) == 1 and cues[0]["start_seconds"] == 1.25
    assert cues[0]["end_seconds"] == 59.5
    assert "反馈" in cues[0]["text"]


def test_subtitle_cleanup_preserves_code_math_and_literal_entities():
    text = "<b>比较</b> vector<T>，a < b > c；&amp;lt; 是转义示例"
    cue = parse_cues(json.dumps({"body": [{"from": 0, "to": 59, "content": text}]}), "json", 60)[0]
    assert cue["text"] == "比较 vector<T>，a < b > c；&lt; 是转义示例"


@pytest.mark.parametrize("cues", [
    [{"from": -1, "to": 59, "content": "a"}],
    [{"from": 1, "to": 100, "content": "a"}],
    [{"from": 1, "to": float("nan"), "content": "a"}],
    [{"from": 1, "to": 2, "content": "only preview"}],
    [{"from": 30, "to": 40, "content": "a"}, {"from": 1, "to": 59, "content": "b"}],
    [{"from": 0, "to": 59, "content": ""}],
])
def test_invalid_partial_or_out_of_order_cues_rejected(cues):
    with pytest.raises(ValueError):
        parse_cues(json.dumps({"body": cues}), "json", 60)


def test_selection_excludes_danmaku_translation_and_respects_original_language():
    srt = "1\n00:00:00,000 --> 00:00:59,000\nhello\n"
    info = {"id": "v", "language": "en", "extractor_key": "Youtube",
            "subtitles": {"danmaku": [{"ext": "xml", "data": "bad"}],
                          "zh": [{"ext": "srt", "data": srt}],
                          "en": [{"ext": "srt", "data": srt}]},
            "automatic_captions": {"en": [{"ext": "srt", "data": srt}]}}
    result = select_subtitles(None, info, 60)
    assert result["language"] == "en" and result["subtitle_type"] == "manual"
    info["subtitles"].pop("en")
    result = select_subtitles(None, info, 60)
    assert result["subtitle_type"] == "automatic"
    info["automatic_captions"]["en"][0]["url"] = "https://example.com/?tlang=en"
    assert select_subtitles(None, info, 60)["kind"] == "asr"


def test_bilibili_unknown_subtitles_are_not_claimed_manual():
    info = {"id": "BVtest_p2", "extractor_key": "BiliBili",
            "subtitles": {"zh": [{"ext": "srt", "data": "1\n00:00:00,000 --> 00:00:59,000\n学习\n"}]}}
    result = select_subtitles(None, info, 60)
    assert result["subtitle_type"] == "unknown" and result["video_id"] == "BVtest_p2"


def test_probe_timeout_is_bounded_cleans_files_and_excludes_secrets(tmp_path, monkeypatch):
    import subprocess
    from app import subtitles
    monkeypatch.setenv("DEEPSEEK_API_KEY", "not-for-extractors")
    monkeypatch.setenv("CLIPSAVE_SECRET_FILE", "private-path")
    state = {"running": True, "terminated": False}
    class Tree:
        def attach(self, proc): pass
        def terminate(self): state.update(running=False, terminated=True)
        def close(self): pass
    class Process:
        def __init__(self, args, **kw):
            assert "DEEPSEEK_API_KEY" not in kw["env"] and "CLIPSAVE_SECRET_FILE" not in kw["env"]
            req = json.loads(Path(args[-1]).read_text(encoding="utf-8"))
            assert req["expected_id"] == "BV_p2"
        def poll(self): return None if state["running"] else 1
        def wait(self, timeout):
            if state["running"]:
                assert timeout == 30
                raise subprocess.TimeoutExpired("extractor", timeout)
            return 1
    monkeypatch.setattr(subtitles, "ProcessTree", Tree)
    monkeypatch.setattr(subtitles.subprocess, "Popen", Process)
    assert probe_subtitles("https://www.bilibili.com/video/BV?p=2", 60, tmp_path, expected_id="BV_p2")["kind"] == "asr"
    assert state["terminated"] and not list(tmp_path.iterdir())


def test_cache_binds_media_hash_part_and_duration(tmp_path):
    from app.storage import Store
    store = Store(tmp_path / "db.sqlite3"); store.init()
    artifact = {"id": "a", "sha256": "hash"}
    url = "https://www.bilibili.com/video/BV?p=1"
    store.save_subtitles(artifact, url, 60, sample())
    assert store.cached_subtitles(artifact, url, 60)["kind"] == "subtitle"
    assert store.cached_subtitles(artifact, url.replace("p=1", "p=2"), 60) is None
    assert store.cached_subtitles({**artifact, "sha256": "changed"}, url, 60) is None
    assert store.cached_subtitles(artifact, url, 90) is None
    store.save_subtitles(artifact, url, 60, ASR_SOURCE)
    store._conn().execute("UPDATE artifact_subtitles SET checked_at=0")
    assert store.cached_subtitles(artifact, url, 60) is None


def test_subtitle_worker_rejects_wrong_video_part(tmp_path, monkeypatch):
    from app import subtitle_worker
    req = tmp_path / "request.json"
    req.write_text(json.dumps({"url": "https://www.bilibili.com/video/BV?p=2", "duration": 60,
                              "expected_id": "BV_p2", "output": str(tmp_path / "out.json")}), encoding="utf-8")
    class YDL:
        def __init__(self, options):
            assert options["noplaylist"] and options["skip_download"]
            assert options["writesubtitles"] and options["writeautomaticsub"]
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def extract_info(self, url, download):
            assert "p=2" in url and download is False
            return {"id": "BV_p1", "duration": 60}
    monkeypatch.setattr(subtitle_worker, "YoutubeDL", YDL)
    monkeypatch.setattr(subtitle_worker.sys, "argv", ["subtitle_worker", str(req)])
    with pytest.raises(ValueError, match="identity"):
        subtitle_worker.main()
    assert not (tmp_path / "out.json").exists()
