"""Prepare versioned public alignment models in the explicit E-drive cache."""
from pathlib import Path
import json
import os
import sys
import hashlib
import io
import urllib.request
import zipfile
import time

root = Path(os.environ.get("CLIPSAVE_ALIGNMENT_MODELS", "E:/Codex产物/模型缓存/视频总结对齐"))
root.mkdir(parents=True, exist_ok=True)
for name in ("HF_HOME", "HF_HUB_CACHE", "TORCH_HOME", "NLTK_DATA"):
    os.environ[name] = str(root / name.lower())
os.environ["NLTK_DATA"] = str(root / "nltk")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_XET"] = "1"

from huggingface_hub import snapshot_download
import nltk
from whisperx.alignment import load_align_model

models = {
    "zh": ("jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn", "99ccb2737be22b8bb50dcfcc39ad4d567fb90cfd"),
    "en": ("facebook/wav2vec2-base-960h", "22aad52d435eb6dbaf354bdad9b0da84ce7d6156"),
}
manifest = {"whisperx": "3.8.6", "models": {}}
for language, (repo, revision) in models.items():
    print("Preparing alignment model:", language, flush=True)
    destination = root / language
    snapshot_download(repo, revision=revision, local_dir=destination,
        allow_patterns=["*.json", "*.bin", "*.safetensors", "*.txt", "*.md"], max_workers=2)
    model, metadata = load_align_model(language, "cpu", model_name=str(destination), model_dir=str(root), model_cache_only=True)
    del model
    metadata_dir = destination / ".cache" / "huggingface" / "download"
    metadata_files = list(metadata_dir.glob("*.metadata"))
    resolved = revision
    if metadata_files:
        first_line = metadata_files[0].read_text(encoding="utf-8").splitlines()[0]
        if len(first_line) == 40:
            resolved = first_line
    manifest["models"][language] = {"repo": repo, "revision": resolved}
# Use the fixed public resource URL; NLTK's dynamic index fetch can fail in
# managed proxy environments. Extraction is restricted to its resource folder.
tokenizers = root / "nltk" / "tokenizers"
tokenizers.mkdir(parents=True, exist_ok=True)
if not (tokenizers / "punkt_tab" / "english" / "abbrev_types.txt").is_file():
    for attempt in range(3):
        try:
            import requests
            url = ("https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/tokenizers/punkt_tab.zip"
                   if attempt == 0 else "https://cdn.jsdelivr.net/gh/nltk/nltk_data@gh-pages/packages/tokenizers/punkt_tab.zip")
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            archive = response.content
            with zipfile.ZipFile(io.BytesIO(archive)) as check:
                if check.testzip() is not None:
                    raise ValueError("Corrupt tokenizer archive")
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            (tokenizers / name).resolve().relative_to(tokenizers.resolve())
        z.extractall(tokenizers)
    manifest["punkt_sha256"] = hashlib.sha256(archive).hexdigest()
(root / "ready.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print("Alignment models ready", flush=True)
