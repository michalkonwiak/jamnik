def core_version() -> str:
    """The installed JAMNIK version, or "unknown" when running from an uninstalled tree."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("jamnik")
    except PackageNotFoundError:
        return "unknown"
