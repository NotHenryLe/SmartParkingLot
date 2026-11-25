"""The body-type heads on the image encoder's embeddings, as manifest.json states them.

`head` holds the arrays of body_type_head.npz (`coef`, `intercept`) and `text` those of
zero_shot_text.npz (`body_embeds`, `logit_scale`, `logit_bias`). Each row of `x` is an
`image_embeds` row L2-normalised. The training scripts and the recognizer service both score
with these, so a report measures the arithmetic the service runs.
"""

import numpy as np


def head_probabilities(head: dict, x: np.ndarray) -> np.ndarray:
    """softmax(coef @ x + intercept) for each row of x (L2-normalised embeddings)."""
    z = x @ head["coef"].T + head["intercept"]
    z = np.exp(z - z.max(axis=1, keepdims=True))
    return z / z.sum(axis=1, keepdims=True)


def zero_shot_logits(text: dict, x: np.ndarray) -> np.ndarray:
    """SigLIP's image-text logits for each row of x against the body-type prompts."""
    return np.exp(text["logit_scale"]) * x @ text["body_embeds"].T + text["logit_bias"]
