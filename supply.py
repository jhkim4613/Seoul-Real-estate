"""건축물대장(전유공용면적)에서 단지, 평형별 공급면적 비율을 구해 data/supply.json 에 모읍니다.
공급면적 = 전용면적 + 주거공용(계단, 복도, 벽체 등). 주차장, 기계실, 주민시설 같은 기타공용은 뺍니다.
한 번 실행할 때 정해진 횟수만 조회하고, 다음 실행 때 이어서 합니다. 애매하면 추정하지 않고 비워 둡니다."""
import collections, datetime as dt, glob, json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from statistics import median

URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrExposPubuseAreaInfo"
BASE = {"seoul": "data", "gg": "data/gg"}[os.environ.get("REGION") or "seoul"]   # update.py 의 REGIONS 와 같게
OUT = f"{BASE}/supply.json"
CALLS = int(os.environ.get("SUPPLY_CALLS") or 3000)      # 한 번 실행할 때 최대 조회 수
MINUTES = float(os.environ.get("SUPPLY_MINUTES") or 45)  # 최대 실행 시간
AGAIN = 180                                              # 못 구한 단지를 다시 찾아볼 때까지 며칠

GOOD = re.compile(r"계단|복도|벽|승강|엘리|ELEV|E/?V|홀|현관|로비|발코니|코아|^(공유면적|공용면적|공용|세대공용|전용공용부|주거공용)$", re.I)
BAD = re.compile(r"주차|기계|전기|기전|변전|펌프|관리|경비|경로|노인|주민|물탱|탱크|저수|집수|보일러|보이라|창고|대피|방재|MDF|M\.D\.F|엠디|발전|정화|보육|어린이|놀이|유치|도서|문고|독서|휘트|헬스|운동|체육|커뮤|부대|복리|복지|통신|감시|상가|근린|DA|피트|PIT|제연|쓰레기|재활|지하실|지하층|설비|화장실|기사|회의|피난|굴뚝|자전거|숙직|공동구|연회|라운지|게스트|샤워|가스|열교환", re.I)


class Stop(Exception):
    pass


lock, used, t0 = threading.Lock(), [0], time.time()


def page(key, lot, n):
    with lock:
        if used[0] >= CALLS or time.time() - t0 > MINUTES * 60:
            raise Stop
        used[0] += 1
    q = urllib.parse.urlencode({"serviceKey": key, **lot, "numOfRows": 100, "pageNo": n})
    for t in range(6):
        try:
            r = urllib.request.Request(URL + "?" + q, headers={"User-Agent": "Mozilla/5.0 banpo-price"})
            with urllib.request.urlopen(r, timeout=40) as f:
                x = ET.fromstring(f.read())
            if (x.findtext(".//resultCode") or "") not in ("00", "000"):
                raise Stop      # 하루 한도를 넘겼거나 점검 중
            g = lambda i, k: (i.findtext(k) or "").strip()
            return int(x.findtext(".//totalCount") or 0), [
                ((g(i, "dongNm"), g(i, "hoNm")), g(i, "exposPubuseGbCdNm"), g(i, "mainAtchGbCdNm"), g(i, "flrNoNm"), g(i, "etcPurps"), float(g(i, "area") or 0))
                for i in x.findall(".//item")]
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise Stop
        except (OSError, ET.ParseError):
            pass
        time.sleep(min(40, 3 * 2 ** t))
    raise Stop


