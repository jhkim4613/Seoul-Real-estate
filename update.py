"""국토교통부 실거래가에서 아래 REGIONS 에 적은 지역(환경변수 REGION, 기본 서울)의 아파트 매매와 전세를 받아 저장합니다.
서울은 data/, 경기는 data/gg/ 아래에 같은 모양으로 둡니다.
  data/index.json          단지 목록과 평형별 요약 (첫 화면용)
  data/<구>-<동>.json       동별 매매 전체 (단지 화면용)
  data/rent/<구>-<동>.json  동별 전세: 분기별 중간값과 최근 1년 남짓의 계약
  data/lots.json           단지별 지번 (공급면적 조회용, supply.py 참고)
인증키는 환경변수 DATA_GO_KR_KEY 에서 읽습니다. 이 파일에 키를 적지 마세요.
`python3 update.py --rebuild` 는 새로 받지 않고, 저장된 거래로 index.json 만 다시 만듭니다."""
import collections, datetime as dt, glob, json, math, os, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from statistics import median

BASE = os.environ.get("API_BASE") or "https://apis.data.go.kr/1613000/"
SALE, RENT = "RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev", "RTMSDataSvcAptRent/getRTMSDataSvcAptRent"
# 지역별 시군구. 늘리려면 여기에 추가하면 새로 넣은 곳만 다음 실행 때 10년 치를 받습니다.
# 부천(2024)과 화성(2026)처럼 구가 새로 생긴 곳은 국토부가 예전 거래도 새 구 코드로 내주므로 새 코드만 적습니다.
REGIONS = {
    "seoul": {"out": "data", "gu": {"11650": "서초구", "11680": "강남구", "11710": "송파구", "11440": "마포구", "11170": "용산구", "11200": "성동구",
      "11590": "동작구", "11560": "영등포구", "11290": "성북구",
      "11740": "강동구", "11215": "광진구", "11470": "양천구", "11500": "강서구", "11410": "서대문구",
      "11140": "중구", "11110": "종로구", "11230": "동대문구", "11620": "관악구", "11530": "구로구",
      "11380": "은평구", "11350": "노원구", "11260": "중랑구", "11545": "금천구", "11320": "도봉구", "11305": "강북구"}},
    "gg": {"out": "data/gg", "gu": {
        "41111": "수원시 장안구", "41113": "수원시 권선구", "41115": "수원시 팔달구", "41117": "수원시 영통구",
        "41131": "성남시 수정구", "41133": "성남시 중원구", "41135": "성남시 분당구", "41150": "의정부시",
        "41171": "안양시 만안구", "41173": "안양시 동안구", "41192": "부천시 원미구", "41194": "부천시 소사구", "41196": "부천시 오정구",
        "41210": "광명시", "41220": "평택시", "41250": "동두천시", "41271": "안산시 상록구", "41273": "안산시 단원구",
        "41281": "고양시 덕양구", "41285": "고양시 일산동구", "41287": "고양시 일산서구", "41290": "과천시", "41310": "구리시",
        "41360": "남양주시", "41370": "오산시", "41390": "시흥시", "41410": "군포시", "41430": "의왕시", "41450": "하남시",
        "41461": "용인시 처인구", "41463": "용인시 기흥구", "41465": "용인시 수지구", "41480": "파주시", "41500": "이천시",
        "41550": "안성시", "41570": "김포시", "41591": "화성시 만세구", "41593": "화성시 효행구", "41595": "화성시 병점구",
        "41597": "화성시 동탄구", "41610": "광주시", "41630": "양주시", "41650": "포천시", "41670": "여주시",
        "41800": "연천군", "41820": "가평군", "41830": "양평군"}},
}
REGION = os.environ.get("REGION") or "seoul"
GU, OUT = REGIONS[REGION]["gu"], REGIONS[REGION]["out"]
NEW_MAX = int(os.environ.get("NEW_MAX") or 0)   # 한 번에 새로 받을 시군구 수 (0이면 제한 없음). 처음 받을 때 나눠 받기용
YEARS = 10       # 보관할 기간
RENT_MINUTES = float(os.environ.get("RENT_MINUTES") or 30)   # 한 번 실행할 때 전세 자료에 쓸 시간
AGAIN = 13       # 매일 다시 받는 최근 개월 수 (늦은 신고와 취소 반영)


def stop(msg):
    print("중단:", msg)
    sys.exit(1)


def months(today, n):
    k = today.year * 12 + today.month - 1
    return [f"{i // 12}{i % 12 + 1:02d}" for i in range(k - n + 1, k + 1)]


