import sys, os
# Ensure repository root is on path
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from ai_diagnosis import DiagnosisEngine


def run_tests():
    engine = DiagnosisEngine()

    # Happy path
    label, conf = engine.predict(['sốt', 'ho', 'đau đầu'])
    assert isinstance(label, str)
    assert isinstance(conf, float)

    # Empty symptoms
    label2, conf2 = engine.predict([])
    assert label2 == 'Không có triệu chứng' or label2 == 'Không xác định'

    # Some symptom that matches allergy rules
    label3, conf3 = engine.predict(['ngứa', 'phát ban'])
    assert isinstance(label3, str)
    assert conf3 >= 0.0

    # Vietnamese-input mapping for binary symptom model (ASCII no-accent form)
    label4, conf4 = engine.predict(['kho tho', 'dau nguc', 'tim dap nhanh'])
    assert isinstance(label4, str)
    assert conf4 >= 0.0

    print('ai_diagnosis tests passed')


if __name__ == '__main__':
    run_tests()
