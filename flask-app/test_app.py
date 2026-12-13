"""Run: python test_app.py  (no network needed; lookups are stubbed)."""
import tempfile
from pathlib import Path

import app

app.DB = Path(tempfile.mkdtemp()) / "test.db"
app.reverse_dns = lambda ip: "host.example"
app.ip_info = lambda ip: {"query": "203.0.113.5", "city": "Lucknow", "isp": "TestISP"}
c = app.app.test_client()

body = {"fingerprint": "abc", "attrs": {"screen": "1920x1080"}, "webrtc_ips": ["8.8.4.4", "x.local", "203.0.113.5"]}
r = c.post("/collect", json=body)
assert r.status_code == 200 and r.json["visits_by_this_device"] == 1, r.json
assert c.post("/collect", json=body).json["visits_by_this_device"] == 2
assert c.post("/collect", data="junk").status_code == 400

page = c.get("/dashboard").get_data(as_text=True)
assert "Lucknow" in page and "Extra public IP via WebRTC: 8.8.4.4" in page  # 203.0.113.5 is the known public IP, not a leak
assert "2 visit(s) from this device" in page
assert c.get("/dashboard", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 403
fwd = {"X-Forwarded-For": "198.51.100.9"}
assert c.get("/dashboard", headers=fwd).status_code == 403  # tunnelled request must not reach the dashboard
assert c.post("/collect", json=body, headers=fwd).json["ip"] == "198.51.100.9"  # real visitor IP via ngrok
assert c.post("/collect", json=body, headers=fwd, environ_base={"REMOTE_ADDR": "192.168.1.20"}).json["ip"] == "192.168.1.20"  # header ignored from non-tunnel peers
assert "sends your coordinates to OpenStreetMap" in c.get("/locate").get_data(as_text=True)  # third party is disclosed
print("all tests passed")
