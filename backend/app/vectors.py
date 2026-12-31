"""How vectors, and the text they stand for, are stored in the database and held in memory for searching."""

import importlib.util
import zlib

import numpy as np

# How chunks are stored. A vector is kept as the search index holds it in memory: 8-bit codes in groups of 64
# with a float16 scale and offset per group, 816 bytes for 768 dimensions where float16 takes 1,536. Loading then
# rebuilds the same index without quantizing again. Text is zlib-compressed. Rows written before either change
# (float16 vectors, plain text) are still read, and pack_old_chunks rewrites them.
PACK_GROUP = 64


def is_packed(blob: bytes) -> bool:
    return len(blob) % 17 == 0 and (len(blob) // 17 * 16) % PACK_GROUP == 0


def _dim(blob: bytes) -> int:
    return len(blob) // 17 * 16 if is_packed(blob) else len(blob) // 2


def pack(vectors: np.ndarray) -> list[bytes]:
    """Vectors as stored. Float16 without MLX, which the quantized form is made with."""
    if importlib.util.find_spec("mlx") is None:
        return [v.astype(np.float16).tobytes() for v in vectors]
    import mlx.core as mx

    w, sc, b = (np.array(a) for a in mx.quantize(mx.array(np.asarray(vectors, np.float16)), group_size=PACK_GROUP, bits=8))
    return [w[i].tobytes() + sc[i].tobytes() + b[i].tobytes() for i in range(len(w))]


def _parts(blob: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A packed vector's codes (as uint32, four to a word, as MLX holds them), scales and offsets."""
    d = _dim(blob)
    groups = d // PACK_GROUP
    return (np.frombuffer(blob, np.uint32, d // 4), np.frombuffer(blob, np.float16, groups, d),
            np.frombuffer(blob, np.float16, groups, d + 2 * groups))


def vector(blob: bytes) -> np.ndarray:
    """A stored vector as float32."""
    if not is_packed(blob):
        return np.frombuffer(blob, np.float16).astype(np.float32)
    w, sc, b = _parts(blob)
    codes = w.view(np.uint8).reshape(-1, PACK_GROUP).astype(np.float32)
    return (codes * sc[:, None].astype(np.float32) + b[:, None].astype(np.float32)).reshape(-1)


def pack_text(text: str) -> bytes:
    return zlib.compress(text.encode(), 6)


def unpack_text(stored: str | bytes) -> str:
    return zlib.decompress(stored).decode() if isinstance(stored, bytes) else stored


class Quantized:
    """Vectors held in GPU memory at 8 bits, a little over half the size of float16. On a library's searches the
    results matched float16's: the few that changed places were within 0.001 of a tie. Indexing gives float32
    rows, and assigning a row stores it in place."""

    BITS, GROUP = 8, 64

    def __init__(self, parts: tuple, dim: int) -> None:
        import mlx.core as mx

        mx.eval(*parts)
        self.parts, self.shape = parts, (parts[0].shape[0], dim)
        # NumPy views of the same memory, for overwriting a row without copying the arrays.
        self._views = [np.array(a, copy=False) for a in parts]

    @classmethod
    def of(cls, matrix: np.ndarray) -> "Quantized":
        import mlx.core as mx

        # In blocks, so the whole matrix isn't copied into MLX at full size before it's shrunk.
        block = 32768
        parts = []
        for start in range(0, len(matrix), block):
            part = mx.quantize(mx.array(matrix[start:start + block].astype(np.float16, copy=False)),
                               group_size=cls.GROUP, bits=cls.BITS)
            mx.eval(*part)
            parts.append(part)
        joined = tuple(mx.concatenate([p[i] for p in parts]) if len(parts) > 1 else parts[0][i]
                       for i in range(len(parts[0])))
        return cls(joined, matrix.shape[1])

    def __len__(self) -> int:
        return self.shape[0]

    def __getitem__(self, pos) -> np.ndarray:
        import mlx.core as mx

        rows = np.arange(len(self))[pos] if isinstance(pos, slice) else np.asarray(pos)
        w, s, b = (a[mx.array(rows.astype(np.uint32).reshape(-1))] for a in self.parts)
        out = np.array(mx.dequantize(w, s, b, group_size=self.GROUP, bits=self.BITS).astype(mx.float32))
        return out if rows.ndim else out[0]

    def __setitem__(self, k: int, row: np.ndarray) -> None:
        import mlx.core as mx

        for view, part in zip(self._views, mx.quantize(mx.array(np.asarray(row, np.float16)[None]),
                                                        group_size=self.GROUP, bits=self.BITS)):
            view[k] = np.array(part)[0]

    def scores(self, vec: np.ndarray) -> np.ndarray:
        """Products with one vector, or with each column of a (dim, k) matrix."""
        import mlx.core as mx

        w, s, b = self.parts
        x = mx.array(vec.T.astype(np.float16))
        out = mx.quantized_matmul(x if vec.ndim == 2 else x[None], w, s, b, transpose=True,
                                  group_size=self.GROUP, bits=self.BITS)
        return np.array(out.T if vec.ndim == 2 else out[0]).astype(np.float32)

    def kept(self, rows: np.ndarray, new: np.ndarray | None) -> "Quantized":
        """These rows, followed by new ones."""
        import mlx.core as mx

        pos = mx.array(rows.astype(np.uint32))
        parts = [a[pos] for a in self.parts]
        if new is not None:
            added = mx.quantize(mx.array(new.astype(np.float16)), group_size=self.GROUP, bits=self.BITS)
            parts = [mx.concatenate([a, n]) for a, n in zip(parts, added)]
        return Quantized(tuple(parts), self.shape[1])


def read_all(rows, n: int) -> tuple[list[str], list[int], "np.ndarray | Quantized"]:
    """Every row's vector, read straight into the index's own arrays: the quantized parts with MLX, so packed rows
    need no work and nothing is held twice; float32 without it."""
    ids: list[str] = []
    idxs: list[int] = []
    mlx = importlib.util.find_spec("mlx") is not None
    arrays = None
    unpacked: list[tuple[int, bytes]] = []
    # One string per item rather than per passage: a long document has hundreds of passages.
    shared: dict[str, str] = {}

    def quantize_unpacked() -> None:
        import mlx.core as mx

        parts = mx.quantize(mx.array(np.vstack([np.frombuffer(b, np.float16) for _, b in unpacked])),
                            group_size=PACK_GROUP, bits=8)
        at = [r for r, _ in unpacked]
        for a, part in zip(arrays, parts):
            a[at] = np.array(part)
        unpacked.clear()

    for row, (item_id, idx, blob) in enumerate(rows):
        if arrays is None:
            d = _dim(blob)
            arrays = ((np.empty((n, d // 4), np.uint32), np.empty((n, d // PACK_GROUP), np.float16),
                       np.empty((n, d // PACK_GROUP), np.float16)) if mlx else (np.empty((n, d), np.float32),))
        if mlx and is_packed(blob):
            for a, part in zip(arrays, _parts(blob)):
                a[row] = part
        elif mlx:
            unpacked.append((row, blob))
            if len(unpacked) >= 32768:
                quantize_unpacked()
        else:
            arrays[0][row] = vector(blob)
        ids.append(shared.setdefault(item_id, item_id))
        idxs.append(idx)
    if arrays is None:
        return ids, idxs, np.zeros((0, 1), np.float32)
    if not mlx:
        return ids, idxs, arrays[0]
    if unpacked:
        quantize_unpacked()
    import mlx.core as mx

    return ids, idxs, Quantized(tuple(mx.array(a) for a in arrays), arrays[0].shape[1] * 4)


def scores(matrix: "np.ndarray | Quantized", vec: np.ndarray) -> np.ndarray:
    """Each row of the loaded matrix against a normalised vector, or each column of a (dim, k) matrix, as float32."""
    if isinstance(matrix, Quantized):
        return matrix.scores(vec)
    return matrix @ vec.astype(matrix.dtype, copy=False)
