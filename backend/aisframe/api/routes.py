"""应用路由。"""
from __future__ import annotations

from dataclasses import asdict

from fastapi import Depends, FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from aisframe.api.deps import get_auth, get_store, require_operator
from aisframe.api.help_text import help_bundle
from aisframe.bitregistry.narratives import cut_narratives
from aisframe.bitregistry.registry import discover_faults
from aisframe.fields.decoder import decode_common
from aisframe.fields.field_registry_lexicon import export_flat, registry_stats
from aisframe.fields.mmsi_guard import (
    POLICY_CODE,
    POLICY_LABEL,
    inspect_frame,
    mmsi_field_row,
    reject_message,
)
from aisframe.ingest.pipeline import IngestPipeline
from aisframe.ingest.validators import validate_source_name, validate_text_bulk
from aisframe.settings import SESSION_COOKIE, fixtures_dir, repo_root
from aisframe.store.repos import IngestRepo, MessageRepo, SlotRepo, TrackRepo
from aisframe.timeline.plot_policy import evaluate_plot_queue
from aisframe.timeline.tracks import TrackBook, TrackPoint
from aisframe.armoring.pipeline import armor_pipeline
from aisframe.vdm.parser import parse_vdm_line
from aisframe.vdm.reassembler import VdmReassembler


def mmsi_policy() -> dict:
    return {
        "policy": POLICY_LABEL,
        "policy_code": POLICY_CODE,
        "field": mmsi_field_row(),
        "rules": [
            "MMSI 三十比特场不足即当场无状态硬拒",
            "正式航迹册零增，草稿廊不收坏电文载荷",
            "仅累计截断拒译数，待岸台重收合规帧",
            "截断口径不与草稿留证口径混用",
        ],
    }


def _load_mmsi_03_truncated() -> dict | None:
    """从样本 AIS-MMS-03 中取第一条 MMSI 位长不足的帧。"""
    path = fixtures_dir() / "ais_mms_03.txt"
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parsed = parse_vdm_line(line)
        if parsed is None:
            continue
        verdict = inspect_frame(parsed.payload, parsed.fill_bits, None)
        if verdict["reason"] == "mmsi_trunc":
            return {
                "line": line,
                "armored": parsed.payload,
                "fill_bits": parsed.fill_bits,
            }
    return None


