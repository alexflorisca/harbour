"""Model loading that uses the copy already on disk before asking Hugging Face for updates. Where Hugging Face is
unreachable but the network doesn't refuse outright (a firewall dropping traffic), asking first hangs for minutes."""


def local_first(load, name: str, **kwargs):
    """`load(name, **kwargs)` (a from_pretrained), from the local cache when the model is there."""
    try:
        return load(name, local_files_only=True, **kwargs)
    except OSError:
        return load(name, **kwargs)


def local_repo(repo: str) -> str:
    """The folder of a downloaded model repo, or the repo name to download it from when it isn't on disk yet."""
    try:
        from huggingface_hub import snapshot_download

        return snapshot_download(repo, local_files_only=True)
    except Exception:
        return repo
