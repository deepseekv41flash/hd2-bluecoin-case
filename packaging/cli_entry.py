"""PyInstaller entry point for the console (CLI) executable."""

from hd2bluecoin.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
