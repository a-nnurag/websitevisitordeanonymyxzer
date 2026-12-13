"""Nearby devices: `python nearby.py lan` (same network) or `python nearby.py ble` (Bluetooth, within 10 m).
BLE needs: pip install bleak. LAN uses only the standard library (Windows ping/arp)."""
import asyncio, ipaddress, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

MAX_M = 10
TX_1M = -59  # shortcut: assumed RSSI at 1 m when the device doesn't report tx power; calibrate per device
N = 2.0      # path-loss exponent, ~2 open air, 2.5-3.5 indoors


def lan():
    ip = re.search(r"IPv4[^:]*:\s*([\d.]+)", subprocess.run(["ipconfig"], capture_output=True, text=True).stdout)
    if not ip:
        sys.exit("no IPv4 address found")
    # shortcut: assumes a /24, wrong for bigger subnets
    hosts = [str(h) for h in ipaddress.ip_network(ip.group(1) + "/24", strict=False).hosts()]
    ping = lambda h: subprocess.run(["ping", "-n", "1", "-w", "300", h], capture_output=True)
    with ThreadPoolExecutor(64) as ex:  # ping sweep fills the ARP cache
        list(ex.map(ping, hosts))
    out = subprocess.run(["arp", "-a"], capture_output=True, text=True).stdout
    for a, mac in re.findall(r"(\d+\.\d+\.\d+\.\d+)\s+([\da-f]{2}(?:-[\da-f]{2}){5})", out):
        if a in hosts:
            print(a, mac)


async def ble():
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=8, return_adv=True)
    for dev, adv in sorted(found.values(), key=lambda x: -x[1].rssi):
        tx = adv.tx_power if adv.tx_power is not None else TX_1M
        d = 10 ** ((tx - adv.rssi) / (10 * N))
        if d <= MAX_M:
            print(f"{d:5.1f} m  rssi {adv.rssi}  {dev.address}  {adv.local_name or dev.name or '?'}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "lan":
        lan()
    elif mode == "ble":
        asyncio.run(ble())
    else:
        sys.exit(__doc__)
