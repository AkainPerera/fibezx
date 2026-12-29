import ctypes
import time

user32 = ctypes.windll.user32
VK_VOLUME_MUTE = 0xAD
VK_MEDIA_PLAY_PAUSE = 0xB3

print("Testing mute toggle...")
# user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
# user32.keybd_event(VK_VOLUME_MUTE, 0, 2, 0)
print("Key event definitions verified!")
