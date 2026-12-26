"""AST Security Sandbox thực thi an toàn mã Pandas `def solve(df):` do LLM sinh.

Gồm 3 lớp bảo vệ độc lập:
1. AST Static Validator: chặn import, vòng lặp while, with, class, dunder, IO/eval.
2. Restricted Globals + Windows-safe Timeout + Deep-copy DataFrame.
3. Output Normalization + NaN/Inf Guard (bắt buộc hợp lệ với JSON allow_nan=False).
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import math
import multiprocessing
from numbers import Real
from typing import Any

import numpy as np
import pandas as pd


class SecurityError(Exception):
    """Ngoại lệ khi mã Python vi phạm quy tắc bảo mật của Sandbox."""


BLOCKED_AST_NODES = (
    ast.Import,
    ast.ImportFrom,
    ast.Global,
    ast.Nonlocal,
    ast.Delete,
    ast.With,
    ast.AsyncWith,
    ast.AsyncFunctionDef,
    ast.Await,
    ast.ClassDef,
    ast.While,
)

BLOCKED_NAMES = frozenset({
    "exec", "eval", "compile", "open", "__import__",
    "getattr", "setattr", "delattr", "hasattr",
    "globals", "locals", "vars", "dir", "input",
    "breakpoint", "memoryview", "type", "object", "super",
    "os", "sys", "subprocess", "pathlib", "shutil",
    "socket", "urllib", "http", "requests", "pickle",
    "ctypes", "importlib", "builtins", "exit", "quit", "help",
})

BLOCKED_ATTRS = frozenset({
    "to_csv", "read_csv", "from_csv", "to_excel", "read_excel",
    "to_pickle", "read_pickle", "to_sql", "read_sql",
    "to_parquet", "read_parquet", "to_json", "read_json",
    "to_html", "read_html", "to_feather", "read_feather",
    "to_hdf", "read_hdf", "to_clipboard", "read_clipboard",
    "read_fwf", "read_table", "read_stata", "to_stata",
    "read_orc", "to_orc", "read_sas", "read_spss",
    "read_xml", "to_xml", "read_gbq", "to_gbq",
    "eval", "query", "pipe", "system", "popen", "spawn",
    "format", "format_map",
})

SAFE_BUILTINS: dict[str, Any] = {
    "abs": abs,
    "min": min,
    "max": max,
    "sum": sum,
    "len": len,
    "round": round,
    "sorted": sorted,
    "list": list,
    "dict": dict,
    "set": set,
    "tuple": tuple,
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
    "range": range,
    "enumerate": enumerate,
    "zip": zip,
    "any": any,
    "all": all,
    "isinstance": isinstance,
    "None": None,
    "True": True,
    "False": False,
}


def kiem_tra_ast(code_str: str) -> ast.Module:
    """Lớp 1: Phân tích cú pháp và chặn toàn bộ nút/định danh/thuộc tính nguy hiểm."""
    if not isinstance(code_str, str) or not code_str.strip():
        raise ValueError("Mã Python không được rỗng.")

    tree = ast.parse(code_str, mode="exec")

    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise SecurityError("Mã phải chứa đúng một định nghĩa hàm top-level `def solve(df):`.")

    fn_node = tree.body[0]
    if fn_node.name != "solve":
        raise SecurityError("Hàm top-level bắt buộc phải có tên `solve`.")
    if len(fn_node.args.args) < 1:
        raise SecurityError("Hàm `solve` phải nhận ít nhất một tham số `df`.")

    for node in ast.walk(tree):
        if isinstance(node, BLOCKED_AST_NODES):
            raise SecurityError(f"Cú pháp bị cấm trong sandbox: {type(node).__name__}")
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise SecurityError(f"Cấm truy cập thuộc tính ẩn/dunder: `{node.attr}`")
            if node.attr in BLOCKED_ATTRS:
                raise SecurityError(f"Cấm gọi phương thức nguy hiểm: `{node.attr}`")
        if isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise SecurityError(f"Cấm sử dụng định danh dunder: `{node.id}`")
            if node.id in BLOCKED_NAMES:
                raise SecurityError(f"Cấm sử dụng định danh bị chặn: `{node.id}`")

    return tree


def _lam_sach_gia_tri(val: Any) -> Any:
    """Chuyển giá trị numpy/pandas/NaN/Inf về kiểu Python thuần hợp lệ với JSON."""
    if val is None or val is pd.NA or val is pd.NaT:
        return None
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, np.integer):
        return int(val)
    if isinstance(val, (float, np.floating)):
        fval = float(val)
        return None if not math.isfinite(fval) else fval
    if isinstance(val, Real):
        return int(val) if isinstance(val, int) else float(val)
    if isinstance(val, pd.Timestamp):
        return val.isoformat()
    if isinstance(val, dict):
        return {str(k): _lam_sach_gia_tri(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_lam_sach_gia_tri(v) for v in val]
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return str(val) if not isinstance(val, str) else val


def chuan_hoa_ket_qua(raw_result: Any) -> list[dict[str, Any]]:
    """Lớp 3: Chuẩn hóa đầu ra về `list[dict]` và kiểm chứng JSON `allow_nan=False`."""
    if isinstance(raw_result, pd.DataFrame):
        records = raw_result.to_dict(orient="records")
        rows = [{str(k): _lam_sach_gia_tri(v) for k, v in row.items()} for row in records]
    elif isinstance(raw_result, pd.Series):
        if isinstance(raw_result.index, pd.RangeIndex):
            col_name = str(raw_result.name) if raw_result.name is not None else "gia_tri"
            rows = [{col_name: _lam_sach_gia_tri(v)} for v in raw_result.tolist()]
        else:
            rows = [{str(k): _lam_sach_gia_tri(v) for k, v in raw_result.items()}]
    elif isinstance(raw_result, dict):
        rows = [{str(k): _lam_sach_gia_tri(v) for k, v in raw_result.items()}]
    elif isinstance(raw_result, (list, tuple)):
        if all(isinstance(item, dict) for item in raw_result):
            rows = [{str(k): _lam_sach_gia_tri(v) for k, v in item.items()} for item in raw_result]
        else:
            rows = [{"gia_tri": _lam_sach_gia_tri(item)} for item in raw_result]
    else:
        rows = [{"gia_tri": _lam_sach_gia_tri(raw_result)}]

    # NaN/Inf Guard cuối cùng
    json.dumps(rows, ensure_ascii=False, allow_nan=False)
    return rows


def _chay_trong_namespace(code_str: str, df_copy: pd.DataFrame) -> list[dict[str, Any]]:
    """Biên dịch và chạy `solve(df_copy)` trong namespace tối thiểu."""
    tree = kiem_tra_ast(code_str)
    compiled = compile(tree, filename="<sandbox_pandas>", mode="exec")
    safe_globals: dict[str, Any] = {
        "__builtins__": dict(SAFE_BUILTINS),
        "pd": pd,
        "np": np,
        "math": math,
    }
    local_ns: dict[str, Any] = {}
    exec(compiled, safe_globals, local_ns)  # noqa: S102 — đã kiểm AST & Restricted Builtins
    solve_fn = local_ns.get("solve")
    if not callable(solve_fn):
        raise SecurityError("Không tìm thấy hàm `solve(df)` sau khi biên dịch.")
    raw_result = solve_fn(df_copy)
    return chuan_hoa_ket_qua(raw_result)


def _subprocess_worker(code_str: str, df_copy: pd.DataFrame, queue: Any) -> None:
    try:
        rows = _chay_trong_namespace(code_str, df_copy)
        queue.put(("ok", rows))
    except Exception as exc:  # noqa: BLE001
        queue.put(("err", type(exc).__name__, str(exc)))


def thuc_thi_sandbox(
    code_str: str,
    df: pd.DataFrame,
    *,
    timeout_s: float = 3.0,
    use_subprocess: bool = False,
) -> list[dict[str, Any]]:
    """Thực thi an toàn mã `def solve(df):` trên bản sao độc lập của `df`.

    - Luôn kiểm AST trước khi chạy.
    - Truyền `df.copy(deep=True)` để bảo toàn dữ liệu gốc.
    - `use_subprocess=False`: chạy bằng thread với timeout `timeout_s` (độ trễ thấp <5ms).
    - `use_subprocess=True`: chạy bằng tiến trình con tách biệt, `terminate()` ngay khi quá hạn.
    """
    if not isinstance(df, pd.DataFrame):
        raise ValueError("Tham số `df` phải là một pandas.DataFrame.")
    if timeout_s <= 0:
        raise ValueError("`timeout_s` phải lớn hơn 0.")

    # Lớp 1: kiểm tra AST ngay tại tiến trình chính
    kiem_tra_ast(code_str)

    # Lớp 2: deep copy để chống đột biến df gốc
    df_copy = df.copy(deep=True)

    if use_subprocess:
        ctx = multiprocessing.get_context("spawn")
        queue = ctx.Queue()
        proc = ctx.Process(target=_subprocess_worker, args=(code_str, df_copy, queue))
        proc.start()
        proc.join(timeout=timeout_s)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=1.0)
            raise TimeoutError(f"Mã vượt quá thời gian thực thi cho phép ({timeout_s:.1f}s).")
        if queue.empty():
            raise RuntimeError("Tiến trình sandbox kết thúc bất thường không trả kết quả.")
        status = queue.get()
        if status[0] == "ok":
            return status[1]
        err_type, err_msg = status[1], status[2]
        if err_type == "SecurityError":
            raise SecurityError(err_msg)
        raise RuntimeError(f"{err_type}: {err_msg}")

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_chay_trong_namespace, code_str, df_copy)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeoutError as exc:
        future.cancel()
        executor.shutdown(wait=False, cancel_futures=True)
        raise TimeoutError(f"Mã vượt quá thời gian thực thi cho phép ({timeout_s:.1f}s).") from exc
    else:
        executor.shutdown(wait=False)
