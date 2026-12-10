"""Общая логика для REST и gRPC: метаданные, ограничение конкурентности, инференс."""
from __future__ import annotations

import os
import threading

import numpy as np

from . import __version__
from .model import (
    INPUT_DATATYPE,
    INPUT_NAME,
    INPUT_SHAPE,
    MODEL_NAME,
    MODEL_VERSION,
    OUTPUTS,
    PLATFORM,
    MnistModel,
)

SERVER_NAME = "mnist-oip-server"
MAX_INFLIGHT = int(os.environ.get("MAX_INFLIGHT", "4"))
QUEUE_TIMEOUT_S = float(os.environ.get("QUEUE_TIMEOUT_S", "2.0"))


class Overloaded(Exception):
    """Слот инференса не освободился за QUEUE_TIMEOUT_S → 503 / RESOURCE_EXHAUSTED."""


class UnknownModel(Exception):
    pass


def server_metadata() -> dict:
    return {"name": SERVER_NAME, "version": __version__, "extensions": []}


def model_metadata() -> dict:
    return {
        "name": MODEL_NAME,
        "versions": [MODEL_VERSION],
        "platform": PLATFORM,
        "inputs": [{"name": INPUT_NAME, "datatype": INPUT_DATATYPE, "shape": list(INPUT_SHAPE)}],
        "outputs": [
            {"name": name, "datatype": dt, "shape": list(shape)} for name, (dt, shape) in OUTPUTS.items()
        ],
    }


def check_model(name: str, version: str | None) -> None:
    if name != MODEL_NAME:
        raise UnknownModel(f"model '{name}' is not served; available: '{MODEL_NAME}'")
    if version not in (None, "", MODEL_VERSION):
        raise UnknownModel(f"model '{name}' has no version '{version}'; available: '{MODEL_VERSION}'")


class InferenceEngine:
    def __init__(self, model: MnistModel, max_inflight: int = MAX_INFLIGHT, queue_timeout: float = QUEUE_TIMEOUT_S):
        self.model = model
        self._slots = threading.BoundedSemaphore(max_inflight)
        self._timeout = queue_timeout

    def infer(self, pixels: np.ndarray) -> dict[str, np.ndarray]:
        """pixels: уже провалидированный float32 массив из 784 значений в [0,1]."""
        x = pixels.reshape(INPUT_SHAPE)
        if not self._slots.acquire(timeout=self._timeout):
            raise Overloaded("inference capacity exhausted, retry later")
        try:
            return self.model.predict(x)
        finally:
            self._slots.release()


def select_outputs(requested: list[str] | None) -> list[str]:
    if not requested:
        return list(OUTPUTS)
    seen: list[str] = []
    for n in requested:
        if n not in seen:
            seen.append(n)
    return seen
