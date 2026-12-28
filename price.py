"""건축물대장(주택가격)에서 호별 공동주택 공시가격을 받아 data/price/<단지>.json 에 모읍니다.
  s: {전용면적: [올해 중간값, 작년 중간값, 세대 수]}, u: {동: [[호, 올해, 작년], ...]}  (단위 만원, 없으면 0)
이미 받은 단지는 건너뛰고, 정해진 횟수나 시간을 넘기면 다음 실행 때 이어서 합니다.
내년 공시가격이 나오면 YEAR 를 올리고 data/price 를 지운 뒤 다시 받으면 됩니다(tax.js, index.html 도 함께 고칠 것)."""
import collections, json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from statistics import median

YEAR = 2026
API, OUT = "https://apis.data.go.kr/1613000/BldRgstHubService/", "data/price"
CALLS = int(os.environ.get("PRICE_CALLS") or 3000)
MINUTES = float(os.environ.get("PRICE_MINUTES") or 100)
PART, PARTS = (int(x) for x in (os.environ.get("PRICE_PART") or "0/1").split("/"))   # 여러 대가 나눠 받을 때


class Stop(Exception):
    pass


pages = ThreadPoolExecutor(8)       # 쪽을 동시에 받는 일꾼
lock, used, t0 = threading.Lock(), collections.Counter(), time.time()


def page(key, op, lot, n, tries=7, **more):
    with lock:
        if sum(used.values()) >= CALLS or time.time() - t0 > MINUTES * 60:
            raise Stop("정해진 양을 다 받음")
        used[op] += 1
    q = urllib.parse.urlencode({"serviceKey": key, **lot, **more, "numOfRows": 100, "pageNo": n})
    why = ""
    for t in range(tries):
        try:
            r = urllib.request.Request(API + op + "?" + q, headers={"User-Agent": "Mozilla/5.0 banpo-price"})
            with urllib.request.urlopen(r, timeout=20) as f:
                x = ET.fromstring(f.read())
            if (x.findtext(".//resultCode") or "") in ("00", "000"):
                return int(x.findtext(".//totalCount") or 0), [{c.tag: (c.text or "").strip() for c in i} for i in x.findall(".//item")]
            why = x.findtext(".//resultMsg") or x.findtext(".//returnAuthMsg") or "알 수 없는 응답"
            if "LIMIT" in why.upper():
                raise Stop(why)
        except urllib.error.HTTPError as e:
            why = f"HTTP {e.code}"
            if e.code in (401, 403, 429):
                raise Stop(why)
        except (OSError, ET.ParseError, ValueError) as e:
            why = type(e).__name__
        except Exception as e:      # http.client 쪽 오류
            if isinstance(e, Stop):
                raise
            why = type(e).__name__
        time.sleep(min(20, 2 * 2 ** t))
    raise Stop(f"{op} 응답 없음 ({why})")


