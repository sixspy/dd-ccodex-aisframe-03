"""切口 03 · 船舶 MMSI 比特截断 · 甲路径“无状态硬拒”动态验证。

验证面（缺一即判未成）：
  1. 标识位长面：三十比特场不足即判截断，页面不得渲染为齐套。
  2. 时隙航迹面：正式航迹册零增，草稿廊不存坏电文载荷。
  3. 比特场登记面：登记表把 MMSI 行标注为三十位固定宽度 + 截断即硬拒。
第二目标：截断报文集中轰炸时进程零崩溃、墙钟拒纳尾延迟在预算内。
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from aisframe.armoring.nmea_crc import checksum_body
from aisframe.armoring.six_bit import encode_payload
from aisframe.fields.decoder import decode_common
from aisframe.fields.mmsi_guard import (
    MMSI_BIT_END,
    MMSI_BIT_LENGTH,
    MIN_VESSEL_MMSI,
    POLICY_CODE,
    REJECT_KIND_MMSI_TRUNC,
    inspect_frame,
)
from aisframe.ingest.pipeline import REJECT_LATENCY_BUDGET_MS, IngestPipeline

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "ais_mms_03.txt"


def _bits_to_bytes(bits: list[int]) -> bytes:
    out = bytearray()
    for i in range(0, len(bits) - len(bits) % 8, 8):
        byte = 0
        for bit in bits[i : i + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return bytes(out)


def _frame(mmsi: int, msg_type: int = 1, total_bits: int = 168) -> str:
    bits: list[int] = []

    def put(value: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((value >> shift) & 1)

    put(msg_type, 6)
    put(0, 2)
    put(mmsi, 30)
    while len(bits) % 8:
        bits.append(0)
    while len(bits) < total_bits:
        bits.append(0)
    return encode_payload(_bits_to_bytes(bits))


def _vdm(armored: str, channel: str = "A", fill: int = 0) -> str:
    body = f"AIVDM,1,1,,{channel},{armored},{fill}"
    return f"!{body}*{checksum_body('!' + body + '*00')}"


def _truncated(mmsi: int = 413076190, keep_chars: int = 4, channel: str = "A") -> str:
    return _vdm(_frame(mmsi)[:keep_chars], channel=channel)


GOOD_LINE = _vdm(_frame(413076190))
TRUNC_LINE = _truncated()


def _store(tmp_path) -> object:
    from aisframe.store.bootstrap import bootstrap_store
    from aisframe.store.sqlite_store import SqliteStore

    store = SqliteStore(tmp_path / "aisframe.sqlite")
    bootstrap_store(store)
    return store


def _count(db_path: Path, sql: str, params: tuple = ()) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        return int(conn.execute(sql, params).fetchone()[0])
    finally:
        conn.close()


# ---------------------------------------------------------------- 标识位长面


def test_mmsi_field_is_thirty_bits_and_truncation_detected():
    verdict = inspect_frame(_frame(413076190)[:4], 0, 1)
    assert verdict["ok"] is False
    assert verdict["reason"] == REJECT_KIND_MMSI_TRUNC
    field = verdict["mmsi_field"]
    assert field["required_bits"] == MMSI_BIT_LENGTH == 30
    assert field["bit_start"] == 8 and field["bit_end"] == MMSI_BIT_END == 38
    assert field["present_bits"] < MMSI_BIT_LENGTH
    assert field["shortfall_bits"] > 0
    assert field["status"] == "截断"


def test_compliant_frame_passes_bit_guard():
    verdict = inspect_frame(_frame(413076190), 0, 1)
    assert verdict["ok"] is True
    assert verdict["reason"] is None
    assert verdict["mmsi_field"]["present_bits"] == 30


def test_low_numeric_mmsi_is_not_rendered_compliant():
    """三十比特位宽足够但数值只有 8 位：同样不得当齐套合规标识。"""
    from aisframe.fields.mmsi_guard import inspect_value

    ok, msg = inspect_value(1, 12345678)
    assert ok is False
    assert "MMSI" in msg


# ---------------------------------------------------------------- 时隙航迹面


def test_truncated_frame_never_reaches_draft_or_formal(tmp_path):
    store = _store(tmp_path)
    pipeline = IngestPipeline(store)
    outcome = pipeline.run(1, "AIS-MMS-03", TRUNC_LINE)
    db = Path(store.path)
    assert outcome.mmsi_trunc_reject_count == 1
    assert outcome.trunc_reject_total == 1
    assert outcome.draft_written == 0
    assert outcome.formal_written == 0
    assert outcome.policy_code == POLICY_CODE
    # 正式/草稿航迹零增，解题册也不收坏字节载荷
    assert _count(db, "SELECT COUNT(*) FROM track_points WHERE layer='formal'") == 1
    assert _count(db, "SELECT COUNT(*) FROM track_points WHERE layer='draft'") == 1
    assert _count(db, "SELECT COUNT(*) FROM vdm_messages WHERE mmsi<?", (MIN_VESSEL_MMSI,)) == 0
    assert _count(db, "SELECT COUNT(*) FROM slot_rows WHERE mmsi<?", (MIN_VESSEL_MMSI,)) == 0


def test_truncated_payload_not_retained_in_draft_lane(tmp_path):
    """草稿廊（assembly_drafts 与 track_points draft）不留坏电文载荷。"""
    store = _store(tmp_path)
    pipeline = IngestPipeline(store)
    pipeline.run(1, "AIS-MMS-03", TRUNC_LINE)
    db = Path(store.path)
    assert _count(db, "SELECT COUNT(*) FROM assembly_drafts") == 0
    assert _count(db, "SELECT COUNT(*) FROM track_points WHERE layer='draft'") == 1


def test_sample_file_mixed_lines(tmp_path):
    """样本 AIS-MMS-03：1 条合规 + 2 条截断（双信道争用副本）。"""
    store = _store(tmp_path)
    outcome = IngestPipeline(store).run(
        1, "AIS-MMS-03", SAMPLE.read_text(encoding="utf-8")
    )
    assert outcome.line_count == 3
    assert outcome.ok_count == 1
    assert outcome.fail_count == 2
    assert outcome.mmsi_trunc_reject_count == 2
    assert outcome.formal_written == 0


def test_concurrent_truncated_push_never_promotes(tmp_path):
    """争用面：两路岸台并发推送同一截断 MMSI，双方都不得升册。"""
    store = _store(tmp_path)
    db = Path(store.path)
    before_formal = _count(db, "SELECT COUNT(*) FROM track_points WHERE layer='formal'")
    results: list = []

    def push(channel: str) -> None:
        try:
            results.append(
                IngestPipeline(store).run(1, f"race-{channel}", _truncated(channel=channel))
            )
        except Exception as exc:  # 进程级崩溃也算失败
            results.append(exc)

    threads = [threading.Thread(target=push, args=(ch,)) for ch in ("A", "B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert all(not isinstance(r, Exception) for r in results), results
    assert len(results) == 2
    assert sum(r.mmsi_trunc_reject_count for r in results) == 2
    assert _count(db, "SELECT COUNT(*) FROM track_points WHERE layer='formal'") == before_formal
    assert _count(db, "SELECT COUNT(*) FROM track_points WHERE mmsi<?", (MIN_VESSEL_MMSI,)) == 0


# ---------------------------------------------------------------- 比特场登记面


def test_registry_marks_mmsi_field_as_30_bits_hard_reject():
    from aisframe.api.routes import mmsi_policy
    from aisframe.fields.field_registry_lexicon import export_flat, registry_stats

    stats = registry_stats()
    assert stats["mmsi_guard_row"] == 1
    first = export_flat(1)[0]
    assert first["field_key"] == "common_mmsi"
    assert first["bit_length"] == 30
    assert first["status"] == "截断即硬拒"
    policy = mmsi_policy()
    assert policy["policy_code"] == POLICY_CODE
    assert policy["field"]["guard"] == POLICY_CODE


# ---------------------------------------------------------------- 第二目标：轰炸与尾延迟


def test_truncation_storm_no_crash_and_latency_bounded(tmp_path):
    store = _store(tmp_path)
    pipeline = IngestPipeline(store)
    good = GOOD_LINE
    storm = "\n".join([TRUNC_LINE] * 400 + [good] + [_truncated(channel="B")] * 400)
    outcome = pipeline.run(1, "storm", storm)
    assert outcome.line_count == 801
    assert outcome.mmsi_trunc_reject_count == 800
    assert outcome.ok_count == 1
    assert outcome.formal_written == 0
    assert outcome.reject_latency_dropped == 0
    assert outcome.reject_latency_max_ms <= REJECT_LATENCY_BUDGET_MS


def test_decoder_never_crashes_on_short_payload():
    from aisframe.fields.decoder import decode_common

    for payload in (b"", b"\x00", b"\x00\x00\x00\x00"):
        with pytest.raises(ValueError):
            decode_common(payload)
