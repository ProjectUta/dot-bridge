from swall import backends


def confirm_backend(config, data, backend="claude"):
    """Record local consent in a test installation without probing real executables."""
    config["ai_backend"] = backend
    backends.update_settings(data, {
        "ai_backend": backend,
        "ai_choice_pending": False,
        "ai_config_backend": config["ai_backend"],
    })
