"""QR code helper for Banana2Bio IoT batch traceability and printable bottle sticker cards."""

from __future__ import annotations

import base64
import html
import io
import json
import os
from typing import Any
from urllib.parse import quote

try:
    import qrcode
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - graceful fallback
    qrcode = None
    Image = ImageDraw = ImageFont = None

try:
    import segno
except Exception:  # pragma: no cover - graceful fallback
    segno = None


def build_batch_qr_payload(
    sample: dict[str, Any],
    batch: dict[str, Any] | None,
    reading: dict[str, Any] | None,
    qc_summary: dict[str, Any],
    f_day: int | None,
) -> str:
    """Build a compact JSON traceability string encoded inside Pitch Mode QR labels."""
    src = (
        "DEMO"
        if (reading and int(reading.get("is_demo") or 0) == 1)
        else (str(reading.get("data_source") or "NONE") if reading else "NONE")
    )
    payload = {
        "app": "Banana2Bio IoT",
        "team": "Quad Core, AITAM",
        "sample_id": sample["sample_id"],
        "batch": sample["short_name"],
        "batch_id": batch["batch_id"] if batch else "UNASSIGNED",
        "crop_stage": sample["crop_growth_stage"],
        "ferm_day": f"{f_day}/12-15d" if f_day else "not_started",
        "ph": round(float(reading["ph"]), 2) if (reading and reading.get("ph") is not None) else None,
        "tds_ppm": round(float(reading["tds"])) if (reading and reading.get("tds") is not None) else None,
        "source": src,
        "qc_status": qc_summary.get("qc_status", "PENDING"),
        "valve": "LOCKED" if qc_summary.get("bottling_locked") else "UNLOCKED",
        "npk_note": "N/K-leaning, low soluble P (lab assay required)",
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def build_batch_label_url(batch_id: str, host: str | None = None) -> str:
    """Build a direct bottle-verification URL: http://<your-host>/?batch=<batch_id>."""
    raw_host = (host or os.getenv("APP_BASE_URL", "http://localhost:8501")).strip().rstrip("/")
    if not raw_host.startswith(("http://", "https://")):
        raw_host = "http://" + raw_host
    return f"{raw_host}/?batch={quote(batch_id.strip(), safe='-_.')}"


def generate_qr_svg_data_uri(
    data: str, dark: str = "#143322", light: str = "#FFFFFF", scale: int = 5
) -> str | None:
    """Return a data:image/svg+xml;base64,... URI for a crisp scannable QR code."""
    if segno is not None:
        qr = segno.make(data, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="svg", scale=scale, border=2, dark=dark, light=light)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/svg+xml;base64,{encoded}"
    png = generate_qr_png_bytes(data, dark=dark, light=light, scale=scale)
    if png:
        return f"data:image/png;base64,{base64.b64encode(png).decode('ascii')}"
    return None


def generate_qr_png_bytes(
    data: str, dark: str = "#143322", light: str = "#FFFFFF", scale: int = 6
) -> bytes | None:
    """Return PNG bytes for a scannable QR code using qrcode[pil] (fallback: segno)."""
    if qrcode is not None and Image is not None:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=max(3, int(scale)),
            border=2,
        )
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color=dark, back_color=light).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    if segno is not None:
        qr = segno.make(data, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=scale, border=2, dark=dark, light=light)
        return buf.getvalue()
    return None


