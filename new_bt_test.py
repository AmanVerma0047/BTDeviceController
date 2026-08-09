"""
bt_volume_callback.py

Your headset uses AVRCP absolute volume: it changes the system
volume directly through the Bluetooth audio driver, with NO
keyboard event generated. That's why the 'keyboard' library never
saw anything, even though volume visibly changed.

Fix: hook the Core Audio API's volume-change notification instead.
This fires any time the master volume changes, for any reason
(headset button, slider, mixer, etc). We compare the new volume to
the last known volume to figure out whether it went up or down,
and only act if our target headset is currently connected.

Requirements:
    pip install pycaw comtypes

No admin rights needed for this approach (unlike the keyboard hook).
"""
import ctypes
import subprocess
import threading
import time
from pycaw.pycaw import AudioUtilities
from pycaw.callbacks import AudioEndpointVolumeCallback

# ---------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------

TARGET_DEVICE = "UiBT-3348"

# Pick which test action fires on each button, by name (see ACTIONS dict
# below). Change these two lines and re-run to try a different one --
# you don't need to touch anything else.
VOLUME_UP_ACTION = "type_a"
VOLUME_DOWN_ACTION = "type_a"

# How often (seconds) to refresh the cached Bluetooth connection status
# in the background. This used to run synchronously inside the volume
# callback via PowerShell, which is what caused the ~2s lock delay.
BT_CHECK_INTERVAL = 3.0

# How long (seconds) to wait after the LAST volume-change event before
# actually firing the action. Holding the button generates many rapid
# events -- this collapses them into a single fire once volume settles
# (i.e. once you let go), instead of firing on every intermediate step.
DEBOUNCE_SECONDS = 0.25


# ---------------------------------------------------------------------
# Bluetooth connection check (cached, refreshed on a background thread)
# ---------------------------------------------------------------------

def get_connected_bluetooth_devices():
    ps_command = (
        "Get-PnpDevice -Class Bluetooth | "
        "Where-Object { $_.Status -eq 'OK' } | "
        "Select-Object -ExpandProperty FriendlyName"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_command],
        capture_output=True, text=True
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


_bt_lock = threading.Lock()
_headset_connected_cache = False


def _bt_watcher_loop():
    global _headset_connected_cache
    while True:
        try:
            devices = get_connected_bluetooth_devices()
            connected = any(TARGET_DEVICE.lower() in d.lower() for d in devices)
        except Exception:
            connected = False
        with _bt_lock:
            _headset_connected_cache = connected
        time.sleep(BT_CHECK_INTERVAL)


def headset_is_connected():
    # Fast, non-blocking: just reads the last background-refreshed value.
    with _bt_lock:
        return _headset_connected_cache


# ---------------------------------------------------------------------
# Set up the audio endpoint + get current volume
# ---------------------------------------------------------------------

device = AudioUtilities.GetSpeakers()
volume_interface = device.EndpointVolume
_last_volume = volume_interface.GetMasterVolumeLevelScalar()


# ---------------------------------------------------------------------
# Library of test actions, all via ctypes (+ a couple of ctypes-backed
# Windows APIs like powrprof). Each is a zero-arg function so it can be
# dropped straight into the ACTIONS dict below.
# ---------------------------------------------------------------------

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# --- virtual key codes used by keybd_event below ---
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_LWIN = 0x5B
VK_D = 0x44
VK_RETURN = 0x0D
VK_A = 0x41
KEYEVENTF_KEYUP = 0x0002

SC_MONITORPOWER = 0xF170
WM_SYSCOMMAND = 0x0112
HWND_BROADCAST = 0xFFFF

MOUSEEVENTF_MOVE = 0x0001


def _key_tap(vk):
    """Simulate a single key press+release via keybd_event."""
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def lock_workstation():
    # user32.LockWorkStation()
    print("locked workstation")


def unlock_workstation():
    # Only works if there's no password/PIN prompt requiring real user
    # input (SAS). Kept from your original for symmetry/testing.
    # user32.UnlockWorkStation()
    print("attempted unlock (often needs credentials Windows won't accept programmatically)")


def sleep_pc():
    # powrprof.dll SetSuspendState(hibernate, forceCritical, disableWakeEvent)
    ctypes.windll.powrprof.SetSuspendState(False, True, False)
    print("sleep triggered")


def hibernate_pc():
    ctypes.windll.powrprof.SetSuspendState(True, True, False)
    print("hibernate triggered")


def monitor_off():
    user32.SendMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)
    print("monitor off")


def monitor_on():
    # There's no direct "monitor on" message; nudging the mouse wakes it.
    user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)
    print("monitor woken via mouse nudge")


def show_desktop():
    # Win+D
    user32.keybd_event(VK_LWIN, 0, 0, 0)
    _key_tap(VK_D)
    user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
    print("show desktop (Win+D)")


def mute_toggle():
    _key_tap(VK_VOLUME_MUTE)
    print("mute toggled")


def media_play_pause():
    _key_tap(VK_MEDIA_PLAY_PAUSE)
    print("play/pause")


def media_next():
    _key_tap(VK_MEDIA_NEXT_TRACK)
    print("next track")


def media_prev():
    _key_tap(VK_MEDIA_PREV_TRACK)
    print("previous track")


def message_box():
    # Blocking call: shows a native Windows message box.
    user32.MessageBoxW(0, "Volume button triggered this box.", "Test", 0)


def system_beep():
    user32.MessageBeep(0xFFFFFFFF)
    print("beep")


def move_mouse_corner():
    # Absolute move to top-left as a simple visible test.
    user32.SetCursorPos(0, 0)
    print("mouse moved to (0,0)")


