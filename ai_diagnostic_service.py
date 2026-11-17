"""AI Diagnostic Service

Service độc lập để tải và suy luận bệnh từ triệu chứng tiếng Việt
bằng 2 file model v3 đã huấn luyện:
- model_trieu_chung_v3_chong_spam.keras
- label_encoder_v3_chong_spam.pkl
"""

from __future__ import annotations

import builtins
from contextlib import contextmanager
import importlib
import io
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
from pyvi import ViTokenizer


class AIDiagnosticService:
    """Singleton service cho chẩn đoán triệu chứng.

    Models được load đúng 1 lần cho toàn bộ vòng đời process.
    """

    _instance: Optional["AIDiagnosticService"] = None
    _lock: Lock = Lock()

    def __new__(cls, *args: Any, **kwargs: Any) -> "AIDiagnosticService":
        # Thread-safe singleton construction.
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, model_dir: str = "model triệu chứng v3") -> None:
        # Prevent re-initialization for singleton instance.
        if getattr(self, "_initialized", False):
            return

        self._initialized: bool = True
        self.model_dir = Path(model_dir)
        self.model_path = self.model_dir / "model_trieu_chung_v3_chong_spam.keras"
        self.label_encoder_path = self.model_dir / "label_encoder_v3_chong_spam.pkl"

        self.model: Any = None
        self.tf: Any = None
        self.label_encoder: Any = None
        self._tensorflow_available: bool = False
        self._load_error: Optional[str] = None

        self._load_models_once()

    def _load_models_once(self) -> None:
        """Load toàn bộ model artifacts đúng một lần."""
        try:
            missing_files = [
                str(path)
                for path in [self.model_path, self.label_encoder_path]
                if not path.exists()
            ]
            if missing_files:
                self._load_error = "Thiếu file model: " + ", ".join(missing_files)
                return

            try:
                self.tf = importlib.import_module("tensorflow")
                self._tensorflow_available = True
            except ImportError:
                self._load_error = "Thiếu TensorFlow. Vui lòng cài đặt tensorflow để chạy model .keras."
                return

            with self._force_utf8_text_open():
                self.model = self.tf.keras.models.load_model(str(self.model_path), compile=False)
            self.label_encoder = joblib.load(self.label_encoder_path)
        except Exception as exc:
            self._load_error = f"Không thể load model artifacts: {exc}"

    @staticmethod
    @contextmanager
    def _force_utf8_text_open():
        """Force UTF-8 for text reads to avoid Windows cp125x decode errors in Keras assets."""
        original_open = builtins.open
        original_io_open = io.open

        def utf8_open(
            file,
            mode="r",
            buffering=-1,
            encoding=None,
            errors=None,
            newline=None,
            closefd=True,
            opener=None,
        ):
            if "b" not in mode and encoding is None:
                encoding = "utf-8"
                if errors is None:
                    errors = "replace"
            return original_open(
                file,
                mode,
                buffering,
                encoding,
                errors,
                newline,
                closefd,
                opener,
            )

        builtins.open = utf8_open
        io.open = utf8_open
        try:
            yield
        finally:
            builtins.open = original_open
            io.open = original_io_open

    @property
    def is_ready(self) -> bool:
        """Service sẵn sàng suy luận khi không có lỗi load."""
        return (
            self._load_error is None
            and self._tensorflow_available
            and self.model is not None
            and self.label_encoder is not None
        )

    @staticmethod
    def _to_probabilities(prediction: Any) -> np.ndarray:
        """Chuẩn hóa output model về vector xác suất 1 chiều."""
        pred = np.asarray(prediction)

        if pred.ndim == 2 and pred.shape[0] == 1:
            pred = pred[0]

        if pred.ndim != 1:
            raise ValueError(f"Output model không hợp lệ: shape={np.asarray(prediction).shape}")

        pred = pred.astype(float)

        # Sigmoid binary output: [p]
        if pred.shape[0] == 1:
            p = float(np.clip(pred[0], 0.0, 1.0))
            return np.array([1.0 - p, p], dtype=float)

        # Nếu không phải xác suất hợp lệ, coi như logits và áp dụng softmax.
        sum_pred = float(np.sum(pred))
        has_negative = bool(np.any(pred < 0.0))
        has_out_of_range = bool(np.any(pred > 1.0))
        if has_negative or has_out_of_range or sum_pred <= 0.0:
            shifted = pred - np.max(pred)
            exp_vals = np.exp(shifted)
            denom = float(np.sum(exp_vals))
            if denom <= 0.0:
                raise ValueError("Không thể chuẩn hóa logits thành xác suất.")
            return exp_vals / denom

        return pred / sum_pred

    def _predict_probabilities(self, raw_text: str, tokenized_text: str) -> np.ndarray:
        """Thử suy luận với một số định dạng input để tương thích model đã train."""
        candidate_inputs: List[Any] = [
            np.array([tokenized_text], dtype=object),
            np.array([raw_text], dtype=object),
            [tokenized_text],
            [raw_text],
        ]

        errors: List[str] = []
        for candidate in candidate_inputs:
            try:
                raw_pred = self.model.predict(candidate, verbose=0)
                return self._to_probabilities(raw_pred)
            except Exception as exc:
                errors.append(str(exc))

        raise ValueError("Không thể suy luận với input text hiện tại. " + " | ".join(errors))

    def predict_disease(self, symptoms_text: str) -> Dict[str, Any]:
        """Dự đoán TOP 3 bệnh từ chuỗi triệu chứng.

        Pipeline:
        1) lower text
        2) tokenize bằng ViTokenizer.tokenize
        3) model.predict
        4) chuẩn hóa output thành xác suất
        5) lấy top 3 xác suất cao nhất
        6) inverse_transform -> tên bệnh tiếng Việt
        """
        try:
            if not self.is_ready:
                return {
                    "status": "error",
                    "message": self._load_error or "Service chưa sẵn sàng.",
                }

            raw_text = (symptoms_text or "").strip()
            if not raw_text:
                return {
                    "status": "error",
                    "message": "Triệu chứng đầu vào rỗng. Vui lòng nhập triệu chứng.",
                }

            lowered_text = raw_text.lower()
            tokenized_text = ViTokenizer.tokenize(lowered_text)

            probabilities = self._predict_probabilities(raw_text=lowered_text, tokenized_text=tokenized_text)

            classes = getattr(self.label_encoder, "classes_", None)
            if classes is not None:
                class_count = len(classes)
                if class_count <= 0:
                    raise ValueError("Label encoder không có classes_ hợp lệ.")
                if probabilities.shape[0] != class_count:
                    limit = min(probabilities.shape[0], class_count)
                    probabilities = probabilities[:limit]

            top_k = min(3, probabilities.shape[0])
            top_indices = np.argsort(probabilities)[::-1][:top_k]

            disease_names = self.label_encoder.inverse_transform(top_indices)

            top_predictions: List[Dict[str, Any]] = []
            for disease_name, class_index in zip(disease_names, top_indices):
                prob_percent = float(probabilities[int(class_index)] * 100.0)
                top_predictions.append(
                    {
                        "disease_name": str(disease_name),
                        "probability": round(prob_percent, 2),
                    }
                )

            return {
                "status": "success",
                "input_symptoms": raw_text,
                "top_predictions": top_predictions,
            }
        except Exception as exc:
            return {
                "status": "error",
                "message": f"Lỗi khi dự đoán bệnh: {exc}",
            }
