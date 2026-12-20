"""Regenerate golden.bin with Espressif's official NVS tool.

NOTE FOR CONTRIBUTORS: nvs.test.ts builds the same inputs (golden.json) with
our TypeScript generator and expects identical bytes. Run from this folder:

    pip install esp-idf-nvs-partition-gen
    python make_golden.py
"""
import json
from pathlib import Path

from esp_idf_nvs_partition_gen import nvs_partition_gen as g

HERE = Path(__file__).parent
SIZE = 0x6000
cfg = {"enabled_types": ["firework", "gunshot", "siren"],
       "ble": {"name": "NTW-AB12", "window_s": 10, "window_mode": "open", "master": None,
               "default_password": "WPJK2672"},
       "relay": {"enabled": True, "may_relay": False, "mesh_id": "ntw-3fa9c1", "mesh_key": "k" * 24, "max_hops": 3},
       "vpn": {"enabled": False}}
spec = {
    "size": SIZE,
    "namespaces": [
        {"name": "ntw", "entries": [
            ["ver", "u8", 1],
            ["node_id", "string", "node-ab12c"],
            ["token", "string", "x" * 32],
            ["server_url", "string", "https://sirens.example.org"],
            ["cfg", "string", json.dumps(cfg, separators=(",", ":"))],
            ["flashed_at", "u32", 1797773123],
            ["pad_a", "string", "A" * 2500],   # forces a second page
            ["pad_b", "string", "B" * 2500],
        ]},
        {"name": "ntw2", "entries": [["n", "u8", 7], ["s", "string", "héllo"]]},
    ],
}

with open(HERE / "golden.bin", "wb") as f:
    # Same as the CLI: check_size() reserves the last page itself.
    with g.nvs_open(f, SIZE - 4096, g.Page.VERSION2) as nvs:
        for ns in spec["namespaces"]:
            g.write_entry(nvs, ns["name"], "namespace", "", "")
            for key, enc, val in ns["entries"]:
                g.write_entry(nvs, key, "data", enc, val if enc == "string" else str(val))
(HERE / "golden.json").write_text(json.dumps(spec, indent=1))
print("wrote golden.bin + golden.json")
