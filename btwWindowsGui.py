import argparse
import sys

# Allow bundled standalone btwWindowsGui.exe binary to run CLI commands in worker subprocesses
if len(sys.argv) >= 2 and sys.argv[1] == "--cli":
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    from btw import Btw
    Btw().fMain()
    sys.exit(0)

from btwSrc.gui_core import iLaunchGuiApp


def main():
    oParser = argparse.ArgumentParser(
        prog="btwWindowsGui",
        description="BTW Build System — Windows Desktop GUI",
    )
    oParser.add_argument(
        "project_dir",
        nargs="?",
        default=None,
        help="Optional project directory to open",
    )
    oParser.add_argument(
        "--headless-check",
        action="store_true",
        help="Verify GUI initialization without opening a window",
    )
    oArgs = oParser.parse_args()
    sys.exit(iLaunchGuiApp("windows", sInitialDir=oArgs.project_dir, bHeadlessCheck=oArgs.headless_check))


if __name__ == "__main__":
    main()
