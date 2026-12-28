import os,collections,urllib.parse,update
key=os.environ["DATA_GO_KR_KEY"].strip(); key=urllib.parse.unquote(key) if "%" in key else key
GG="41111 41113 41115 41117 41131 41133 41135 41150 41171 41173 41190 41192 41194 41196 41210 41220 41250 41271 41273 41281 41285 41287 41290 41310 41360 41370 41390 41410 41430 41450 41461 41463 41465 41480 41500 41550 41570 41590 41591 41593 41595 41597 41599 41610 41630 41650 41670 41800 41820 41830".split()
def one(code,ym):
    try: rows=update.fetch(key,update.SALE,code,ym,2)
    except Exception as e: return f"ERR {e}"[:60]
    g=lambda it,k:(it.findtext(k) or '').strip()
    seq=collections.Counter(g(it,'aptSeq')[:5] for it in rows); dong=collections.Counter(g(it,'umdNm') for it in rows).most_common(3)
    ex=[(g(it,'aptNm'),g(it,'aptSeq'),g(it,'umdCd')) for it in rows[:2]]
    return f"{len(rows)} seq={dict(seq)} dong={dong} ex={ex}"
for c in GG: print(c,'202606',one(c,'202606'),flush=True)
for c in "41190 41192 41194 41196".split():
    for ym in ("202306","202406"): print(c,ym,one(c,ym),flush=True)
for c in "41590 41591 41593 41595 41597".split():
    for ym in ("202506","202603"): print(c,ym,one(c,ym),flush=True)
# 같은 단지가 코드가 바뀌어도 같은 id 인지
for c,ym in (("41590","202506"),("41597","202606"),("41590","202606")):
    rows=update.fetch(key,update.SALE,c,ym,2)
    print(c,ym,sorted({((it.findtext('aptNm') or '').strip(),(it.findtext('aptSeq') or '').strip()) for it in rows if '롯데캐슬' in (it.findtext('aptNm') or '') or '동탄역' in (it.findtext('aptNm') or '')})[:6])
for c,ym in (("41190","202306"),("41192","202406"),("41190","202406")):
    rows=update.fetch(key,update.SALE,c,ym,2)
    print(c,ym,sorted({((it.findtext('aptNm') or '').strip(),(it.findtext('aptSeq') or '').strip()) for it in rows if '래미안' in (it.findtext('aptNm') or '') or '자이' in (it.findtext('aptNm') or '')})[:6])
