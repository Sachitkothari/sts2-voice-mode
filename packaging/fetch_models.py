"""Downloads the speech models that ship inside the app into build/models."""
import shutil
import sys
from pathlib import Path

import openwakeword.utils
from huggingface_hub import snapshot_download

out = Path(sys.argv[1])
wake = out / "openwakeword"
tmp = out / "tmp"
openwakeword.utils.download_models(["hey_jarvis"], target_directory=str(tmp))
wake.mkdir(parents=True, exist_ok=True)
for f in tmp.glob("*.onnx"):
    shutil.copy(f, wake)
snapshot_download("Systran/faster-whisper-base.en", local_dir=out / "whisper" / "base.en",
                  allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"])
shutil.rmtree(out / "whisper" / "base.en" / ".cache", ignore_errors=True)
