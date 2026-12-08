from __future__ import annotations

import json
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from app.api import SESSION_COOKIE, build_app
from app.config import Settings
from app.summaries import Summaries
from app.summary_store import SummaryStore
from app.summary_types import validate_notes
from app.alignment_worker import sentence_segments
from app.vendor.request_chunker import RequestChunker


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(Summaries, "start", lambda self: self.store.recover())
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-credential")
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: {"kind": "asr", "label": "云端转写 · WhisperX 音频对齐"})
    models = tmp_path/"models";models.mkdir();(models/"ready.json").write_text("{}")
    for language in ("zh", "en"):
        (models/language).mkdir()
        (models/language/"config.json").write_text("{}")
        (models/language/"pytorch_model.bin").touch()
    python = tmp_path/"python.exe";python.touch()
    app = build_app(Settings(data_dir=tmp_path/"runtime", alignment_models=str(models), alignment_python=str(python)))
    monkeypatch.setattr("app.summaries._probe", lambda *a: {"has_audio":True,"duration":60})
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.get("/api/session")
        sid=client.cookies.get(SESSION_COOKIE)
        store=app.state.store
        analysis=store.create_analysis(sid,"https://www.bilibili.com/video/BVtest","bilibili")
        store.finish_analysis_success(analysis["id"], {"title":"学习样本","options":[]})
        job=store.create_job(sid,store.get_analysis(analysis["id"]),{"id":"a-original"})
        source=app.state.settings.media_dir/"sample.wav";source.write_bytes(b"audio")
        artifact=store.create_artifact(job_id=job["id"],session_id=sid,path=str(source),filename="学习样本.wav",mime="audio/wav",size=5,sha256="a"*64,duration=60,probe={},expires_at=time.time()+3600)
        store.finish_job(job["id"],"succeeded",artifact_id=artifact["id"])
        yield client, app.state.summaries, artifact, job


def create(state):
    client,service,artifact,job=state
    p=client.post("/api/summary-previews",json={"artifact_id":artifact["id"]})
    assert p.status_code==200,p.text
    response=client.post("/api/summaries",json={"preview_id":p.json()["preview_id"],"cloud_processing_confirmed":True})
    assert response.status_code==202,response.text
    return response.json()


def test_preview_requires_owned_live_audio(state, monkeypatch):
    client,service,artifact,_=state
    assert client.post("/api/summary-previews",json={"artifact_id":"other"}).status_code==404
    monkeypatch.setattr("app.summaries._probe",lambda *a:{"has_audio":False,"duration":60})
    response=client.post("/api/summary-previews",json={"artifact_id":artifact["id"]})
    assert response.json()["error"]["code"]=="no_audio"


def test_status_never_exposes_key_or_paths(state):
    client,*_=state
    text=client.get("/api/ai/status").text
    assert "test-credential" not in text and "python.exe" not in text
    assert client.get("/api/ai/status").json()["alignment_ready"]


def subtitle_input():
    from app.subtitles import parse_cues
    return {"kind": "subtitle", "label": "平台自动字幕", "language": "ai-zh", "subtitle_type": "automatic",
            "timing_source": "platform_subtitle", "video_id": "BVtest",
            "segments": parse_cues(json.dumps({"body": [
                {"from": 1.25, "to": 28.75, "content": "学习需要练习。vector<T>；&amp;lt; 是转义示例。"},
                {"from": 32, "to": 59.5, "content": "通过练习检查理解。"}]}), "json", 60)}


def test_subtitle_preview_and_submission_without_alignment_models(state, monkeypatch):
    client, service, artifact, _ = state
    calls = []
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: calls.append(a) or subtitle_input())
    Path(service.settings.alignment_models, "ready.json").unlink()
    preview = client.post("/api/summary-previews", json={"artifact_id": artifact["id"]}).json()
    assert preview["estimated_asr_yuan"] == 0 and preview["requires_alignment"] is False
    assert preview["transcript_source"]["kind"] == "subtitle"
    assert "segments" not in preview["transcript_source"]
    response = client.post("/api/summaries", json={"preview_id": preview["preview_id"], "cloud_processing_confirmed": True})
    assert response.status_code == 202 and response.json()["transcript_source"]["kind"] == "subtitle"
    again = client.post("/api/summary-previews", json={"artifact_id": artifact["id"]}).json()
    assert len(calls) == 1 and again["estimated_asr_yuan"] == 0


