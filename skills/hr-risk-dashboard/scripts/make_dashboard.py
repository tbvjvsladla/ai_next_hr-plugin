#!/usr/bin/env python3
"""HR 퇴직 위험 대시보드 생성 (외부 CDN 없는 단일 HTML 2종).

  python make_dashboard.py --results output/퇴직위험_결과_202604.xlsx \
      [--source data/원본.xlsx] [--salt 솔트] [--out-dir output]

출력: dashboard.html(담당자용, anon_id 포함) / dashboard_share.html(공유용, 개인 데이터 없음)
의존성: xlsx 입력 시에만 openpyxl (results.json만 쓰면 표준 라이브러리로 충분)
종료 코드: 0 정상, 1 입력 오류, 2 기준일 불일치, 3 익명 ID 매칭 실패
"""
import argparse, collections, datetime as dt, hashlib, json, os, sys

DEFAULT_SALT = "hr-risk-default-salt"   # analyze.py 기본값과 동일해야 한다
MIN_ORG_N = 5
METRICS = ["ot_level", "ot_change", "rating_drop", "rating_low", "tenure", "attendance", "leave_low"]
RATING = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}
FORBIDDEN_KEYS = {"name", "employee_id", "이름", "사번"}


def die(msg, code=1):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(code)


def need_openpyxl():
    try:
        import openpyxl
        return openpyxl
    except ImportError:
        die("openpyxl이 필요합니다. 예: uv run --with openpyxl python make_dashboard.py ... 또는 pip install openpyxl")


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str) and v:
        return dt.date.fromisoformat(v[:10])
    return None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


# ---------------------------------------------------------------- 입력
def load_results(path):
    if path.lower().endswith(".json"):
        d = json.load(open(path, encoding="utf-8"))
        return {"as_of": d["as_of"], "employees": d["employees"], "orgs": d["orgs"], "validation": d["validation"]}
    ox = need_openpyxl()
    wb = ox.load_workbook(path, data_only=True)
    for n in ("직원별", "조직별", "검증"):
        if n not in wb.sheetnames:
            die(f"결과 엑셀에 '{n}' 시트가 없습니다.")

    def rows(n):
        it = wb[n].iter_rows(values_only=True)
        head = next(it)
        return [dict(zip(head, r)) for r in it if any(c is not None for c in r)]
    val = {}
    for r in rows("검증"):
        v = r["값"]
        if isinstance(v, str) and v[:1] in "{[":
            try:
                v = json.loads(v)
            except ValueError:
                pass
        val[r["항목"]] = v
    return {"as_of": str(val.get("as_of", "")), "employees": rows("직원별"), "orgs": rows("조직별"), "validation": val}


def check_results(res):
    if not res["as_of"]:
        die("결과 파일에서 기준일(as_of)을 찾을 수 없습니다.")
    for e in res["employees"]:
        bad = FORBIDDEN_KEYS & set(e)
        if bad:
            die(f"결과 파일에 직접 식별자 필드가 있습니다({', '.join(sorted(bad))}). 처리를 중단합니다.")
    if not res["employees"]:
        die("결과 파일에 직원 행이 없습니다.")
    ids = [e["anon_id"] for e in res["employees"]]
    if len(ids) != len(set(ids)):
        die("결과 파일의 anon_id가 중복됩니다.")
    if res["validation"].get("input_rows") not in (None, len(res["employees"])):
        die("결과 파일의 입력 행 수와 직원 행 수가 다릅니다(인원 누락 의심).")


