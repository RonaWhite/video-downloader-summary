import io
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import engine
from app.api import build_app
from app.config import Settings
from app.dto import analysis_dto, artifact_dto, job_dto
from app.scheduler import Running, Scheduler, SchedulerError
from app.storage import Store


@pytest.fixture
def state(tmp_path):
    settings = Settings(data_dir=tmp_path / 'data', queue_limit=2, anonymous_job_limit=10)
    settings.ensure_dirs()
    store = Store(settings.db_path)
    store.init()
    scheduler = Scheduler(settings, store)
    analysis = store.create_analysis('owner', 'https://b23.tv/test', 'bilibili')
    option = {'id': 'v-720', 'kind': 'video', 'height': 720, 'source_ext': 'private'}
    store.finish_analysis_success(analysis['id'], {'title': '测试', 'options': [option]})
    analysis = store.get_analysis(analysis['id'])
    return scheduler, store, analysis, option


def make_running(scheduler, row, kind='download', **kwargs):
    work = scheduler._make_work_dir(row['id'])
    return Running(kind=kind, task_id=row['id'], session_id=row['session_id'],
                   proc=SimpleNamespace(poll=lambda: 0), tree=Mock(), work_dir=work,
                   event_path=work / 'events.jsonl', log_path=work / 'task.log',
                   cancel_path=work / 'cancel', log_handle=io.BytesIO(),
                   deadline=time.time() + 60, **kwargs)


def test_submit_cancel_retry_delete_and_session_isolation(state):
    scheduler, store, analysis, option = state
    with pytest.raises(SchedulerError) as error:
        scheduler.submit_job('stranger', analysis['id'], option['id'])
    assert error.value.status == 404
    with pytest.raises(SchedulerError) as error:
        scheduler.submit_job('owner', analysis['id'], 'missing')
    assert error.value.code == 'invalid_option'
    job = scheduler.submit_job('owner', analysis['id'], option['id'])
    assert scheduler.cancel_job('owner', job['id'])['status'] == 'cancelled'
    retried = scheduler.retry_job('owner', job['id'])
    assert retried['status'] == 'queued'
    assert all(retried[key] is None for key in ('finished_at', 'started_at', 'progress_json', 'error_code', 'artifact_id'))
    with pytest.raises(SchedulerError):
        scheduler.delete_job('owner', job['id'])
    scheduler.cancel_job('owner', job['id'])
    scheduler.delete_job('owner', job['id'])
    assert store.get_job(job['id']) is None


def test_queue_limit(state):
    scheduler, store, analysis, option = state
    for _ in range(2):
        scheduler.submit_job('owner', analysis['id'], option['id'])
    with pytest.raises(SchedulerError) as error:
        scheduler.submit_job('owner', analysis['id'], option['id'])
    assert (error.value.status, error.value.code) == (429, 'busy')


@pytest.mark.parametrize('status', ['queued', 'downloading', 'postprocessing', 'cancelling'])
def test_restart_recovers_all_active_jobs(state, status):
    scheduler, store, analysis, option = state
    job = store.create_job('owner', analysis, option)
    store.set_job_status(job['id'], status)
    assert store.count_active_jobs() == 1
    assert len(store.active_jobs()) == 1
    assert store.mark_interrupted() == 1
    assert store.get_job(job['id'])['error_code'] == 'interrupted'


def test_store_persists_and_scopes_records(state):
    scheduler, store, analysis, option = state
    job = store.create_job('owner', analysis, option)
    reopened = Store(scheduler.settings.db_path)
    assert reopened.get_job(job['id'], 'owner')['option_json'] == json.dumps(option, ensure_ascii=False)
    assert reopened.get_job(job['id'], 'other') is None
    assert reopened.get_analysis(analysis['id'], 'other') is None
    assert reopened.list_jobs('other') == []
    store.finish_job(job['id'], 'failed', error_code='timeout', error_message='x' * 900)
    assert len(reopened.get_job(job['id'])['error_message']) == 800


@pytest.mark.parametrize('with_result', [False, True])
def test_analysis_timeout_has_timeout_code_even_with_late_result(state, with_result):
    scheduler, store, analysis, option = state
    running = make_running(scheduler, analysis, kind='analyze', timed_out=True)
    if with_result:
        running.result = {'title': 'late', 'options': []}
    scheduler._finalize(running, -1)
    row = store.get_analysis(analysis['id'])
    assert row['status'] == 'failed'
    assert analysis_dto(row)['error'] == {'code': 'timeout', 'message': '解析超时，已终止进程树', 'retryable': True}


def test_cancelled_request_wins_over_late_success(state, monkeypatch):
    scheduler, store, analysis, option = state
    job = store.create_job('owner', analysis, option)
    store.mark_job_started(job['id'])
    running = make_running(scheduler, job)
    running.result = {'path': 'late'}
    scheduler._running[job['id']] = running
    promote = Mock()
    monkeypatch.setattr(scheduler, '_promote_artifact', promote)
    assert scheduler.cancel_job('owner', job['id'])['status'] == 'cancelling'
    assert running.cancel_path.read_text() == 'cancel'
    scheduler._finalize(running, 0)
    assert store.get_job(job['id'])['status'] == 'cancelled'
    promote.assert_not_called()
    assert not running.work_dir.exists()


