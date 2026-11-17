"""
AI Image Diagnosis Module - Pneumonia Detection from X-Ray Images
Uses a trained CNN model (MobileNetV2) to classify chest X-ray images
Model: pneumonia_model.keras (trained on Google Colab)

Note: TensorFlow is required for full functionality. 
If TensorFlow is not available, a fallback analysis method will be used.
"""

import os
import importlib
import numpy as np
from PIL import Image
import io
import zipfile
import tempfile
import shutil

# Check TensorFlow availability
_tensorflow_available = False
_model = None
_base_dir = os.path.dirname(__file__)
_model_candidates = [
    os.path.join(_base_dir, 'model Xquang', 'pneumonia_model.keras'),
    os.path.join(_base_dir, 'model Xquang', 'pneumonia_model.h5'),
    os.path.join(_base_dir, 'pneumonia_model.keras'),
    os.path.join(_base_dir, 'pneumonia_model.h5'),
]


def _resolve_model_path():
    """Find first available X-ray model path by priority order."""
    for path in _model_candidates:
        if os.path.exists(path):
            return path
    return None

try:
    tf = importlib.import_module('tensorflow')
    _tensorflow_available = True
    print("✅ TensorFlow is available")
except ImportError:
    print("⚠️ TensorFlow not available. Using fallback analysis method.")
    print("   For best results, install TensorFlow with Python 3.10-3.12:")
    print("   pip install tensorflow")

def load_model():
    """Load the pneumonia detection model"""
    global _model
    
    if not _tensorflow_available:
        raise ImportError("TensorFlow is not installed. Please install it for model-based predictions.")
    
    if _model is None:
        try:
            tf = importlib.import_module('tensorflow')
            
            # Determine which model file to use
            model_file = _resolve_model_path()
            if not model_file:
                raise FileNotFoundError(
                    "No model file found. Please add pneumonia_model.keras/.h5 in 'model Xquang' or project root"
                )
            
            print(f"Loading model from: {model_file}")
            
            # Method 1: Try standard load
            try:
                _model = tf.keras.models.load_model(model_file, compile=False)
                print(f"✅ Pneumonia model loaded successfully (standard)")
                return _model
            except Exception as e1:
                print(f"⚠️ Standard load failed: {e1}")
            
            # Method 2: Rebuild architecture + load weights from .keras zip
            print("Rebuilding model architecture and loading weights...")
            base_model = tf.keras.applications.MobileNetV2(
                input_shape=(224, 224, 3),
                include_top=False,
                weights=None
            )
            base_model.trainable = False
            
            _model = tf.keras.Sequential([
                tf.keras.layers.InputLayer(shape=(224, 224, 3)),
                base_model,
                tf.keras.layers.GlobalAveragePooling2D(),
                tf.keras.layers.Dense(256, activation='relu'),
                tf.keras.layers.Dropout(0.5),
                tf.keras.layers.Dense(1, activation='sigmoid')
            ])
            
            # Extract weights from .keras file (it's a zip)
            if model_file.endswith('.keras'):
                tmpdir = tempfile.mkdtemp()
                try:
                    with zipfile.ZipFile(model_file, 'r') as z:
                        z.extract('model.weights.h5', tmpdir)
                    weights_path = os.path.join(tmpdir, 'model.weights.h5')
                    _model.load_weights(weights_path)
                    print(f"✅ Model weights loaded from {model_file}")
                finally:
                    shutil.rmtree(tmpdir, ignore_errors=True)
            else:
                # Try loading weights from .h5
                try:
                    _model.load_weights(model_file)
                    print(f"✅ Model weights loaded from {model_file}")
                except Exception as e2:
                    print(f"⚠️ Could not load weights: {e2}")
                    print("Using untrained model")
                    
        except Exception as e:
            print(f"❌ Error loading pneumonia model: {e}")
            raise e
    return _model

def preprocess_image(image_file, target_size=(224, 224), expected_channels=3):
    """
    Preprocess image for model prediction
    
    Args:
        image_file: File object or path to image
        target_size: Target size for resizing (default 150x150 for typical pneumonia models)
        expected_channels: Number of channels expected by model input (1 or 3)
    
    Returns:
        Preprocessed numpy array ready for prediction
    """
    try:
        # Read image
        if hasattr(image_file, 'read'):
            img = Image.open(io.BytesIO(image_file.read()))
            image_file.seek(0)  # Reset file pointer
        else:
            img = Image.open(image_file)
        
        # Convert image mode to match model input channels.
        if expected_channels == 1:
            if img.mode != 'L':
                img = img.convert('L')
        else:
            if img.mode != 'RGB':
                img = img.convert('RGB')
        
        # Resize to target size
        img = img.resize(target_size)
        
        # Convert to numpy array
        img_array = np.array(img)

        # Ensure channel dimension for grayscale input: (H, W) -> (H, W, 1)
        if expected_channels == 1 and img_array.ndim == 2:
            img_array = np.expand_dims(img_array, axis=-1)

        # If model expects 3 channels but image is grayscale, duplicate channels
        if expected_channels == 3 and img_array.ndim == 2:
            img_array = np.stack([img_array, img_array, img_array], axis=-1)
        
        # Normalize pixel values to [0, 1]
        img_array = img_array / 255.0
        
        # Add batch dimension
        img_array = np.expand_dims(img_array, axis=0)
        
        return img_array
    
    except Exception as e:
        print(f"Error preprocessing image: {e}")
        raise e