def load_source(path, salt, res):
    """원본 엑셀 -> anon_id 기준 실제 지표/추이. employee_id는 해시 변환 직후 버리고, name 컬럼은 읽지 않는다."""
    ox = need_openpyxl()
    wb = ox.load_workbook(path, data_only=True, read_only=True)

    def rows(sheet, cols):
        if sheet not in wb.sheetnames:
            return []
        it = wb[sheet].iter_rows(values_only=True)
        head = list(next(it))
        idx = {c: head.index(c) for c in cols if c in head}
        return [{c: r[i] for c, i in idx.items()} for r in it]

    # 기준일 확인
    src_asof = None
    for r in rows("개요", ["항목", "내용"]):
        if r.get("항목") == "기준일":
            src_asof = to_date(str(r["내용"]))
    emp_rows = rows("v_employees_current", ["employee_id", "as_of"])
    if src_asof is None and emp_rows:
        src_asof = to_date(emp_rows[0].get("as_of"))
    if src_asof is None:
        die("원본에서 기준일을 확인할 수 없습니다(개요 시트 '기준일' 또는 v_employees_current.as_of).")
    r_asof = dt.date.fromisoformat(res["as_of"][:10])
    if src_asof != r_asof:
        die(f"기준일 불일치: 결과 파일 {r_asof} / 원본 {src_asof}. 같은 달의 결과와 원본을 사용하세요. 대시보드를 만들지 않고 중단합니다.", 2)
    cur_m = r_asof.year * 12 + r_asof.month

    def anon(eid):
        return "E-" + hashlib.sha256((salt + str(eid)).encode()).hexdigest()[:8]

    org = {e["anon_id"]: e["org_unit"] for e in res["employees"]}
    valid = set(org)
    found = {anon(r["employee_id"]) for r in emp_rows} & valid
    if len(found) != len(valid):
        die(f"익명 ID 매칭 실패: 결과 {len(valid)}명 중 {len(found)}명만 원본과 일치합니다. --salt 값이 분석 때와 같은지 확인하세요.", 3)

    ot = collections.defaultdict(dict)           # anon -> {월키: 연장근로}
    for r in rows("v_attendance_monthly", ["employee_id", "pay_month", "overtime_hours"]):
        a = anon(r["employee_id"])
        y, m = map(int, str(r["pay_month"]).split("-"))
        if a in valid and y * 12 + m <= cur_m and r["overtime_hours"] is not None:   # 기준월 이후 제외
            ot[a][y * 12 + m] = float(r["overtime_hours"])
    rate = {}
    for r in rows("hr_performance_reviews", ["employee_id", "status", "final_rating", "finalized_at"]):
        a, fd = anon(r["employee_id"]), to_date(r.get("finalized_at"))
        if a in valid and r.get("status") == "확정" and fd and fd <= r_asof and r.get("final_rating") in RATING:
            if a not in rate or fd >= rate[a][0]:
                rate[a] = (fd, r["final_rating"])
    raise_ = {}
    for r in rows("hr_compensation_history", ["employee_id", "effective_from", "change_pct"]):
        a, ef = anon(r["employee_id"]), to_date(r.get("effective_from"))
        if a in valid and ef and ef <= r_asof and r.get("change_pct") is not None:
            if a not in raise_ or ef >= raise_[a][0]:
                raise_[a] = (ef, float(r["change_pct"]))

    actual = {}
    for a in valid:
        last3 = [ot[a][m] for m in range(cur_m - 2, cur_m + 1) if m in ot[a]]
        actual[a] = {"ot3": round(mean(last3), 1) if last3 else None,
                     "rating": rate[a][1] if a in rate else None,
                     "raise": round(raise_[a][1], 1) if a in raise_ else None}
    months = sorted({m for a in ot for m in ot[a]})
    label = lambda m: f"{(m - 1) // 12}-{(m - 1) % 12 + 1:02d}"
    headcount = collections.Counter(org.values())
    trend = {"months": [label(m) for m in months], "company": [], "depts": {}}
    for m in months:
        trend["company"].append(round(mean([ot[a][m] for a in ot if m in ot[a]]), 1))
    for d, n in headcount.items():
        if n < MIN_ORG_N:
            continue
        trend["depts"][d] = [round(mean([ot[a][m] for a in ot if org[a] == d and m in ot[a]]) or 0, 1) for m in months]
    return {"actual": actual, "trend": trend, "source_as_of": src_asof.isoformat()}


