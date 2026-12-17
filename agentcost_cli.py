"""Console entry point for packaged installs (uvx / pipx / pip)."""

import sys
from pathlib import Path


def main():
    pkg_dir = str(Path(__file__).resolve().parent)
    if pkg_dir not in sys.path:
        sys.path.insert(0, pkg_dir)
    import agentcost

    agentcost.main()


if __name__ == "__main__":
    main()