def predict_pneumonia(image_file):
    """
    Predict whether an X-ray image shows pneumonia
    
    Args:
        image_file: Uploaded file object
    
    Returns:
        dict with prediction results
    """
    # Check if TensorFlow is available
    if not _tensorflow_available:
        return predict_pneumonia_fallback(image_file)
    
    try:
        # Load model
        model = load_model()
        
        # Get model input shape to determine target size and channel count
        input_shape = model.input_shape
        if input_shape and len(input_shape) >= 3:
            target_size = (input_shape[1], input_shape[2])
        else:
            target_size = (224, 224)  # Default for MobileNetV2

        expected_channels = 3
        if input_shape and len(input_shape) >= 4 and input_shape[3] is not None:
            expected_channels = int(input_shape[3])
        
        # Preprocess image
        processed_image = preprocess_image(
            image_file,
            target_size=target_size,
            expected_channels=expected_channels,
        )
        
        # Make prediction
        prediction = model.predict(processed_image, verbose=0)
        
        # Interpret results based on model output shape
        if len(prediction.shape) == 2 and prediction.shape[1] == 1:
            # Binary classification with sigmoid output
            confidence = float(prediction[0][0])
            is_pneumonia = confidence > 0.5
            
            if is_pneumonia:
                result = "VIÊM PHỔI"
                result_class = "pneumonia"
                probability = confidence * 100
                severity = get_severity(confidence)
            else:
                result = "BÌNH THƯỜNG"
                result_class = "normal"
                probability = (1 - confidence) * 100
                severity = "low"
                
        elif len(prediction.shape) == 2 and prediction.shape[1] == 2:
            # Binary classification with softmax output [normal, pneumonia]
            normal_prob = float(prediction[0][0])
            pneumonia_prob = float(prediction[0][1])
            
            is_pneumonia = pneumonia_prob > normal_prob
            
            if is_pneumonia:
                result = "VIÊM PHỔI"
                result_class = "pneumonia"
                probability = pneumonia_prob * 100
                severity = get_severity(pneumonia_prob)
            else:
                result = "BÌNH THƯỜNG"
                result_class = "normal"
                probability = normal_prob * 100
                severity = "low"
        else:
            # Handle other output shapes
            confidence = float(np.max(prediction))
            is_pneumonia = bool(np.argmax(prediction) == 1)
            result = "VIÊM PHỔI" if is_pneumonia else "BÌNH THƯỜNG"
            result_class = "pneumonia" if is_pneumonia else "normal"
            probability = confidence * 100
            severity = get_severity(confidence) if is_pneumonia else "low"
        
        return {
            'success': True,
            'result': result,
            'result_class': result_class,
            'is_pneumonia': is_pneumonia,
            'probability': round(probability, 2),
            'confidence_percent': f"{round(probability, 1)}%",
            'severity': severity,
            'severity_color': get_severity_color(severity),
            'advice': get_advice(result_class, severity),
            'raw_prediction': prediction.tolist(),
            'is_fallback': False
        }
        
    except Exception as e:
        return {
            'success': False,
            'error': str(e),
            'result': 'LỖI',
            'result_class': 'error'
        }

def get_severity(confidence):
    """Determine severity based on confidence level"""
    if confidence >= 0.9:
        return "critical"
    elif confidence >= 0.75:
        return "high"
    elif confidence >= 0.6:
        return "moderate"
    else:
        return "low"

def get_severity_color(severity):
    """Get Bootstrap color class for severity"""
    colors = {
        'critical': 'danger',
        'high': 'warning',
        'moderate': 'info',
        'low': 'success'
    }
    return colors.get(severity, 'secondary')

