"""Reusable Streamlit UI block for APPROVED batch QR Bottle Sticker Cards."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import streamlit as st

from database.db import set_batch_qc_status
from utils.helpers import fmt_val
from utils.qr_helper import (
    build_batch_label_url,
    generate_qr_sticker_card_html,
    generate_qr_sticker_card_png,
)


def render_bottle_qr_label_section(
    sample: dict[str, Any],
    active_batch: dict[str, Any] | None,
    latest_reading: dict[str, Any] | None,
    qc_summary: dict[str, Any],
    *,
    key_prefix: str = "qr",
    show_approval_controls: bool = True,
) -> None:
    """Render approval status controls and printable QR Sticker Card when APPROVED."""
    st.markdown("### 🏷️ QR Code Bottle Label Generator")
    qc_status = str(qc_summary.get("qc_status") or "PENDING").upper()
    is_locked = bool(qc_summary.get("bottling_locked"))
    reject_tags = qc_summary.get("reject_tags") or []

    if show_approval_controls:
        if not active_batch:
            st.info("Create a fermentation batch in **Sample Management** before approving a bottle label.")
        else:
            b_id = active_batch["batch_id"]
            a1, a2, a3 = st.columns([1.4, 1.1, 1.1])
            approve_disabled = (qc_status == "REJECTED") or bool(reject_tags)
            if a1.button(
                "✅ Mark Batch APPROVED",
                type="primary" if qc_status != "APPROVED" else "secondary",
                disabled=approve_disabled,
                width="stretch",
                key=f"{key_prefix}_approve_{sample['sample_id']}",
                help="Blocked automatically if any Auto-Reject QC tag exists.",
            ):
                ok, msg = set_batch_qc_status(b_id, "APPROVED", reason="Approved for bottling & QR label", bottling_date=date.today().isoformat())
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
            if a2.button(
                "⏸ Put on HOLD",
                disabled=(qc_status == "REJECTED"),
                width="stretch",
                key=f"{key_prefix}_hold_{sample['sample_id']}",
            ):
                ok, msg = set_batch_qc_status(b_id, "HOLD", reason="Placed on HOLD pending lab/visual review")
                if ok:
                    st.warning(msg)
                    st.rerun()
            if a3.button(
                "↺ Set SAFE_ACTIVE",
                disabled=approve_disabled or qc_status == "SAFE_ACTIVE",
                width="stretch",
                key=f"{key_prefix}_active_{sample['sample_id']}",
            ):
                ok, msg = set_batch_qc_status(b_id, "SAFE_ACTIVE", reason="")
                if ok:
                    st.info(msg)
                    st.rerun()

    if qc_status != "APPROVED":
        if qc_status == "REJECTED" or reject_tags:
            st.error(
                f"⛔ **Bottle Label LOCKED — `qc_status = REJECTED`.** "
                f"{qc_summary.get('qc_reason') or 'Auto-Reject QC tag logged.'} "
                "QR Sticker Cards cannot be issued for rejected batches."
            )
        elif qc_status == "HOLD" or is_locked:
            st.warning(
                "⏸ **Bottle Label LOCKED — `qc_status = HOLD`.** "
                "Resolve the hold review and mark the batch **`APPROVED`** to unlock the QR Sticker Card."
            )
        else:
            st.info(
                f"Current QC status: **`{qc_status}`**. "
                "A downloadable / printable **QR Sticker Card** unlocks automatically once this batch reaches **`APPROVED`**."
            )
        return

    # Batch is APPROVED -> render customizable host, Batch ID, Bottling Date & Sticker Card
    default_host = os.getenv("APP_BASE_URL", "http://localhost:8501")
    default_bid = active_batch["batch_id"] if active_batch else f"{sample['short_name'].replace('Batch ', '').replace('–', '-')}-001"
    saved_bdate = str(qc_summary.get("bottling_date") or (active_batch.get("bottling_date") if active_batch else "") or "").strip()
    try:
        default_bdate = date.fromisoformat(saved_bdate[:10]) if saved_bdate else date.today()
    except Exception:
        default_bdate = date.today()

    c1, c2, c3 = st.columns([1.6, 1.1, 1.0])
    host_val = c1.text_input(
        "Label Host URL (`http://<your-host>`)",
        value=default_host,
        key=f"{key_prefix}_host_{sample['sample_id']}",
        help="Used to build the scannable QR link: http://<your-host>/?batch=<Batch ID>",
    )
    bid_val = c2.text_input(
        "Printed Batch ID",
        value=default_bid,
        key=f"{key_prefix}_bid_{sample['sample_id']}",
    )
    bdate_val = c3.date_input(
        "Bottling Date",
        value=default_bdate,
        key=f"{key_prefix}_bdate_{sample['sample_id']}",
    )

    label_url = build_batch_label_url(bid_val, host=host_val)
    tested_ph = fmt_val(latest_reading["ph"] if latest_reading else None, 2)
    tested_tds = fmt_val(latest_reading["tds"] if latest_reading else None, 0, " ppm")
    bdate_str = bdate_val.isoformat()

    card_png = generate_qr_sticker_card_png(
        batch_id=bid_val.strip() or default_bid,
        stage=sample["crop_growth_stage"],
        tested_ph=tested_ph,
        tested_tds=tested_tds,
        bottling_date=bdate_str,
        label_url=label_url,
        qc_status="APPROVED",
        sample_name=sample["name"],
    )
    card_html = generate_qr_sticker_card_html(
        batch_id=bid_val.strip() or default_bid,
        stage=sample["crop_growth_stage"],
        tested_ph=tested_ph,
        tested_tds=tested_tds,
        bottling_date=bdate_str,
        label_url=label_url,
        qc_status="APPROVED",
        sample_name=sample["name"],
    )

    st.image(card_png, caption=f"Encoded URL: {label_url}", width="stretch")

    dl1, dl2 = st.columns(2)
    safe_bid = (bid_val.strip() or sample["sample_id"]).replace(" ", "_")
    dl1.download_button(
        "⬇️ Download QR Sticker Card (PNG)",
        data=card_png,
        file_name=f"Banana2Bio_QR_Label_{safe_bid}.png",
        mime="image/png",
        type="primary",
        width="stretch",
        key=f"{key_prefix}_dl_png_{sample['sample_id']}",
    )
    dl2.download_button(
        "🖨️ Download Printable Sticker (HTML)",
        data=card_html.encode("utf-8"),
        file_name=f"Banana2Bio_QR_Label_{safe_bid}.html",
        mime="text/html",
        width="stretch",
        key=f"{key_prefix}_dl_html_{sample['sample_id']}",
    )
