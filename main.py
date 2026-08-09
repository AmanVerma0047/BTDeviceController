import ctypes
import subprocess
import time
from pycaw.pycaw import AudioUtilities
from pycaw.callbacks import AudioEndpointVolumeCallback

TARGET_DEVICE = "UiBT-3348"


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


def headset_is_connected():
    devices = get_connected_bluetooth_devices()
    return any(TARGET_DEVICE.lower() in d.lower() for d in devices)

device = AudioUtilities.GetSpeakers()
volume_interface = device.EndpointVolume
_last_volume = volume_interface.GetMasterVolumeLevelScalar()


def on_volume_up():
    ctypes.windll.user32.LockWorkStation()
    print("hello")  # swap this for whatever you actually want later

def on_volume_down():
    
    print("volume down pressed")  # placeholder

class DeviceVolumeMonitor(AudioEndpointVolumeCallback):
    def on_notify(self, new_volume, new_mute, event_context, channels, channel_volumes):
        global _last_volume

        if not headset_is_connected():
            _last_volume = new_volume
            return

        if new_volume > _last_volume + 0.001:
            on_volume_up()
        elif new_volume < _last_volume - 0.001:
            on_volume_down()

        _last_volume = new_volume


def main():
    print("Watching for device:", TARGET_DEVICE)
    print("Currently connected:", get_connected_bluetooth_devices())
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
    main()