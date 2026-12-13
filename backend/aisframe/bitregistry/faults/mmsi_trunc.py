"""切口 03 · 比特场登记 0x5203。"""
from __future__ import annotations

CUT_ID = 3
FIELD_REG_ID = 0x5203
SLUG = 'mmsi_trunc'
TITLE = 'MMSI 比特截断'
SYMPTOM = '海上移动业务标识被截断仍升册'
H3_AXIS = '拒册 vs 截断草稿'
POLICY = '甲路径·无状态硬拒'
POLICY_CODE = 'stateless_hard_reject'


def wired() -> bool:
    return True


def policy() -> dict:
    return {
        "slug": SLUG,
        "cut_id": CUT_ID,
        "field_reg_id": FIELD_REG_ID,
        "policy": POLICY,
        "policy_code": POLICY_CODE,
        "mmsi_bit_length": 30,
        "reject_on_truncation": True,
        "draft_retains_payload": False,
    }