# ---------------------------------------------------------------- 데이터 구성
def build(res, src, mode):
    E, O = res["employees"], res["orgs"]
    allm = {k: mean([e.get(k) for e in E]) for k in METRICS}
    hc = collections.Counter(e["org_unit"] for e in E)
    hidden = {d for d, n in hc.items() if n < MIN_ORG_N}
    visible = [e for e in E if e["org_unit"] not in hidden]
    D = {"mode": mode, "as_of": res["as_of"][:10], "has_source": src is not None,
         "company_metrics": {k: round(v, 1) if v is not None else None for k, v in allm.items()},
         "validation": {k: res["validation"].get(k) for k in
                        ("label_available", "n", "positives", "auc", "by_grade", "feature_auc", "base_rate_pct",
                         "excluded_future_attendance_rows", "excluded_future_review_rows", "weights", "grade_cuts", "org_cuts")}}
    orgmeta = {(o["org_unit"]): o for o in O}
    depts = []
    for d in sorted(hc):
        o = orgmeta.get(d, {})
        rows = [e for e in E if e["org_unit"] == d]
        item = {"name": d, "division": rows[0].get("division"), "hidden": d in hidden}
        if d not in hidden:
            item.update({"headcount": len(rows), "org_grade": o.get("org_grade"), "org_score": o.get("org_score"),
                         "avg_score": o.get("avg_score"),
                         "grades": {g: sum(e["grade"] == g for e in rows) for g in ("상", "중", "하")},
                         "metrics": {k: (round(mean([e.get(k) for e in rows]), 1) if mean([e.get(k) for e in rows]) is not None else None) for k in METRICS}})
        depts.append(item)
    D["depts"] = depts
    D["hidden_orgs"] = len(hidden)
    if mode == "share":
        pool = visible
        D["total"] = len(pool)
        D["grades"] = {g: sum(e["grade"] == g for e in pool) for g in ("상", "중", "하")}
        D["missing_n"] = sum(e["missing_flag"] == "Y" for e in pool)
        D["hidden_note"] = len(E) - len(pool)
    else:
        D["total"] = len(E)
        D["missing_n"] = sum(e["missing_flag"] == "Y" for e in E)
        emps = []
        for e in E:
            x = {k: e.get(k) for k in ("anon_id", "division", "org_unit", "grade", "score", "top_factors",
                                      "missing_flag", "missing_items", *METRICS)}
            if src:
                x["actual"] = src["actual"][e["anon_id"]]
            emps.append(x)
        D["employees"] = emps
        if src:
            ac = src["actual"].values()
            D["company_actual"] = {"ot3": round(mean([a["ot3"] for a in ac]), 1),
                                   "rating": round(mean([RATING[a["rating"]] for a in ac if a["rating"]]), 2),
                                   "raise": round(mean([a["raise"] for a in ac]), 1)}
    D["trend"] = src["trend"] if src else None
    return D


