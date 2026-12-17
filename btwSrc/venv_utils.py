import importlib.util
import os
import subprocess
import venv
from pathlib import Path


def oGetVenvPython(oVenvPath):
    """Return path to the Python executable inside .btw/venv."""
    if os.name == "nt":
        return Path(oVenvPath) / "Scripts" / "python.exe"
    return Path(oVenvPath) / "bin" / "python"


def bCreateVenv(oConfigDir, oVenvPath, oLog):
    """Create .btw/venv if it does not already exist."""
    oVenvPython = oGetVenvPython(oVenvPath)
    if oVenvPython.exists():
        oLog.fDebug("venv already exists in %s", oVenvPath)
        return True

    Path(oConfigDir).mkdir(parents=True, exist_ok=True)
    bWithPip = importlib.util.find_spec("ensurepip") is not None
    try:
        venv.create(oVenvPath, with_pip=bWithPip)
        oLog.fDebug("venv created in %s (with_pip=%s)", oVenvPath, bWithPip)
        return True
    except (OSError, subprocess.CalledProcessError) as oErr:
        oLog.fError("venv creation failed: %s", oErr)
        return False