def test_subtitle_pipeline_skips_asr_ffmpeg_alignment_and_retry_uses_snapshot(state, monkeypatch):
    from app import summary_worker
    from app.summary_ai import SummaryError
    client, service, artifact, _ = state
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: subtitle_input())
    row = create(state); sid = row["id"]
    root = service.root / sid; root.mkdir()
    fail = [True]
    class AI:
        def __init__(self, *a, **kw): pass
        def check_cancel(self): pass
        def transcribe(self, *a): pytest.fail("subtitles must never trigger ASR")
        def complete(self, *a):
            if fail[0]: raise SummaryError("ai_balance_insufficient", "余额不足")
            return {"overview": "学习需要练习", "chapters": [{"title": "学习", "summary": "反馈", "source_segment_ids": ["sub-0", "sub-1"]}], "knowledge_points": [], "limitations": []}
    monkeypatch.setattr(summary_worker, "DeepSeek", AI)
    def forbidden(*a, **kw): pytest.fail("subtitles must skip FFmpeg and WhisperX")
    monkeypatch.setattr(summary_worker.subprocess, "run", forbidden)
    monkeypatch.setattr(summary_worker.subprocess, "Popen", forbidden)
    req = {"id": sid, "db": str(service.settings.db_path), "work": str(root), "source": artifact["path"], "budget": 5}
    with pytest.raises(SummaryError): summary_worker.run(req)
    service.store.finish(sid, "failed", code="ai_balance_insufficient", message="余额不足")
    service.release(sid)
    Path(artifact["path"]).unlink()
    Path(service.settings.alignment_models, "ready.json").unlink()
    # Neither missing original media nor a changed subtitle cache can invalidate the frozen input.
    service.store._conn().execute("DELETE FROM artifact_subtitles")
    assert client.post(f"/api/summaries/{sid}/retry").status_code == 200
    fail[0] = False
    summary_worker.run(req)
    result = service.store.get(sid)
    assert result["status"] == "succeeded"
    assert json.loads(result["result_json"])["chapters"][0]["start_seconds"] == 1.25
    assert not (root / "preview.m4a").exists()
    assert service.store.usage(sid)["audio_seconds"] == 0
    assert "vector<T>；&lt;" in service.store.segments(sid)[0]["text"]
    assert "平台自动字幕" in client.get(f"/api/summaries/{sid}/export").text
    assert "00:00:01,250" in client.get(f"/api/summaries/{sid}/export?kind=transcript&format=srt").text


def test_invalid_frozen_subtitles_never_fall_back_to_paid_asr(state, monkeypatch):
    from app import summary_worker
    from app.summary_ai import SummaryError
    _, service, artifact, _ = state
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: subtitle_input())
    row = create(state); sid = row["id"]
    broken = subtitle_input(); broken["segments"][0]["start_seconds"] = -1
    service.store._conn().execute("UPDATE summaries SET transcript_source_json=? WHERE id=?", (json.dumps(broken), sid))
    root = service.root / sid; root.mkdir()
    class AI:
        def __init__(self, *a, **kw): pass
        def check_cancel(self): pass
        def transcribe(self, *a): pytest.fail("no unconfirmed billing")
        def complete(self, *a): pytest.fail("invalid input")
    monkeypatch.setattr(summary_worker, "DeepSeek", AI)
    with pytest.raises(SummaryError) as exc:
        summary_worker.run({"id": sid, "db": str(service.settings.db_path), "work": str(root), "source": artifact["path"], "budget": 5})
    assert exc.value.code == "subtitle_invalid" and service.store.usage(sid)["requests"] == 0


