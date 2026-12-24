#!/usr/bin/env bash
# Example environment variables for commercial optimization solver shared
# libraries (only needed if PyOptInterface cannot auto-detect your install).
# HiGHS is bundled automatically via `highsbox` and needs no manual setup.
#
# On Linux, set LD_LIBRARY_PATH; on macOS, set DYLD_LIBRARY_PATH.
# Copy or source this file after replacing the paths with your local install.

# MOSEK (replace <version> and <platform>, e.g. linux64x86 or osxaarch64)
# export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$HOME/mosek/<version>/tools/platform/<platform>/bin"
# export DYLD_LIBRARY_PATH="$DYLD_LIBRARY_PATH:$HOME/mosek/<version>/tools/platform/<platform>/bin"

# COPT (replace <version>, e.g. copt71)
# export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:/opt/copt/<version>/lib"
# export DYLD_LIBRARY_PATH="$DYLD_LIBRARY_PATH:/opt/copt/<version>/lib"
