class BtwLogger:
    """Simple debug logger shared across btwSrc modules."""

    def __init__(self, bDebug=True):
        self.bDebug = bDebug

    def fDebug(self, sFormat, *aArgs):
        if not self.bDebug:
            return
        sMsg = (sFormat % aArgs) if aArgs else str(sFormat)
        print("[debug]: " + sMsg)