def _load_font(size: int, bold: bool = False) -> Any:
    """Load a crisp TrueType font if available on Linux/Windows, else Pillow default."""
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def generate_qr_sticker_card_png(
    *,
    batch_id: str,
    stage: str,
    tested_ph: str,
    tested_tds: str,
    bottling_date: str,
    label_url: str,
    qc_status: str = "APPROVED",
    sample_name: str = "",
) -> bytes:
    """Generate a high-resolution printable bottle QR Sticker Card (PNG) using qrcode[pil]."""
    if qrcode is None or Image is None:
        raise RuntimeError("qrcode[pil] is required to generate QR Sticker Cards.")

    W, H = 900, 460
    card = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(card)

    # Outer border & green header banner
    draw.rounded_rectangle((6, 6, W - 7, H - 7), radius=22, outline="#1B5E20", width=4)
    draw.rounded_rectangle((6, 6, W - 7, 94), radius=20, fill="#1B5E20")
    draw.rectangle((6, 62, W - 7, 94), fill="#1B5E20")

    f_title = _load_font(30, bold=True)
    f_sub = _load_font(16, bold=False)
    f_badge = _load_font(18, bold=True)
    f_label = _load_font(18, bold=False)
    f_value = _load_font(22, bold=True)
    f_url = _load_font(15, bold=False)
    f_foot = _load_font(14, bold=False)

    draw.text((34, 20), "Banana2Bio IoT", fill="#FFFFFF", font=f_title)
    draw.text((34, 58), "Team Quad Core, AITAM  |  Verified Bottle Traceability Label", fill="#DCF2D8", font=f_sub)

    # APPROVED pill
    pill_text = str(qc_status).upper()
    draw.rounded_rectangle((W - 210, 26, W - 32, 70), radius=22, fill="#E8F5E9", outline="#A5D6A7", width=2)
    bbox = draw.textbbox((0, 0), pill_text, font=f_badge)
    tw = bbox[2] - bbox[0]
    draw.text((W - 121 - tw // 2, 36), pill_text, fill="#1B5E20", font=f_badge)

    # QR code on left (generated with qrcode[pil])
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(label_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#143322", back_color="#FFFFFF").convert("RGB")
    qr_size = 278
    qr_img = qr_img.resize((qr_size, qr_size), Image.Resampling.NEAREST)

    draw.rounded_rectangle((32, 118, 32 + qr_size + 16, 118 + qr_size + 16), radius=14, outline="#CFE2C9", width=2, fill="#FFFFFF")
    card.paste(qr_img, (40, 126))
    draw.text((52, 418), "Scan to verify batch record", fill="#46614D", font=f_foot)

    # Printed batch details on right (Batch ID, Stage, Tested pH, Tested TDS, Bottling Date)
    rx = 362
    rows = [
        ("Batch ID", batch_id),
        ("Stage", stage),
        ("Tested pH", tested_ph),
        ("Tested TDS", tested_tds),
        ("Bottling Date", bottling_date),
    ]
    y = 122
    for lbl, val in rows:
        draw.text((rx, y), f"{lbl}:", fill="#46614D", font=f_label)
        draw.text((rx + 150, y - 2), str(val), fill="#143322", font=f_value)
        draw.line((rx, y + 34, W - 34, y + 34), fill="#E4EDE2", width=1)
        y += 48

    if sample_name:
        draw.text((rx, 366), sample_name[:52], fill="#2E7D32", font=f_foot)

    # Direct URL line + honest NPK note
    url_short = label_url if len(label_url) <= 66 else label_url[:63] + "..."
    draw.text((rx, 392), url_short, fill="#1976D2", font=f_url)
    draw.text((rx, 418), "N/K-leaning, low soluble P — lab assay required for NPK.", fill="#6B7F70", font=f_foot)

    buf = io.BytesIO()
    card.save(buf, format="PNG")
    return buf.getvalue()


def generate_qr_sticker_card_html(
    *,
    batch_id: str,
    stage: str,
    tested_ph: str,
    tested_tds: str,
    bottling_date: str,
    label_url: str,
    qc_status: str = "APPROVED",
    sample_name: str = "",
) -> str:
    """Return a standalone printable HTML QR Sticker Card with a Print button."""
    png_bytes = generate_qr_png_bytes(label_url, dark="#143322", light="#FFFFFF", scale=6) or b""
    qr_b64 = base64.b64encode(png_bytes).decode("ascii")
    esc = html.escape
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"/>'
        '<style>'
        'body{margin:0;padding:12px;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#F6F9F5;color:#143322;}'
        '.card{max-width:680px;margin:0 auto;background:#fff;border:3px solid #1B5E20;border-radius:16px;overflow:hidden;box-shadow:0 4px 16px rgba(20,51,34,.08);}'
        '.hdr{background:#1B5E20;color:#fff;padding:12px 18px;display:flex;justify-content:space-between;align-items:center;}'
        '.pill{background:#E8F5E9;color:#1B5E20;font-weight:800;font-size:12px;padding:4px 12px;border-radius:999px;border:1px solid #A5D6A7;}'
        '.body{display:flex;gap:18px;padding:16px 18px;align-items:center;flex-wrap:wrap;}'
        '.qrbox{border:1px solid #CFE2C9;border-radius:10px;padding:6px;background:#fff;text-align:center;}'
        '.qrbox img{width:168px;height:168px;display:block;}'
        '.rows{flex:1 1 240px;font-size:14px;}'
        '.row{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid #E4EDE2;padding:6px 0;}'
        '.lbl{color:#46614D;} .val{font-weight:800;color:#143322;text-align:right;}'
        '.url{margin-top:8px;font-size:12px;color:#1976D2;word-break:break-all;}'
        '.note{font-size:11px;color:#6B7F70;margin-top:4px;}'
        '.act{max-width:680px;margin:10px auto 0;text-align:right;}'
        'button{background:#1B5E20;color:#fff;border:none;border-radius:999px;padding:8px 16px;font-weight:700;cursor:pointer;}'
        '@media print{body{background:#fff;padding:0;}.act{display:none;}.card{box-shadow:none;}}'
        '</style></head><body>'
        f'<div class="card"><div class="hdr"><div><div style="font-size:18px;font-weight:800;">Banana2Bio IoT</div>'
        '<div style="font-size:11px;color:#DCF2D8;">Team Quad Core, AITAM &middot; Verified Bottle Label</div></div>'
        f'<span class="pill">{esc(qc_status.upper())}</span></div>'
        f'<div class="body"><div class="qrbox"><img src="data:image/png;base64,{qr_b64}" alt="QR"/>'
        '<div style="font-size:10px;color:#46614D;margin-top:2px;">Scan to verify batch</div></div>'
        '<div class="rows">'
        f'<div class="row"><span class="lbl">Batch ID</span><span class="val">{esc(batch_id)}</span></div>'
        f'<div class="row"><span class="lbl">Stage</span><span class="val">{esc(stage)}</span></div>'
        f'<div class="row"><span class="lbl">Tested pH</span><span class="val">{esc(tested_ph)}</span></div>'
        f'<div class="row"><span class="lbl">Tested TDS</span><span class="val">{esc(tested_tds)}</span></div>'
        f'<div class="row"><span class="lbl">Bottling Date</span><span class="val">{esc(bottling_date)}</span></div>'
        f'{f"<div style=\"font-size:11px;color:#2E7D32;margin-top:6px;\">{esc(sample_name)}</div>" if sample_name else ""}'
        f'<div class="url">{esc(label_url)}</div>'
        '<div class="note">N/K-leaning, low soluble P &mdash; lab assay required for NPK.</div>'
        '</div></div></div>'
        '<div class="act"><button onclick="window.print()">&#128424; Print QR Sticker</button></div>'
        '</body></html>'
    )
