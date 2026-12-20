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
print("== 전월세")
for g, m in (("11680", "202611"), ("11680", "202012")):
    c, msg, n, it = get("RTMSDataSvcAptRent/getRTMSDataSvcAptRent", LAWD_CD=g, DEAL_YMD=m, numOfRows=1000, pageNo=1)
    print(g, m, c, msg, n, len(it))
    if it:
        print(" 항목", sorted({k for i in it for k in i}))
        e = [i for i in it if i.get("aptNm") == "은마"][:3]
        for i in e: print("  ", i)
        print(" 계약유형", collections.Counter(i.get("contractType") for i in it), "전세", sum(i.get("monthlyRent") in ("0", "") for i in it), "aptSeq 빈값", sum(not i.get("aptSeq") for i in it))
print("== 매매(지번 확인) + 건축물대장")
want = {"11680": ["은마", "래미안대치팰리스"], "11200": ["센트라스"], "11710": ["파크리오", "헬리오시티"], "11650": ["래미안퍼스티지", "래미안원베일리"]}
for g, names in want.items():
    seen = {}
    for m in ("202611", "202610"):
        for i in get("RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev", LAWD_CD=g, DEAL_YMD=m, numOfRows=1000, pageNo=1)[3]:
            if i.get("aptNm") in names: seen.setdefault(i["aptNm"], i)
    for nm, i in seen.items():
        print("--", nm, {k: i.get(k) for k in ("umdCd", "landCd", "bonbun", "bubun", "jibun", "aptSeq", "excluUseAr")})
        c, msg, n, it = get("BldRgstHubService/getBrExposPubuseAreaInfo", sigunguCd=g, bjdongCd=i.get("umdCd"), platGbCd="0", bun=i.get("bonbun", "").zfill(4), ji=i.get("bubun", "").zfill(4), numOfRows=100, pageNo=1)
        print("  대장", c, msg, "총", n, "받음", len(it))
        if it and nm in ("은마",): print("  항목", list(it[0]))
        for r in it[:14]: print("   ", r.get("dongNm"), r.get("hoNm"), r.get("flrNoNm"), "|", r.get("exposPubuseGbCdNm"), r.get("mainAtchGbCdNm"), r.get("mainPurpsCdNm"), "/", r.get("etcPurps"), r.get("area"))