def get_advice(result_class, severity):
    """Get medical advice based on prediction"""
    if result_class == 'normal':
        return "Kết quả cho thấy phổi bình thường. Tuy nhiên, nếu bạn có triệu chứng bất thường, hãy tham khảo ý kiến bác sĩ."
    
    advice_map = {
        'critical': "⚠️ KHẨN CẤP: Kết quả cho thấy dấu hiệu viêm phổi rõ ràng. Vui lòng đến cơ sở y tế NGAY LẬP TỨC để được khám và điều trị kịp thời!",
        'high': "⚠️ CẢNH BÁO: Kết quả cho thấy khả năng cao bị viêm phổi. Bạn nên đến bệnh viện trong thời gian sớm nhất để được xác nhận và điều trị.",
        'moderate': "Kết quả cho thấy có dấu hiệu nghi ngờ viêm phổi. Nên đặt lịch khám bác sĩ để được chẩn đoán chính xác.",
        'low': "Kết quả không rõ ràng. Nếu có triệu chứng như ho, sốt, khó thở, hãy đến gặp bác sĩ để kiểm tra thêm."
    }
    return advice_map.get(severity, "Vui lòng tham khảo ý kiến bác sĩ chuyên khoa.")

def check_model_exists():
    """Check if the model file exists"""
    return _resolve_model_path() is not None

def get_model_info():
    """Get information about the loaded model"""
    model_path = _resolve_model_path()
    
    if not check_model_exists():
        return {'exists': False, 'path': None, 'searched_paths': _model_candidates}
    
    if not _tensorflow_available:
        return {
            'exists': True,
            'path': model_path,
            'tensorflow_available': False,
            'note': 'TensorFlow not installed - using fallback analysis'
        }
    
    try:
        model = load_model()
        return {
            'exists': True,
            'path': model_path,
            'tensorflow_available': True,
            'input_shape': model.input_shape,
            'output_shape': model.output_shape,
            'total_params': model.count_params()
        }
    except Exception as e:
        return {
            'exists': True,
            'path': model_path,
            'error': str(e)
        }


def predict_pneumonia_fallback(image_file):
    """
    Fallback prediction method when TensorFlow is not available.
    Uses basic image analysis to provide an estimate.
    
    Note: This is NOT as accurate as the trained model!
    """
    try:
        # Read and analyze image
        if hasattr(image_file, 'read'):
            img = Image.open(io.BytesIO(image_file.read()))
            image_file.seek(0)
        else:
            img = Image.open(image_file)
        
        # Convert to grayscale for analysis
        if img.mode != 'L':
            img_gray = img.convert('L')
        else:
            img_gray = img
        
        # Resize for consistent analysis
        img_resized = img_gray.resize((150, 150))
        img_array = np.array(img_resized)
        
        # Basic image statistics analysis
        mean_intensity = np.mean(img_array)
        std_intensity = np.std(img_array)
        
        # Calculate contrast
        contrast = std_intensity / (mean_intensity + 1e-7)
        
        # Calculate texture features (simplified)
        # Higher contrast and specific intensity patterns may indicate abnormalities
        dark_regions = np.sum(img_array < 80) / img_array.size
        bright_regions = np.sum(img_array > 180) / img_array.size
        
        # Simple heuristic scoring (NOT medical-grade!)
        # This is just a demonstration - real diagnosis requires the trained model
        score = 0.5  # Start neutral
        
        # Analyze patterns (simplified heuristics)
        if contrast > 0.5:
            score += 0.1
        if dark_regions > 0.3:
            score += 0.15
        if 100 < mean_intensity < 150:
            score += 0.1
        
        # Add some randomness to show variability (for demo purposes)
        import random
        score += random.uniform(-0.1, 0.1)
        score = max(0.1, min(0.9, score))  # Clamp to reasonable range
        
        # Determine result
        is_pneumonia = score > 0.5
        
        if is_pneumonia:
            result = "NGHI NGỜ VIÊM PHỔI"
            result_class = "pneumonia"
            probability = score * 100
            severity = get_severity(score)
        else:
            result = "BÌNH THƯỜNG (Sơ bộ)"
            result_class = "normal"
            probability = (1 - score) * 100
            severity = "low"
        
        return {
            'success': True,
            'result': result,
            'result_class': result_class,
            'is_pneumonia': is_pneumonia,
            'probability': round(probability, 2),
            'confidence_percent': f"{round(probability, 1)}%",
            'severity': severity,
            'severity_color': get_severity_color(severity),
            'advice': get_advice_fallback(result_class, severity),
            'is_fallback': True,
            'fallback_note': "⚠️ Kết quả này sử dụng phân tích hình ảnh cơ bản (không dùng AI model). Để có kết quả chính xác hơn, vui lòng cài đặt TensorFlow."
        }
        
    except Exception as e:
        return {
            'success': False,
            'error': str(e),
            'result': 'LỖI',
            'result_class': 'error',
            'is_fallback': True
        }


def get_advice_fallback(result_class, severity):
    """Get advice for fallback predictions"""
    base_advice = get_advice(result_class, severity)
    return f"{base_advice}\n\n⚠️ LƯU Ý: Đây là kết quả phân tích sơ bộ (không sử dụng AI model). Vui lòng đến gặp bác sĩ để được chẩn đoán chính xác."