def flash_active_window():
    hwnd = user32.GetForegroundWindow()
    user32.FlashWindow(hwnd, True)
    print("flashed active window")


def press_enter():
    _key_tap(VK_RETURN)
    print("pressed Enter")


def type_letter_a():
    _key_tap(VK_A)
    print("typed 'A'")


def noop():
    print("(no-op -- placeholder)")


# ---------------------------------------------------------------------
# DEMO: how simulated key taps actually work, step by step.
# Run with:  python bt_volume_callback.py --demo-key-tap
# This does NOT touch the volume-callback system at all -- it's just
# here so you can see keybd_event() fire in isolation.
# ---------------------------------------------------------------------

def demo_key_tap():
    """
    A 'tap' is just: key DOWN, tiny pause, key UP.
    keybd_event(vk_code, scan_code, flags, extra_info):
        - vk_code: which key (a "virtual key code", e.g. 0x41 = 'A')
        - scan_code: hardware scan code, 0 is fine to leave for most uses
        - flags: 0 = press, KEYEVENTF_KEYUP (0x0002) = release
        - extra_info: unused here, 0
    """
    VK_A = 0x41
    KEYEVENTF_KEYUP = 0x0002

    print("Demo 1: tapping 'A' in 3 seconds -- click into Notepad or")
    print("any text field now so you can see it land.")
    for i in (3, 2, 1):
        print(i)
        time.sleep(1)

    user32.keybd_event(VK_A, 0, 0, 0)              # key down
    time.sleep(0.02)                                # brief hold
    user32.keybd_event(VK_A, 0, KEYEVENTF_KEYUP, 0) # key up
    print("-> sent 'A' key down + key up.\n")

    print("Demo 2: same idea, but tapping the actual VOLUME UP key")
    print("(0xAF) to show it's identical mechanics -- this really")
    print("will bump your system volume by one step.")
    time.sleep(2)

    user32.keybd_event(VK_VOLUME_UP, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(VK_VOLUME_UP, 0, KEYEVENTF_KEYUP, 0)
    print("-> sent VOLUME UP key down + key up.")
    print("   (If your headset is connected, this will also trigger")
    print("   on_notify() in the main script -- but only if that")
    print("   script is running at the same time as this demo.)")


ACTIONS = {
    "lock": lock_workstation,
    "unlock": unlock_workstation,
    "sleep": sleep_pc,
    "hibernate": hibernate_pc,
    "monitor_off": monitor_off,
    "monitor_on": monitor_on,
    "show_desktop": show_desktop,
    "mute_toggle": mute_toggle,
    "media_play_pause": media_play_pause,
    "media_next": media_next,
    "media_prev": media_prev,
    "message_box": message_box,
    "beep": system_beep,
    "move_mouse": move_mouse_corner,
    "flash_window": flash_active_window,
    "press_enter": press_enter,
    "type_a": type_letter_a,
    "noop": noop,
}


def on_volume_up():
    ACTIONS[VOLUME_UP_ACTION]()


def on_volume_down():
    ACTIONS[VOLUME_DOWN_ACTION]()


# ---------------------------------------------------------------------
# Debounce: collapse a burst of notify events (e.g. from holding the
# button) into a single action fired DEBOUNCE_SECONDS after the last
# event, instead of firing on every intermediate step.
# ---------------------------------------------------------------------

_debounce_timer = None
_debounce_lock = threading.Lock()


def _fire_debounced(direction):
    if direction == "up":
        on_volume_up()
    elif direction == "down":
        on_volume_down()


def _schedule_debounced(direction):
    global _debounce_timer
    with _debounce_lock:
        if _debounce_timer is not None:
            _debounce_timer.cancel()
        _debounce_timer = threading.Timer(DEBOUNCE_SECONDS, _fire_debounced, args=(direction,))
        _debounce_timer.daemon = True
        _debounce_timer.start()


# ---------------------------------------------------------------------
# The callback -- fires on any volume change
# ---------------------------------------------------------------------

class DeviceVolumeMonitor(AudioEndpointVolumeCallback):
    def on_notify(self, new_volume, new_mute, event_context, channels, channel_volumes):
        global _last_volume

        if not headset_is_connected():
            _last_volume = new_volume
            return

        if new_volume > _last_volume + 0.001:
            _schedule_debounced("up")
        elif new_volume < _last_volume - 0.001:
            _schedule_debounced("down")

        _last_volume = new_volume


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------

def main():
    global _headset_connected_cache

    # Prime the cache synchronously once at startup so the first button
    # press right after launch isn't ignored, then hand off to the
    # background thread for all subsequent checks.
    initial_devices = get_connected_bluetooth_devices()
    _headset_connected_cache = any(TARGET_DEVICE.lower() in d.lower() for d in initial_devices)
    threading.Thread(target=_bt_watcher_loop, daemon=True).start()

    print("Watching for device:", TARGET_DEVICE)
    print("Currently connected:", initial_devices)
    print(f"Volume UP -> {VOLUME_UP_ACTION}   |   Volume DOWN -> {VOLUME_DOWN_ACTION}")
    print(f"Debounce: {DEBOUNCE_SECONDS}s   |   BT recheck interval: {BT_CHECK_INTERVAL}s")
    print("Play some audio, then press the headset's volume buttons.")
    print("Ctrl+C to quit.\n")

    callback = DeviceVolumeMonitor()
    volume_interface.RegisterControlChangeNotify(callback)

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        volume_interface.UnregisterControlChangeNotify(callback)
        print("\nStopped.")


if __name__ == "__main__":
    import sys
    if "--demo-key-tap" in sys.argv:
        demo_key_tap()
    else:
        main()