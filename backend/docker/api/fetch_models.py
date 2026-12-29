"""Puts the public language and speech models into the image, so that a new server needs no download to answer."""
from faster_whisper.utils import download_model
from huggingface_hub import snapshot_download
from sentence_transformers import SentenceTransformer

# The same names as in app/services/semantic_matcher.py, technical_grading.py and video_interview.py.
SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
snapshot_download("cross-encoder/nli-deberta-v3-xsmall", revision="a150876415327c80daeff35ca6f68f5ed8cf5c24",
                  allow_patterns=["config.json", "tokenizer.json", "onnx/model_quint8_avx2.onnx"])
download_model("base.en")
