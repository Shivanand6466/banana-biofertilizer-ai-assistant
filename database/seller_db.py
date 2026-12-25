"""Seller-Only Production Dashboard SQLite schema & CRUD helpers.

Manages the complete end-to-end village-unit seller pipeline:
1. Raw Material Procurement (source farm, distance km, waste kg, ₹ cost)
2. Consumables Inventory (jaggery, wood ash, bottles, caps, QR sticker rolls)
3. Production Drums (50 L / 100 L / 200 L+ scaled submerged aqueous batches)
4. Daily Submerged-Fermentation Task Checklist
5. Bottling Yield Runs (drum L -> strained L -> bottle counts + loss % + expiry)
6. Rejected-Batch Disposal & Cost Loss Log
7. Buyer Orders & Sales Ledger (revenue, paid/pending, ₹/L profit calculation)

No fabricated sales, revenue, or profit numbers are ever seeded automatically.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from database.db import get_connection, utc_or_local_now_iso

SELLER_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS raw_procurement (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    procured_date TEXT NOT NULL,
    supplier_name TEXT NOT NULL,
    distance_km REAL DEFAULT 0.0,
    material_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL DEFAULT 'kg',
    total_cost_inr REAL NOT NULL DEFAULT 0.0,
    batch_id TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consumables_stock (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_name TEXT UNIQUE NOT NULL,
    category TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 0.0,
    unit TEXT NOT NULL,
    low_threshold REAL NOT NULL DEFAULT 0.0,
    unit_cost_inr REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS production_drums (
    drum_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    volume_l REAL NOT NULL,
    baseline_water_tds REAL,
    start_date TEXT NOT NULL,
    target_days INTEGER NOT NULL DEFAULT 14,
    status TEXT NOT NULL DEFAULT 'FERMENTING'
        CHECK (status IN ('FERMENTING', 'READY_TO_STRAIN', 'BOTTLED', 'REJECTED')),
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS daily_fermentation_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    drum_id TEXT NOT NULL,
    task_date TEXT NOT NULL,
    stirred INTEGER NOT NULL DEFAULT 0,
    solids_submerged INTEGER NOT NULL DEFAULT 0,
    kahm_skimmed INTEGER NOT NULL DEFAULT 0,
    vent_checked INTEGER NOT NULL DEFAULT 0,
    operator_note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(drum_id, task_date),
    FOREIGN KEY (drum_id) REFERENCES production_drums(drum_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bottling_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bottling_date TEXT NOT NULL,
    drum_id TEXT DEFAULT '',
    batch_id TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    drum_volume_l REAL NOT NULL,
    strained_l REAL NOT NULL,
    loss_l REAL NOT NULL,
    loss_pct REAL NOT NULL,
    bottles_500ml INTEGER NOT NULL DEFAULT 0,
    bottles_1l INTEGER NOT NULL DEFAULT 0,
    bottles_5l INTEGER NOT NULL DEFAULT 0,
    best_before_date TEXT NOT NULL,
    production_cost_inr REAL NOT NULL DEFAULT 0.0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS rejected_disposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    disposal_date TEXT NOT NULL,
    drum_id TEXT DEFAULT '',
    batch_id TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    litres_lost REAL NOT NULL DEFAULT 0.0,
    cost_loss_inr REAL NOT NULL DEFAULT 0.0,
    disposal_method TEXT DEFAULT 'Composted safely / neutralized',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS buyer_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_date TEXT NOT NULL,
    buyer_name TEXT NOT NULL,
    village TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    crop TEXT DEFAULT 'Banana',
    sample_id TEXT NOT NULL,
    batch_id TEXT DEFAULT '',
    bottle_size TEXT NOT NULL CHECK (bottle_size IN ('500 mL', '1 L', '5 L')),
    quantity_bottles INTEGER NOT NULL,
    litres_total REAL NOT NULL,
    unit_price_inr REAL NOT NULL,
    total_amount_inr REAL NOT NULL,
    payment_status TEXT NOT NULL DEFAULT 'Paid' CHECK (payment_status IN ('Paid', 'Pending')),
    payment_mode TEXT NOT NULL DEFAULT 'UPI' CHECK (payment_mode IN ('UPI', 'Cash', 'Credit', 'Bank Transfer')),
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
);
"""

