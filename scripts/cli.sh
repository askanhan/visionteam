#!/bin/bash
# Run an admin command with the right user and settings, for example:
#   sudo bash /opt/visionteam/scripts/cli.sh tenants
#   sudo bash /opt/visionteam/scripts/cli.sh source-key --practice anka --code site
#   sudo bash /opt/visionteam/scripts/cli.sh set-password --practice anka --username eva
#   sudo bash /opt/visionteam/scripts/cli.sh brand --slug anka --color "#1d6b66"
source "$(dirname "$0")/lib.sh"
need_root
cli "$@"
