"""駅500m以内のカフェ・飲食店の数（east_area_competitor_research.md §8）。east_rank.py の後に作業フォルダで実行する。
入力: st2/food.json（OpenStreetMap の amenity=cafe/restaurant/fast_food/bar/pub、Overpass API）、st2/base.json、st2/rank.json。"""
import json,math,re,collections
def dist(a,b,c,e): return math.hypot((a-c)*111000,(b-e)*111000*math.cos(math.radians(a)))
F=[]
for e in json.load(open('st2/food.json'))['elements']:
    la=e.get('lat') or e.get('center',{}).get('lat'); lo=e.get('lon') or e.get('center',{}).get('lon')
    if la: F.append((la,lo,e['tags'].get('amenity'),e['tags'].get('name',''),e['tags'].get('brand','')))
B=json.load(open('st2/base.json'))['stations']
R={x['name']:x for x in json.load(open('st2/rank.json'))}
CH=re.compile(r'スターバックス|Starbucks|ドトール|タリーズ|コメダ|エクセルシオール|ベローチェ|サンマルク|上島珈琲|星乃珈琲|ブルーボトル|Blue Bottle')
out=[]
for n,(la,lo,w) in B.items():
    near=[f for f in F if dist(la,lo,f[0],f[1])<=500]
    c=collections.Counter(f[2] for f in near)
    chains=sorted(set(re.sub(r'\s.*','',m.group(0)) for f in near for m in [CH.search(f[3]+' '+f[4])] if m))
    x=R[n]; x.update(cafe=c['cafe'],food=c['restaurant']+c['fast_food'],bar=c['bar']+c['pub'],total=len(near),chains=chains)
    out.append(x)
json.dump(out,open('st2/rank_food.json','w'),ensure_ascii=False,indent=0)
cand=[x for x in out if x['km']<=15 and x['pop']>=40000]
print('参考：', [(n,next(x for x in out if x['name']==n)['cafe'],next(x for x in out if x['name']==n)['total']) for n in ['清澄白河','錦糸町','木場','門前仲町','北千住','亀戸','東向島','南砂町','平井']])
print('駅|区|km|カフェ500m|飲食計500m|チェーン|整形主|Ⅰ|65+/整形主')
for x in sorted(cand,key=lambda x:-x['cafe'])[:35]:
    print(x['name'],x['ward'],x['km'],x['cafe'],x['total'],','.join(x['chains']),x['o1'],x['r1'],x['old_per'])