# Starter empty consumable rows (qty=0, honest — seller enters actual stock)
DEFAULT_CONSUMABLES = [
    ("Jaggery", "Raw Material", 0.0, "kg", 5.0, 55.0),
    ("Clean Wood Ash", "Raw Material", 0.0, "kg", 1.0, 0.0),
    ("Bottles (500 mL)", "Packaging", 0.0, "pcs", 20.0, 10.0),
    ("Bottles (1 L)", "Packaging", 0.0, "pcs", 20.0, 14.0),
    ("Cans (5 L)", "Packaging", 0.0, "pcs", 10.0, 45.0),
    ("Caps & Seals", "Packaging", 0.0, "pcs", 30.0, 3.0),
    ("QR Sticker Labels", "Packaging", 0.0, "pcs", 30.0, 2.0),
]

BOTTLE_LITRES = {"500 mL": 0.5, "1 L": 1.0, "5 L": 5.0}


def ensure_seller_tables() -> None:
    """Create seller operational tables idempotently (no fake sales/cost data)."""
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.executescript(SELLER_SCHEMA_SQL)
        for name, cat, qty, unit, low_thr, ucost in DEFAULT_CONSUMABLES:
            conn.execute(
                """
                INSERT OR IGNORE INTO consumables_stock
                    (item_name, category, quantity, unit, low_threshold, unit_cost_inr, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, cat, qty, unit, low_thr, ucost, now),
            )


def _df(query: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    with get_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


# --- 1. Raw Material Procurement ---
def add_procurement(
    procured_date: str,
    supplier_name: str,
    distance_km: float,
    material_type: str,
    quantity: float,
    unit: str,
    total_cost_inr: float,
    batch_id: str = "",
    notes: str = "",
) -> int:
    if not supplier_name.strip():
        raise ValueError("Supplier / farm name is required.")
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    if total_cost_inr < 0:
        raise ValueError("Cost cannot be negative.")
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO raw_procurement
                (procured_date, supplier_name, distance_km, material_type, quantity, unit, total_cost_inr, batch_id, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (procured_date, supplier_name.strip(), float(distance_km), material_type.strip(),
             float(quantity), unit.strip(), float(total_cost_inr), batch_id.strip(), notes.strip(), now),
        )
        return int(cur.lastrowid)


def get_procurement_df() -> pd.DataFrame:
    return _df("SELECT * FROM raw_procurement ORDER BY procured_date DESC, id DESC")


def delete_procurement(row_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM raw_procurement WHERE id = ?", (int(row_id),))


# --- 2. Consumables Inventory ---
def get_consumables_df() -> pd.DataFrame:
    return _df("SELECT * FROM consumables_stock ORDER BY category, item_name")


def update_consumable(item_name: str, quantity: float, low_threshold: float, unit_cost_inr: float) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE consumables_stock
            SET quantity = ?, low_threshold = ?, unit_cost_inr = ?, updated_at = ?
            WHERE item_name = ?
            """,
            (max(0.0, float(quantity)), max(0.0, float(low_threshold)), max(0.0, float(unit_cost_inr)), now, item_name),
        )


def _decrement_consumable(conn: Any, item_name: str, delta: float) -> None:
    if delta <= 0:
        return
    conn.execute(
        "UPDATE consumables_stock SET quantity = MAX(0.0, quantity - ?), updated_at = ? WHERE item_name = ?",
        (float(delta), utc_or_local_now_iso(), item_name),
    )


