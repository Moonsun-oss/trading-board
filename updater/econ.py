"""경제지표를 받아 public/econ.json 을 만든다. 실패해도 시세 갱신을 막지 않는다.
API 키는 환경 변수(GitHub Secrets)로만 받으며 파일이나 로그에 남기지 않는다."""
import json,os,time,urllib.error,urllib.parse,urllib.request
from datetime import date,datetime,timedelta
YEARS=5
# 화면 순서대로: id, 이름, 단위, 자릿수, 주기(D/M), 설명, 받는 방법
US=[('us_base','기준금리 (상단)','%',2,'D','연준 목표 범위의 위쪽',('DFEDTARU','lin')),
 ('us_2y','국채 2년','%',2,'D','통화정책 기대에 민감',('DGS2','lin')),
 ('us_10y','국채 10년','%',2,'D','주식 할인율의 기준으로 자주 쓰임',('DGS10','lin')),
 ('us_sp','장단기 금리차 (10년−2년)','%p',2,'D','0 아래면 역전',('T10Y2Y','lin')),
 ('us_cpi','소비자물가','%',1,'M','전년 같은 달 대비',('CPIAUCSL','pc1')),
 ('us_core','근원 소비자물가','%',1,'M','식품·에너지 제외, 전년 같은 달 대비',('CPILFESL','pc1')),
 ('us_pce','근원 PCE 물가','%',1,'M','연준이 중요하게 보는 물가, 전년 같은 달 대비',('PCEPILFE','pc1')),
 ('us_un','실업률','%',1,'M','계절조정',('UNRATE','lin'))]
# 통계표, 주기, 항목들, 돌아온 항목 이름에 있어야 하는 말(코드가 바뀌어 엉뚱한 값이 들어오는 일을 막는다)
KR=[('kr_base','기준금리','%',2,'D','한국은행 기준금리',('722Y001','D',['0101000'],['기준금리'])),
 ('kr_3y','국고채 3년','%',2,'D','통화정책 기대에 민감',('817Y002','D',['010200000'],['국고채','3년'])),
 ('kr_10y','국고채 10년','%',2,'D','장기 금리의 기준',('817Y002','D',['010210000'],['국고채','10년'])),
 ('kr_sp','장단기 금리차 (10년−3년)','%p',2,'D','0 아래면 역전',None),
 ('kr_cpi','소비자물가','%',1,'M','전년 같은 달 대비',('901Y009','M',['0'],['총지수'])),
 ('kr_core','근원 소비자물가','%',1,'M','식료품·에너지 제외, 전년 같은 달 대비',('901Y010','M',['DB'],['제외'])),
 ('kr_un','실업률','%',1,'M','계절조정',('901Y027','M',['I61BC','I28B'],['실업률'])),
 ('kr_fx','원·달러 환율','원',1,'D','매매기준율',('731Y001','D',['0000001'],['달러']))]

class Bad(Exception):pass
def get(url):
    """주소에 키가 들어 있으므로 예외 내용을 그대로 내보내지 않는다."""
    why=''
    for k in range(3):
        if k:time.sleep(4*k)
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'trading-board/1.0'}),timeout=15) as r:return json.load(r)
        except urllib.error.HTTPError as e:
            why=f'HTTP {e.code}'
            if e.code in(400,401,403,404):break
        except Exception as e:why=type(e).__name__
    raise Bad(why) from None
def fred(key,sid,units,start):
    j=get('https://api.stlouisfed.org/fred/series/observations?'+urllib.parse.urlencode(dict(series_id=sid,units=units,observation_start=start.isoformat(),file_type='json',api_key=key)))
    return num((o['date'],o['value']) for o in j.get('observations',[]))
def ecos(key,tb,cy,items,must,start,end):
    f='%Y%m%d' if cy=='D' else '%Y%m'
    j=get('/'.join(['https://ecos.bok.or.kr/api/StatisticSearch',urllib.parse.quote(key,safe=''),'json/kr/1/5000',tb,cy,start.strftime(f),end.strftime(f),*items]))
    if 'StatisticSearch' not in j:raise Bad('ECOS '+str((j.get('RESULT') or {}).get('CODE','응답 형식 오류')))
    R=j['StatisticSearch'].get('row') or []
    if R:
        nm=' '.join(str(R[0].get(k) or '') for k in('STAT_NAME','ITEM_NAME1','ITEM_NAME2')).replace(' ','')
        if not all(m in nm for m in must):raise Bad('항목 이름이 다름: '+nm[:60])
    iso=lambda t:f'{t[:4]}-{t[4:6]}-{t[6:8] or "01"}'
    return num((iso(r['TIME']),r.get('DATA_VALUE')) for r in R)
