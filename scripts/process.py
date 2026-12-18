"""Ejecución acotada para herramientas de verificación, sin intérprete de shell."""
from pathlib import Path
# El módulo solo se usa mediante la allowlist, argv y shell=False de run_process.
import subprocess  # nosec B404
import sys

DOCKER = "/usr/bin/docker"
GIT = "/usr/bin/git"


def ensure(condition, message="Falló una comprobación de la demostración"):
    """A diferencia de assert, también se ejecuta con python -O."""
    if not condition:
        raise RuntimeError(str(message))


def run_process(args, *, timeout=60, check=True, capture_output=False, text=True,
                env=None, input=None, stdout=None, merge_stderr=False):
    if not isinstance(args, (list, tuple)) or not args or not all(isinstance(arg, str) for arg in args):
        raise ValueError("Se exige una lista de argumentos de texto")
    if args[0] not in {DOCKER, GIT, sys.executable} or not Path(args[0]).is_absolute():
        raise ValueError("Ejecutable fuera de la allowlist de herramientas")
    if not 0 < timeout <= 600:
        raise ValueError("Timeout de herramienta fuera de rango")
    # El ejecutable es absoluto y validado arriba. Los argumentos no se
    # interpretan como shell; no se admite shell como parámetro de esta API.
    return subprocess.run(  # nosec B603
        args, shell=False, timeout=timeout, check=check, capture_output=capture_output,
        text=text, env=env, input=input, stdout=stdout,
        stderr=subprocess.STDOUT if merge_stderr else None,
    )