# --- 3. Production Drums & Scaling ---
def create_production_drum(
    drum_id: str,
    batch_id: str,
    sample_id: str,
    volume_l: float,
    baseline_water_tds: float | None,
    start_date: str,
    target_days: int = 14,
    notes: str = "",
) -> None:
    did = drum_id.strip().upper()
    bid = batch_id.strip().upper()
    if not did or not bid:
        raise ValueError("Drum ID and Batch ID are required.")
    if volume_l <= 0:
        raise ValueError("Drum volume must be greater than 0 L.")
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO production_drums
                (drum_id, batch_id, sample_id, volume_l, baseline_water_tds, start_date, target_days, status, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'FERMENTING', ?, ?, ?)
            """,
            (did, bid, sample_id, float(volume_l), baseline_water_tds, start_date, int(target_days), notes.strip(), now, now),
        )
        # Ensure matching fermentation_batches row exists for QC Lock / QR / Monitoring pages
        conn.execute(
            """
            INSERT OR IGNORE INTO fermentation_batches
                (batch_id, sample_id, preparation_date, fermentation_start_date, planned_fermentation_days,
                 water_volume_ml, status, qc_status, bottling_locked, notes, is_demo, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'active', 'PENDING', 0, ?, 0, ?, ?)
            """,
            (bid, sample_id, start_date, start_date, int(target_days), float(volume_l) * 1000.0, notes.strip(), now, now),
        )


def get_drums_df() -> pd.DataFrame:
    return _df(
        """
        SELECT d.*, s.short_name, s.crop_growth_stage,
               COALESCE(b.qc_status, 'PENDING') AS qc_status,
               COALESCE(b.bottling_locked, 0) AS bottling_locked
        FROM production_drums d
        LEFT JOIN samples s ON d.sample_id = s.sample_id
        LEFT JOIN fermentation_batches b ON d.batch_id = b.batch_id
        ORDER BY d.start_date DESC, d.created_at DESC
        """
    )


def update_drum_status(drum_id: str, new_status: str) -> None:
    if new_status not in ("FERMENTING", "READY_TO_STRAIN", "BOTTLED", "REJECTED"):
        raise ValueError("Invalid drum status.")
    with get_connection() as conn:
        conn.execute(
            "UPDATE production_drums SET status = ?, updated_at = ? WHERE drum_id = ?",
            (new_status, utc_or_local_now_iso(), drum_id),
        )


def drum_day_number(start_date_str: str) -> int:
    try:
        sd = date.fromisoformat(str(start_date_str)[:10])
        return max(1, (date.today() - sd).days + 1)
    except Exception:
        return 1


# --- 4. Daily Submerged-Fermentation Task Checklist ---
def save_daily_task(
    drum_id: str,
    task_date: str,
    stirred: bool,
    solids_submerged: bool,
    kahm_skimmed: bool,
    vent_checked: bool,
    operator_note: str = "",
) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO daily_fermentation_tasks
                (drum_id, task_date, stirred, solids_submerged, kahm_skimmed, vent_checked, operator_note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(drum_id, task_date) DO UPDATE SET
                stirred = excluded.stirred,
                solids_submerged = excluded.solids_submerged,
                kahm_skimmed = excluded.kahm_skimmed,
                vent_checked = excluded.vent_checked,
                operator_note = excluded.operator_note
            """,
            (drum_id, task_date, int(stirred), int(solids_submerged), int(kahm_skimmed), int(vent_checked), operator_note.strip(), now),
        )


def get_tasks_df(drum_id: str | None = None, task_date: str | None = None) -> pd.DataFrame:
    clauses, params = [], []
    if drum_id:
        clauses.append("drum_id = ?")
        params.append(drum_id)
    if task_date:
        clauses.append("task_date = ?")
        params.append(task_date)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return _df(f"SELECT * FROM daily_fermentation_tasks {where} ORDER BY task_date DESC, id DESC", tuple(params))


