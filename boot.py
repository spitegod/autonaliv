# MicroPython ESP8266: edit Wi-Fi settings here.
import network
import time
SSID = 'YOUR_WIFI_NAME'
PASSWORD = 'YOUR_WIFI_PASSWORD'
wlan = network.WLAN(network.STA_IF)
wlan.active(True)
if not wlan.isconnected():
    wlan.connect(SSID, PASSWORD)
    start = time.ticks_ms()
    while not wlan.isconnected() and time.ticks_diff(time.ticks_ms(), start) < 20000:
        time.sleep_ms(100)
if wlan.isconnected():
    print('Open http://' + wlan.ifconfig()[0])
else:
    print('Wi-Fi connection failed; check boot.py and restart.')
