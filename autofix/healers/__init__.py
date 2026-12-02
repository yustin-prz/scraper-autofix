from .heuristic import HeuristicHealer


def get_healer(name: str, **kwargs):
    if name == "heuristic":
        return HeuristicHealer()
    if name == "claude":
        from .claude import ClaudeHealer  # imported lazily: needs credentials only when used

        return ClaudeHealer(**kwargs)
    raise ValueError(f"unknown healer {name!r} (expected 'heuristic' or 'claude')")
