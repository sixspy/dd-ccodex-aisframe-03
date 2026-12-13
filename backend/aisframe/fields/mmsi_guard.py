"""船舶 MMSI 比特场闸门（切口 03 · 比特场登记 0x5203）。

选定口径：**甲路径 · 无状态硬拒**。

MMSI 三十比特场被截断的畸形 AIS 电文一律当场硬拒：
不落解码册、不占时隙、不进航迹草稿层、更不进正式航迹册；
草稿廊不保留坏电文载荷，只累计截断拒译数，待岸台重收合规帧。
乙路径（把截断字节留证进草稿廊独立版本再派生修订帧）不启用，
两路口径不得混用。

本模块只做纯函数判定，不读写任何存储，因此并发推送同一截断报文时
双方都走同一条无状态拒纳分支，不存在“谁先写谁升册”的竞态。
"""
from __future__ import annotations

# 消息类型(6) + 重复标识(2) 之后才是 MMSI 三十比特场。
MMSI_BIT_START = 8
MMSI_BIT_LENGTH = 30
MMSI_BIT_END = MMSI_BIT_START + MMSI_BIT_LENGTH  # 38

MIN_VESSEL_MMSI = 100_000_000
MAX_MMSI = 999_999_999

# 只有船舶位置报告类型会派生航迹点；基站/静态/助航消息不占船位航迹。
POSITION_TRACK_TYPES = frozenset({1, 2, 3, 18, 19})

# 会按船舶 MMSI 约束的类型（基站 4、助航 21 另有编号口径，不在此列）。
VESSEL_TYPES = frozenset({1, 2, 3, 5, 18, 19, 24})

# 解码器完整展开消息体所需的最小比特数（不足即载荷截断，不得硬解）。
MIN_TYPE_BITS: dict[int, int] = {
    1: 137,
    2: 137,
    3: 137,
    4: 137,
    5: 422,
    18: 116,
    19: 116,
}

REJECT_KIND_MMSI_TRUNC = "mmsi_trunc"
REJECT_KIND_MMSI_VALUE = "mmsi_value"
REJECT_KIND_PAYLOAD_SHORT = "payload_short"

POLICY_LABEL = "甲路径·无状态硬拒"
POLICY_CODE = "stateless_hard_reject"


def meaningful_bits(sixbit_chars: int, fill_bits: int) -> int:
    """装甲串实际承载的比特数：六比特字符数扣掉尾部声明填充。"""
    return max(0, 6 * int(sixbit_chars) - int(fill_bits))


def aligned_bits(sixbit_chars: int, fill_bits: int) -> int:
    """字节对齐后可被比特抽取器读取的比特数（余位被装甲还原丢弃）。"""
    bits = meaningful_bits(sixbit_chars, fill_bits)
    return (bits // 8) * 8


def armored_char_count(armored: str) -> int:
    return sum(1 for ch in armored if ch != ",")


def present_mmsi_bits(present_bits: int) -> int:
    return max(0, min(MMSI_BIT_LENGTH, int(present_bits) - MMSI_BIT_START))


def inspect_mmsi_bits(present_bits: int) -> dict:
    """标识位长面：三十比特场是否完整。纯函数，无状态。"""
    ok = int(present_bits) >= MMSI_BIT_END
    return {
        "field": "mmsi",
        "bit_start": MMSI_BIT_START,
        "bit_end": MMSI_BIT_END,
        "required_bits": MMSI_BIT_LENGTH,
        "present_bits": present_mmsi_bits(present_bits),
        "available_bits": max(0, int(present_bits)),
        "status": "完整" if ok else "截断",
        "shortfall_bits": max(0, MMSI_BIT_END - int(present_bits)),
        "ok": ok,
    }


def is_plausible_vessel_mmsi(value: int | None) -> bool:
    if value is None:
        return False
    try:
        number = int(value)
    except (TypeError, ValueError):
        return False
    return MIN_VESSEL_MMSI <= number <= MAX_MMSI


def inspect_frame(armored: str, fill_bits: int, message_type: int | None = None) -> dict:
    """对一帧（已拼装）装甲串给出标识位长判定，供管线在落库前调用。"""
    chars = armored_char_count(armored)
    raw_bits = meaningful_bits(chars, int(fill_bits))
    bits = aligned_bits(chars, int(fill_bits))
    field = inspect_mmsi_bits(bits)
    verdict: dict = {
        "sixbit_chars": chars,
        "fill_bits": int(fill_bits),
        "payload_bits": raw_bits,
        "extractable_bits": bits,
        "mmsi_field": field,
        "ok": bool(field["ok"]),
        "reason": None,
        "detail": "MMSI 三十比特场完整" if field["ok"] else "MMSI 比特场截断",
    }
    if not field["ok"]:
        verdict["reason"] = REJECT_KIND_MMSI_TRUNC
        return verdict
    if message_type is not None:
        need = MIN_TYPE_BITS.get(int(message_type))
        if need is not None and bits < need:
            verdict["ok"] = False
            verdict["reason"] = REJECT_KIND_PAYLOAD_SHORT
            verdict["detail"] = (
                f"载荷截断：类型 {int(message_type)} 需 {need} 比特，实有 {bits} 比特"
            )
    return verdict


def inspect_value(message_type: int | None, mmsi: int | None) -> tuple[bool, str]:
    """标识数值面：船舶类消息的 MMSI 是否落在合法九位区间。"""
    try:
        mt = int(message_type) if message_type is not None else -1
    except (TypeError, ValueError):
        mt = -1
    if mt not in VESSEL_TYPES:
        return True, ""
    if is_plausible_vessel_mmsi(mmsi):
        return True, ""
    return False, f"MMSI 短标识不合规（数值 {mmsi}），不得升册"


def reject_message(verdict: dict) -> str:
    field = verdict.get("mmsi_field", {})
    if verdict.get("reason") == REJECT_KIND_PAYLOAD_SHORT:
        return f"载荷截断硬拒：{verdict.get('detail', '')}"
    return (
        "MMSI 比特场截断硬拒：登记 30 位，实有 "
        f"{field.get('present_bits', 0)} 位（缺 {field.get('shortfall_bits', 0)} 位），"
        "未入册待重收合规帧"
    )


def mmsi_field_row() -> dict:
    """比特场登记栏里的船舶 MMSI 行（三十比特固定宽度）。"""
    return {
        "field_key": "common_mmsi",
        "message_type": None,
        "slot_index": None,
        "bit_start": MMSI_BIT_START,
        "bit_length": MMSI_BIT_LENGTH,
        "registry_band": 0x5203,
        "label_cn": "船舶水上移动业务标识",
        "unit": "无量纲",
        "signed": False,
        "scale": 1,
        "status": "截断即硬拒",
        "guard": POLICY_CODE,
        "doc": (
            "MMSI 固定占第 8 至 38 比特；不足三十位即判截断，"
            f"按{POLICY_LABEL}处理，不得渲染为字段齐套。"
        ),
    }
