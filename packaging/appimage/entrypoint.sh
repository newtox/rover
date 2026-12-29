# Programs started from the deck get the original value back, see actions.child_environment().
export ROVER_PLATFORMTHEME="${QT_QPA_PLATFORMTHEME-unset}"
if [ -z "${ROVER_KEEP_QT_THEME:-}" ]; then
    export QT_QPA_PLATFORMTHEME=xdgdesktopportal
fi
exec {{ python-executable }} -s -m rover "$@"
