"""BERT on MLX, for the embedding and reranking models on Apple silicon.

PyTorch sets aside a 1 GB block of GPU memory for any tensor over about 10 MB, so these two small models cost
over a gigabyte there. MLX holds just their weights, runs as fast, and is already loaded for the other models.
"""

import importlib.util

import numpy as np


def usable() -> bool:
    if importlib.util.find_spec("mlx") is None:
        return False
    try:
        import mlx.core as mx

        return mx.metal.is_available()
    except Exception:
        return False


class Bert:
    """A BERT encoder in float16, from a Hugging Face model's weights. `classifier` adds the pooler and the
    one-number head of a cross-encoder."""

    def __init__(self, torch_model, classifier: bool = False) -> None:
        import mlx.core as mx

        config = torch_model.config
        prefix = "bert." if classifier else ""
        self.w = {k.removeprefix(prefix): mx.array(v.detach().float().numpy()).astype(mx.float16)
                  for k, v in torch_model.state_dict().items()}
        mx.eval(list(self.w.values()))
        self.layers = config.num_hidden_layers
        self.heads = config.num_attention_heads
        self.eps = config.layer_norm_eps
        self.classifier = classifier

    def _linear(self, x, name: str):
        return x @ self.w[name + ".weight"].T + self.w[name + ".bias"]

    def _norm(self, x, name: str):
        import mlx.core as mx

        return mx.fast.layer_norm(x, self.w[name + ".weight"], self.w[name + ".bias"], self.eps)

    def _forward(self, input_ids: np.ndarray, attention_mask: np.ndarray, token_type_ids: np.ndarray | None):
        import mlx.core as mx
        import mlx.nn as nn

        w = self.w
        ids = mx.array(input_ids)
        n, length = input_ids.shape
        types = mx.array(token_type_ids) if token_type_ids is not None else mx.zeros_like(ids)
        x = (w["embeddings.word_embeddings.weight"][ids] + w["embeddings.position_embeddings.weight"][:length]
             + w["embeddings.token_type_embeddings.weight"][types])
        x = self._norm(x, "embeddings.LayerNorm")
        # Padding is masked out of attention, as in BERT: a large negative added before the softmax.
        mask = mx.array(np.where(attention_mask[:, None, None, :] > 0, 0.0, -1e4).astype(np.float16))
        size = x.shape[-1] // self.heads
        for i in range(self.layers):
            p = f"encoder.layer.{i}."

            def split(t):
                return t.reshape(n, length, self.heads, size).transpose(0, 2, 1, 3)

            q = split(self._linear(x, p + "attention.self.query"))
            k = split(self._linear(x, p + "attention.self.key"))
            v = split(self._linear(x, p + "attention.self.value"))
            att = mx.fast.scaled_dot_product_attention(q, k, v, scale=size ** -0.5, mask=mask)
            att = att.transpose(0, 2, 1, 3).reshape(n, length, -1)
            x = self._norm(x + self._linear(att, p + "attention.output.dense"), p + "attention.output.LayerNorm")
            h = nn.gelu(self._linear(x, p + "intermediate.dense"))
            x = self._norm(x + self._linear(h, p + "output.dense"), p + "output.LayerNorm")
        return x

    def cls(self, input_ids: np.ndarray, attention_mask: np.ndarray, token_type_ids: np.ndarray | None = None) -> np.ndarray:
        """The first token's final state for each input, as float32."""
        import mlx.core as mx

        return np.array(self._forward(input_ids, attention_mask, token_type_ids)[:, 0].astype(mx.float32))

    def score(self, input_ids: np.ndarray, attention_mask: np.ndarray, token_type_ids: np.ndarray | None = None) -> np.ndarray:
        """A cross-encoder's score for each input."""
        import mlx.core as mx

        first = self._forward(input_ids, attention_mask, token_type_ids)[:, 0]
        pooled = mx.tanh(self._linear(first, "pooler.dense"))
        return np.array((pooled @ self.w["classifier.weight"].T + self.w["classifier.bias"]).astype(mx.float32))[:, 0]