def full(key, op, lot, **more):
    n, rows = page(key, op, lot, 1, **more)
    for r in pages.map(lambda p: page(key, op, lot, p, **more)[1], range(2, (n + 99) // 100 + 1)):
        rows += r
    return rows


def prices(key, lot, year):
    """{대장번호: 만원}. 같은 해 값이 여러 번 실려 있으면 나중에 실린 값을 쓴다"""
    spans = [("0601", "1231"), ("0401", "0531")] if year == YEAR else [("0401", "1231")]
    best = {}
    for a, b in spans:
        for r in full(key, "getBrHsprcInfo", lot, startDate=f"{year}{a}", endDate=f"{year}{b}"):
            if r.get("stdDay", "")[:4] == str(year) and r.get("hsprc", "").isdigit() and int(r["hsprc"]):
                k, v = r["mgmBldrgstPk"], (r.get("crtnDay", ""), r["stdDay"], int(r["hsprc"]) // 10000)
                if k not in best or v > best[k]:
                    best[k] = v
        if best:
            break
    return {k: v[2] for k, v in best.items()}


def sizes(key, lot, want, areas, now):
    """몇 쪽만 골라 {대장번호: 전용면적(정수)}. 거래되는 평형이 세 세대씩 확인되면 멈춘다.
    실거래 전용면적과 정확히 맞는 세대만 쓴다. 오래된 단지는 대장의 전유면적에 공용면적이 섞여 있어서,
    맞는 세대가 절반이 안 되면 평형을 구분하지 않는다."""
    seen = 0
    got, n, last, order = {}, 1, None, iter(())
    while n:
        cnt, rows = page(key, "getBrExposPubuseAreaInfo", lot, n)
        if last is None:
            last = (cnt + 99) // 100
            order = iter(p for p in dict.fromkeys(1 + (last - 1) * k // 7 for k in (4, 2, 6, 1, 5, 3, 7)) if p > 1)
        own = collections.defaultdict(list)
        for r in rows:
            if r.get("exposPubuseGbCdNm") == "전유":
                own[r["mgmBldrgstPk"]].append(float(r.get("area") or 0))
        for k, v in own.items():
            if k in now:            # 상가 제외
                seen += 1
                if len(v) == 1 and any(abs(v[0] - a) < .06 for a in areas):
                    got[k] = int(v[0])
        c = collections.Counter(got.values())
        if sum(w for s, w in want.items() if c[s] >= 3) >= .95 * sum(want.values()):
            break
        n = next(order, None)
    return got if len(got) >= seen / 2 else {}


def one(key, lot, want, areas):
    now = prices(key, lot, YEAR)
    if not now:
        return {"s": {}, "u": {}}
    old, area = prices(key, lot, YEAR - 1), sizes(key, lot, want, areas, now)
    units, line = [], collections.defaultdict(set)
    for r in full(key, "getBrExposInfo", lot):
        k = r["mgmBldrgstPk"]
        if k not in now:
            continue            # 상가처럼 공시가격이 없는 곳
        dong = re.sub(r"^제|\s|동$", "", r.get("dongNm", ""))
        ho = re.sub(r"\s|호$", "", r.get("hoNm", ""))
        ho = re.sub(r"^제?\d+층제?|^제", "", ho) or ho
        ln = (dong, int(ho) % 100) if re.fullmatch(r"\d{3,4}", ho) else (dong, ho)     # 같은 라인은 같은 평형
        units.append((dong, ho, k, ln))
        if k in area:
            line[ln].add(area[k])
    by, u = collections.defaultdict(list), collections.defaultdict(dict)
    for dong, ho, k, ln in units:
        u[dong][ho] = [ho, now[k], old.get(k, 0)]
        s = area.get(k) or (next(iter(line[ln])) if len(line.get(ln, ())) == 1 else 0)
        if s in want:
            by[s].append((now[k], old.get(k, 0)))
    num = lambda h: (int(re.sub(r"\D", "", h) or 0), h)
    return {
        "s": {str(s): [round(median(a for a, _ in v)), round(median([b for _, b in v if b] or [0])), len(v)] for s, v in sorted(by.items())},
        "u": {d: sorted(u[d].values(), key=lambda x: num(x[0])) for d in sorted(u, key=num)},
    }


def main():
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    key = urllib.parse.unquote(key) if "%" in key else key
    if not key:
        sys.exit("DATA_GO_KR_KEY 가 비어 있습니다.")
    # 서울(data)과 경기(data/gg)를 한 목록으로. 단지 id 가 겹치지 않아서 결과는 data/price 한 곳에 둔다
    apts, lots, base = [], {}, {}
    for b in ("data", "data/gg"):
        if os.path.exists(f"{b}/index.json"):
            for a in json.load(open(f"{b}/index.json", encoding="utf-8"))["apts"]:
                apts.append(a)
                base[a[0]] = b
            lots.update(json.load(open(f"{b}/lots.json", encoding="utf-8")))
    os.makedirs(OUT, exist_ok=True)
    todo = [a for a in apts if a[0] in lots and not os.path.exists(f"{OUT}/{a[0]}.json")]
    todo.sort(key=lambda a: -sum(s[1] for s in a[4]))       # 거래 많은 단지부터
    print(f"남은 단지 {len(todo)}곳", flush=True)
    todo = todo[PART::PARTS]
    if not todo:
        return
    areas = {}
    for b, d in {(base[a[0]], a[2]) for a in todo}:
        for i, ds in json.load(open(f"{b}/{d}.json", encoding="utf-8")).items():
            areas[i] = {x[1] for x in ds}
    halt, n = [], collections.Counter()

    def job(a):
        if halt:
            return
        bun, ji = lots[a[0]]
        lot = {"sigunguCd": a[2][:5], "bjdongCd": a[2][6:], "platGbCd": 0, "bun": bun, "ji": ji}
        try:
            r = one(key, lot, {s[0]: s[1] for s in a[4]}, areas[a[0]])
        except Stop as e:
            halt.append(str(e))
            return
        except Exception as e:      # 한 단지 때문에 전체가 멈추지 않게
            print(f"  {a[1]}: {type(e).__name__} {e}", flush=True)
            return
        with open(f"{OUT}/{a[0]}.json", "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, separators=(",", ":"))
        n["단지"] += 1
        n["공시가격 있음"] += bool(r["u"])
        n["평형까지 확인"] += bool(r["s"])
        if n["단지"] % 10 == 1:
            print(f"  {time.time() - t0:.0f}초 {dict(n)} {a[1]}", flush=True)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(job, todo))
    print(f"{(time.time() - t0) / 60:.0f}분, 조회 {dict(used)}, {dict(n)}, 멈춘 까닭: {halt[:1] or '끝까지 받음'}")


if __name__ == "__main__":
    main()