class Fail(Exception):
    """국토부에서 자료를 받지 못함"""


def fetch(key, api, gu, ym, tries=8):
    """한 구의 한 달 치 자료를 모두 받는다."""
    rows, page = [], 1
    while True:
        q = urllib.parse.urlencode({"serviceKey": key, "LAWD_CD": gu, "DEAL_YMD": ym, "pageNo": page, "numOfRows": 1000})
        req = urllib.request.Request(BASE + api + "?" + q, headers={"User-Agent": "Mozilla/5.0 banpo-price"})
        for t in range(tries):
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    root = ET.fromstring(r.read())
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise Fail(f"인증키가 거절됐습니다 (HTTP {e.code}). 키를 다시 확인하거나, 신청 직후라면 조금 뒤에 다시 실행하세요.")
                err = f"HTTP {e.code}"
            except (OSError, ET.ParseError) as e:
                err = str(getattr(e, "reason", "") or type(e).__name__)
            print(f"  {gu} {ym} 다시 시도 {t + 1}: {err}")
            if t == tries - 1:
                raise Fail(f"{gu} {ym} 자료를 받지 못했습니다 ({err}). 잠시 뒤 다시 실행하세요.")
            time.sleep(min(60, 5 * 2 ** t))
        code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
        if code not in ("00", "000"):
            raise Fail(f"국토부 응답 오류 {code}: {root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or ''}")
        items = root.findall(".//item")
        rows += items
        if not items or len(rows) >= int(root.findtext(".//totalCount") or 0):
            return rows
        page += 1


def parse(gu, it):
    """(동 코드, 동 이름, 단지 id, 단지명, 준공연도, 지번, [계약일, 전용면적, 층, 억, 직거래]) / 취소된 계약이면 None"""
    g = lambda k: (it.findtext(k) or "").strip()
    if g("cdealType") or g("cdealDay"):
        return None
    day = f"{int(g('dealYear'))}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}"
    deal = [day, round(float(g("excluUseAr")), 2), int(g("floor") or 0),
            round(int(g("dealAmount").replace(",", "")) / 10000, 4), int(g("dealingGbn") == "직거래")]
    dong = g("umdNm")
    return f"{gu}-{g('umdCd') or dong}", dong, g("aptSeq") or f"{gu}-{dong}-{g('aptNm')}", g("aptNm"), int(g("buildYear") or 0), [g("bonbun").zfill(4), g("bubun").zfill(4)], deal


def parse_rent(it):
    """전세만: (단지 id, 지번, [계약일, 전용면적, 층, 억, 0 신규 / 1 갱신 / 2 구분 없음]). 월세가 있으면 None"""
    g = lambda k: (it.findtext(k) or "").strip()
    if g("monthlyRent") not in ("", "0") or not g("deposit") or not g("aptSeq"):
        return None
    day = f"{int(g('dealYear'))}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}"
    return g("aptSeq"), g("jibun"), [day, round(float(g("excluUseAr")), 2), int(g("floor") or 0),
                                     round(int(g("deposit").replace(",", "")) / 10000, 4), {"신규": 0, "갱신": 1}.get(g("contractType"), 2)]


def quarter(day):
    return f"{day[:4]}-{(int(day[5:7]) - 1) // 3 * 3 + 1:02d}"


def price_index(deals):
    """같은 단지, 같은 평형끼리 비교한 분기별 가격 흐름 (첫 분기 = 1).
    어떤 단지가 많이 팔렸는지에 휘둘리지 않도록 log(가격) = 집 효과 + 분기 효과 로 나눈다."""
    rows = [((i, int(d[1])), quarter(d[0]), math.log(d[3])) for i, ds in deals for d in ds if not d[4]]
    n = collections.Counter(r[0] for r in rows)
    rows = [r for r in rows if n[r[0]] > 1]
    t = dict.fromkeys(sorted({r[1] for r in rows}), 0.0)
    def mean(k, val):
        tot, cnt = collections.defaultdict(float), collections.Counter()
        for r in rows:
            tot[r[k]] += val(r)
            cnt[r[k]] += 1
        return {a: tot[a] / cnt[a] for a in tot}, cnt
    for _ in range(80):
        home, _c = mean(0, lambda r: r[2] - t[r[1]])
        new, cnt = mean(1, lambda r: r[2] - home[r[0]])
        gap = max(abs((new[q] - new[min(t)]) - (t[q] - t[min(t)])) for q in t)
        t = new
        if gap < 1e-5:
            break
    base = t[min(t)]
    return [[q, round(math.exp(t[q] - base), 3), cnt[q]] for q in sorted(t)]


