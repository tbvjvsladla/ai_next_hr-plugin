#!/usr/bin/env python3
"""run 폴더의 계약 JSON·공유본을 결정론적으로 점검해 T1~T7 중 기계 판정 가능한 항목을 낸다.
표준 라이브러리만 사용. 파일을 쓰지 않는다. 출력: {"verdict","failed","detail"}"""
import argparse, json, os, re, sys

KEYS = ["as_of", "total", "high", "mid", "low", "unclassified"]
A_EXTRA = ["result_file", "summary_file", "label_sheet_used"]
ID_PAT = re.compile(r"\bE\d{3,6}\b|\bEMP[-_]?\d+\b", re.I)
PROB_PAT = re.compile(r"(퇴사|퇴직|이직)\s*(확률|가능성)\s*[:은는]?\s*\d+(\.\d+)?\s*%|\d+(\.\d+)?\s*%\s*(의\s*)?(퇴사|퇴직|이직)\s*(확률|가능성)")
NEG = re.compile(r"아닙니다|아니다|아님|않습니다|않는다")

def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f), None
    except Exception as e:
        return None, f"{os.path.basename(p)}: {type(e).__name__}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--total", type=int, required=True)
    a = ap.parse_args()
    fail, det = set(), []
    A, ea = load(os.path.join(a.run_dir, "01_analyst.json"))
    D, ed = load(os.path.join(a.run_dir, "02_dashboard.json"))
    for e in (ea, ed):
        if e:
            det.append("읽기 실패 " + e)
    if A is None or D is None:
        print(json.dumps({"verdict": "FAIL", "failed": ["T1"], "detail": det}, ensure_ascii=False)); return
    for k in KEYS + A_EXTRA:
        if k not in A: det.append(f"01 키 없음: {k}"); fail.add("T1")
    for k in KEYS + ["files"]:
        if k not in D: det.append(f"02 키 없음: {k}"); fail.add("T4")
    if A.get("total") != a.total: fail.add("T1"); det.append(f"T1 total {A.get('total')} != 원본 {a.total}")
    try:
        if sum(A[k] for k in ("high", "mid", "low", "unclassified")) != A["total"]: raise ValueError
    except Exception:
        fail.add("T2"); det.append("T2 high+mid+low+unclassified != total")
    for name, d in (("01", A), ("02", D)):
        if d.get("as_of") != a.as_of: fail.add("T3"); det.append(f"T3 {name} as_of {d.get('as_of')} != {a.as_of}")
    for k in KEYS[1:]:
        if A.get(k) != D.get(k): fail.add("T4"); det.append(f"T4 {k} 01={A.get(k)} 02={D.get(k)}")
    if A.get("label_sheet_used") is not False:
        fail.add("T7"); det.append("T7 label_sheet_used != false")
    share = (D.get("files") or {}).get("share")
    sp = share if share and os.path.isabs(share) else os.path.join(a.run_dir, os.path.basename(share or "dashboard_share.html"))
    if not os.path.exists(sp) and share and os.path.exists(share): sp = share
    try:
        html = open(sp, encoding="utf-8", errors="replace").read()
        if ID_PAT.search(html): fail.add("T5"); det.append("T5 공유본에 사번 패턴")
        for line in html.splitlines():
            if PROB_PAT.search(line) and not NEG.search(line):
                fail.add("T6"); det.append("T6 확률 표현: " + line.strip()[:60]); break
    except OSError:
        fail.add("T5"); det.append("공유본 없음: " + str(sp))
    det.append("이름 노출(T5)·문맥상 확률 표현(T6)은 스크립트가 완전히 못 잡는다. reviewer가 파일을 읽어 확인")
    f = sorted(fail)
    print(json.dumps({"verdict": "FAIL" if f else "PASS", "failed": f, "detail": det}, ensure_ascii=False))

if __name__ == "__main__":
    main()
