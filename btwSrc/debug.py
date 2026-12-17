import sys
import threading


class BtwLogger:
    """Thread-safe debug and error logger shared across btwSrc modules."""

    def __init__(self, bDebug=False):
        self.bDebug = bDebug
        self._oLock = threading.Lock()

    def fDebug(self, sFormat, *aArgs):
        if not self.bDebug:
            return
        sMsg = (sFormat % aArgs) if aArgs else str(sFormat)
        with self._oLock:
            print("[debug]: " + sMsg)

    def fError(self, sFormat, *aArgs):
        sMsg = (sFormat % aArgs) if aArgs else str(sFormat)
        with self._oLock:
            print("[error]: " + sMsg, file=sys.stderr)

    def fPrintOutput(self, sStdout, sStderr):
        with self._oLock:
            if sStdout:
                print(sStdout, end="" if sStdout.endswith("\n") else "\n")
            if sStderr:
                print(sStderr, end="" if sStderr.endswith("\n") else "\n", flush=True)