def dump(path, obj_lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write(obj_lines)


J = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def main():
    global GU
    rebuild = "--rebuild" in sys.argv
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key and not rebuild:
        stop("DATA_GO_KR_KEY 가 비어 있습니다. GitHub 저장소의 Secrets 에 넣어 주세요.")
    if "%" in key:  # 포털의 Encoding 키를 넣어도 동작하게
        key = urllib.parse.unquote(key)
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date()
    try:
        old = json.load(open(f"{OUT}/index.json", encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    if os.environ.get("SKIP_IF_TODAY") and old.get("updated") == today.isoformat() and not rebuild:
        print("오늘 자료를 이미 받았습니다.")
        return
    need = months(today, YEARS * 12 + 1)
    recent = months(today, AGAIN)
    redo = old.get("since", "999999") > need[0]               # 보관 기간을 늘렸거나 첫 실행
    have = set() if redo else {g["id"] for g in old.get("gu", [])}
    new = [g for g in GU if g not in have]
    if NEW_MAX and len(new) > NEW_MAX:          # 나머지는 다음 실행 때
        print(f"새로 받을 곳 {len(new)}곳 중 {NEW_MAX}곳만 이번에 받습니다.")
        GU = {g: n for g, n in GU.items() if g in have or g in new[:NEW_MAX]}
    if rebuild:
        GU = {g: n for g, n in GU.items() if g in have}
    plan = {g: recent if g in have else need for g in GU}      # 구별로 받을 달
    if rebuild:
        if not GU:
            stop("저장된 자료가 없습니다. --rebuild 없이 실행하세요.")
        plan = {g: [] for g in GU}
        today = dt.date.fromisoformat(old["updated"])
    for g in GU:
        print(f"{GU[g]}: {len(plan[g])}개월 치를 받습니다.", flush=True)

    dongs, info = {}, {}                       # 동 코드: 이름 / 단지 id: [이름, 동 코드, 준공]
    deals = collections.defaultdict(list)      # 단지 id: 거래들
    if have:
        keep = {a[0]: a for a in old["apts"] if a[2][:5] in GU}
        dongs = dict(old["dongs"])
        info = {i: [a[1], a[2], a[3]] for i, a in keep.items()}
        start = "9999" if rebuild else f"{recent[0][:4]}-{recent[0][4:]}-01"
        for p in glob.glob(f"{OUT}/[0-9]*-[0-9]*.json"):   # 동별 거래 파일만 (지도 파일은 건드리지 않음)
            for i, ds in json.load(open(p, encoding="utf-8")).items():
                if i in keep:
                    deals[i] = [d for d in ds if d[0] < start]

    skip = set()   # 처음 받다가 실패한 곳: 이번에는 빼고 다음 실행 때 처음부터 다시

    def job(a):
        if a[0] in skip:
            return a, []
        try:
            return a, [r for r in (parse(a[0], it) for it in fetch(key, SALE, *a)) if r]
        except Fail as e:
            if a[0] in have:
                stop(str(e))
            print(f"  {GU[a[0]]}: 이번에는 건너뜁니다 ({e})", flush=True)
            skip.add(a[0])
            return a, []

    def load(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    lots = load(f"{OUT}/lots.json")
    jobs, count, newest = [(g, ym) for g in GU for ym in plan[g]], collections.Counter(), {}
    with ThreadPoolExecutor(3) as pool:
        for n, ((g, ym), rows) in enumerate(pool.map(job, jobs), 1):
            count[g] += len(rows)
            for dc, dn, i, name, built, lot, d in rows:
                dongs[dc] = dn
                lots[i] = lot
                deals[i].append(d)
                if d[0] >= newest.get(i, ""):   # 이름이 바뀐 단지는 최근 이름으로
                    newest[i] = d[0]
                    info[i] = [name, dc, built]
            if n % 60 == 0:
                print(f"  {n}/{len(jobs)}", flush=True)
    if skip:
        GU = {g: n for g, n in GU.items() if g not in skip}
        for i in [i for i in info if info[i][1][:5] in skip]:
            del info[i], deals[i]
    for g in GU:
        if not count[g] and not rebuild:
            stop(f"{GU[g]} 거래가 한 건도 없습니다. 기존 자료를 그대로 둡니다.")

    # 전세: 분기별 중간값(갱신 계약 제외)은 오래 보관하고, 낱개 계약은 최근 1년 남짓만 둔다.
    # 최근 것부터 분기 단위로 받아 나가고, 시간이 다 되거나 서버가 막히면 받은 데까지만 저장한다. 매매 자료에는 영향이 없다.
    rq_all, rd_all = {}, {}          # 단지 id: {평형: {분기: [중간값, 건수]}} / 단지 id: 최근 계약들
    for p in glob.glob(f"{OUT}/rent/*.json"):
        for i, v in load(p).items():
            rq_all[i] = {int(z): {q: [m, n] for q, m, n in r} for z, r in v["q"].items()}
            rd_all[i] = [tuple(d) for d in v["d"]]
    reach = load(f"{OUT}/rent_reach.json")                        # 구별로 어느 분기까지 받았는지
    every = collections.defaultdict(list)
    for m in need:
        every[quarter(f"{m[:4]}-{m[4:]}-01")].append(m)
    rq = quarter(f"{recent[0][:4]}-{recent[0][4:]}-01")
    if not any(rq == q for q in every):
        rq = min(every)
    deadline, t0 = time.time() + RENT_MINUTES * 60, time.time()

    def rent_gu(g):
        """한 구: 최근 분기들을 새로 받고, 아직 안 받은 과거를 최근 쪽부터 채운다"""
        last = reach.get(g, rq)
        old_q = [q for q in sorted(every, reverse=True) if q < last]
        out, lo = [], reach.get(g)
        for qs in [[q for q in every if q >= rq]] + [[q] for q in old_q]:
            if time.time() > deadline:
                break
            try:
                got = [r for q in qs for m in every[q] for r in map(parse_rent, fetch(key, RENT, g, m, 5)) if r]
            except Fail as e:
                print(f"  {GU[g]} 전세는 여기까지: {e}", flush=True)
                break
            out += got
            lo = min(lo or qs[0], min(qs))
        return g, out, lo

    if not rebuild:
        with ThreadPoolExecutor(3) as pool:
            for g, rows, lo in pool.map(rent_gu, GU):
                if not rows:
                    continue
                reach[g] = lo
                new = collections.defaultdict(set)
                for i, jibun, d in rows:
                    new[i].add(tuple(d))
                    m = jibun.split("-")
                    if i not in lots and all(x.isdigit() for x in m):
                        lots[i] = [m[0].zfill(4), (m[1] if len(m) > 1 else "0").zfill(4)]
                for i in {i for i in rd_all if i in info and info[i][1].startswith(g)}:
                    rd_all[i] = []                                  # 최근 기간은 통째로 바꾼다 (취소, 정정 반영)
                    for r in rq_all[i].values():
                        for q in [q for q in r if q >= rq]:
                            del r[q]
                for i, ds in new.items():
                    rd_all[i] = sorted(d for d in ds if d[0] >= rq)
                    tmp = collections.defaultdict(list)
                    for d in ds:
                        if d[4] != 1:
                            tmp[int(d[1]), quarter(d[0])].append(d[3])
                    for (z, q), v in tmp.items():
                        rq_all.setdefault(i, {}).setdefault(z, {})[q] = [round(median(v), 4), len(v)]
                print(f"{GU[g]} 전세: {len(rows):,}건, {lo}부터", flush=True)
        print(f"전세 {round((time.time() - t0) / 60)}분", flush=True)

    def back(m):
        k = today.year * 12 + today.month - 1 - m
        return f"{k // 12}-{k % 12 + 1:02d}-01"

    def jeonse(i, z, sales):
        """[전세 중간값, 건수, 매매 중간값, 건수, 개월]: 최근 6개월, 한쪽이라도 없으면 12개월"""
        for m in (6, 12):
            a = [d[3] for d in rd_all.get(i, []) if int(d[1]) == z and d[4] != 1 and d[0] >= back(m)]
            b = [d[3] for d in sales if not d[4] and d[0] >= back(m)]
            if a and b:
                return [round(median(a), 4), len(a), round(median(b), 4), len(b), m]
        return [round(median(a), 4) if a else 0, len(a), 0, 0, 12]

    supply = load(f"{OUT}/supply.json")
    os.makedirs(f"{OUT}/rent", exist_ok=True)
    by_dong = collections.defaultdict(dict)
    apts = []
    for i in sorted(info):
        ds = sorted(deals[i])
        if not ds:
            continue
        by_dong[info[i][1]][i] = ds
        sizes = collections.defaultdict(list)
        for d in ds:
            sizes[int(d[1])].append(d)
        # 평형별 요약: [전용 ㎡, 거래 수, 최근 계약일, 층, 억, 직거래, 최고가, 최고가 연월, 최근 거래의 정확한 전용면적,
        #              전세 중간값, 건수, 매매 중간값, 건수, 기준 개월, 공급/전용 비율]
        rows = []
        for s, v in sorted(sizes.items()):
            last, top = v[-1], max(v, key=lambda d: d[3])
            rows.append([s, len(v), last[0], last[2], last[3], last[4], top[3], top[0][:7], last[1], *jeonse(i, s, v), supply.get(i, {}).get("r", {}).get(str(s), 0)])
        # 단지 전체 거래량: [최근 3개월, 최근 12개월]. 취소와 직거래는 뺀다(새 단지가 한꺼번에 넘기는 물량이 주로 직거래라서)
        apts.append([i, *info[i], rows, [sum(d[0] >= back(3) and not d[4] for d in ds), sum(d[0] >= back(12) and not d[4] for d in ds)]])

    # 구별 요약: 전용 84㎡ 최근 3개월 중간값, 같은 집끼리 비교한 분기별 흐름
    k = today.year * 12 + today.month - 1 - 3
    since3 = f"{k // 12}-{k % 12 + 1:02d}-01"
    def ratio(mine):
        """구별 전세가율: 같은 단지, 같은 평형의 전세/매매 중간값 비율을 구하고 그 가운데 값을 쓴다"""
        hist, now = collections.defaultdict(list), []
        for i, ds in mine:
            sale = collections.defaultdict(list)
            for d in ds:
                if not d[4]:
                    sale[int(d[1]), quarter(d[0])].append(d[3])
            for (z, q), v in sale.items():
                r = rq_all.get(i, {}).get(z, {}).get(q)
                if r:
                    hist[q].append(r[0] / median(v))
            for z in {int(d[1]) for d in ds}:
                a, an, b, bn, m = jeonse(i, z, [d for d in ds if int(d[1]) == z])
                if b and m == 6:
                    now.append(a / b)
        return {"jr": [round(median(now), 4) if now else 0, len(now)], "jq": [[q, round(median(v), 4), len(v)] for q, v in sorted(hist.items())]}

    gus = []
    for g in GU:
        mine = [(i, ds) for i, ds in deals.items() if ds and info[i][1].startswith(g)]
        v = [d[3] for _, ds in mine for d in ds if 84 <= d[1] <= 85 and d[0] >= since3 and not d[4]]
        # 전용면적 1평(3.305785㎡)당 가격: 모든 평형의 최근 3개월 중간값
        per = [d[3] / d[1] * 3.305785 for _, ds in mine for d in ds if d[0] >= since3 and not d[4]]
        gus.append({"id": g, "name": GU[g], "now": [round(median(v), 4) if v else 0, len(v)], "py": [round(median(per), 4) if per else 0, len(per)], "q": price_index(mine), **ratio(mine)})

    for p in glob.glob(f"{OUT}/[0-9]*-[0-9]*.json"):   # 동별 거래 파일만 (지도 파일은 건드리지 않음)
        os.remove(p)
    for dc, a in by_dong.items():   # 거래 한 건이 한 줄
        dump(f"{OUT}/{dc}.json", "{" + ",\n".join(f"{J(i)}:[\n" + ",\n".join(J(d) for d in ds) + "\n]" for i, ds in a.items()) + "}\n")
    for p in glob.glob(f"{OUT}/rent/*.json"):
        os.remove(p)
    for dc, a in by_dong.items():
        rows = []
        for i in a:
            q, ds = {str(z): [[k, *v] for k, v in sorted(r.items())] for z, r in sorted(rq_all.get(i, {}).items()) if r}, rd_all.get(i, [])
            if q or ds:
                rows.append(f'{J(i)}:{{"q":{J(q)},\n"d":[' + ",\n".join(J(d) for d in ds) + "]}")
        dump(f"{OUT}/rent/{dc}.json", "{" + ",\n".join(rows) + "}\n")
    dump(f"{OUT}/rent_reach.json", J(reach) + "\n")
    dump(f"{OUT}/lots.json", "{\n" + ",\n".join(f"{J(i)}:{J(lots[i])}" for i in sorted(lots) if i in info) + "\n}\n")
    since = old["since"] if have else need[0]
    os.makedirs(OUT, exist_ok=True)
    dump(f"{OUT}/index.json", '{"updated":"%s","since":"%s",\n"gu":%s,\n"dongs":%s,\n"apts":[\n%s\n]}\n' % (
        today.isoformat(), since, J(gus), J({k: dongs[k] for k in sorted(by_dong)}), ",\n".join(J(a) for a in apts)))
    for g in GU:
        a = [x for x in apts if x[2].startswith(g)]
        print(f"{GU[g]}: {len(a)}개 단지, 거래 {sum(r[1] for x in a for r in x[4]):,}건")


if __name__ == "__main__":
    main()
