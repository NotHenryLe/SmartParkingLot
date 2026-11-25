"""The body-type heads' arithmetic, as manifest.json's body_type_head and zero_shot_text entries
state it. That the trained head matches scikit-learn's predict_proba is checked in the ml workspace
(ml/tests/test_body_type.py), which has scikit-learn."""

import math

import numpy as np

from spl_recognizer.heads import head_probabilities, zero_shot_logits


def test_head_probabilities_are_the_softmax_of_the_linear_scores():
    head = {
        "coef": np.array([[1, 0], [0, 1], [1, 1]], np.float32),
        "intercept": np.array([0, 0, -1], np.float32),
    }
    p = head_probabilities(head, np.array([[1, 0], [0, 2]], np.float32))
    assert p.shape == (2, 3)
    np.testing.assert_allclose(p.sum(axis=1), [1, 1], rtol=1e-6)
    e = math.e
    np.testing.assert_allclose(p[0], [e / (e + 2), 1 / (e + 2), 1 / (e + 2)], rtol=1e-6)
    assert p[1].argmax() == 1  # scores 0, 2, 1


def test_head_probabilities_stay_finite_when_the_scores_are_large():
    head = {"coef": np.array([[1000.0], [-1000.0]]), "intercept": np.zeros(2)}
    p = head_probabilities(head, np.array([[1.0]]))
    assert np.isfinite(p).all()
    np.testing.assert_allclose(p, [[1.0, 0.0]])


def test_zero_shot_logits_are_scaled_cosines_plus_the_bias():
    text = {
        "logit_scale": np.float32(math.log(10)),
        "logit_bias": np.float32(-5),
        "body_embeds": np.eye(2, dtype=np.float32),
    }
    logits = zero_shot_logits(text, np.array([[1, 0], [0.6, 0.8]], np.float32))
    np.testing.assert_allclose(logits, [[5, -5], [1, 3]], rtol=1e-5)
