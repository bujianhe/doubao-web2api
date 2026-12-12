from __future__ import annotations

VIDEO_MODELS = {
    "seedance-2.5": "Seedance 2.5",
    "seedance-2.5-flash": "Seedance 2.5 Flash",
    "seedance-2.0": "Seedance 2.0",
    "seedance-2.0-fast": "Seedance 2.0 Fast",
    "seedance-2.0-mini": "Seedance 2.0 Mini",
}

IMAGE_MODELS = {
    "seedream-5.5": "Seedream 5.5",
    "seedream-5.0-pro": "Seedream 5.0 Pro",
    "seedream-5.0-flash": "Seedream 5.0 Flash",
    "seedream-4.5": "Seedream 4.5",
    "seedream-4.0": "Seedream 4.0",
    "doubao-image": "Seedream 5.5",
}


def resolve_label(mapping: dict[str, str], value: str | None, fallback: str) -> str:
    if not value or value == fallback:
        return fallback
    if value in mapping:
        return mapping[value]
    if value in mapping.values():
        return value
    return value
