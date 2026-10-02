"""候補外6区の全駅比較（east_area_competitor_research.md §7）。作業フォルダで実行する。
入力: scan/clinics.json（competitor_scan.py fetch の出力）、kj/tokyo_rows.json（関東信越厚生局 届出受理医療機関名簿 東京都を読み出したもの）、
pop/（東京都 第5表 町丁別人口 jy26qv0500.csv、第3-1表 jy26qv0301.csv、江東・墨田・荒川・葛飾の町丁別年齢別人口）、st2/st.json（OpenStreetMap の駅）。
実行順: east_scan.py → east_rank.py。取得データはリポジトリに置かない。"""
import json,re,math,csv,io,subprocess,unicodedata,collections
def dist(a,b,c,e): return math.hypot((a-c)*111000,(b-e)*111000*math.cos(math.radians(a)))
B=json.load(open('st2/base.json')); geo=json.load(open('pop/geo_all.json'))
stations=B['stations']; ratio=B['ratio']
def kan(s):
    s=unicodedata.normalize('NFKC',s)
    return re.sub(r'(\d+)丁目',lambda m:('一二三四五六七八九'[int(m.group(1))-1] if int(m.group(1))<10 else m.group(1))+'丁目',s)
# 区の65歳以上割合（第3-1表）
t=open('pop/jy0301.csv','rb').read().decode('utf-8-sig'); R=list(csv.reader(io.StringIO(t))); H=R[0]
wr={}
for r in R[1:]:
    if len(r)>=12 and r[3].isdigit():
        y,p,o=int(r[3]),int(r[6]),int(r[9]); wr[r[2]]=o/(y+p+o)
print('区の65歳以上割合',{k:round(v,3) for k,v in wr.items() if k in ('足立区','江戸川区','台東区','北区')})
chome=[]
for code,w,c,p in B['chome']:
    pt=geo.get(w+c)
    if not pt: continue
    rr=ratio.get(w+kan(c), wr.get(w))
    chome.append((pt[1],pt[0],p,p*rr if rr else 0, w+kan(c) in ratio))
# 競合と施設基準
cl=json.load(open('scan/clinics.json'))
WN={'kotoku':'江東区','sumidaku':'墨田区','arakawaku':'荒川区','edogawaku':'江戸川区','adachiku':'足立区','katsushikaku':'葛飾区','taitoku':'台東区','chuuoku':'中央区','bunkyoku':'文京区','kitaku':'北区'}
seen={}
for x in cl:
    if x['ward'] in WN and x['addr'].startswith(WN[x['ward']]) and x['code']=='013': seen[x['id']]=x
hosp=lambda x: bool(re.search(r'病院|医療センター',x['name']))
om=[x for x in seen.values() if not hosp(x) and ('整形' in x['name'] or (x['spec'] and x['spec'][0]=='整形外科'))]
rows=json.load(open('kj/tokyo_rows.json'))[3:]
reg=collections.defaultdict(lambda:{'name':'','addr':'','rh':''})
for r in rows:
    if not r.get('E'): continue
    d=reg[r['E']]; d['name']=r['H']; d['addr']=r['J']
    m=re.search(r'運動器リハビリテーション料（(Ⅰ|Ⅱ|Ⅲ)）',r['N'])
    if m and (not d['rh'] or m.group(1)<d['rh']): d['rh']=m.group(1)
def core(n):
    n=unicodedata.normalize('NFKC',n); n=re.sub(r'\s','',n)
    n=re.sub(r'^(医療法人社団|医療法人財団|医療法人|社会医療法人|一般社団法人)','',n)
    n=re.sub(r'^[^ ]{1,6}?会(?=.{3,})','',n) if re.match(r'^[^ ]{1,6}?会',n) and not n.startswith('会') else n
    return n
regw=collections.defaultdict(list)
for k,d in reg.items():
    a=re.sub(r'^東京都','',unicodedata.normalize('NFKC',d['addr']))
    for w in WN.values():
        if a.startswith(w): regw[w].append((core(d['name']),d))
for x in om:
    w=WN[x['ward']]; c=core(x['name']); x['rh']='?'
    hits=[d for n,d in regw[w] if c and (c in n or n in c)]
    if hits: x['rh']=min([h['rh'] for h in hits if h['rh']] or ['なし'])
print('整形主',len(om),collections.Counter(x['rh'] for x in om))
# 四谷からの経路距離（OSRM）
names=list(stations)
pts=[(35.6860,139.7302)]+[tuple(stations[n][:2]) for n in names]
coords=';'.join(f'{lo},{la}' for la,lo in pts)
r=json.loads(subprocess.run(['curl','-s','-m','90',f'https://router.project-osrm.org/table/v1/driving/{coords}?sources=0&annotations=distance'],capture_output=True).stdout)
km={n:r['distances'][0][i+1]/1000 for i,n in enumerate(names)}
out=[]
for n,(la,lo,w) in stations.items():
    near=[x for x in om if dist(la,lo,x['lat'],x['lon'])<=1000]
    n5=sum(dist(la,lo,x['lat'],x['lon'])<=500 for x in near)
    r1=[x for x in near if x['rh']=='Ⅰ']
    pop=sum(c[2] for c in chome if dist(la,lo,c[0],c[1])<=1000)
    old=sum(c[3] for c in chome if dist(la,lo,c[0],c[1])<=1000)
    out.append(dict(name=n,ward=w,km=round(km[n],1),pop=round(pop),old=round(old),o1=len(near),o5=n5,r1=len(r1),
        unk=sum(x['rh']=='?' for x in near),old_per=round(old/max(len(near),1)),old_per_r1=round(old/max(len(r1),1)),
        near=[(x['name'],round(dist(la,lo,x['lat'],x['lon'])),x['rh']) for x in sorted(near,key=lambda x:dist(la,lo,x['lat'],x['lon']))]))
json.dump(out,open('st2/rank.json','w'),ensure_ascii=False,indent=0)
