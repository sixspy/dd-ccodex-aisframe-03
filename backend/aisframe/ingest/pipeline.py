"""VDM 文本摄入管线。"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

from aisframe.armoring.pipeline import armor_pipeline
from aisframe.fields.decoder import decode_common, validate_ranges
from aisframe.fields.mmsi_guard import (
    POSITION_TRACK_TYPES,
    POLICY_CODE,
    POLICY_LABEL,
    inspect_frame,
    inspect_value,
    reject_message,
)
from aisframe.store.repos import IngestRepo, MessageRepo, SlotRepo, TrackRepo
from aisframe.store.sqlite_store import SqliteStore
from aisframe.timeline.slots import SlotLedger
from aisframe.timeline.tracks import TrackBook, TrackPoint
from aisframe.vdm.parser import parse_vdm_line
from aisframe.vdm.reassembler import VdmReassembler

# 单帧截断拒纳的墙钟预算（毫秒）。只做位长比对就返回，远低于此值。
REJECT_LATENCY_BUDGET_MS = 50


@dataclass
class IngestOutcome:
    job_key: str
    line_count: int
    ok_count: int
    fail_count: int
    notes: list[str]
    # 甲路径：截断拒译只累计计数，坏电文载荷不落任何层。
    mmsi_trunc_reject_count: int = 0
    payload_short_reject_count: int = 0
    mmsi_value_reject_count: int = 0
    draft_written: int = 0
    formal_written: int = 0
    policy: str = POLICY_LABEL
    policy_code: str = POLICY_CODE
    reject_latency_budget_ms: int = 0
    reject_latency_max_ms: float = 0.0
    reject_latency_dropped: int = 0

    @property
    def trunc_reject_total(self) -> int:
        return (
            self.mmsi_trunc_reject_count
            + self.payload_short_reject_count
            + self.mmsi_value_reject_count
        )


class IngestPipeline:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store
        self.reassembler = VdmReassembler()
        self.slot_ledger = SlotLedger()
        self.track_book = TrackBook()

    def run(self, operator_id: int, source_name: str, text: str, strict_crc: bool = True) -> IngestOutcome:
        ingest_repo = IngestRepo(self.store)
        msg_repo = MessageRepo(self.store)
        slot_repo = SlotRepo(self.store)
        track_repo = TrackRepo(self.store)
        job_key = ingest_repo.create_job(operator_id, source_name)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        ok_count = 0
        fail_count = 0
        notes: list[str] = []
        counters = {
            "mmsi_trunc": 0,
            "payload_short": 0,
            "mmsi_value": 0,
            "draft": 0,
            "formal": 0,
            "reject_ms": 0.0,
            "reject_dropped": 0,
        }
        for raw_line in lines:
            try:
                accepted = self._process_line(
                    raw_line,
                    job_key=job_key,
                    strict_crc=strict_crc,
                    msg_repo=msg_repo,
                    slot_repo=slot_repo,
                    track_repo=track_repo,
                    notes=notes,
                    counters=counters,
                )
            except Exception as exc:  # 单行畸形不得掀翻整个作业进程
                accepted = False
                notes.append(f"行处理异常硬拒: {type(exc).__name__}")
            if accepted:
                ok_count += 1
            else:
                fail_count += 1
        ingest_repo.finish_job(
            job_key,
            len(lines),
            ok_count,
            fail_count,
            trunc_reject_count=(
                counters["mmsi_trunc"] + counters["payload_short"] + counters["mmsi_value"]
            ),
        )
        return IngestOutcome(
            job_key=job_key,
            line_count=len(lines),
            ok_count=ok_count,
            fail_count=fail_count,
            notes=notes[:20],
            mmsi_trunc_reject_count=counters["mmsi_trunc"],
            payload_short_reject_count=counters["payload_short"],
            mmsi_value_reject_count=counters["mmsi_value"],
            draft_written=counters["draft"],
            formal_written=counters["formal"],
            reject_latency_budget_ms=REJECT_LATENCY_BUDGET_MS,
            reject_latency_max_ms=round(counters["reject_ms"], 3),
            reject_latency_dropped=counters["reject_dropped"],
        )

    def _process_line(
        self,
        raw_line: str,
        *,
        job_key: str,
        strict_crc: bool,
        msg_repo: MessageRepo,
        slot_repo: SlotRepo,
        track_repo: TrackRepo,
        notes: list[str],
        counters: dict[str, int],
    ) -> bool:
        line_started = time.perf_counter()
        parsed = parse_vdm_line(raw_line)
        if parsed is None:
            notes.append(f"无法解析行: {raw_line[:40]}")
            return False
        frag_crc = armor_pipeline(raw_line, parsed.payload, strict_crc=strict_crc)
        if not frag_crc.ok:
            notes.append(frag_crc.message)
            return False
        report = self.reassembler.ingest(parsed)
        if not report.ok:
            if report.message.startswith("等待分片"):
                notes.append(report.message)
                return False
            notes.append(report.message)
            return False
        armor = armor_pipeline(raw_line, report.armored, strict_crc=False)
        if not armor.ok:
            notes.append(armor.message)
            return False

        # ---- 切口 03 闸门：拼装完成即做 MMSI 三十比特位长判定 ----
        prefix = decode_common_prefix(armor.payload)
        msg_type = prefix.get("message_type")
        verdict = inspect_frame(report.armored, report.fill_bits, msg_type)
        if not verdict["ok"]:
            counters["mmsi_trunc" if verdict["reason"] == "mmsi_trunc" else "payload_short"] += 1
            notes.append(reject_message(verdict))
            # 从入行到拒纳返回的整条墙钟，而非只计登记动作。
            elapsed_ms = (time.perf_counter() - line_started) * 1000.0
            counters["reject_ms"] = max(counters["reject_ms"], elapsed_ms)
            if elapsed_ms > REJECT_LATENCY_BUDGET_MS:
                counters["reject_dropped"] += 1
            # 无状态硬拒：解题册、时隙簿、草稿廊、正式册全部零写。
            return False

        decoded = decode_common(armor.payload)
        value_ok, value_msg = inspect_value(decoded.get("message_type"), decoded.get("mmsi"))
        if not value_ok:
            counters["mmsi_value"] += 1
            notes.append(value_msg)
            return False

        issues = validate_ranges(decoded, strict=strict_crc)
        status = "ok" if not issues else "warn"
        if issues:
            notes.extend(issues)
        msg_repo.insert_message(
            job_key,
            report.seq_key,
            parsed.channel,
            decoded.get("message_type"),
            decoded.get("mmsi"),
            armor.payload,
            decoded,
            status,
        )

        # 只有船舶位置报告类型才派生时隙与航迹点；其余消息仅入解题册。
        if int(decoded.get("message_type") or 0) not in POSITION_TRACK_TYPES:
            return True

        # 用稳定摘要代替进程内 hash()，避免不同进程/重启后时隙漂移。
        epoch_second = int(hashlib.sha1(report.seq_key.encode("utf-8")).hexdigest(), 16) % 86400
        mmsi = int(decoded.get("mmsi") or 0)
        mt = int(decoded.get("message_type") or 0)
        claimed, slot_msg = self.slot_ledger.claim(epoch_second, parsed.channel, mmsi, mt)
        slot_repo.upsert(
            f"{epoch_second}:{parsed.channel}",
            mmsi,
            mt,
            "occupied" if claimed else "overlap",
        )
        if not claimed:
            notes.append(slot_msg)
        point = TrackPoint(
            mmsi=mmsi,
            latitude=decoded.get("latitude"),
            longitude=decoded.get("longitude"),
            sog_knots=decoded.get("sog_knots"),
            cog_deg=decoded.get("cog_deg"),
            layer="draft",
            utc_label=f"slot-{epoch_second}",
        )
        self.track_book.append_draft(point)
        track_repo.insert_point(
            mmsi,
            "draft",
            point.latitude,
            point.longitude,
            point.sog_knots,
            point.cog_deg,
            point.utc_label,
        )
        counters["draft"] += 1
        return True


def decode_common_prefix(payload: bytes) -> dict:
    """只读最前 8 比特得到消息类型，任何长度不足都返回空判定。"""
    if len(payload) < 1:
        return {}
    msg_type = payload[0] >> 2
    return {"message_type": msg_type}
