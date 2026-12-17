"""ATHRIX backend package (internal codename: RecallOps).

Backward compatibility: the product was renamed, so environment variables
moved from the legacy ``PROJECT_K_*`` prefix to ``ATHRIX_*``. Any legacy
variable still present (old ``.env`` / ``settings.env``) is honoured by
copying it to the new name when the new name is unset. This shim is the
only place the legacy prefix appears in the backend.
"""
import os as _os

_LEGACY_PREFIX = "PROJECT_K_"
_NEW_PREFIX = "ATHRIX_"


def _apply_legacy_env_aliases(environ=None):
    env = _os.environ if environ is None else environ
    for key in list(env):
        if key.startswith(_LEGACY_PREFIX):
            env.setdefault(_NEW_PREFIX + key[len(_LEGACY_PREFIX):], env[key])


_apply_legacy_env_aliases()
