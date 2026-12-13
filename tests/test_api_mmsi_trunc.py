"""切口 03 · 甲路径口径的接口层动态验证（真实登录 + 上传 + 页面接口）。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "ais_mms_03.txt"


def _login(client):
    res = client.post("/api/auth/login", json={"login": "ais01", "password": "ais01"})
    assert res.json()["ok"]


def _upload(client, text: str, name: str = "AIS-MMS-03"):
    files = {"file": ("sample.txt", text, "text/plain")}
    data = {"source_name": name, "strict_crc": "true"}
    return client.post("/api/ingest/upload", data=data, files=files).json()


def test_upload_sample_rejects_truncated_and_keeps_formal_empty(client):
    _login(client)
    body = _upload(client, SAMPLE.read_text(encoding="utf-8"))
    assert body["ok"]
    outcome = body["outcome"]
    assert outcome["policy_code"] == "stateless_hard_reject"
    assert outcome["mmsi_trunc_reject_count"] == 2
    assert outcome["formal_written"] == 0
    assert outcome["draft_written"] == 1  # 仅合规基准帧进草稿

    formal = client.get("/api/timeline/tracks?layer=formal").json()["items"]
    undersized = [r for r in formal if int(r["mmsi"]) < 100_000_000]
    assert undersized == []


def test_job_list_carries_truncation_counter(client):
    _login(client)
    _upload(client, SAMPLE.read_text(encoding="utf-8"))
    jobs = client.get("/api/ingest/jobs").json()["items"]
    assert jobs[0]["trunc_reject_count"] == 2


def test_mmsi_probe_reports_short_field_not_green(client):
    _login(client)
    body = client.get("/api/fields/mmsi-probe").json()
    assert body["ok"] and body["sample"] == "AIS-MMS-03"
    assert body["display_green"] is False
    field = body["verdict"]["mmsi_field"]
    assert field["required_bits"] == 30
    assert field["present_bits"] < 30
    assert field["status"] == "截断"
    assert body["reject_message"]


def test_registry_exposes_mmsi_guard_row(client):
    _login(client)
    body = client.get("/api/fields/registry?limit=3").json()
    assert body["guard"]["policy_code"] == "stateless_hard_reject"
    assert body["items"][0]["field_key"] == "common_mmsi"
    assert body["items"][0]["bit_length"] == 30
    assert body["stats"]["mmsi_guard_row"] == 1


def test_decode_preview_truncated_line_is_structured_reject(client):
    _login(client)
    line = "!AIVDM,1,1,,A,169t,0*6C"
    body = client.post(
        "/api/decode/preview", data={"line": line, "strict_crc": "true"}
    ).json()
    assert body["ok"] is False
    assert body["display_green"] is False
    assert body["verdict"]["reason"] == "mmsi_trunc"


def test_cut3_registered_as_wired(client):
    _login(client)
    items = client.get("/api/bitregistry/faults").json()["items"]
    cut = [r for r in items if r["slug"] == "mmsi_trunc"][0]
    assert cut["wired"] is True
    assert cut["policy_code"] == "stateless_hard_reject"
