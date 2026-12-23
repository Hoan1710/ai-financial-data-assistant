"""Sinh 4 biểu đồ 300 DPI từ các tệp CSV đánh giá thực nghiệm trong `danh_gia/`.

Tuyệt đối không hardcode số liệu: đọc trực tiếp từ `danh_gia/*.csv` và `danh_gia/logs/*.jsonl`.

Chạy từ thư mục gốc dự án:
    python scripts/ve_bieu_do.py --danh-gia danh_gia --out ban_nop/hinh
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


DPI = 300
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
plt.rcParams["axes.unicode_minus"] = False


def _doc_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _doc_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def ve_hinh1_ablation(ablation_rows: list[dict[str, str]], out_path: Path) -> bool:
    if not ablation_rows:
        return False
    modes = [r["mode"] for r in ablation_rows]
    pa = [float(r.get("pa_pct") or 0.0) for r in ablation_rows]
    ea = [float(r.get("ea_pct") or 0.0) for r in ablation_rows]
    hall = [float(r.get("hallucination_rate_pct") or 0.0) for r in ablation_rows]

    x = np.arange(len(modes))
    width = 0.25
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    b1 = ax.bar(x - width, pa, width, label="Program Accuracy (PA %)", color="#155b65")
    b2 = ax.bar(x, ea, width, label="Execution Accuracy (EA %)", color="#2b9348")
    b3 = ax.bar(x + width, hall, width, label="Hallucination Rate (%)", color="#d62828")

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h:.1f}", (bar.get_x() + bar.get_width() / 2, h),
                        ha="center", va="bottom", fontsize=8, xytext=(0, 3), textcoords="offset points")

    ax.set_ylabel("Tỷ lệ (%)")
    ax.set_title("So sánh Ablation PA / EA / Hallucination Rate trên VN-BCTC")
    ax.set_xticks(x)
    ax.set_xticklabels(modes)
    ax.set_ylim(0, 112)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return True


def ve_hinh2_multiturn(log_dir: Path, out_path: Path) -> bool:
    series: dict[str, dict[int, list[bool]]] = {}
    for p in sorted(log_dir.glob("*_preds.jsonl")):
        label = p.stem.replace("_preds", "")
        rows = _doc_jsonl(p)
        by_turn: dict[int, list[bool]] = {}
        for r in rows:
            t = min(int(r.get("turn") or 1), 4)
            by_turn.setdefault(t, []).append(bool(r.get("ea_ok")))
        if len(by_turn) >= 2:
            series[label] = by_turn

    if not series:
        return False

    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    for label, by_turn in series.items():
        turns = sorted(by_turn)
        eas = [sum(by_turn[t]) / len(by_turn[t]) * 100.0 for t in turns]
        ax.plot(turns, eas, marker="o", linewidth=2, label=label)

    ax.set_xticks([1, 2, 3, 4])
    ax.set_xticklabels(["Lượt 1", "Lượt 2", "Lượt 3", "Lượt 4+"])
    ax.set_ylabel("Execution Accuracy (EA %)")
    ax.set_ylim(0, 108)
    ax.set_title("Độ chính xác EA theo chiều sâu hội thoại (Multi-turn)")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return True


def ve_hinh3_robustness(log_dir: Path, out_path: Path) -> bool:
    nhoms = ["chuan_tv", "khong_dau", "code_switching"]
    nhan_nhom = {"chuan_tv": "Tiếng Việt chuẩn", "khong_dau": "Không dấu", "code_switching": "Code-switching"}
    data: dict[str, list[float]] = {}
    for p in sorted(log_dir.glob("vn_bctc_*_preds.jsonl")):
        mode = p.stem.replace("vn_bctc_", "").replace("_preds", "")
        rows = _doc_jsonl(p)
        vals = []
        for nh in nhoms:
            sub = [r for r in rows if (r.get("nhom_ngon_ngu") or "chuan_tv") == nh]
            vals.append(sum(1 for r in sub if r.get("ea_ok")) / len(sub) * 100.0 if sub else 0.0)
        if any(v > 0 for v in vals):
            data[mode] = vals

    if not data:
        return False

    modes = list(data.keys())
    x = np.arange(len(nhoms))
    width = 0.8 / max(len(modes), 1)
    fig, ax = plt.subplots(figsize=(9.0, 5.0))
    for idx, mode in enumerate(modes):
        offset = (idx - (len(modes) - 1) / 2) * width
        ax.bar(x + offset, data[mode], width, label=mode)

    ax.set_xticks(x)
    ax.set_xticklabels([nhan_nhom[n] for n in nhoms])
    ax.set_ylabel("Execution Accuracy (EA %)")
    ax.set_ylim(0, 112)
    ax.set_title("Đánh giá Linguistic Robustness trên tiếng Việt tài chính")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return True


def ve_hinh4_latency(ablation_rows: list[dict[str, str]], out_path: Path) -> bool:
    if not ablation_rows:
        return False
    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    for r in ablation_rows:
        lat = max(float(r.get("p50_latency_ms") or 0.1), 0.1)
        ea = float(r.get("ea_pct") or 0.0)
        ax.scatter(lat, ea, s=110)
        ax.annotate(r["mode"], (lat, ea), xytext=(6, 6), textcoords="offset points", fontsize=9)

    ax.set_xscale("log")
    ax.set_xlabel("Độ trễ p50 (ms, thang log)")
    ax.set_ylabel("Execution Accuracy (EA %)")
    ax.set_ylim(0, 108)
    ax.set_title("Đánh đổi Độ chính xác (EA) vs. Độ trễ (Latency p50)")
    ax.grid(True, which="both", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--danh-gia", default="danh_gia")
    parser.add_argument("--out", default="ban_nop/hinh")
    args = parser.parse_args(argv)

    dg_dir = Path(args.danh_gia)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    ablation = _doc_csv(dg_dir / "ket_qua_ablation.csv")
    log_dir = dg_dir / "logs"

    ket_qua = {
        "hinh1_ablation_pa_ea.png": ve_hinh1_ablation(ablation, out_dir / "hinh1_ablation_pa_ea.png"),
        "hinh2_multiturn_curve.png": ve_hinh2_multiturn(log_dir, out_dir / "hinh2_multiturn_curve.png"),
        "hinh3_robustness.png": ve_hinh3_robustness(log_dir, out_dir / "hinh3_robustness.png"),
        "hinh4_latency_tradeoff.png": ve_hinh4_latency(ablation, out_dir / "hinh4_latency_tradeoff.png"),
    }
    print(json.dumps(ket_qua, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
