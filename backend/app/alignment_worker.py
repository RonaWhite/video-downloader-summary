"""Run in the isolated CPU environment, without cloud credentials.

WhisperX performs acoustic alignment; pySBD performs sentence segmentation.
Only character-index mapping and application quality checks live here.

Two entry points share the same model code:

* ``run(request.json)``  - batch mode, one process handles a list of windows.
* ``serve()``            - resident session mode, driven by JSON lines on
  stdin/stdout.  A parent summary process keeps one interpreter alive so the
  expensive ``torch``/``whisperx`` import and model load are paid once per
  summary instead of once per batch of windows.
"""
from __future__ import annotations

import difflib
import json
import math
import os
from pathlib import Path
import sys
import time
import wave
from types import SimpleNamespace


class ChunkedCTC:
    """Bound acoustic inference memory using Hugging Face's overlap/stride recipe.

    WhisperX still aligns the complete transcript against the stitched emissions;
    text is never split or assigned proportional timestamps at chunk boundaries.
    """

    def __init__(self, model, feature_extractor, seconds: int = 5):
        self.model = model
        self.feature_extractor = feature_extractor
        self.seconds = seconds

    def __call__(self, waveform):
        import torch
        from transformers.pipelines.automatic_speech_recognition import chunk_iter, rescale_stride

        sample_rate = self.feature_extractor.sampling_rate
        ratio = 1 / self.model.config.inputs_to_logits_ratio
        parts = []
        for chunk in chunk_iter(waveform[0].cpu().numpy(), self.feature_extractor,
                                self.seconds * sample_rate, sample_rate, sample_rate):
            logits = self.model(chunk["input_values"]).logits
            count, left, right = rescale_stride([chunk["stride"]], ratio)[0]
            parts.append(logits[:, left:count-right].clone())
            del logits
        return SimpleNamespace(logits=torch.cat(parts, dim=1))


def sentence_segments(text: str, chars: list[dict], language: str, offset: float, window: int) -> list[dict]:
    import pysbd

    char_text = "".join(c.get("char", "") for c in chars)
    mapping: dict[int, dict] = {}
    for block in difflib.SequenceMatcher(None, text, char_text, autojunk=False).get_matching_blocks():
        for delta in range(block.size):
            mapping[block.a + delta] = chars[block.b + delta]
    result = []
    for idx, span in enumerate(pysbd.Segmenter(language=language, clean=False, char_span=True).segment(text)):
        relevant = [i for i in range(span.start, span.end) if text[i].isalnum()]
        valid = []
        for i in relevant:
            c = mapping.get(i, {})
            start, end = c.get("start"), c.get("end")
            if isinstance(start, (int, float)) and isinstance(end, (int, float)) and math.isfinite(start) and math.isfinite(end) and 0 <= start < end:
                valid.append((i, start, end))
        coverage = len(valid) / len(relevant) if relevant else 0
        aligned = bool(relevant and coverage >= .8 and valid and valid[0][0] == relevant[0] and valid[-1][0] == relevant[-1])
        result.append({"id": f"w{window}-s{idx}", "window": window, "text": span.sent.strip(),
            "start_seconds": round(offset + min(v[1] for v in valid), 3) if aligned else None,
            "end_seconds": round(offset + max(v[2] for v in valid), 3) if aligned else None,
            "alignment": "aligned" if aligned else "unaligned", "coverage": round(coverage, 3),
            "char_start": span.start, "char_end": span.end})
    return result


class ModelCache:
    """Keep at most one language model resident, reconfigurable for OOM retries."""

    def __init__(self, models_dir: str, *, cpu_int8: bool = True, cpu_threads: int = 1,
                 chunked_ctc: bool = True, ctc_chunk_seconds: int = 5):
        self.models_dir = models_dir
        self.cpu_int8 = cpu_int8
        self.cpu_threads = cpu_threads
        self.chunked_ctc = chunked_ctc
        self.ctc_chunk_seconds = ctc_chunk_seconds
        self._models: dict[str, tuple] = {}

    def configure(self, *, cpu_int8: bool | None = None, cpu_threads: int | None = None,
                  chunked_ctc: bool | None = None, ctc_chunk_seconds: int | None = None) -> bool:
        """Apply new options. Returns True when the resident model must reload."""
        reload_needed = False
        if cpu_int8 is not None and cpu_int8 != self.cpu_int8:
            self.cpu_int8, reload_needed = cpu_int8, True
        if cpu_threads is not None and cpu_threads != self.cpu_threads:
            import torch
            self.cpu_threads = cpu_threads
            torch.set_num_threads(cpu_threads)
        if chunked_ctc is not None and chunked_ctc != self.chunked_ctc:
            self.chunked_ctc, reload_needed = chunked_ctc, True
        if ctc_chunk_seconds is not None and ctc_chunk_seconds != self.ctc_chunk_seconds:
            self.ctc_chunk_seconds, reload_needed = ctc_chunk_seconds, True
        if reload_needed:
            self.clear()
        return reload_needed

    def clear(self) -> None:
        import gc
        self._models.clear()
        gc.collect()

    def get(self, language: str) -> tuple:
        if language in self._models:
            return self._models[language]
        import torch
        from whisperx.alignment import load_align_model

        model = metadata = None
        # Keep only one language model resident on memory-constrained CPUs.
        self.clear()
        model, metadata = load_align_model(language_code=language, device="cpu",
            model_name=str(Path(self.models_dir) / language), model_dir=self.models_dir, model_cache_only=True)
        if self.cpu_int8:
            model = torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
        if self.chunked_ctc:
            from transformers import Wav2Vec2FeatureExtractor
            extractor = Wav2Vec2FeatureExtractor.from_pretrained(
                str(Path(self.models_dir) / language), local_files_only=True)
            model = ChunkedCTC(model, extractor, self.ctc_chunk_seconds)
        self._models[language] = (model, metadata)
        return self._models[language]