def test_subtitle_probe_failure_falls_back_with_quote_and_alignment_requirement(state, monkeypatch):
    client, service, artifact, _ = state
    def unavailable(*a): raise OSError("network unavailable")
    monkeypatch.setattr("app.summaries.probe_subtitles", unavailable)
    Path(service.settings.alignment_models, "ready.json").unlink()
    preview = client.post("/api/summary-previews", json={"artifact_id": artifact["id"]}).json()
    assert preview["estimated_asr_yuan"] > 0 and preview["requires_alignment"] is True
    assert preview["transcript_source"]["kind"] == "asr"
    response = client.post("/api/summaries", json={"preview_id": preview["preview_id"], "cloud_processing_confirmed": True})
    assert response.json()["error"]["code"] == "model_not_ready"


def test_frozen_subtitle_confirmation_survives_cache_eviction(state, monkeypatch):
    client, service, artifact, _ = state
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: subtitle_input())
    preview = client.post("/api/summary-previews", json={"artifact_id": artifact["id"]}).json()
    service.store._conn().execute("DELETE FROM artifact_subtitles")
    response = client.post("/api/summaries", json={"preview_id": preview["preview_id"], "cloud_processing_confirmed": True})
    assert response.status_code == 202 and response.json()["transcript_source"]["kind"] == "subtitle"


def test_confirmation_and_preview_scoping(state):
    client,service,artifact,_=state
    pid=client.post("/api/summary-previews",json={"artifact_id":artifact["id"]}).json()["preview_id"]
    assert client.post("/api/summaries",json={"preview_id":pid,"cloud_processing_confirmed":False}).status_code==400
    client.cookies.clear()
    assert client.post("/api/summaries",json={"preview_id":pid,"cloud_processing_confirmed":True}).status_code==410


def test_create_deduplicates_and_pins_source(state):
    row=create(state)
    client,service,artifact,job=state
    p=client.post("/api/summary-previews",json={"artifact_id":artifact["id"]}).json()
    second=client.post("/api/summaries",json={"preview_id":p["preview_id"],"cloud_processing_confirmed":True})
    assert second.status_code==200 and second.json()["id"]==row["id"]
    assert client.delete("/api/jobs/"+job["id"]).json()["error"]["code"]=="source_in_use"
    assert service.downloads._active_downloads[artifact["id"]]==1


def test_expired_download_endpoint_does_not_delete_pinned_source(state):
    create(state)
    client,service,artifact,_=state
    service.store._conn().execute("UPDATE artifacts SET expires_at=? WHERE id=?",(time.time()-1,artifact["id"]))
    assert client.get("/api/artifacts/"+artifact["id"]+"/download").status_code==200
    assert Path(artifact["path"]).is_file()
    service.downloads._maybe_cleanup()
    assert Path(artifact["path"]).is_file()


def test_cancel_retry_keeps_attempt_history_and_release(state):
    row=create(state)
    client,service,artifact,_=state
    assert client.post(f"/api/summaries/{row['id']}/cancel").json()["status"]=="cancelled"
    assert not service.downloads._active_downloads
    assert client.post(f"/api/summaries/{row['id']}/retry").json()["status"]=="queued"
    assert service.store._conn().execute("SELECT COUNT(*) FROM summary_attempts WHERE summary_id=?",(row["id"],)).fetchone()[0]==2
    assert service.downloads._active_downloads[artifact["id"]]==1


def test_cross_session_cannot_access_notes_transcript_media_or_export(state):
    row=create(state);client,*_=state
    client.cookies.clear()
    for suffix in ("","/transcript","/media","/export"):
        assert client.get(f"/api/summaries/{row['id']}"+suffix).status_code==404
    assert client.get("/api/summaries").json()["items"]==[]


def test_cancel_wins_over_late_worker_success(state):
    row=create(state);client,service,*_=state
    service.store._conn().execute("UPDATE summaries SET status='cancelling' WHERE id=?",(row["id"],))
    service.store.finish(row["id"],"succeeded",result={"overview":"late"})
    fresh=service.store.get(row["id"])
    assert fresh["status"]=="cancelled" and fresh["result_json"] is None


def test_budget_reservations_survive_retry_and_unknown_outcomes(state):
    row=create(state);_,service,*_=state
    sid=row["id"];aid=service.store.attempt_id(sid)
    assert service.store.reserve(sid,aid,"asr",3,5)
    assert service.store.reserve(sid,aid,"asr",3,5) is None
    service.store.attempt(sid)
    assert service.store.reserve(sid,service.store.attempt_id(sid),"summary",2,5)
    assert service.store.reserve(sid,aid,"summary",.01,5) is None
    assert service.store.usage(sid)["unknown_requests"]==2


