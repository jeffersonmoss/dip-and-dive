"""Stand-in Claude and Codex programs for the tests: small Python scripts, run with this Python on every system."""
import sys

from dipdive import models, providers

_real_verify, _real_signed_in = models.verify_codex_features, providers.signed_in


def use(name, script):
    providers.OVERRIDE[name] = [sys.executable, script]


def trust():
    """The stand-ins cannot answer `features list` or `auth status`: take both as fine."""
    models.verify_codex_features = lambda force=False: list(models.CODEX_DISABLED_FEATURES)
    providers.signed_in = lambda name: True


def reset():
    providers.OVERRIDE.clear()
    models._works.clear()
    models._isolation = None
    models.verify_codex_features, providers.signed_in = _real_verify, _real_signed_in
