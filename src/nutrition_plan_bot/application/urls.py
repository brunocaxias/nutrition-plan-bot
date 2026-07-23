from urllib.parse import urlsplit


def require_https_base_url(value: str) -> str:
    return _require_base_url(value, schemes={"https"}, label="HTTPS")


def require_http_or_https_base_url(value: str) -> str:
    return _require_base_url(value, schemes={"http", "https"}, label="HTTP or HTTPS")


def _require_base_url(value: str, *, schemes: set[str], label: str) -> str:
    if not isinstance(value, str):
        raise TypeError("base URL must be a string")
    value = value.strip()
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
    except ValueError as exc:
        raise ValueError(f"base URL must be a valid {label} URL") from exc
    if (
        parsed.scheme.casefold() not in schemes
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError(
            f"base URL must be a valid {label} URL without credentials, path, or query data"
        )
    return value.rstrip("/")