# ---------------------------------------------------------------- HTML
TEMPLATE = r"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>퇴직 위험 대시보드</title>
<style>
:root{--bg:#16171a;--panel:#212328;--line:#33363d;--tx:#e6e7ea;--mut:#9a9ea8;--hi:#e5534b;--mid:#e0a030;--lo:#4caf7d;--acc:#7aa2f7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px system-ui,'Malgun Gothic',sans-serif}
header{padding:18px 28px;border-bottom:1px solid var(--line)}h1{margin:0;font-size:20px}header p{margin:4px 0 0;color:var(--mut);font-size:12px}
main{max-width:1280px;margin:auto;padding:16px 28px 40px}
.filters{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 0;display:flex;gap:10px;flex-wrap:wrap;align-items:center;border-bottom:1px solid var(--line)}
select,input,button{background:#2a2d34;color:var(--tx);border:1px solid var(--line);border-radius:6px;padding:5px 8px;font:inherit}button{cursor:pointer}
section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-top:16px}h2{margin:0 0 12px;font-size:15px}
.cards{display:flex;gap:12px;flex-wrap:wrap}.card{background:#2a2d34;border-radius:8px;padding:12px 16px;min-width:140px}.card b{display:block;font-size:26px;margin-top:2px}
.hi{color:var(--hi)}.mid{color:var(--mid)}.lo{color:var(--lo)}.mut{color:var(--mut)}.note{font-size:12px;color:var(--mut);margin-top:8px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}th{color:var(--mut);font-weight:500;position:sticky;top:0;background:var(--panel)}
.scroll{max-height:520px;overflow:auto}
.bar{height:10px;background:#33363d;border-radius:5px;overflow:hidden;min-width:70px}.bar i{display:block;height:100%}
.tag{padding:2px 8px;border-radius:10px;font-size:12px;color:#111;font-weight:600}.t상{background:var(--hi)}.t중{background:var(--mid)}.t하{background:var(--lo)}.t비공개{background:#777}
.hm td{text-align:center;min-width:64px}.hm td:first-child,.hm th:first-child{text-align:left}
.legend span{display:inline-block;margin-right:12px;font-size:12px}.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}
details summary{cursor:pointer;font-weight:600}.warn{color:var(--mid)}
.cmp small{color:var(--mut)}.ok{color:var(--lo)}.bad{color:var(--hi)}
td input{width:110px}td select{width:96px}
</style></head><body>
<header><h1>퇴직 위험 대시보드 <span class="mut" id="modeTag"></span></h1><p id="meta"></p></header>
<main>
<div class="filters" id="filters"></div>
<section><h2>1. 핵심 요약 지표</h2><div class="cards" id="cards"></div><div class="note" id="cardNote"></div></section>
<section id="secEmp"><h2>2. 직원별 현황 목록 <span class="mut" id="empCount"></span></h2><div class="note" id="empNote"></div>
<div class="scroll"><table id="emps"></table></div>
<div style="margin-top:10px"><button id="btnExp">메모 JSON 내보내기</button> <button id="btnImp">메모 JSON 가져오기</button><input type="file" id="fileImp" accept="application/json" style="display:none"> <span class="note" id="memoMsg"></span></div>
<div class="note">메모(담당자·상태·차기 확인일)는 이 브라우저(localStorage)에만 저장됩니다. 담당자 칸에는 실명 대신 이니셜·팀 코드 사용을 권장합니다.</div></section>
<section><h2>3. 조직 단위 분석</h2><div class="legend" id="hmLegend"></div><div class="scroll"><table class="hm" id="heat"></table></div>
<div class="note">셀 값 = 부서 평균 지표 점수(0~100, 높을수록 위험 요인 큼). 색 = 회사 평균 대비(붉을수록 높음, 초록일수록 낮음). 5명 미만 부서는 비공개.</div>
<h2 style="margin-top:18px">부서별 위험 등급 분포</h2><table id="dist"></table></section>
<section><h2>4. 월간 변화 추이: 부서별 연장근로(월평균 h)</h2><div id="trend"></div><div class="legend" id="trLegend"></div><div class="note" id="trNote"></div></section>
<section><h2>5. 상세 분석 정보</h2><details><summary>가설 · 검증 결과 · 한계점 (펼치기)</summary><div id="detail" style="margin-top:10px"></div></details></section>
<div class="note">규칙 기반 참고 지표이며 개인 평가·불이익 근거로 사용하지 않습니다. 이름·사번 등 직접 식별자는 포함하지 않습니다. 필터는 화면 표시만 바꾸며 점수·등급을 재계산하지 않습니다.</div>
</main>
<script>
const D=__DATA__;
const SHARE=D.mode==='share';
const esc=v=>v==null?'':String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=id=>document.getElementById(id);
const ML={ot_level:'초과근무 수준',ot_change:'초과근무 증가',rating_drop:'평가 하락',rating_low:'낮은 평가',tenure:'근속',attendance:'근태',leave_low:'연차 미사용'};
const MK=Object.keys(ML);
const RN={S:5,A:4,B:3,C:2,D:1};
const STATUS=['미확인','면담예정','진행중','완료'];
const GR=['상','중','하'];
const clamp=v=>Math.min(100,Math.max(0,Number(v)||0));
const bar=(v,c)=>v==null?'-':`<div class="bar"><i style="width:${clamp(v)}%;background:${c}"></i></div>`;
const tag=g=>{const k=String(g).startsWith('비공')?'비공개':(GR.includes(g)?g:'');return `<span class="tag t${k}">${esc(g)}</span>`;};
const gcol={상:'var(--hi)',중:'var(--mid)',하:'var(--lo)'};
const flabel=s=>String(s||'').split(',').map(x=>x.trim()).filter(Boolean).map(k=>ML[k]||k);
$('modeTag').textContent=SHARE?'· 공유용(부서 요약)':'· 담당자용';
$('meta').textContent='기준일 '+D.as_of+' · '+(SHARE?'개인별 정보 제외, 5명 미만 부서 비공개':'대상 '+D.total+'명 전원 포함(결측 처리 '+D.missing_n+'명)')+' · 원본 데이터 '+(D.has_source?'연결됨':'없음');

// ---- 메모 (localStorage, 담당자용만)
const KEY='hrrisk_notes_'+D.as_of.slice(0,7);
let notes={};
if(!SHARE){try{notes=JSON.parse(localStorage.getItem(KEY)||'{}')||{}}catch(e){notes={}}}
const saveNotes=()=>{try{localStorage.setItem(KEY,JSON.stringify(notes))}catch(e){$('memoMsg').textContent='저장 실패: 브라우저 저장소를 쓸 수 없습니다.'}};
const note=id=>notes[id]||{owner:'',status:'미확인',next:''};

// ---- 필터 (표시만 변경)
const F={dept:'',q:'',grade:'',status:''};
const depts=D.depts.map(d=>d.name);
function buildFilters(){
  let h=`<label>부서 <select id="fDept"><option value="">전체</option>${depts.map(d=>`<option>${esc(d)}</option>`).join('')}</select></label>`;
  h+=`<label>위험 등급 <select id="fGrade"><option value="">전체</option>${GR.map(g=>`<option>${g}</option>`).join('')}</select></label>`;
  if(!SHARE){
    h+=`<label>확인 상태 <select id="fStatus"><option value="">전체</option>${STATUS.map(s=>`<option>${s}</option>`).join('')}</select></label>`;
    h+=`<input id="fQ" placeholder="anon_id / 요인 검색" size="22">`;
  }
  h+=`<button id="fReset">초기화</button>`;
  $('filters').innerHTML=h;
  $('fDept').onchange=e=>{F.dept=e.target.value;render()};
  $('fGrade').onchange=e=>{F.grade=e.target.value;render()};
  if(!SHARE){$('fStatus').onchange=e=>{F.status=e.target.value;render()};$('fQ').oninput=e=>{F.q=e.target.value.trim().toLowerCase();render()};}
  $('fReset').onclick=()=>{Object.assign(F,{dept:'',q:'',grade:'',status:''});buildFilters();render()};
}
const empOK=e=>(!F.dept||e.org_unit===F.dept)&&(!F.grade||e.grade===F.grade)&&(!F.status||note(e.anon_id).status===F.status)&&
  (!F.q||(e.anon_id+' '+e.top_factors+' '+flabel(e.top_factors).join(' ')).toLowerCase().includes(F.q));
const deptOK=d=>!F.dept||d.name===F.dept;

// ---- 1. 요약
function renderCards(){
  let g,total,miss;
  if(SHARE){const ds=D.depts.filter(d=>!d.hidden&&deptOK(d));g={상:0,중:0,하:0};ds.forEach(d=>GR.forEach(k=>g[k]+=d.grades[k]));total=ds.reduce((s,d)=>s+d.headcount,0);}
  else{const es=D.employees.filter(empOK);g={상:0,중:0,하:0};es.forEach(e=>g[e.grade]++);total=es.length;}
  const sel=k=>!F.grade||F.grade===k;
  $('cards').innerHTML=`<div class="card">기준일<b style="font-size:20px">${esc(D.as_of)}</b></div><div class="card">총인원<b>${esc(total)}</b></div>`+
   GR.map(k=>`<div class="card" style="${sel(k)?'':'opacity:.35'}">위험 등급 ${tag(k)}<b class="${{상:'hi',중:'mid',하:'lo'}[k]}">${esc(g[k])}</b></div>`).join('');
  $('cardNote').textContent=SHARE?(D.hidden_note?`5명 미만 비공개 부서 ${D.hidden_orgs}곳(${D.hidden_note}명)은 집계에서 제외했습니다.`:''):'결측이 있어도 전원을 포함합니다(필터 적용 시 해당 조건의 인원).';
}

// ---- 2. 직원 목록
function cmpCell(val,avg,unit,higherRisk,fmt){
  if(val==null)return '<span class="mut">없음</span>';
  const v=fmt?fmt(val):val+unit;
  if(avg==null)return esc(v);
  const diff=val-avg,cls=Math.abs(diff)<0.05?'':((diff>0)===higherRisk?'bad':'ok');
  return `${esc(v)} <small class="${cls}">(평균 ${esc(fmt?fmt(avg):avg+unit)})</small>`;
}
function renderEmps(){
  if(SHARE){$('secEmp').style.display='none';return}
  const es=D.employees.filter(empOK);
  $('empCount').textContent='('+es.length+'/'+D.employees.length+'명)';
  const ca=D.company_actual;
  $('empNote').textContent=D.has_source?'판단 근거: 원본 인사데이터의 실제 지표(야근=최근 3개월 월평균, 평가=기준일까지 확정된 최근 등급, 인상률=최근 연봉 변경) 대 회사 평균.':'원본 데이터 없음: 실제 지표(야근 h·평가·인상률)를 표시할 수 없어 0~100 지표 점수로 대체합니다. 원본 엑셀을 --source로 지정하세요.';
  const head=D.has_source?'<th>야근(h/월)</th><th>최근 평가</th><th>인상률</th>':'<th>초과근무</th><th>평가 요인</th><th>근속</th>';
  $('emps').innerHTML=`<tr><th>anon_id</th><th>부서</th><th>등급</th><th>점수</th><th></th>${head}<th>주요 요인</th><th>결측</th><th>담당자</th><th>상태</th><th>차기 확인일</th></tr>`+
  es.map(e=>{
    const n=note(e.anon_id),a=e.actual;let cells;
    if(D.has_source){cells=`<td class="cmp">${cmpCell(a.ot3,ca.ot3,'h',true)}</td><td class="cmp">${cmpCell(a.rating?RN[a.rating]:null,ca.rating,'',false,v=>(a.rating&&v===RN[a.rating]?a.rating+'('+v+')':v.toFixed(2)))}</td><td class="cmp">${cmpCell(a.raise,ca.raise,'%',false)}</td>`;}
    else{cells=`<td>${esc(e.ot_level??'-')}</td><td>${esc(e.rating_low??'-')} / ${esc(e.rating_drop??'-')}</td><td>${esc(e.tenure??'-')}</td>`;}
    const id=esc(e.anon_id);
    return `<tr><td>${id}</td><td>${esc(e.org_unit)}</td><td>${tag(e.grade)}</td><td>${esc(e.score)}</td><td>${bar(e.score,gcol[e.grade]||'#888')}</td>${cells}`+
     `<td>${esc(flabel(e.top_factors).join(', '))}</td><td>${e.missing_flag==='Y'?'<span class="warn">⚠ '+esc(flabel(e.missing_items).join(', '))+'</span>':''}</td>`+
     `<td><input data-id="${id}" data-f="owner" value="${esc(n.owner)}" maxlength="30"></td>`+
     `<td><select data-id="${id}" data-f="status">${STATUS.map(s=>`<option${s===n.status?' selected':''}>${s}</option>`).join('')}</select></td>`+
     `<td><input type="date" data-id="${id}" data-f="next" value="${esc(n.next)}"></td></tr>`;}).join('');
}
$('emps').addEventListener('change',e=>{
  const t=e.target,id=t.dataset.id,f=t.dataset.f;if(!id)return;
  notes[id]=Object.assign(note(id),{[f]:t.value});saveNotes();if(f==='status'&&F.status)render();
});
$('btnExp').onclick=()=>{
  const blob=new Blob([JSON.stringify({as_of:D.as_of,notes},null,1)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='hr_risk_notes_'+D.as_of.slice(0,7)+'.json';a.click();URL.revokeObjectURL(a.href);
};
$('btnImp').onclick=()=>$('fileImp').click();
$('fileImp').onchange=ev=>{
  const f=ev.target.files[0];if(!f)return;const r=new FileReader();
  r.onload=()=>{try{
    const j=JSON.parse(r.result);if(j.as_of!==D.as_of)throw new Error('기준일 불일치('+j.as_of+')');
    const ids=new Set(D.employees.map(e=>e.anon_id));let n=0;
    for(const [id,v] of Object.entries(j.notes||{})){
      if(!ids.has(id)||typeof v!=='object')continue;
      notes[id]={owner:String(v.owner||'').slice(0,30),status:STATUS.includes(v.status)?v.status:'미확인',next:/^\d{4}-\d{2}-\d{2}$/.test(v.next||'')?v.next:''};n++;}
    saveNotes();$('memoMsg').textContent=n+'건 가져옴';render();
  }catch(err){$('memoMsg').textContent='가져오기 실패: '+err.message}};
  r.readAsText(f);ev.target.value='';
};

// ---- 3. 조직 (히트맵 + 분포)
function heatColor(diff){const a=Math.min(1,Math.abs(diff)/20)*0.75;return diff>0?`rgba(229,83,75,${a})`:`rgba(76,175,125,${a})`}
function deptStats(d){
  if(d.hidden)return null;
  if(SHARE)return {n:d.headcount,grades:d.grades,metrics:d.metrics};
  const es=D.employees.filter(e=>e.org_unit===d.name&&empOK({...e,org_unit:e.org_unit}));
  const m={};MK.forEach(k=>{const v=es.map(e=>e[k]).filter(x=>x!=null);m[k]=v.length?v.reduce((a,b)=>a+b,0)/v.length:null});
  const g={상:0,중:0,하:0};es.forEach(e=>g[e.grade]++);
  return {n:es.length,grades:g,metrics:m};
}
function renderOrg(){
  $('hmLegend').innerHTML='<span><i style="background:rgba(76,175,125,.6)"></i>회사 평균보다 낮음</span><span><i style="background:#33363d"></i>평균 수준</span><span><i style="background:rgba(229,83,75,.7)"></i>회사 평균보다 높음</span>';
  const cm=D.company_metrics,ds=D.depts.filter(deptOK);
  $('heat').innerHTML='<tr><th>부서</th>'+MK.map(k=>`<th>${ML[k]}</th>`).join('')+'<th>조직 등급</th></tr>'+
   ds.map(d=>{
    if(d.hidden)return `<tr><td>${esc(d.name)}</td><td colspan="${MK.length}" class="mut">비공개(5명 미만)</td><td>${tag('비공개')}</td></tr>`;
    const s=deptStats(d);
    return `<tr><td>${esc(d.name)} <span class="mut">(${esc(s.n)}명)</span></td>`+MK.map(k=>{const v=s.metrics[k];
      return v==null?'<td class="mut">-</td>':`<td style="background:${heatColor(v-cm[k])}" title="${esc(ML[k])}: ${v.toFixed(1)} (회사 평균 ${esc(cm[k])}, 차이 ${(v-cm[k]).toFixed(1)})">${v.toFixed(1)}</td>`}).join('')+`<td>${tag(d.org_grade)}</td></tr>`}).join('')+
   `<tr><td><b>회사 평균</b></td>${MK.map(k=>`<td><b>${esc(cm[k])}</b></td>`).join('')}<td></td></tr>`;
  $('dist').innerHTML='<tr><th>부서</th><th>상</th><th>중</th><th>하</th><th>분포</th></tr>'+ds.map(d=>{
    if(d.hidden)return `<tr><td>${esc(d.name)}</td><td colspan="4" class="mut">비공개(5명 미만)</td></tr>`;
    const s=deptStats(d),t=Math.max(1,s.n);
    const seg=GR.map(k=>`<i style="display:inline-block;height:100%;width:${clamp(s.grades[k]/t*100)}%;background:${gcol[k]};opacity:${!F.grade||F.grade===k?1:.25}"></i>`).join('');
    return `<tr><td>${esc(d.name)}</td>${GR.map(k=>`<td>${esc(s.grades[k])}</td>`).join('')}<td><div class="bar" style="min-width:160px;white-space:nowrap">${seg}</div></td></tr>`}).join('');
}

// ---- 4. 추이 (SVG)
function renderTrend(){
  const T=D.trend;
  if(!T){$('trend').innerHTML='<div class="mut">원본 데이터 없음: 월별 연장근로 추이는 원본 인사데이터 엑셀(근태 시트)이 있어야 표시됩니다.</div>';$('trLegend').innerHTML='';$('trNote').textContent='';return}
  const names=Object.keys(T.depts).filter(d=>!F.dept||d===F.dept);
  const W=900,H=300,L=44,R=12,Tp=12,B=28,n=T.months.length;
  const all=[...T.company,...names.flatMap(d=>T.depts[d])],mx=Math.max(10,Math.ceil(Math.max(...all)/5)*5);
  const x=i=>L+(n<2?0:i*(W-L-R)/(n-1)),y=v=>Tp+(H-Tp-B)*(1-v/mx);
  const col=i=>`hsl(${(i*47)%360},65%,62%)`;
  let s=`<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="부서별 월평균 연장근로 추이">`;
  for(let t=0;t<=4;t++){const v=mx*t/4;s+=`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="#33363d"/><text x="${L-6}" y="${y(v)+4}" fill="#9a9ea8" font-size="11" text-anchor="end">${v.toFixed(0)}</text>`}
  T.months.forEach((m,i)=>{if(n<=12||i%2===0)s+=`<text x="${x(i)}" y="${H-8}" fill="#9a9ea8" font-size="11" text-anchor="middle">${esc(m.slice(2))}</text>`});
  const line=(arr,c,w,dash,label)=>`<polyline fill="none" stroke="${c}" stroke-width="${w}" ${dash?'stroke-dasharray="6 4"':''} points="${arr.map((v,i)=>x(i)+','+y(v)).join(' ')}"><title>${esc(label)}</title></polyline>`+arr.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="2.5" fill="${c}"><title>${esc(label)} ${esc(T.months[i])}: ${esc(v)}h</title></circle>`).join('');
  names.forEach((d,i)=>{s+=line(T.depts[d],col(Object.keys(T.depts).indexOf(d)),1.6,false,d)});
  s+=line(T.company,'#ffffff',2.6,true,'회사 평균')+'</svg>';
  $('trend').innerHTML=s;
  $('trLegend').innerHTML=names.map(d=>`<span><i style="background:${col(Object.keys(T.depts).indexOf(d))}"></i>${esc(d)}</span>`).join('')+'<span><i style="background:#fff"></i>회사 평균(점선)</span>';
  $('trNote').textContent=`기간 ${T.months[0]} ~ ${T.months[n-1]} (기준월 이후 데이터 제외). 5명 미만 부서 제외. 등급·상태·검색 필터는 추이에 적용되지 않고 부서 필터만 연동됩니다.`;
}

// ---- 5. 상세
function renderDetail(){
  const V=D.validation||{};let h='<p><b>가설</b>: 초과근무 수준·증가, 평가 하락·낮은 등급, 근속 구간, 근태 악화, 연차 미사용이 퇴직 위험과 관련된다.</p>';
  if(V.label_available){
    h+=`<p><b>검증(퇴사라벨, 검증 전용)</b>: AUC ${esc(V.auc)} · 전체 퇴사율 ${esc(V.base_rate_pct)}% (퇴사 ${esc(V.positives)}/${esc(V.n)}명)</p><table><tr><th>등급</th><th>인원</th><th>퇴사</th><th>퇴사율</th></tr>`+
     Object.entries(V.by_grade||{}).map(([g,v])=>`<tr><td>${tag(g)}</td><td>${esc(v.n)}</td><td>${esc(v.left)}</td><td>${esc(v.left_rate_pct??'-')}%</td></tr>`).join('')+'</table>';
    const fa=V.feature_auc||{};
    h+='<p style="margin-top:10px"><b>지표별 AUC</b> (0.5 = 무신호, 0.5 미만 = 가설과 반대)</p><table><tr><th>지표</th><th>AUC</th><th>판정</th></tr>'+
     Object.entries(fa).map(([k,v])=>`<tr><td>${esc(ML[k]||k)}</td><td>${esc(v)}</td><td class="${v<0.5?'bad':''}">${v<0.5?'반례(가설과 반대 방향)':v<0.55?'약한 신호':'가설과 같은 방향'}</td></tr>`).join('')+'</table>';
    if((fa.ot_level??1)<0.5)h+=`<p class="warn">초과근무 반례: 초과근무 수준 지표의 AUC가 ${esc(fa.ot_level)}로 0.5 미만입니다. 초과근무가 많은 쪽이 오히려 덜 퇴사했습니다. 지표를 뒤집지 않고 그대로 두었으므로 해석에 주의하세요.</p>`;
  }else h+='<p class="mut">퇴사라벨이 없어 검증 수치가 없습니다.</p>';
  h+=`<p><b>미래 정보 제외</b>: 기준일 이후 근태 ${esc(V.excluded_future_attendance_rows??'-')}행, 평가 ${esc(V.excluded_future_review_rows??'-')}건을 점수에서 제외했습니다.</p>`;
  h+='<p><b>한계점</b></p><ul><li>퇴사자 수십 명 이하의 소표본에 맞춘 보정값이므로 매월 재검증이 필요합니다.</li><li>점수는 확률이 아닌 우선순위 참고용입니다.</li><li>결측 지표는 가용 지표로 재정규화하므로 결측 직원의 점수는 불확실성이 큽니다.</li><li>합성 데이터 기준 검증이며 실제 조직에서는 다를 수 있습니다.</li></ul>';
  $('detail').innerHTML=h;
}

function render(){renderCards();renderEmps();renderOrg();renderTrend()}
buildFilters();renderDetail();render();
</script></body></html>"""


def render(D):
    data = json.dumps(D, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", data)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", "--input", dest="results", required=True, help="퇴직위험_결과_YYYYMM.xlsx 또는 results.json")
    ap.add_argument("--source", default=None, help="(선택) 같은 달 원본 인사데이터 엑셀")
    ap.add_argument("--salt", default=DEFAULT_SALT, help="analyze.py 실행 때 쓴 --salt 와 같은 값")
    ap.add_argument("--out-dir", default=None, help="기본: 결과 파일이 있는 폴더")
    a = ap.parse_args()

    if not os.path.exists(a.results):
        die(f"결과 파일이 없습니다: {a.results}")
    res = load_results(a.results)
    check_results(res)
    src = None
    if a.source:
        if not os.path.exists(a.source):
            die(f"원본 파일이 없습니다: {a.source}")
        src = load_source(a.source, a.salt, res)      # 기준일 불일치/매칭 실패 시 여기서 중단(파일 생성 전)
    out = a.out_dir or os.path.dirname(os.path.abspath(a.results))
    pages = {"dashboard.html": render(build(res, src, "full")),
             "dashboard_share.html": render(build(res, src, "share"))}
    os.makedirs(out, exist_ok=True)
    for name, html_text in pages.items():             # 두 페이지가 모두 만들어진 뒤에만 기록
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(html_text)
        print("saved:", os.path.join(out, name))
    if not src:
        print("안내: 원본 데이터 없음 - 실제 지표와 월별 추이 패널은 사유만 표시됩니다.")


if __name__ == "__main__":
    main()
