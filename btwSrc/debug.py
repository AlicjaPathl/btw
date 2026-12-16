import threading


class BtwLogger:
    """Thread-safe debug logger shared across btwSrc modules."""

    def __init__(self, bDebug=True):
        self.bDebug = bDebug
        self._oLock = threading.Lock()

    def fDebug(self, sFormat, *aArgs):
        if not self.bDebug:
            return
        sMsg = (sFormat % aArgs) if aArgs else str(sFormat)
        with self._oLock:
            print("[debug]: " + sMsg)

    def fPrintOutput(self, sStdout, sStderr):
        with self._oLock:
            if sStdout:
                print(sStdout, end="" if sStdout.endswith("\n") else "\n")
            if sStderr:
                print(sStderr, end="" if sStderr.endswith("\n") else "\n", flush=True)