def test_recovery_marks_interrupted_and_retains_windows(state):
    row=create(state);_,service,*_=state
    service.store._conn().execute("INSERT INTO summary_windows VALUES(?,0,0,60,?,?,NULL)",(row["id"],"原文","provider-request"))
    service.store.recover()
    assert service.store.get(row["id"])["error_code"]=="interrupted"
    assert service.store.windows(row["id"])[0]["text"]=="原文"


def test_notes_validate_references_and_derive_time():
    segments=[{"id":"s1","alignment":"aligned","start_seconds":2.5,"end_seconds":6}]
    data={"overview":"概述","chapters":[{"title":"主题","summary":"摘要","source_segment_ids":["s1"]}],"knowledge_points":[],"limitations":[],"schema_version":1}
    assert validate_notes(data,segments)["chapters"][0]["start_seconds"]==2.5
    data["chapters"][0]["source_segment_ids"]=["invented"]
    with pytest.raises(ValueError):validate_notes(data,segments)


def test_char_alignment_does_not_invent_missing_sentence_times():
    text="学习需要练习。反馈非常重要。"
    chars=[{"char":c,"start":i*.1,"end":i*.1+.09} for i,c in enumerate(text)]
    segments=sentence_segments(text,chars,"zh",90,1)
    assert len(segments)==2 and segments[0]["start_seconds"]==90
    chars=[{"char":c} for c in text]
    failed=sentence_segments(text,chars,"zh",90,1)
    assert all(s["alignment"]=="unaligned" and s["start_seconds"] is None for s in failed)


def test_export_uses_only_reliable_times_and_survives_download_deletion(state):
    row=create(state);client,service,artifact,job=state;sid=row["id"]
    segments=[{"id":"s1","text":"学习需要练习。","alignment":"aligned","start_seconds":3601.2,"end_seconds":3605.4},
              {"id":"s2","text":"未对齐原文","alignment":"unaligned","start_seconds":None,"end_seconds":None}]
    service.store._conn().execute("INSERT INTO summary_windows VALUES(?,0,0,60,?,?,?)",(sid,"原文","r",json.dumps(segments)))
    service.store.finish(sid,"failed",code="alignment_incomplete",message="存在未对齐内容")
    service.release(sid)
    assert client.post(f"/api/summaries/{sid}/media/unlink").status_code == 200
    assert client.delete("/api/jobs/"+job["id"]).status_code==204
    response=client.get(f"/api/summaries/{sid}/export?kind=transcript&format=srt")
    assert response.status_code==200 and "01:00:01,200" in response.text
    assert "未对齐原文" not in response.text and response.headers["X-Unaligned-Segments"]=="1"
    assert client.get(f"/api/summaries/{sid}/transcript").json()["total"]==2
    plain = client.get(f"/api/summaries/{sid}/export?kind=transcript&format=txt&search=不存在&limit=1")
    assert plain.status_code == 200
    assert plain.content.decode("utf-8") == "学习需要练习。\n未对齐原文"
    assert "charset=utf-8" in plain.headers["content-type"]
    assert "attachment" in plain.headers["content-disposition"]
    assert ".txt" in plain.headers["content-disposition"]
    assert "01:00" not in plain.text


def test_long_transcript_chunking_keeps_the_last_source_and_order():
    def messages(segments, images, **kw):
        return [{"role":"user","content":json.dumps(segments,ensure_ascii=False)}]
    segments=[{"id":f"s{i}","text":"长课程中的方法、数字和适用条件。"*12} for i in range(1800)]
    chunker=RequestChunker(messages,64*1024)
    chunks=chunker.chunk(segments,[])
    assert len(chunks)>5
    assert [s["id"] for chunk in chunks for s in chunk.segments]==[s["id"] for s in segments]
    assert chunks[-1].segments[-1]["id"]=="s1799"
    assert all(chunker.estimate(messages(chunk.segments,[]))<=64*1024 for chunk in chunks)


