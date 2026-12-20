import os,json,urllib.parse,collections,price
key=os.environ["DATA_GO_KR_KEY"].strip(); key=urllib.parse.unquote(key) if "%" in key else key
l=json.load(open('data/lots.json'))
for a in json.load(open('data/index.json'))['apts']:
    if a[1] in('은마','주공아파트 5단지','장미1','아크로리버파크'):
        b,j=l[a[0]]; lot=dict(sigunguCd=a[2][:5],bjdongCd=a[2][6:],platGbCd=0,bun=b,ji=j)
        op="getBrExposPubuseAreaInfo"; n,_=price.page(key,op,lot,1); N=(n+99)//100; print('##',a[1],n,N,[s[:2] for s in a[4]])
        for p in sorted({1,N//4,N//2,3*N//4,N}-{0}):
            _,r=price.page(key,op,lot,p); own=[x for x in r if x.get('exposPubuseGbCdNm')=='전유']
            print(p,len(r),'전유',len(own),collections.Counter(x.get('exposPubuseGbCdNm') for x in r),'pk',len({x['mgmBldrgstPk'] for x in r}),collections.Counter(x['area'] for x in own).most_common(5),[(x.get('dongNm'),x.get('hoNm'),x['mgmBldrgstPk'],x.get('etcPurps')) for x in own[:3]])
