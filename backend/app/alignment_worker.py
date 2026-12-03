"""Run in the isolated CPU environment, without cloud credentials.

WhisperX performs acoustic alignment; pySBD performs sentence segmentation.
Only character-index mapping and application quality checks live here.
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


def run(request_path: Path) -> None:
    req = json.loads(request_path.read_text(encoding="utf-8"))
    # Import only inside this dedicated interpreter.
    import torch
    from whisperx.alignment import align, load_align_model

    torch.set_num_threads(req.get("cpu_threads", 1))
    torch.set_num_interop_threads(1)
    models = {}
    for item in req["windows"]:
        target = Path(item["output"])
        if target.is_file():
            continue
        text = item["text"]
        han = sum("\u4e00" <= c <= "\u9fff" for c in text)
        latin = sum(c.isascii() and c.isalpha() for c in text)
        language = "zh" if han > max(0, latin / 2) else "en"
        if language not in models:
            # Keep only one language model resident on memory-constrained CPUs.
            model = metadata = original = None
            models.clear()
            import gc
            gc.collect()
            models[language] = load_align_model(language_code=language, device="cpu",
                model_name=str(Path(req["models"]) / language), model_dir=req["models"], model_cache_only=True)
            if req.get("cpu_int8"):
                original, meta = models[language]
                original = torch.ao.quantization.quantize_dynamic(original, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
                models[language] = original, meta
            if req.get("chunked_ctc", True):
                from transformers import Wav2Vec2FeatureExtractor
                original, meta = models[language]
                extractor = Wav2Vec2FeatureExtractor.from_pretrained(
                    str(Path(req["models"]) / language), local_files_only=True)
                models[language] = ChunkedCTC(original, extractor, req.get("ctc_chunk_seconds", 5)), meta
        model, metadata = models[language]
        with wave.open(item["audio"], "rb") as wav:
            duration = wav.getnframes() / wav.getframerate()
        before = time.monotonic()
        aligned = align([{"start": 0.0, "end": duration, "text": text}], model, metadata,
                        item["audio"], "cpu", interpolate_method="ignore", return_char_alignments=True)
        chars = [c for seg in aligned["segments"] for c in seg.get("chars", [])]
        segments = sentence_segments(text, chars, language, item["start"], item["idx"])
        if any(s["end_seconds"] is not None and s["end_seconds"] > item["start"] + duration + .1 for s in segments):
            raise ValueError("alignment exceeds audio")
        output = {"segments": segments, "chars": chars, "language": language,
                  "elapsed_seconds": round(time.monotonic() - before, 3)}
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temp.replace(target)


def is_memory_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return isinstance(exc, MemoryError) or any(marker in message for marker in (
        "not enough memory", "out of memory", "can't allocate memory", "cannot allocate memory",
        "defaultcpuallocator", "paging file is too small", "页面文件太小"))


if __name__ == "__main__":
    try:
        run(Path(sys.argv[1]))
    except Exception as exc:
        # No cloud key is present; a diagnostic traceback is confined to the local task log.
        import traceback
        traceback.print_exc()
        sys.exit(3 if is_memory_error(exc) else 2)
