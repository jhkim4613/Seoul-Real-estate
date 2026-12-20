"""새 API 두 개가 열렸는지, 어떤 항목이 오는지 확인하는 시험용 (키는 출력하지 않음)"""
import collections, os, sys, urllib.error, urllib.parse, urllib.request, time
import xml.etree.ElementTree as ET
K = urllib.parse.unquote(os.environ["DATA_GO_KR_KEY"].strip()) if "%" in os.environ["DATA_GO_KR_KEY"] else os.environ["DATA_GO_KR_KEY"].strip()
B = "https://apis.data.go.kr/1613000/"
def get(path, **q):
    for t in range(6):
        try:
            r = urllib.request.Request(B + path + "?" + urllib.parse.urlencode({"serviceKey": K, **q}), headers={"User-Agent": "Mozilla/5.0 banpo-price"})
            with urllib.request.urlopen(r, timeout=60) as f:
                x = ET.fromstring(f.read())
            return x.findtext(".//resultCode"), x.findtext(".//resultMsg"), int(x.findtext(".//totalCount") or 0), [{c.tag: (c.text or "").strip() for c in i} for i in x.findall(".//item")]
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}", e.read()[:200].decode("utf8", "replace").replace(K, "***"), 0, []
        except Exception as e:
            print("  재시도", type(e).__name__); time.sleep(5 * 2 ** t)
    return "실패", "", 0, []

import json, random
from concurrent.futures import ThreadPoolExecutor
t0 = time.time()
D = json.load(open("data/index.json")); rank = {a[0]: sum(x[1] for x in a[4]) for a in D["apts"]}
J = {}
for g in ("11650", "11680", "11710", "11440", "11170", "11200"):
    for m in ("202611", "202610", "202609", "202607", "202605"):
        for i in get("RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev", LAWD_CD=g, DEAL_YMD=m, numOfRows=1000, pageNo=1)[3]:
            J[i["aptSeq"]] = (g, i["umdCd"], i.get("landCd"), i["bonbun"].zfill(4), i["bubun"].zfill(4), i["aptNm"])
print("지번", len(J), round(time.time() - t0))
ids = sorted(J, key=lambda i: -rank.get(i, 0)); random.seed(1)
pick = ids[:90] + random.sample(ids[90:], 130)
def q(i, rows=100, page=1):
    g, u, l, b, j, n = J[i]
    return get("BldRgstHubService/getBrExposPubuseAreaInfo", sigunguCd=g, bjdongCd=u, platGbCd="0", bun=b, ji=j, numOfRows=rows, pageNo=page)
for r in (500, 1000):
    c, m, n, it = q(ids[0], r); print("한 번에", r, "→", c, n, len(it))
print("산 지번(landCd≠1)", sum(v[2] not in ("1", None) for v in J.values()))
out = {}
def one(i):
    c, m, n, it = q(i)
    return i, c, n, [[r.get(k) for k in ("dongNm", "hoNm", "flrNoNm", "exposPubuseGbCdNm", "mainAtchGbCdNm", "mainPurpsCdNm", "etcPurps", "area")] for r in it]
t0 = time.time()
with ThreadPoolExecutor(3) as p:
    for i, c, n, rows in p.map(one, pick):
        out[i] = {"name": J[i][5], "code": c, "total": n, "rows": rows}
print("조회", len(out), "초", round(time.time() - t0), collections.Counter((v["code"], v["total"] > 0) for v in out.values()))
json.dump(out, open("probe.json", "w"), ensure_ascii=False)
