"""Allow ``python -m prepshot`` invocation. Delegates to the CLI."""
from prepshot.cli import cli_main

if __name__ == "__main__":
    cli_main()