# --- 5. Bottling Yield Runs ---
def record_bottling_run(
    bottling_date: str,
    batch_id: str,
    sample_id: str,
    drum_volume_l: float,
    bottles_500ml: int,
    bottles_1l: int,
    bottles_5l: int,
    production_cost_inr: float,
    shelf_life_days: int = 90,
    drum_id: str = "",
    notes: str = "",
    deduct_packaging: bool = True,
) -> int:
    bid = batch_id.strip().upper()
    # Hard safety check: refuse bottling if batch is REJECTED or HOLD/locked
    with get_connection() as conn:
        row = conn.execute(
            "SELECT qc_status, bottling_locked, qc_reason FROM fermentation_batches WHERE batch_id = ?",
            (bid,),
        ).fetchone()
        if row and (row["qc_status"] in ("REJECTED", "HOLD") or int(row["bottling_locked"]) == 1):
            raise ValueError(
                f"Cannot bottle `{bid}` — qc_status is **{row['qc_status']}** (bottling LOCKED: {row['qc_reason'] or 'QC check failed'})."
            )

    strained_l = round(bottles_500ml * 0.5 + bottles_1l * 1.0 + bottles_5l * 5.0, 2)
    if drum_volume_l <= 0:
        raise ValueError("Drum volume must be > 0 L.")
    if strained_l <= 0:
        raise ValueError("Enter at least 1 bottled unit.")
    if strained_l > drum_volume_l * 1.05:
        raise ValueError(f"Bottled volume ({strained_l} L) exceeds drum volume ({drum_volume_l} L).")

    loss_l = max(0.0, round(drum_volume_l - strained_l, 2))
    loss_pct = round((loss_l / drum_volume_l) * 100.0, 1)
    try:
        bb_date = (date.fromisoformat(bottling_date[:10]) + timedelta(days=int(shelf_life_days))).isoformat()
    except Exception:
        bb_date = (date.today() + timedelta(days=int(shelf_life_days))).isoformat()

    now = utc_or_local_now_iso()
    total_pcs = int(bottles_500ml) + int(bottles_1l) + int(bottles_5l)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO bottling_runs
                (bottling_date, drum_id, batch_id, sample_id, drum_volume_l, strained_l, loss_l, loss_pct,
                 bottles_500ml, bottles_1l, bottles_5l, best_before_date, production_cost_inr, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (bottling_date, drum_id.strip().upper(), bid, sample_id, float(drum_volume_l), strained_l, loss_l, loss_pct,
             int(bottles_500ml), int(bottles_1l), int(bottles_5l), bb_date, float(production_cost_inr), notes.strip(), now),
        )
        conn.execute(
            "UPDATE fermentation_batches SET bottling_date = ?, status = 'completed', updated_at = ? WHERE batch_id = ?",
            (bottling_date, now, bid),
        )
        if drum_id.strip():
            conn.execute(
                "UPDATE production_drums SET status = 'BOTTLED', updated_at = ? WHERE drum_id = ?",
                (now, drum_id.strip().upper()),
            )
        if deduct_packaging:
            _decrement_consumable(conn, "Bottles (500 mL)", bottles_500ml)
            _decrement_consumable(conn, "Bottles (1 L)", bottles_1l)
            _decrement_consumable(conn, "Cans (5 L)", bottles_5l)
            _decrement_consumable(conn, "Caps & Seals", total_pcs)
            _decrement_consumable(conn, "QR Sticker Labels", total_pcs)
        return int(cur.lastrowid)


def get_bottling_df() -> pd.DataFrame:
    return _df(
        """
        SELECT r.*, s.short_name
        FROM bottling_runs r
        LEFT JOIN samples s ON r.sample_id = s.sample_id
        ORDER BY r.bottling_date DESC, r.id DESC
        """
    )


# --- 6. Rejected-Batch Disposal Log ---
def record_rejected_disposal(
    disposal_date: str,
    batch_id: str,
    sample_id: str,
    reason: str,
    litres_lost: float,
    cost_loss_inr: float,
    disposal_method: str,
    drum_id: str = "",
    notes: str = "",
) -> int:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO rejected_disposals
                (disposal_date, drum_id, batch_id, sample_id, reason, litres_lost, cost_loss_inr, disposal_method, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (disposal_date, drum_id.strip().upper(), batch_id.strip().upper(), sample_id,
             reason.strip(), max(0.0, float(litres_lost)), max(0.0, float(cost_loss_inr)),
             disposal_method.strip(), notes.strip(), now),
        )
        if drum_id.strip():
            conn.execute(
                "UPDATE production_drums SET status = 'REJECTED', updated_at = ? WHERE drum_id = ?",
                (now, drum_id.strip().upper()),
            )
        return int(cur.lastrowid)