def language_of(text: str) -> str:
    han = sum("\u4e00" <= c <= "\u9fff" for c in text)
    latin = sum(c.isascii() and c.isalpha() for c in text)
    return "zh" if han > max(0, latin / 2) else "en"


def align_item(cache: ModelCache, item: dict) -> dict:
    from whisperx.alignment import align

    text = item["text"]
    language = language_of(text)
    model, metadata = cache.get(language)
    with wave.open(item["audio"], "rb") as wav:
        duration = wav.getnframes() / wav.getframerate()
    before = time.monotonic()
    aligned = align([{"start": 0.0, "end": duration, "text": text}], model, metadata,
                    item["audio"], "cpu", interpolate_method="ignore", return_char_alignments=True)
    chars = [c for seg in aligned["segments"] for c in seg.get("chars", [])]
    segments = sentence_segments(text, chars, language, item["start"], item["idx"])
    if any(s["end_seconds"] is not None and s["end_seconds"] > item["start"] + duration + .1 for s in segments):
        raise ValueError("alignment exceeds audio")
    return {"segments": segments, "chars": chars, "language": language,
            "elapsed_seconds": round(time.monotonic() - before, 3)}


def write_output(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temp.replace(target)


def run(request_path: Path) -> None:
    req = json.loads(request_path.read_text(encoding="utf-8"))
    # Import only inside this dedicated interpreter.
    import torch

    torch.set_num_threads(req.get("cpu_threads", 1))
    torch.set_num_interop_threads(1)
    cache = ModelCache(req["models"], cpu_int8=bool(req.get("cpu_int8")),
        cpu_threads=int(req.get("cpu_threads", 1)), chunked_ctc=bool(req.get("chunked_ctc", True)),
        ctc_chunk_seconds=int(req.get("ctc_chunk_seconds", 5)))
    for item in req["windows"]:
        target = Path(item["output"])
        if target.is_file():
            continue
        write_output(target, align_item(cache, item))


def serve() -> None:
    """Resident session: one JSON command per stdin line, one JSON reply per line."""
    import torch

    cache: ModelCache | None = None

    def reply(payload: dict) -> None:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply({"ok": False, "memory": False, "error": "invalid json command"})
            continue
        command = message.get("cmd")
        try:
            if command == "init":
                torch.set_num_threads(int(message.get("cpu_threads", 1)))
                torch.set_num_interop_threads(1)
                cache = ModelCache(message["models"],
                    cpu_int8=bool(message.get("cpu_int8", True)),
                    cpu_threads=int(message.get("cpu_threads", 1)),
                    chunked_ctc=bool(message.get("chunked_ctc", True)),
                    ctc_chunk_seconds=int(message.get("ctc_chunk_seconds", 5)))
                reply({"ok": True, "pid": os.getpid()})
            elif command == "configure":
                if cache is None:
                    raise RuntimeError("session not initialized")
                reloaded = cache.configure(
                    ctc_chunk_seconds=message.get("ctc_chunk_seconds"),
                    chunked_ctc=message.get("chunked_ctc"))
                reply({"ok": True, "reloaded": reloaded})
            elif command == "align":
                if cache is None:
                    raise RuntimeError("session not initialized")
                item = {key: message[key] for key in ("idx", "start", "text", "audio")}
                output = align_item(cache, item)
                if message.get("output"):
                    write_output(Path(message["output"]), output)
                reply({"ok": True, "idx": item["idx"], "elapsed_seconds": output["elapsed_seconds"],
                       "language": output["language"], "segments": output["segments"]})
            elif command == "quit":
                reply({"ok": True})
                return
            else:
                reply({"ok": False, "memory": False, "error": f"unknown command {command!r}"})
        except Exception as exc:  # noqa: BLE001 - reported to the parent verbatim
            reply({"ok": False, "memory": is_memory_error(exc), "error": str(exc)[:500]})
            if is_memory_error(exc):
                # The allocator is usually poisoned after an OOM; exit so the
                # parent can restart with smaller chunks.
                return


def is_memory_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return isinstance(exc, MemoryError) or any(marker in message for marker in (
        "not enough memory", "out of memory", "can't allocate memory", "cannot allocate memory",
        "defaultcpuallocator", "paging file too small", "页面文件太小", "bad allocation"))


def main(argv: list[str]) -> int:
    try:
        if "--serve" in argv:
            serve()
        else:
            run(Path(argv[1]))
    except Exception as exc:
        # No cloud key is present; a diagnostic traceback is confined to the local task log.
        import traceback
        traceback.print_exc()
        return 3 if is_memory_error(exc) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
