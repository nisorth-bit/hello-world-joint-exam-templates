"""候補外6区の全駅比較（east_area_competitor_research.md §7）。作業フォルダで実行する。
入力: scan/clinics.json（competitor_scan.py fetch の出力）、kj/tokyo_rows.json（関東信越厚生局 届出受理医療機関名簿 東京都を読み出したもの）、
pop/（東京都 第5表 町丁別人口 jy26qv0500.csv、第3-1表 jy26qv0301.csv、江東・墨田・荒川・葛飾の町丁別年齢別人口）、st2/st.json（OpenStreetMap の駅）。
実行順: east_scan.py → east_rank.py。取得データはリポジトリに置かない。"""
import json,re,math,csv,io,subprocess,time,urllib.parse,unicodedata,collections
S='.'
def sh(url,data=None):
    return subprocess.run(['curl','-s','-m','40',url],capture_output=True).stdout
def dist(a,b,c,e): return math.hypot((a-c)*111000,(b-e)*111000*math.cos(math.radians(a)))
OUT={'13108':'江東区','13107':'墨田区','13118':'荒川区','13123':'江戸川区','13121':'足立区','13122':'葛飾区'}
NB={'13106':'台東区','13102':'中央区','13105':'文京区','13117':'北区'}
# 1. 駅
st=json.load(open('st2/st.json'))['elements']
g=collections.defaultdict(list)
for e in st:
    n=e['tags'].get('name','')
    if not n or 'ステーション' in n or 'ディズニー' in n: continue
    n=re.sub(r'[〈(（].*?[〉)）]','',n).replace('駅前','')
    g[n].append((e['lat'],e['lon']))
cache={}
try: cache=json.load(open('st2/rev.json'))
except Exception: pass
stations={}
for n,pts in g.items():
    la=sum(p[0] for p in pts)/len(pts); lo=sum(p[1] for p in pts)/len(pts)
    if n not in cache:
        r=sh(f'https://mreversegeocoder.gsi.go.jp/reverse-geocoder/LonLatToAddress?lat={la}&lon={lo}')
        try: cache[n]=json.loads(r)['results']['muniCd'].zfill(5)[:5]
        except Exception: cache[n]=None
        time.sleep(0.1)
    m=cache[n]
    # 13108 等の5桁（muniCdは '13108' 形式）
    if m and ('13'+m[-3:] if len(m)==5 and not m.startswith('13') else m) in OUT: stations[n]=(la,lo,OUT[m])
json.dump(cache,open('st2/rev.json','w'),ensure_ascii=False)
print('stations',len(stations))
def kan(s):
    s=unicodedata.normalize('NFKC',s)
    return re.sub(r'(\d+)丁目',lambda m:('一二三四五六七八九'[int(m.group(1))-1] if int(m.group(1))<10 else m.group(1))+'丁目',s)
# 2. 町丁人口
b=open('pop/chome_all.csv','rb').read().decode('utf-8-sig'); R=list(csv.reader(io.StringIO(b)))
wards={**OUT,**NB}
chome=[(r[0],r[1],r[3],int(r[5])) for r in R[1:] if len(r)>5 and r[0] in wards and r[2]=='1' and r[5].isdigit()]
geo={}
try: geo=json.load(open('pop/geo_all.json'))
except Exception: pass
for code,w,c,p in chome:
    k=w+c
    if k in geo: continue
    q='東京都'+w+kan(c)
    r=sh('https://msearch.gsi.go.jp/address-search/AddressSearch?q='+urllib.parse.quote(q))
    try:
        js=json.loads(r); best=[x for x in js if x['properties']['title'].startswith(q)]
        geo[k]=best[0]['geometry']['coordinates'] if best else None
    except Exception: geo[k]=None
    time.sleep(0.1)
json.dump(geo,open('pop/geo_all.json','w'),ensure_ascii=False)
print('chome',len(chome),'geocoded',sum(1 for c in chome if geo.get(c[1]+c[2])))
# 65歳以上の割合：町丁別があれば町丁、なければ区
ratio={}
P=json.load(open('pop/pop_chome.json'))  # 江東・墨田（total,65+,0-14）
for k,(t,o,y) in P.items():
    if t: ratio[kan(k)]=o/t
for f,w in [('pop/arakawa.csv','荒川区'),('pop/katsushika.csv','葛飾区')]:
    t=open(f,'rb').read().decode('cp932'); RR=list(csv.reader(io.StringIO(t))); H=RR[0]
    iname=H.index('地域名'); itot=H.index('総人口')
    old=[i for i,h in enumerate(H) if re.match(r'(6[5-9]|[7-9]\d|1\d\d)',h) or re.match(r'\d+歳以上',h)]
    for r in RR[1:]:
        try:
            t_=int(r[itot]); o_=sum(int(r[i] or 0) for i in old)
            if t_: ratio[w+kan(r[iname])]=o_/t_
        except Exception: pass
T=list(csv.reader(io.StringIO(open('pop/jy0301.csv','rb').read().decode('utf-8-sig')))) if False else None
print('町丁別の65歳以上割合',len(ratio))
json.dump({'stations':stations,'chome':chome,'ratio':ratio},open('st2/base.json','w'),ensure_ascii=False)