def create_app() -> FastAPI:
    app = FastAPI(title="AIS 帧实验室", version="0.1.0")
    static_root = repo_root() / "static"

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "aisframe"}

    @app.get("/api/help")
    def help_index():
        return {"ok": True, "items": help_bundle()}

    @app.post("/api/auth/login")
    async def login(payload: dict):
        login_name = str(payload.get("login", "")).strip()
        password = str(payload.get("password", ""))
        result = get_auth().login(login_name, password)
        if result is None:
            return {"ok": False, "message": "账号或口令错误"}
        token, profile = result
        resp = JSONResponse({"ok": True, "profile": profile})
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
        return resp

    @app.get("/api/auth/me")
    def me(profile: dict = Depends(require_operator)):
        return {"ok": True, "profile": profile}

    @app.get("/api/bitregistry/faults")
    def bitregistry_faults(profile: dict = Depends(require_operator)):
        return {"ok": True, "items": discover_faults()}

    @app.get("/api/bitregistry/narratives")
    def bitregistry_narratives(profile: dict = Depends(require_operator)):
        return {"ok": True, "items": cut_narratives()}

    @app.get("/api/fields/registry")
    def fields_registry(profile: dict = Depends(require_operator), limit: int = 40):
        return {
            "ok": True,
            "stats": registry_stats(),
            "guard": mmsi_policy(),
            "items": export_flat(limit),
        }

    @app.get("/api/fields/mmsi-policy")
    def mmsi_policy_route(profile: dict = Depends(require_operator)):
        return {"ok": True, **mmsi_policy()}

    @app.post("/api/fields/mmsi-probe")
    async def fields_mmsi_probe(
        armored: str = Form(""),
        fill_bits: int = Form(0),
        message_type: int | None = Form(None),
        profile: dict = Depends(require_operator),
    ):
        """比特场登记页对照：给定装甲串，报告 MMSI 三十比特场实有位长。"""
        verdict = inspect_frame(armored, fill_bits, message_type)
        return {
            "ok": True,
            "verdict": verdict,
            "display_green": bool(verdict["ok"]),
            "reject_message": "" if verdict["ok"] else reject_message(verdict),
        }

    @app.get("/api/fields/mmsi-probe")
    def fields_mmsi_probe_sample(profile: dict = Depends(require_operator)):
        """用样本 AIS-MMS-03 的截断帧做位长对照（无需手填装甲串）。"""
        sample = _load_mmsi_03_truncated()
        if sample is None:
            return {"ok": False, "message": "样本 AIS-MMS-03 缺失"}
        verdict = inspect_frame(sample["armored"], sample["fill_bits"], 1)
        return {
            "ok": True,
            "sample": "AIS-MMS-03",
            "line": sample["line"],
            "verdict": verdict,
            "display_green": bool(verdict["ok"]),
            "reject_message": "" if verdict["ok"] else reject_message(verdict),
        }

    @app.get("/api/ingest/jobs")
    def ingest_jobs(profile: dict = Depends(require_operator)):
        rows = IngestRepo(get_store()).list_recent()
        return {"ok": True, "items": rows}

    @app.get("/api/ingest/jobs/{job_key}")
    def ingest_job(job_key: str, profile: dict = Depends(require_operator)):
        detail = IngestRepo(get_store()).job_detail(job_key)
        if detail is None:
            return {"ok": False, "message": "作业不存在"}
        return {"ok": True, "job": detail}

    @app.post("/api/ingest/upload")
    async def ingest_upload(
        source_name: str = Form(...),
        strict_crc: bool = Form(True),
        file: UploadFile = File(...),
        profile: dict = Depends(require_operator),
    ):
        raw = await file.read()
        text = raw.decode("utf-8", errors="replace")
        ok_bulk, bulk_msg = validate_text_bulk(text)
        if not ok_bulk:
            return {"ok": False, "message": bulk_msg}
        ok_name, name_or_msg = validate_source_name(source_name)
        if not ok_name:
            return {"ok": False, "message": name_or_msg}
        outcome = IngestPipeline(get_store()).run(
            int(profile["id"]), name_or_msg, text, strict_crc=strict_crc
        )
        return {"ok": True, "outcome": asdict(outcome)}

    @app.post("/api/decode/preview")
    async def decode_preview(
        line: str = Form(""),
        strict_crc: bool = Form(True),
        profile: dict = Depends(require_operator),
    ):
        parsed = parse_vdm_line(line)
        if parsed is None:
            return {"ok": False, "message": "无法解析 VDM 行"}
        armor = armor_pipeline(line, parsed.payload, strict_crc=strict_crc)
        if not armor.ok:
            return {"ok": False, "message": armor.message}
        # 单行预览同样走甲路径闸门，截断帧结构化硬拒而非抛异常。
        verdict = inspect_frame(parsed.payload, parsed.fill_bits, None)
        if not verdict["ok"]:
            return {
                "ok": False,
                "message": reject_message(verdict),
                "verdict": verdict,
                "display_green": False,
            }
        try:
            decoded = decode_common(armor.payload)
        except ValueError as exc:
            return {"ok": False, "message": str(exc), "display_green": False}
        return {"ok": True, "decoded": decoded, "fill_report": armor.fill_report,
                "verdict": verdict, "display_green": True}

    @app.post("/api/vdm/reassemble-demo")
    async def reassemble_demo(
        text: str = Form(...),
        profile: dict = Depends(require_operator),
    ):
        engine = VdmReassembler()
        reports = []
        for raw in text.splitlines():
            parsed = parse_vdm_line(raw)
            if parsed is None:
                continue
            reports.append(asdict(engine.ingest(parsed)))
        return {"ok": True, "reports": reports, "pending": engine.pending_keys()}

    @app.get("/api/timeline/slots")
    def timeline_slots(profile: dict = Depends(require_operator)):
        rows = SlotRepo(get_store()).list_all()
        return {"ok": True, "items": rows}

    @app.get("/api/timeline/tracks")
    def timeline_tracks(layer: str = "draft", profile: dict = Depends(require_operator)):
        rows = TrackRepo(get_store()).list_by_layer(layer)
        return {"ok": True, "items": rows}

    @app.get("/api/messages/recent")
    def messages_recent(profile: dict = Depends(require_operator)):
        rows = MessageRepo(get_store()).list_recent()
        return {"ok": True, "items": rows}

    @app.get("/api/plot/board")
    def plot_board(profile: dict = Depends(require_operator)):
        book = TrackBook()
        for row in TrackRepo(get_store()).list_by_layer("formal", limit=200):
            book.formal.setdefault(int(row["mmsi"]), []).append(
                TrackPoint(
                    int(row["mmsi"]),
                    row.get("latitude"),
                    row.get("longitude"),
                    row.get("sog_knots"),
                    row.get("cog_deg"),
                    "formal",
                    str(row.get("utc_label", "")),
                )
            )
        for row in TrackRepo(get_store()).list_by_layer("draft", limit=200):
            book.draft.setdefault(int(row["mmsi"]), []).append(
                TrackPoint(
                    int(row["mmsi"]),
                    row.get("latitude"),
                    row.get("longitude"),
                    row.get("sog_knots"),
                    row.get("cog_deg"),
                    "draft",
                    str(row.get("utc_label", "")),
                )
            )
        candidates = book.plot_candidates()
        policy = evaluate_plot_queue(candidates)
        return {"ok": True, "policy": policy, "items": candidates}

    app.mount("/assets", StaticFiles(directory=str(static_root / "assets")), name="assets")

    @app.get("/")
    def index_page():
        return FileResponse(static_root / "index.html")

    return app