def get_disposals_df() -> pd.DataFrame:
    return _df("SELECT * FROM rejected_disposals ORDER BY disposal_date DESC, id DESC")


# --- 7. Buyer Orders & Inventory ---
def record_buyer_order(
    order_date: str,
    buyer_name: str,
    village: str,
    phone: str,
    crop: str,
    sample_id: str,
    batch_id: str,
    bottle_size: str,
    quantity_bottles: int,
    unit_price_inr: float,
    payment_status: str = "Paid",
    payment_mode: str = "UPI",
    notes: str = "",
) -> int:
    if not buyer_name.strip():
        raise ValueError("Buyer / farmer name is required.")
    if quantity_bottles <= 0:
        raise ValueError("Quantity must be at least 1.")
    if unit_price_inr < 0:
        raise ValueError("Price cannot be negative.")
    litres_each = BOTTLE_LITRES[bottle_size]
    litres_total = round(int(quantity_bottles) * litres_each, 2)
    total_amt = round(int(quantity_bottles) * float(unit_price_inr), 2)
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO buyer_orders
                (order_date, buyer_name, village, phone, crop, sample_id, batch_id, bottle_size,
                 quantity_bottles, litres_total, unit_price_inr, total_amount_inr, payment_status, payment_mode, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (order_date, buyer_name.strip(), village.strip(), phone.strip(), crop.strip(), sample_id,
             batch_id.strip().upper(), bottle_size, int(quantity_bottles), litres_total,
             float(unit_price_inr), total_amt, payment_status, payment_mode, notes.strip(), now),
        )
        return int(cur.lastrowid)


def mark_order_paid(order_id: int) -> None:
    with get_connection() as conn:
        conn.execute("UPDATE buyer_orders SET payment_status = 'Paid' WHERE id = ?", (int(order_id),))


def get_orders_df() -> pd.DataFrame:
    return _df(
        """
        SELECT o.*, s.short_name
        FROM buyer_orders o
        LEFT JOIN samples s ON o.sample_id = s.sample_id
        ORDER BY o.order_date DESC, o.id DESC
        """
    )


def get_inventory_df() -> pd.DataFrame:
    """Compute live remaining bottle stock by batch type & size (bottled - sold)."""
    bottled = get_bottling_df()
    orders = get_orders_df()
    samples = _df("SELECT sample_id, short_name FROM samples ORDER BY sample_id")
    rows = []
    for _, s in samples.iterrows():
        sid = s["sample_id"]
        b_sub = bottled[bottled["sample_id"] == sid] if not bottled.empty else pd.DataFrame()
        o_sub = orders[orders["sample_id"] == sid] if not orders.empty else pd.DataFrame()
        for size_label, col_name in [("500 mL", "bottles_500ml"), ("1 L", "bottles_1l"), ("5 L", "bottles_5l")]:
            made = int(b_sub[col_name].sum()) if not b_sub.empty else 0
            sold = int(o_sub[o_sub["bottle_size"] == size_label]["quantity_bottles"].sum()) if not o_sub.empty else 0
            avail = max(0, made - sold)
            rows.append({
                "sample_id": sid,
                "Batch Type": s["short_name"],
                "Bottle Size": size_label,
                "Bottled": made,
                "Sold": sold,
                "In Stock": avail,
                "Stock (L)": round(avail * BOTTLE_LITRES[size_label], 1),
            })
    return pd.DataFrame(rows)


