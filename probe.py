import re, urllib.request, urllib.parse, http.cookiejar, zipfile, io, os, json, time
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
op.addheaders = [("User-Agent", "Mozilla/5.0"), ("Referer", "https://www.data.go.kr/data/3073746/fileData.do")]
def get(u, n=None):
    for t in range(4):
        try:
            with op.open(u, timeout=120) as r: return r.read(n), dict(r.headers), r.geturl()
        except Exception as e: print(" 재시도", type(e).__name__, e); time.sleep(8)
    return b"", {}, u
h, hd, u = get("https://www.data.go.kr/data/3073746/fileData.do")
t = h.decode("utf8", "replace"); print("페이지", len(t), re.findall(r"<title>(.*?)</title>", t, re.S)[:1])
for p in (r"atchFileId[^<>\n]{0,160}", r"fileDetailSn[^<>\n]{0,120}", r"publicDataDetailPk[^<>\n]{0,120}", r"fn_fileDataDown[^<>\n]{0,160}", r"(?:20\d{2})[^<>\n]{0,40}(?:csv|zip|CSV|ZIP)[^<>\n]{0,80}", r"contentUrl[^<>\n]{0,220}"):
    print(p[:18], list(dict.fromkeys(re.findall(p, t)))[:12])
