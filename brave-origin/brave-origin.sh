#!/bin/bash
# Flags for every start go into ~/.config/brave-origin-flags.conf, one on each line.
flags=()
conf="${XDG_CONFIG_HOME:-$HOME/.config}/brave-origin-flags.conf"
if [[ -f $conf ]]; then
    while IFS= read -r line || [[ -n $line ]]; do
        [[ $line =~ ^[[:space:]]*(#|$) ]] || flags+=("$line")
    done < "$conf"
fi
export CHROME_VERSION_EXTRA=stable
export CHROME_WRAPPER=/usr/bin/brave-origin
exec /usr/lib/brave-origin/brave "${flags[@]}" "$@"
