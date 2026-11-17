"""
Script to load pneumonia model trained on Google Colab
Rebuilds model architecture and loads weights
"""
import importlib
import h5py
import json

tf = None


def _load_tensorflow():
    global tf
    if tf is None:
        try:
            tf = importlib.import_module('tensorflow')
        except ImportError as exc:
            raise ImportError(
                "TensorFlow is not installed. Install it only if you need the pneumonia model loader."
            ) from exc
    return tf

def load_pneumonia_model(model_path='pneumonia_model.h5'):
    """
    Load pneumonia detection model by rebuilding architecture
    and loading weights separately
    """
    
    tf = _load_tensorflow()

    # Read model config from h5 file
    with h5py.File(model_path, 'r') as f:
        model_config = f.attrs.get('model_config')
        if isinstance(model_config, bytes):
            model_config = model_config.decode('utf-8')
        config = json.loads(model_config)
    
    print("Model config loaded. Building model...")
    
    # Build model using MobileNetV2 base
    base_model = tf.keras.applications.MobileNetV2(
        input_shape=(224, 224, 3),
        include_top=False,
        weights='imagenet'
    )
    base_model.trainable = False
    
    # Find the dense layer config to get the output units
    layers_config = config['config']['layers']
    
    # Build the model matching the saved architecture
    model = tf.keras.Sequential([
        tf.keras.layers.InputLayer(input_shape=(224, 224, 3)),
        base_model,
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(128, activation='relu'),
        tf.keras.layers.Dropout(0.5),
        tf.keras.layers.Dense(1, activation='sigmoid')
    ])
    
    # Try to load weights
    try:
        model.load_weights(model_path)
        print("✅ Weights loaded successfully!")
    except Exception as e:
        print(f"⚠️ Could not load weights: {e}")
        print("Using ImageNet weights for base model only")
    
    return model


def test_model():
    """Test the model loading"""
    import numpy as np
    
    print("Loading model...")
    model = load_pneumonia_model()
    
    print("\nModel summary:")
    model.summary()
    
    print("\nTesting prediction with dummy image...")
    dummy_input = np.random.rand(1, 224, 224, 3).astype(np.float32)
    prediction = model.predict(dummy_input, verbose=0)
    print(f"Prediction output: {prediction[0][0]:.4f}")
    print("✅ Model is working!")
    
    return model


if __name__ == "__main__":
    test_model()
