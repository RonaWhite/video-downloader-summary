import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import worker


class Events:
    def __init__(self):
        self.items = []
    def write(self, event):
        self.items.append(event)
    def progress(self, event):
        self.items.append(event)


@pytest.fixture
def download(tmp_path, monkeypatch):
    monkeypatch.setattr("app.subtitles.probe_subtitles", lambda *a: {"kind": "asr"})
    target = tmp_path / 'final.mp4'
    target.write_bytes(b'media')
    captured = {}
    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def add_post_processor(self, processor, when):
            assert when == 'after_move'
        def extract_info(self, url, download):
            assert download is True
            return {'filepath': str(target)}
    monkeypatch.setattr(worker, 'YoutubeDL', FakeYDL)
    probe = Mock(return_value={'has_video': True, 'has_audio': True, 'duration': 4})
    monkeypatch.setattr(worker, '_probe', probe)
    req = {'url': 'https://b23.tv/test', 'work_dir': str(tmp_path),
           'cancel_file': str(tmp_path / 'cancel'), 'max_bytes': 100,
           'option': {'id': 'v-720', 'kind': 'video', 'height': 720}}
    return req, Events(), captured, probe, target


def test_selected_height_cannot_fall_back_to_unbounded_format(download):
    req, events, opts, probe, target = download
    assert worker._download(req, events, Mock()) == 0
    # 每个回退分支都必须在短边（P）上限 720：横屏短边=height，竖屏短边=width
    assert all(
        ('[height<=720]' in branch or '[width<=720]' in branch)
        for branch in opts['format'].split('/')
    )
    probe.assert_called_once_with(target, None)
    assert events.items[-1]['t'] == 'result'
    assert events.items[-2]['processor'] == 'subtitles'
    assert any(e.get('processor') == 'verify' for e in events.items)


def test_original_audio_selector_does_not_fall_back_to_video(download):
    req, events, opts, probe, target = download
    req['option'] = {'id': 'a-original', 'kind': 'audio'}
    probe.return_value = {'has_video': False, 'has_audio': True}
    assert worker._download(req, events, Mock()) == 0
    assert opts['format'] == 'bestaudio'
    assert opts['postprocessors'] == []


def test_subtitle_error_never_fails_download(download, monkeypatch):
    def unavailable(*args): raise RuntimeError("subtitle unavailable")
    monkeypatch.setattr("app.subtitles.probe_subtitles", unavailable)
    req, events, *_ = download
    assert worker._download(req, events, Mock()) == 0
    assert events.items[-1]["subtitles"]["kind"] == "asr"


@pytest.mark.parametrize(('kind', 'probe_data'), [
    ('video', {'has_video': False, 'has_audio': True}),
    ('audio', {'has_video': True, 'has_audio': True}),
    ('audio', {'has_video': False, 'has_audio': False}),
])
def test_final_probe_rejects_wrong_media_tracks(download, kind, probe_data):
    req, events, opts, probe, target = download
    if kind == 'audio':
        req['option'] = {'id': 'a-original', 'kind': 'audio'}
    probe.return_value = probe_data
    assert worker._download(req, events, Mock()) == 2
    assert events.items[-1]['t'] == 'error'
    assert not any(event['t'] == 'result' for event in events.items)


def test_probe_failure_never_reports_success(download):
    req, events, opts, probe, target = download
    probe.side_effect = RuntimeError('ffprobe failed')
    assert worker._download(req, events, Mock()) == 2
    assert events.items[-1]['code'] == 'ffmpeg_failed'


@pytest.mark.parametrize('size', [0, 101])
def test_invalid_size_rejected_before_probe(download, size):
    req, events, opts, probe, target = download
    target.write_bytes(b'x' * size)
    assert worker._download(req, events, Mock()) == 2
    probe.assert_not_called()
    assert events.items[-1]['t'] == 'error'


def test_outside_work_directory_rejected(download, tmp_path):
    req, events, opts, probe, target = download
    work = tmp_path / 'nested'
    req['work_dir'] = str(work)
    assert worker._download(req, events, Mock()) == 2
    probe.assert_not_called()


def test_cancelled_before_final_verification(download):
    req, events, opts, probe, target = download
    target.with_name('cancel').touch()
    assert worker._download(req, events, Mock()) == 3
    probe.assert_not_called()
    assert events.items[-1] == {'t': 'cancelled'}


def test_probe_ignores_cover_art_and_parses_streams(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, '_ffprobe_path', lambda _: 'ffprobe')
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout=json.dumps({
        'streams': [{'codec_type': 'video', 'codec_name': 'mjpeg', 'disposition': {'attached_pic': 1}},
                    {'codec_type': 'audio', 'codec_name': 'aac'}],
        'format': {'duration': '2.5', 'size': '42', 'format_name': 'mov,mp4'}
    })))
    monkeypatch.setattr(worker.subprocess, 'run', run)
    result = worker._probe(tmp_path / 'audio.m4a', None)
    assert result['has_video'] is False
    assert result['has_audio'] is True
    assert (result['duration'], result['size']) == (2.5, 42)
    assert '-show_streams' in run.call_args.args[0]
    assert run.call_args.kwargs['timeout'] == 90


@pytest.mark.parametrize('failure', ['missing', 'exit', 'json', 'timeout'])
def test_probe_failures_are_not_accepted(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(worker, '_ffprobe_path', lambda _: None if failure == 'missing' else 'ffprobe')
    run = Mock(return_value=SimpleNamespace(returncode=1 if failure == 'exit' else 0,
                                           stdout='bad', stderr='invalid media'))
    if failure == 'timeout':
        run.side_effect = subprocess.TimeoutExpired('ffprobe', 90)
    monkeypatch.setattr(worker.subprocess, 'run', run)
    with pytest.raises((RuntimeError, ValueError, subprocess.TimeoutExpired)):
        worker._probe(tmp_path / 'bad.mp4', None)
