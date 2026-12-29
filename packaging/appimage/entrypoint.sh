# Programs started from the deck get the original value back, see actions.child_environment().
export TUXDECK_PLATFORMTHEME="${QT_QPA_PLATFORMTHEME-unset}"
if [ -z "${TUXDECK_KEEP_QT_THEME:-}" ]; then
    export QT_QPA_PLATFORMTHEME=xdgdesktopportal
fi
exec {{ python-executable }} -s -m tuxdeck "$@"