def test_finalize_keeps_running_registered_until_terminal_commit(state, monkeypatch):
    scheduler, store, analysis, option = state
    job = store.create_job('owner', analysis, option)
    store.mark_job_started(job['id'])
    running = make_running(scheduler, job)
    scheduler._running[job['id']] = running
    original = scheduler._finalize_download
    def finish(item, code):
        assert item.task_id in scheduler._running
        original(item, code)
    monkeypatch.setattr(scheduler, '_finalize_download', finish)
    scheduler._finalize(running, 2)
    assert job['id'] not in scheduler._running
    assert store.get_job(job['id'])['status'] == 'failed'


def test_timeout_terminates_tree_and_does_not_accept_result(state):
    scheduler, store, analysis, option = state
    job = store.create_job('owner', analysis, option)
    running = make_running(scheduler, job)
    running.deadline = 0
    running.result = {'path': 'late'}
    scheduler._running[job['id']] = running
    scheduler._enforce_timeouts()
    running.tree.terminate.assert_called_once()
    assert running.cancel_path.read_text() == 'timeout'
    scheduler._finalize(running, 0)
    assert store.get_job(job['id'])['error_code'] == 'timeout'


def test_drain_preserves_partial_event_and_ignores_bad_json(state):
    scheduler, store, analysis, option = state
    running = make_running(scheduler, analysis, kind='analyze')
    running.event_path.write_bytes(b'bad\n{"t":"result","title":"ok"')
    scheduler._drain(running)
    assert running.offset == 4
    assert running.result is None
    with running.event_path.open('ab') as handle:
        handle.write(b'}\n')
    scheduler._drain(running)
    assert running.result['title'] == 'ok'


def test_drain_final_accepts_complete_line_without_newline(state):
    """进程退出后，末尾没有换行的完整 JSON 事件仍然要收下。"""
    scheduler, store, analysis, option = state
    running = make_running(scheduler, analysis, kind='analyze')
    payload = json.dumps({'t': 'result', 'title': '尾行无换行'}, ensure_ascii=False)
    running.event_path.write_bytes(payload.encode('utf-8'))
    assert scheduler._drain(running, final=True) == 1
    assert running.result['title'] == '尾行无换行'


def test_drain_final_keeps_truncated_tail_unread(state):
    """剪断的半行即使 final 也不能猜，offset 不推进。"""
    scheduler, store, analysis, option = state
    running = make_running(scheduler, analysis, kind='analyze')
    running.event_path.write_bytes(b'{"t":"result","title":"half')
    assert scheduler._drain(running, final=True) == 0
    assert running.offset == 0
    assert running.result is None


def test_settle_picks_up_event_written_after_process_exit(state, monkeypatch):
    """worker 已退出但最后一行稍后才可见时，不能判成 worker_crashed。"""
    scheduler, store, analysis, option = state
    monkeypatch.setattr('app.scheduler.SETTLE_SECONDS', 1.0)
    running = make_running(scheduler, analysis, kind='analyze')
    running.event_path.write_bytes(b'{"t":"progress","status":"downloading"}\n')

    import threading
    def late_write():
        time.sleep(0.2)
        with running.event_path.open('ab') as handle:
            handle.write(json.dumps({'t': 'result', 'title': '迟到结果'}).encode('utf-8'))
    writer = threading.Thread(target=late_write)
    writer.start()
    try:
        scheduler._finish_running(running, 0)
    finally:
        writer.join()
    assert running.result['title'] == '迟到结果'
    assert store.get_analysis(analysis['id'])['status'] == 'succeeded'
    assert store.get_analysis(analysis['id'])['title'] == '迟到结果'


def test_cancel_path_does_not_wait_for_settle(state, monkeypatch):
    """取消时不必补读，避免退任务变慢。"""
    scheduler, store, analysis, option = state
    calls = []
    monkeypatch.setattr(scheduler, '_settle', lambda running: calls.append('settle'))
    running = make_running(scheduler, analysis, kind='analyze')
    running.cancelled = True
    scheduler._finish_running(running, 3)
    assert calls == []


def test_dto_whitelists_private_fields_and_bad_json(state):
    scheduler, store, analysis, option = state
    public = analysis_dto(analysis)
    assert 'source_ext' not in public['options'][0]
    assert 'session_id' not in public
    job = store.create_job('owner', analysis, option)
    job.update(option_json='broken', progress_json='broken')
    assert job_dto(job)['option'] == {}
    assert job_dto(job)['progress'] is None
    assert analysis_dto({**analysis, 'options_json': 'broken'})['options'] == []
    artifact = {'id': 'art', 'filename': 'x.mp4', 'path': 'private', 'probe_json': 'secret', 'session_id': 'owner'}
    assert set(artifact_dto(artifact)).isdisjoint({'path', 'probe_json', 'session_id'})


@pytest.mark.parametrize('url', ['https://[bad/path', 'https://b23.tv:abc/a', 'https://b23.tv:99999/a', 'https://b23.tv/\x01'])
def test_malformed_url_returns_400_not_500(tmp_path, url):
    app = build_app(Settings(data_dir=tmp_path))
    with TestClient(app, base_url='http://127.0.0.1:8765', raise_server_exceptions=False) as client:
        response = client.post('/api/analyses', json={'url': url})
    assert response.status_code == 400
    assert response.json()['error']['code'] == 'invalid_url'