def test_budget_concurrent_reservations_are_atomic(state):
    from concurrent.futures import ThreadPoolExecutor
    row=create(state);_,service,*_=state;sid=row["id"];aid=service.store.attempt_id(sid)
    with ThreadPoolExecutor(max_workers=8) as pool:
        reservations=list(pool.map(lambda _:service.store.reserve(sid,aid,"asr",.25,1),range(20)))
    assert sum(x is not None for x in reservations)==4
    assert service.store.usage(sid)["reserved_yuan"]==1


def test_transcript_search_includes_later_pages_and_targeted_source(state):
    row=create(state);client,service,*_=state;sid=row["id"]
    segments=[{"id":f"s{i}","text":f"第{i}句" if i!=250 else "最终条件必须保留","alignment":"unaligned","start_seconds":None,"end_seconds":None} for i in range(300)]
    service.store._conn().execute("INSERT INTO summary_windows VALUES(?,0,0,60,?,?,?)",(sid,"原文","r",json.dumps(segments)))
    searched=client.get(f"/api/summaries/{sid}/transcript?search=最终条件").json()
    assert searched["total"]==1 and searched["items"][0]["id"]=="s250"
    target=client.get(f"/api/summaries/{sid}/transcript?segment_id=s250").json()
    assert target["items"][0]["id"]=="s250"


def test_retry_incomplete_alignment_keeps_asr_and_recomputes_bad_window(state):
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    root=service.root/sid;root.mkdir()
    for i in range(3):
        aligned=i!=1
        data=[{"id":f"s{i}","alignment":"aligned" if aligned else "unaligned","text":"已有转录"}]
        service.store._conn().execute("INSERT INTO summary_windows VALUES(?,?,?,?,?,?,?)",(sid,i,i*20,(i+1)*20,"已有转录","paid",json.dumps(data)))
        (root/f"window-{i}.wav").write_bytes(b"audio")
        (root/f"alignment-{i}.json").write_text("{}")
    service.store.finish(sid,"failed",code="alignment_incomplete",message="需重新对齐")
    service.release(sid)
    Path(artifact["path"]).unlink()
    response=client.post(f"/api/summaries/{sid}/retry")
    assert response.status_code==200
    windows=service.store.windows(sid)
    assert windows[0]["segments_json"] and windows[1]["segments_json"] is None
    assert windows[1]["text"]=="已有转录"
    assert not (root/"alignment-1.json").exists()


def test_pipeline_summary_retry_reuses_paid_asr_and_local_alignment(state, monkeypatch):
    from app import summary_worker
    from app.summary_ai import SummaryError
    import threading
    row=create(state);_,service,artifact,_=state;sid=row["id"]
    root=service.root/sid;root.mkdir();(root/"preview.m4a").write_bytes(b"preview")
    for i in range(3):
        (root/f"window-{i}.wav").write_bytes(b"wave")
    calls=[];call_lock=threading.Lock();fail=[True]
    class FakeAI:
        def __init__(self,*args,**kwargs):pass
        def check_cancel(self):pass
        def transcribe(self,audio,duration):
            with call_lock:calls.append(audio.name)
            return {"text":"学习需要练习。","request_id":"paid"}
        def complete(self,messages):
            if fail[0]:raise SummaryError("ai_balance_insufficient","余额不足")
            return {"overview":"学习需要练习。","chapters":[{"title":"学习方法","summary":"通过练习检查理解","source_segment_ids":["w0-s0","w1-s0","w2-s0"]}],"knowledge_points":[],"limitations":[],"schema_version":1}
    class FakeSession:
        """Stands in for the resident alignment interpreter."""
        def __init__(self,*args,**kwargs):self.ready_at=None;self.started_at=0.0
        def init(self):self.ready_at=1.0
        def configure(self,**kwargs):pass
        def align(self,item,output,check_cancel=None):
            return {"segments":[{"id":f"w{item['idx']}-s0","text":"学习需要练习。","alignment":"aligned",
                                 "start_seconds":item["start"]+.1,"end_seconds":item["start"]+5}],
                    "language":"zh","elapsed_seconds":.1}
        def close(self):pass
    monkeypatch.setattr(summary_worker,"DeepSeek",FakeAI)
    monkeypatch.setattr(summary_worker,"AlignmentSession",FakeSession)
    req={"id":sid,"db":str(service.settings.db_path),"work":str(root),"source":artifact["path"],"budget":5,"models":"models","alignment_python":"python","ffmpeg":"ffmpeg"}
    with pytest.raises(SummaryError):summary_worker.run(req)
    assert len(calls)==3
    assert len(service.store.segments(sid))==3
    service.store.finish(sid,"failed",code="ai_balance_insufficient",message="余额不足")
    service.store.attempt(sid);service.store._conn().execute("UPDATE summaries SET status='queued' WHERE id=?",(sid,))
    fail[0]=False
    summary_worker.run(req)
    assert len(calls)==3
    assert service.store.get(sid)["status"]=="succeeded"


