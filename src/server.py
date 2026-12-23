"""Run the unpacked server with a persistent state directory outside the release."""

from pathlib import Path

from game.launcher import cli


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    cli(assets=root / "game/assets", default_runtime=root.parent / "runtime")
