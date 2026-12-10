"""Загрузка ONNX-модели MNIST и инференс.

Инференс выполняется встроенным в пакет `onnx` эталонным исполнителем
(`onnx.reference.ReferenceEvaluator`, чистый numpy) — onnxruntime и torch
не входят в список разрешённых зависимостей образа.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import onnx
from onnx.reference import ReferenceEvaluator

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).resolve().parent.parent / "model"))

# Публичный контракт (имена тензоров и границы значений) — часть API.
MODEL_NAME = "mnist"
MODEL_VERSION = "1"
PLATFORM = "onnx_onnxv1"
INPUT_NAME = "input"
INPUT_DATATYPE = "FP32"
INPUT_SHAPE = (1, 1, 28, 28)
INPUT_SIZE = 1 * 1 * 28 * 28
PIXEL_MIN, PIXEL_MAX = 0.0, 1.0  # README модели: яркость масштабирована в [0, 1]
OUTPUT_LOGITS = "logits"
OUTPUT_PROBS = "probabilities"
OUTPUT_LABEL = "label"
OUTPUTS = {
    OUTPUT_LOGITS: ("FP32", (1, 10)),
    OUTPUT_PROBS: ("FP32", (1, 10)),
    OUTPUT_LABEL: ("INT64", (1,)),
}


class ModelLoadError(RuntimeError):
    pass


@dataclass
class MnistModel:
    model_path: Path
    metadata: dict
    proto: onnx.ModelProto
    onnx_input: str
    onnx_output: str
    _local: threading.local = field(default_factory=threading.local, repr=False)

    def _evaluator(self) -> ReferenceEvaluator:
        # ReferenceEvaluator не документирован как потокобезопасный —
        # держим по экземпляру на поток (модель весит 26 КБ).
        ev = getattr(self._local, "ev", None)
        if ev is None:
            ev = ReferenceEvaluator(self.proto)
            self._local.ev = ev
        return ev

    def predict(self, x: np.ndarray) -> dict[str, np.ndarray]:
        """x: float32 [1,1,28,28] в диапазоне [0,1]."""
        (logits,) = self._evaluator().run([self.onnx_output], {self.onnx_input: x})
        logits = np.asarray(logits, dtype=np.float32).reshape(1, 10)
        shifted = logits - logits.max(axis=1, keepdims=True)
        exp = np.exp(shifted)
        probs = (exp / exp.sum(axis=1, keepdims=True)).astype(np.float32)
        label = np.argmax(logits, axis=1).astype(np.int64)
        return {OUTPUT_LOGITS: logits, OUTPUT_PROBS: probs, OUTPUT_LABEL: label}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_model(model_dir: Path = MODEL_DIR) -> MnistModel:
    """Проверяет артефакт и делает прогрев. Любая ошибка — ошибка старта."""
    meta_path = model_dir / "metadata.json"
    try:
        metadata = json.loads(meta_path.read_text())
        model_path = model_dir / metadata["file"]
        digest = _sha256(model_path)
    except (OSError, KeyError, ValueError) as e:
        raise ModelLoadError(f"cannot read model artifact: {e}") from e
    if digest != metadata["sha256"]:
        raise ModelLoadError(f"sha256 mismatch: {digest} != {metadata['sha256']}")

    proto = onnx.load(str(model_path))
    onnx.checker.check_model(proto)
    model = MnistModel(
        model_path=model_path,
        metadata=metadata,
        proto=proto,
        onnx_input=proto.graph.input[0].name,
        onnx_output=proto.graph.output[0].name,
    )
    # прогрев + контрольный пример: пустое изображение даёт конечные логиты
    out = model.predict(np.zeros(INPUT_SHAPE, dtype=np.float32))
    if not np.all(np.isfinite(out[OUTPUT_LOGITS])):
        raise ModelLoadError("warmup produced non-finite output")
    return model