def num(it):
    o={}
    for d,v in it:
        try:x=float(str(v).replace(',',''))
        except ValueError:continue      # 값이 없는 날은 '.' 등으로 온다
        if x==x and abs(x)<1e12:o[d]=x
    return dict(sorted(o.items()))
def yoy(s):
    o={}
    for d,v in s.items():
        b=s.get(f'{int(d[:4])-1}{d[4:]}')
        if b:o[d]=(v/b-1)*100
    return o
def ago(D,d,**k):
    """d에서 그만큼 앞선 날 또는 그 직전 자료(10일 안)"""
    t=(datetime.fromisoformat(d)-timedelta(**k)).date();p=[x for x in D if x<=t.isoformat()]
    return p[-1] if p and (t-date.fromisoformat(p[-1])).days<=10 else None
def pack(row,s):
    i,n,u,nd,cy,note,_=row;D=list(s)
    if len(D)<2:raise Bad('자료 부족')
    d=D[-1];R=lambda x:None if x is None else round(s[x],nd)
    if cy=='D':
        pv=ago(D,d,days=30);y=ago(D,d,days=365);keep={}
        for x in D:keep[date.fromisoformat(x).isocalendar()[:2]]=x      # 그림은 주별 마지막 값
        G=list(keep.values())
    else:pv=D[-2];y=f'{int(d[:4])-1}{d[4:]}';y=y if y in s else None;G=D
    return dict(id=i,n=n,u=u,nd=nd,cy=cy,note=note,d=d,v=R(d),pd=pv,pv=R(pv),yd=y,yv=R(y),h=[[x,R(x)] for x in G])
def collect(today,env=os.environ):
    fk,ek=(str(env.get(k) or '').strip() for k in('FRED_API_KEY','ECOS_API_KEY'))
    start=date(today.year-YEARS,today.month,1);out={'us':[],'kr':[]};miss=[];cache={}
    need=[n for n,k in(('FRED_API_KEY',fk),('ECOS_API_KEY',ek)) if not k]
    for side,key,rows in(('us',fk,US),('kr',ek,KR)):
        if not key:continue
        down=0
        for r in rows:
            if down>=3:miss.append(('미국 ' if side=='us' else '한국 ')+r[1]);continue      # 서버가 멈춘 듯하면 더 기다리지 않는다
            try:
                if side=='us':s=fred(key,*r[6],start)
                elif r[6] is None:
                    a,b=cache.get('kr_10y',{}),cache.get('kr_3y',{});s={d:a[d]-b[d] for d in a if d in b}
                else:
                    y=r[0] in('kr_cpi','kr_core')
                    s=ecos(key,*r[6],date(start.year-1,start.month,1) if y else start,today)
                    if y:s=yoy(s)
                    cache[r[0]]=s
                out[side].append(pack(r,s));down=0
            except Bad as e:miss.append(('미국 ' if side=='us' else '한국 ')+r[1]);down+=r[6] is not None;print('경제지표 받기 실패',r[0],e)
            except Exception as e:miss.append(('미국 ' if side=='us' else '한국 ')+r[1]);print('경제지표 처리 실패',r[0],type(e).__name__)
            time.sleep(.3)
    print(f"경제지표 미국 {len(out['us'])}/{len(US)}, 한국 {len(out['kr'])}/{len(KR)}"+(f", 키 없음: {', '.join(need)}" if need else ''))
    return dict(**out,need=need,miss=miss)
def write(pub,now):
    try:o=collect(now.date())
    except Exception as e:print('경제지표 전체 실패',type(e).__name__);o=dict(us=[],kr=[],need=[],miss=['전체'])
    o['at']=now.isoformat(timespec='minutes')
    with open(os.path.join(pub,'econ.json'),'w',encoding='utf-8') as f:json.dump(o,f,ensure_ascii=False,separators=(',',':'),allow_nan=False)
