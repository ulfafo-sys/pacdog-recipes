#!/bin/bash
# Flags for every start go into ~/.config/code-flags.conf.
conf="${XDG_CONFIG_HOME:-$HOME/.config}/code-flags.conf"
flags=()
if [[ -f $conf ]]; then
    read -r -d '' -a flags < <(sed 's/#.*//' "$conf")
fi
exec /usr/lib/visual-studio-code/bin/code "$@" "${flags[@]}"