def get_seller_kpis() -> dict[str, Any]:
    """Aggregate real seller operational & financial KPIs (zero fabricated figures)."""
    drums = get_drums_df()
    proc = get_procurement_df()
    cons = get_consumables_df()
    bottled = get_bottling_df()
    disp = get_disposals_df()
    orders = get_orders_df()
    inv = get_inventory_df()
    today_str = date.today().isoformat()
    today_tasks = get_tasks_df(task_date=today_str)

    active_drums = drums[drums["status"].isin(["FERMENTING", "READY_TO_STRAIN"])] if not drums.empty else pd.DataFrame()
    next_ready_label = "No active drums"
    tasks_due_today = 0
    if not active_drums.empty:
        days_left = []
        done_ids = set(today_tasks["drum_id"].tolist()) if not today_tasks.empty else set()
        for _, d in active_drums.iterrows():
            day_n = drum_day_number(d["start_date"])
            left = max(0, int(d["target_days"]) - day_n)
            days_left.append((left, d["drum_id"], day_n, int(d["target_days"])))
            if d["status"] == "FERMENTING" and d["drum_id"] not in done_ids:
                tasks_due_today += 1
        days_left.sort(key=lambda x: x[0])
        left, did, dn, td = days_left[0]
        next_ready_label = f"{did}: Day {dn}/{td}" if left > 0 else f"{did}: READY (Day {dn})"

    low_items = cons[cons["quantity"] <= cons["low_threshold"]]["item_name"].tolist() if not cons.empty else []

    total_proc_cost = float(proc["total_cost_inr"].sum()) if not proc.empty else 0.0
    total_run_cost = float(bottled["production_cost_inr"].sum()) if not bottled.empty else 0.0
    total_spent = round(total_proc_cost if total_proc_cost > 0 else total_run_cost, 2)
    # If both exist, prefer procurement cost + disposal loss clearly separated
    total_loss_inr = round(float(disp["cost_loss_inr"].sum()), 2) if not disp.empty else 0.0
    total_litres_bottled = round(float(bottled["strained_l"].sum()), 2) if not bottled.empty else 0.0
    cost_per_l = round(total_spent / total_litres_bottled, 2) if total_litres_bottled > 0 else None

    revenue_total = round(float(orders["total_amount_inr"].sum()), 2) if not orders.empty else 0.0
    revenue_paid = round(float(orders[orders["payment_status"] == "Paid"]["total_amount_inr"].sum()), 2) if not orders.empty else 0.0
    pending_amt = round(revenue_total - revenue_paid, 2)
    net_profit = round(revenue_total - total_spent - total_loss_inr, 2)
    total_litres_sold = round(float(orders["litres_total"].sum()), 2) if not orders.empty else 0.0
    margin_per_l = round(net_profit / total_litres_sold, 2) if total_litres_sold > 0 else None

    bottles_in_stock = int(inv["In Stock"].sum()) if not inv.empty else 0
    litres_in_stock = round(float(inv["Stock (L)"].sum()), 1) if not inv.empty else 0.0

    # Aging stock alerts (best-before within 15 days)
    aging_batches = 0
    if not bottled.empty:
        soon = (date.today() + timedelta(days=15)).isoformat()
        aging_batches = int((bottled["best_before_date"] <= soon).sum())

    # Rejected batches in fermentation_batches
    with get_connection() as conn:
        rej_count = int(conn.execute("SELECT COUNT(*) FROM fermentation_batches WHERE qc_status = 'REJECTED' AND is_demo = 0").fetchone()[0])

    return {
        "active_drums": int(len(active_drums)),
        "next_ready_label": next_ready_label,
        "tasks_due_today": tasks_due_today,
        "low_stock_items": low_items,
        "low_stock_count": len(low_items),
        "bottles_in_stock": bottles_in_stock,
        "litres_in_stock": litres_in_stock,
        "total_litres_bottled": total_litres_bottled,
        "total_litres_sold": total_litres_sold,
        "total_spent_inr": total_spent,
        "total_loss_inr": total_loss_inr,
        "revenue_total_inr": revenue_total,
        "revenue_paid_inr": revenue_paid,
        "pending_amount_inr": pending_amt,
        "net_profit_inr": net_profit,
        "cost_per_l": cost_per_l,
        "margin_per_l": margin_per_l,
        "aging_batches": aging_batches,
        "rejected_real_batches": rej_count,
    }
