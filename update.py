"""국토교통부 실거래가에서 반포 다섯 단지의 전용 84㎡ 매매를 받아 data.json 으로 저장합니다.
인증키는 환경변수 DATA_GO_KR_KEY 에서 읽습니다. 이 파일에 키를 적지 마세요."""
import datetime as dt, json, os, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

URL = os.environ.get("API_URL") or "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
SEOCHO = "11650"
OUT = "data.json"
YEARS = 10       # 보관할 기간. 늘리면 다음 실행 때 빠진 과거 자료를 한 번에 받습니다
AGAIN = 13       # 매일 다시 받는 최근 개월 수 (늦은 신고와 취소 반영)
# 화면용 id: (국토부 단지 일련번호, 국토부 단지명)
APTS = {
    "onebailey": ("11650-5126", "래미안원베일리"),
    "acro": ("11650-4440", "아크로리버파크"),
    "firstige": ("11650-3559", "래미안퍼스티지"),
    "xi": ("11650-3500", "반포자이"),
    "mido": ("11650-172", "반포미도"),
}


def stop(msg):
    print("중단:", msg)
    sys.exit(1)


def months(today, n):
    k = today.year * 12 + today.month - 1
    return [f"{i // 12}{i % 12 + 1:02d}" for i in range(k - n + 1, k + 1)]


def fetch(key, ym):
    """한 달 치 서초구 거래를 모두 받는다."""
    rows, page = [], 1
    while True:
        q = urllib.parse.urlencode({"serviceKey": key, "LAWD_CD": SEOCHO, "DEAL_YMD": ym, "pageNo": page, "numOfRows": 1000})
        req = urllib.request.Request(URL + "?" + q, headers={"User-Agent": "Mozilla/5.0 banpo-price"})
        for t in range(8):
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    root = ET.fromstring(r.read())
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    stop(f"인증키가 거절됐습니다 (HTTP {e.code}). 키를 다시 확인하거나, 신청 직후라면 조금 뒤에 다시 실행하세요.")
                err = f"HTTP {e.code}"
            except (OSError, ET.ParseError) as e:
                err = str(getattr(e, "reason", "") or type(e).__name__)
            print(f"  {ym} 다시 시도 {t + 1}: {err}")
            if t == 7:
                stop(f"{ym} 자료를 받지 못했습니다 ({err}). 잠시 뒤 다시 실행하세요.")
            time.sleep(min(60, 5 * 2 ** t))
        code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
        if code not in ("00", "000"):
            stop(f"국토부 응답 오류 {code}: {root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or ''}")
        items = root.findall(".//item")
        rows += items
        if not items or len(rows) >= int(root.findtext(".//totalCount") or 0):
            return rows
        page += 1


def parse(it):
    """대상 거래면 (id, [계약일, 층, 억, 직거래 여부]), 아니면 None"""
    g = lambda k: (it.findtext(k) or "").strip()
    if g("umdNm") != "반포동" or g("cdealType") or g("cdealDay"):  # 취소된 계약 제외
        return None
    if not 84 <= float(g("excluUseAr") or 0) <= 85:
        return None
    for i, (seq, name) in APTS.items():
        if g("aptSeq") == seq or g("aptNm").replace(" ", "") == name:
            day = f"{int(g('dealYear'))}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}"
            return i, [day, int(g("floor") or 0), round(int(g("dealAmount").replace(",", "")) / 10000, 4), int(g("dealingGbn") == "직거래")]
    return None


def main():
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        stop("DATA_GO_KR_KEY 가 비어 있습니다. GitHub 저장소의 Secrets 에 넣어 주세요.")
    if "%" in key:  # 포털의 Encoding 키를 넣어도 동작하게
        key = urllib.parse.unquote(key)
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date()
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    need = months(today, YEARS * 12 + 1)
    full = old.get("source") != "api" or old.get("since", "999999") > need[0]
    yms = need if full else months(today, AGAIN)
    print("10년 치 전체를 받습니다." if full else "최근 자료만 다시 받습니다.")
    got = {i: [] for i in APTS}
    for ym in yms:
        for it in fetch(key, ym):
            p = parse(it)
            if p:
                got[p[0]].append(p[1])
    start = f"{yms[0][:4]}-{yms[0][4:]}-01"
    prev = {a["id"]: a["deals"] for a in old.get("apts", [])}
    if not any(got.values()):
        stop("대상 거래가 한 건도 없습니다. 기존 data.json 을 그대로 둡니다.")
    out = []
    for i in APTS:
        # 다시 받은 기간은 새 자료로 바꾸고, 그 이전은 보관해 둔 것을 쓴다
        keep = [] if full else [d for d in prev.get(i, []) if d[0] < start]
        deals = sorted(keep + got[i])
        if not deals:
            stop(f"{APTS[i][1]} 거래를 찾지 못했습니다. 단지명이 바뀌었는지 확인하세요.")
        print(f"{APTS[i][1]}: {len(deals)}건, {deals[0][0]}부터, 최고가 {max(d[2] for d in deals)}억")
        out.append('{"id":"%s","deals":[\n%s\n]}' % (i, ",\n".join(json.dumps(d, separators=(",", ":")) for d in deals)))
    since = need[0] if full else old["since"]
    with open(OUT, "w", encoding="utf-8") as f:  # 거래 한 건이 한 줄
        f.write('{"updated":"%s","source":"api","since":"%s","apts":[\n%s\n]}\n' % (today.isoformat(), since, ",\n".join(out)))


if __name__ == "__main__":
    main()
