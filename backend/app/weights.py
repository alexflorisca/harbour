"""Model weights PyTorch can read safely on the CPU."""


def aligned(model):
    """The model, with any weight that sits at an unaligned address copied to memory of its own.

    Transformers maps safetensors files straight into memory, so a weight lands wherever the file's header leaves
    it: in cross-encoder/ms-marco-MiniLM-L-6-v2, two bytes past a boundary. PyTorch's CPU kernels then return NaN
    or crash the process with a bus error. Moving a model to a GPU copies the weights anyway."""
    import torch

    with torch.no_grad():
        for t in [*model.parameters(), *model.buffers()]:
            if t.data_ptr() % 64:
                t.data = t.data.clone()
    return model
