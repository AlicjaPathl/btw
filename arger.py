import argparse
import tomllib

class BtwArgs:
    def __init__(self):
        self.oParser = argparse.ArgumentParser(
            prog="btw",
            description="BTW Build System"
        )

        self.oParser.add_argument(
            "command",
            choices=["init", "build", "run"],
            help="BTW command"
        )

        self.oArgs = self.oParser.parse_args()

    def sGetCommand(self):
        return self.oArgs.command

import tomllib

class BtwToml:
    def __init__(self, sFileConf):
        self.sFileConf = sFileConf
        self.dConfig = {}

        self.sName = ""
        self.tLang = []
        self.sVersion = ""

        self.bUseC = False
        self.bUseAsm = False
        self.bUsePy = False

    def bLoad(self):
        try:
            with open(self.sFileConf, "rb") as fFile:
                self.dConfig = tomllib.load(fFile)

            dProject = self.dConfig["projekt"]
            tLang = dProject["lang"]
            if not isinstance(tLang, list) or not all(isinstance(sItem, str) for sItem in tLang):
                return False

            self.sName = dProject["name"]
            self.tLang = tLang
            self.sVersion = dProject["version"]

            setLangs = {sItem.strip().lower() for sItem in tLang}
            self.bUseC = "c" in setLangs
            self.bUseAsm = "asm" in setLangs
            self.bUsePy = "py" in setLangs

            return True

        except (FileNotFoundError, tomllib.TOMLDecodeError, KeyError, TypeError):
            return False