def test_alignment_memory_error_classification():
    from app.alignment_worker import is_memory_error
    from app.summary_worker import alignment_failure
    assert is_memory_error(MemoryError())
    assert is_memory_error(RuntimeError("DefaultCPUAllocator: not enough memory"))
    assert not is_memory_error(ValueError("invalid audio"))
    assert alignment_failure(3).code == "alignment_memory"
    assert "不会重复付费转写" in alignment_failure(3).message
    assert alignment_failure(2).code == "alignment_failed"


def test_alignment_oom_retries_smaller_chunks_and_preserves_paid_asr(state, monkeypatch):
    from app import summary_worker
    from app.alignment_session import AlignmentError
    from app.summary_ai import SummaryError
    row=create(state);_,service,artifact,_=state;sid=row["id"]
    root=service.root/sid;root.mkdir();(root/"preview.m4a").write_bytes(b"preview")
    for i in range(3):
        (root/f"window-{i}.wav").write_bytes(b"wave")
        service.store._conn().execute("INSERT INTO summary_windows VALUES(?,?,?,?,?,?,NULL)",
            (sid,i,i*20,(i+1)*20,"已有付费转录","paid"))
    class OfflineAI:
        def __init__(self,*args,**kwargs):pass
        def check_cancel(self):pass
        def transcribe(self,*args):pytest.fail("cached ASR must not be billed again")
        def complete(self,*args):pytest.fail("failed alignment must not trigger paid notes")
    chunks=[]
    class OOMSession:
        ready_at=None;started_at=0.0
        def __init__(self,*args,**kwargs):pass
        def init(self):self.ready_at=1.0
        def configure(self,*,ctc_chunk_seconds):chunks.append(ctc_chunk_seconds)
        def align(self,item,output,check_cancel=None):
            raise AlignmentError("alignment_memory","DefaultCPUAllocator: not enough memory")
        def close(self):pass
    monkeypatch.setattr(summary_worker,"DeepSeek",OfflineAI)
    monkeypatch.setattr(summary_worker,"AlignmentSession",OOMSession)
    req={"id":sid,"db":str(service.settings.db_path),"work":str(root),"source":artifact["path"],
         "budget":5,"models":"models","alignment_python":"python","ffmpeg":"ffmpeg"}
    with pytest.raises(SummaryError) as error:summary_worker.run(req)
    assert error.value.code == "alignment_memory"
    assert chunks == [5,3,3]
    assert len(service.store.windows(sid)) == 3
    assert all(w["text"] == "已有付费转录" for w in service.store.windows(sid))


def test_retained_media_survives_expiry_until_explicit_unlink(state):
    row=create(state);client,service,artifact,job=state;sid=row["id"]
    service.store.finish(sid,"succeeded",result={})
    service.release(sid)
    service.store._conn().execute("UPDATE artifacts SET expires_at=? WHERE id=?",(time.time()-5,artifact["id"]))
    service.downloads._last_cleanup=0;service.downloads._maybe_cleanup()
    assert Path(artifact["path"]).exists()
    assert client.get(f"/api/summaries/{sid}/media").status_code==200
    assert client.delete(f"/api/jobs/{job['id']}").status_code==409
    assert client.post(f"/api/summaries/{sid}/media/unlink").json()["media"]["retained"] is False
    assert client.get(f"/api/summaries/{sid}/media").status_code==410
    service.downloads._last_cleanup=0;service.downloads._maybe_cleanup()
    assert not Path(artifact["path"]).exists()
    assert client.get(f"/api/summaries/{sid}").status_code==200


