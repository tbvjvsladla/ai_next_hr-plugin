#!/usr/bin/env python3
"""원본 인사 엑셀에서 기준일과 직원 수만 읽어 JSON으로 출력한다. 퇴사라벨 시트는 열지 않는다."""
import argparse, datetime as dt, json, sys, xml.etree.ElementTree as ET, zipfile


def _read_stdlib(path: str) -> tuple[str | None, int]:
    ns = {
        "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    with zipfile.ZipFile(path) as zf:
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {el.attrib["Id"]: el.attrib["Target"] for el in rels_xml}
        sheets = {}
        for sh in wb_xml.findall(".//m:sheet", ns):
            name = sh.attrib["name"]
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            tgt = rel_map[rid].lstrip("/")
            if not tgt.startswith("xl/"):
                tgt = "xl/" + tgt
            sheets[name] = tgt
        miss = [n for n in ("개요", "v_employees_current") if n not in sheets]
        if miss:
            sys.exit(f"필수 시트 없음: {miss}")
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_xml = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_xml.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.findall(".//m:t", ns)))

        def cell_val(c):
            t = c.attrib.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None and v.text is not None:
                return shared[int(v.text)]
            if t == "inlineStr":
                return "".join(x.text or "" for x in c.findall(".//m:t", ns))
            return v.text if v is not None else None

        as_of = None
        ov_xml = ET.fromstring(zf.read(sheets["개요"]))
        for row in ov_xml.findall(".//m:sheetData/m:row", ns):
            vals = [cell_val(c) for c in row.findall("m:c", ns)]
            vals = [v for v in vals if v is not None and str(v).strip() != ""]
            if len(vals) >= 2 and str(vals[0]).strip() == "기준일":
                raw = str(vals[1]).strip()
                if raw.isdigit() and len(raw) == 5:
                    as_of = (dt.date(1899, 12, 30) + dt.timedelta(days=int(raw))).isoformat()
                else:
                    as_of = raw[:10]
                break

        emp_xml = ET.fromstring(zf.read(sheets["v_employees_current"]))
        rows = emp_xml.findall(".//m:sheetData/m:row", ns)
        total = 0
        for row in rows[1:]:
            vals = [cell_val(c) for c in row.findall("m:c", ns)]
            if any(v is not None and str(v).strip() != "" for v in vals):
                total += 1
        return as_of, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    a = ap.parse_args()
    try:
        import openpyxl
        wb = openpyxl.load_workbook(a.input, read_only=True, data_only=True)
        need = ("개요", "v_employees_current")
        miss = [n for n in need if n not in wb.sheetnames]
        if miss:
            sys.exit(f"필수 시트 없음: {miss}")
        as_of = None
        for row in wb["개요"].iter_rows(values_only=True):
            cells = [c for c in row if c is not None]
            if len(cells) >= 2 and str(cells[0]).strip() == "기준일":
                v = cells[1]
                as_of = v.date().isoformat() if isinstance(v, (dt.datetime, dt.date)) and hasattr(v, "date") else str(v)[:10]
                break
        rows = wb["v_employees_current"].iter_rows(values_only=True)
        next(rows, None)
        total = sum(1 for r in rows if any(c is not None for c in r))
    except ImportError:
        as_of, total = _read_stdlib(a.input)

    if not as_of:
        sys.exit("개요 시트에서 기준일을 읽지 못함")
    print(json.dumps({"as_of": as_of, "total": total}, ensure_ascii=False))


if __name__ == "__main__":
    main()