def units(rows, cut, areas, old):
    """세대별로 묶어 (전용면적, 공급/전용 비율)을 낸다. 규칙에 안 맞는 세대는 버린다."""
    by = collections.OrderedDict()
    for r in rows:
        by.setdefault(r[0], []).append(r)
    by = list(by.values())
    for rs in by[1 if cut[0] else 0:len(by) - 1 if cut[1] else None]:   # 쪽 경계에서 잘린 세대 제외
        own = [r[5] for r in rs if r[1] == "전유"]
        if len(own) != 1 or not any(abs(own[0] - a) < .06 for a in areas):
            continue
        add = vague = under = 0
        for _, kind, part, fl, use, area in rs:
            if kind != "공용" or part != "주건축물":
                continue
            good, bad = (bool(GOOD.search(use)), bool(BAD.search(use))) if use else ("지" not in fl, "지" in fl)
            if good and not bad:
                add += area
            elif not bad or good:
                vague += area
            else:
                under += area
        # 1998년 이전 단지는 본건물에 지하실, 대피소를 따로 적었거나 공용면적이 적게 적힌 경우
        # 실제 분양 평형과 달라서 쓰지 않는다
        if old and under > .03 * own[0]:
            continue
        if vague <= .02 * own[0] and (1.25 if old else 1.10) <= (own[0] + add) / own[0] <= 1.75:
            yield int(own[0]), (own[0] + add) / own[0]


def one(key, i, lot, sizes, areas, old):
    """sizes: {평형: 거래 수}. 거래의 95%를 차지하는 평형을 확인하면 멈춘다"""
    got, seen, n, total = collections.defaultdict(list), 0, 1, None
    while True:
        cnt, rows = page(key, lot, n)
        pages = (cnt + 99) // 100
        if total is None:
            total = pages
            # 첫 쪽 다음에는 전체에 고르게 흩어진 쪽을 본다
            order = iter(dict.fromkeys(min(total, 2 + (total - 1) * k // 7) for k in range(7)))
        for s, r in units(rows, (n > 1, n < total), areas, old):
            got[s].append(r)
        seen += 1
        if not total or sum(c for s, c in sizes.items() if len(got.get(s, [])) >= 2) >= .95 * sum(sizes.values()) or (seen >= 3 and not got):
            break
        n = next((p for p in order if p > 1), None)
        if n is None:
            break
    return {str(s): round(median(v), 3) for s, v in sorted(got.items())}


def main():
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    key = urllib.parse.unquote(key) if "%" in key else key
    if not key:
        sys.exit("DATA_GO_KR_KEY 가 비어 있습니다.")
    idx = json.load(open(f"{BASE}/index.json", encoding="utf-8"))
    lots = json.load(open(f"{BASE}/lots.json", encoding="utf-8"))
    try:
        done = json.load(open(OUT, encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    today = dt.date.fromisoformat(idx["updated"])
    old = (today - dt.timedelta(days=AGAIN)).isoformat()
    areas = {}
    for p in glob.glob(f"{BASE}/[0-9]*-[0-9]*.json"):
        for i, ds in json.load(open(p, encoding="utf-8")).items():
            areas[i] = {d[1] for d in ds}
    todo = [a for a in idx["apts"] if a[0] in lots and (a[0] not in done or not done[a[0]]["r"] and done[a[0]]["d"] < old)]
    todo.sort(key=lambda a: -sum(s[1] for s in a[4]))       # 거래 많은 단지부터
    print(f"남은 단지 {len(todo)}곳", flush=True)

    def job(a):
        bun, ji = lots[a[0]]
        lot = {"sigunguCd": a[2][:5], "bjdongCd": a[2][6:], "platGbCd": 0, "bun": bun, "ji": ji}
        try:
            return a[0], one(key, a[0], lot, {s[0]: s[1] for s in a[4]}, areas[a[0]], a[3] < 1998)
        except Stop:
            return a[0], None
        except Exception as e:      # 한 단지 때문에 전체가 멈추지 않게
            print(f"  {a[1]}: {type(e).__name__} {e}", flush=True)
            return a[0], None

    n = ok = 0
    with ThreadPoolExecutor(4) as pool:
        for i, r in pool.map(job, todo):
            if r is not None:
                done[i] = {"d": today.isoformat(), "r": r}
                n += 1
                ok += bool(r)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(f'"{i}":' + json.dumps(done[i], separators=(",", ":")) for i in sorted(done)) + "\n}\n")
    print(f"조회 {used[0]}회, 확인 {n}곳(공급면적 구함 {ok}곳), 누적 {len(done)}곳 중 {sum(bool(v['r']) for v in done.values())}곳")


if __name__ == "__main__":
    main()