def test_note_media_budget_releases_oldest_notes(state):
    row=create(state);client,service,artifact,job=state;sid=row["id"]
    service.store.finish(sid,"succeeded",result={});service.release(sid)
    assert service.get(sid,client.cookies.get(SESSION_COOKIE))["media_retained"]==1
    object.__setattr__(service.settings,"note_media_total_gb",1e-9)  # 上限压到 1 字节，必然超
    service._enforce_media_budget()
    assert service.get(sid,client.cookies.get(SESSION_COOKIE))["media_retained"]==0
    assert not (service.root/sid/"preview.m4a").exists()
    assert Path(artifact["path"]).exists()  # 文件本身交给过期清理，这里只释放关联


def test_note_media_budget_keeps_media_under_limit(state):
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    service.store.finish(sid,"succeeded",result={});service.release(sid)
    object.__setattr__(service.settings,"note_media_total_gb",1.0)  # 1 GB，远大于 5 字节样本
    service._enforce_media_budget()
    assert service.get(sid,client.cookies.get(SESSION_COOKIE))["media_retained"]==1


def test_media_probe_video_overrides_mime_and_range_is_supported(state):
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    service.store._conn().execute("UPDATE artifacts SET mime=?,probe_json=? WHERE id=?",
        ("application/octet-stream",json.dumps({"has_video":True,"has_audio":True,"codecs":["av1","aac"]}),artifact["id"]))
    detail=client.get(f"/api/summaries/{sid}").json()
    assert detail["video_available"] and detail["media"]["codecs"]==["av1","aac"]
    response=client.get(f"/api/summaries/{sid}/media?kind=video",headers={"Range":"bytes=1-3"})
    assert response.status_code==206 and response.content==b"udi"
    assert service.downloads._active_downloads.get(artifact["id"],0)==1  # only the running summary's lease remains


def test_media_links_are_scoped_to_same_source_duration_and_session(state):
    row=create(state);client,service,artifact,job=state;sid=row["id"]
    service.store.finish(sid,"succeeded",result={});service.release(sid)
    # Existing fixture's notes have no URL; match the owned source explicitly.
    service.store._conn().execute("UPDATE summaries SET source_url=? WHERE id=?",(job["url"],sid))
    video=Path(artifact["path"]).with_name("same-source.mp4");video.write_bytes(b"video")
    other=service.store.create_artifact(job_id=job["id"],session_id=row["session_id"] if "session_id" in row else service.store.get(sid)["session_id"],path=str(video),filename="same-source.mp4",mime="video/mp4",size=5,sha256="b"*64,duration=60,probe={"has_video":True},expires_at=time.time()+100)
    assert client.post(f"/api/summaries/{sid}/media/link",json={"artifact_id":"foreign"}).status_code==400
    assert client.get(f"/api/summaries/{sid}/media/status").json()["candidates"][0]["artifact_id"]==other["id"]
    assert client.post(f"/api/summaries/{sid}/media/link",json={"artifact_id":other["id"]}).json()["video_available"]
    assert not service.store.artifact_retained(artifact["id"])
    assert service.store.artifact_retained(other["id"])
    client.cookies.clear()
    for suffix in ("/media/status","/media/compatible","/media/compatible/cancel","/media/unlink","/media/link"):
        response=client.get(f"/api/summaries/{sid}"+suffix) if suffix.endswith("status") else client.post(f"/api/summaries/{sid}"+suffix,json={"artifact_id":other["id"]})
        assert response.status_code==404


def test_shared_retention_and_compatibility_cache_not_removed_with_one_note(state):
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    service.store.finish(sid,"succeeded",result={});service.release(sid)
    raw=service.store.get(sid)
    second,_=service.store.create(raw["session_id"],artifact,{"title":"另一笔记","duration":60},"different-config","test-model")
    service.store.finish(second["id"],"succeeded",result={})
    service.media.path(artifact).write_bytes(b"cached")
    assert client.post(f"/api/summaries/{sid}/media/unlink").status_code==200
    assert service.store.artifact_retained(artifact["id"])
    assert service.media.path(artifact).exists()
    assert client.delete(f"/api/summaries/{second['id']}").status_code==204
    assert not service.store.artifact_retained(artifact["id"])
    assert not service.media.path(artifact).exists()


