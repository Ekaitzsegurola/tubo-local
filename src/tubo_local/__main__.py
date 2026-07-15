from __future__ import annotations

import sys

from .app import TuboLocalApplication


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv if argv is None else argv)
    debug = "--debug" in arguments
    application = TuboLocalApplication(debug=debug)
    return application.run(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
