import argparse

class BtwArgs:
    def __init__(self):
        self.oParser = argparse.ArgumentParser(
            prog="btw",
            description="BTW Build System"
        )

        self.oParser.add_argument(
            "command",
            nargs="?",
            choices=["init", "build", "run"],
            help="BTW command"
        )
        self.oParser.add_argument(
            "--install-pip",
            nargs="+",
            metavar="PACKAGE",
            dest="install_pip",
            help="Install pip package(s) into .btw/venv"
        )

        self.oArgs = self.oParser.parse_args()
        if self.oArgs.command is None and not self.oArgs.install_pip:
            self.oParser.error("provide a command (init, build, run) or --install-pip")

    def sGetCommand(self):
        return self.oArgs.command

    def tGetInstallPip(self):
        return self.oArgs.install_pip or []