def test_real_short_local_compatible_preview(state):
    import shutil, subprocess
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:pytest.skip("FFmpeg unavailable")
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    video=Path(artifact["path"]).with_suffix(".mp4")
    subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-f","lavfi","-i","testsrc2=size=120x180:rate=10","-f","lavfi","-i","sine=frequency=440:sample_rate=16000","-t","2","-c:v","mpeg4","-c:a","aac",str(video)],check=True)
    service.store._conn().execute("UPDATE artifacts SET path=?,mime=?,probe_json=?,duration=2 WHERE id=?",(str(video),"video/mp4",json.dumps({"has_video":True,"has_audio":True,"codecs":["mpeg4","aac"]}),artifact["id"]))
    first=client.post(f"/api/summaries/{sid}/media/compatible").json()
    assert first["status"] in {"queued","processing"}
    assert client.post(f"/api/summaries/{sid}/media/compatible").status_code==200
    assert len(service.media.threads)==1
    service.media.threads[0].join(30)
    status=client.get(f"/api/summaries/{sid}/media/status").json()
    assert status["compatibility"]["status"]=="ready",status
    response=client.get(f"/api/summaries/{sid}/media?kind=compatible",headers={"Range":"bytes=0-31"})
    assert response.status_code==206 and len(response.content)==32
    assert service.store.usage(sid)["requests"]==0
    from app.worker import _probe
    probe=_probe(service.media.path(service.media_artifact(service.store.get(sid))),None)
    assert probe["has_video"] and "h264" in probe["codecs"]


def test_transcript_follow_can_find_a_later_time_page(state):
    row=create(state);client,service,*_=state;sid=row["id"]
    segments=[{"id":f"s{i}","text":f"句子{i}","alignment":"aligned","start_seconds":i*2,"end_seconds":i*2+1} for i in range(500)]
    service.store._conn().execute("INSERT INTO summary_windows VALUES(?,0,0,1000,?,?,?)",(sid,"原文","r",json.dumps(segments)))
    data=client.get(f"/api/summaries/{sid}/transcript?at_seconds=800&limit=30").json()
    assert any(s["id"]=="s400" for s in data["items"])


def test_cancel_queued_preview_and_retry_do_not_duplicate_or_bill(state, monkeypatch):
    row=create(state);client,service,artifact,_=state;sid=row["id"]
    service.store._conn().execute("UPDATE artifacts SET probe_json=? WHERE id=?",(json.dumps({"has_video":True}),artifact["id"]))
    service.media.slot.acquire()
    try:
        assert client.post(f"/api/summaries/{sid}/media/compatible").json()["status"]=="queued"
        assert client.post(f"/api/summaries/{sid}/media/compatible/cancel").json()["status"]=="cancelling"
        assert client.post(f"/api/summaries/{sid}/media/compatible?retry=true").json()["status"]=="cancelling"
        assert len(service.media.threads)==1
    finally:service.media.slot.release()
    service.media.threads[0].join(5)
    status=client.get(f"/api/summaries/{sid}/media/status").json()["compatibility"]
    assert status["status"]=="failed" and "取消" in status["message"]
    from app import summary_media
    def fail_spawn(*args,**kwargs):
        assert "DEEPSEEK_API_KEY" not in kwargs["env"]
        raise OSError("local ffmpeg unavailable")
    monkeypatch.setattr(summary_media.subprocess,"Popen",fail_spawn)
    client.post(f"/api/summaries/{sid}/media/compatible?retry=true")
    service.media.threads[-1].join(5)
    assert client.get(f"/api/summaries/{sid}/media/status").json()["compatibility"]["status"]=="failed"
    assert service.store.usage(sid)["requests"]==0


def test_media_retention_migration_is_idempotent(state):
    row=create(state);_,service,*_=state
    service.store.init();service.store.init()
    assert service.store.get(row["id"])["media_retained"]==1
