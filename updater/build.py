"""시세를 받아 public/data.json, pool.json, s/*.json 을 만든다. 못 받은 값은 만들지 않는다."""
import csv,json,math,os,shutil,sys,time,urllib.request
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import numpy as np,pandas as pd,yfinance as yf
from engine import calc,idxs,clean
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));PUB=os.path.join(ROOT,'public')
KST=ZoneInfo('Asia/Seoul');NY=ZoneInfo('America/New_York')
NOW=datetime.now(timezone.utc)
if os.environ.get('BUILD_NOW'):NOW=datetime.fromisoformat(os.environ['BUILD_NOW'])   # 시험용

def ysym(mk,code):return code.replace('.','-') if mk=='US' else code+('.KS' if mk=='KOSPI' else '.KQ')
def last_done(mk):
    """장이 끝난 가장 최근 날짜(그날 장이 아직 안 끝났으면 전날까지만 인정)"""
    z,h,m=(NY,16,20) if mk=='US' else (KST,15,50)
    n=NOW.astimezone(z);d=n.date()
    if (n.hour,n.minute)<(h,m):d-=timedelta(days=1)
    return d.isoformat()
def frame(x,mk):
    x=x.dropna(subset=['Close'])
    if not len(x):return None
    f=pd.DataFrame({'h':x['High'].values,'l':x['Low'].values,'c':x['Close'].values,'v':x['Volume'].values},index=[d.strftime('%Y-%m-%d') for d in x.index]).astype(float)
    f=f[f.index<=last_done(mk)];f=f[~f.index.duplicated(keep='last')].sort_index()
    f=f[f.c>0]
    f['h']=f[['h','c']].max(axis=1);f['l']=f[['l','c']].min(axis=1)
    return f if len(f) else None
def fetch(sym_mk):
    """{심볼:시장} -> {심볼:DataFrame}. 100개씩 받고 빠진 것은 두 번까지 다시 시도"""
    out={}
    for attempt in range(3):
        todo=[s for s in sym_mk if s not in out]
        if not todo:break
        if attempt:print(f'다시 시도 {attempt}: {len(todo)}개');time.sleep(20*attempt)
        for i in range(0,len(todo),100):
            b=todo[i:i+100]
            try:r=yf.download(b,period='2y',interval='1d',auto_adjust=False,actions=False,group_by='ticker',threads=4,progress=False)
            except Exception as e:print('받기 실패',repr(e)[:120]);continue
            if r is None or not len(r):continue
            have=set(r.columns.get_level_values(0))
            for s in b:
                if s in have:
                    f=frame(r[s],sym_mk[s])
                    if f is not None:out[s]=f
            time.sleep(1)
    return out
def fear_greed():
    try:
        q=urllib.request.Request('https://production.dataviz.cnn.io/index/fearandgreed/current',headers={'User-Agent':'trading-board-updater/1.0','Accept':'application/json'})
        j=json.load(urllib.request.urlopen(q,timeout=20));s=float(j['score'])
        if not 0<=s<=100:return None
        t=datetime.fromisoformat(j['timestamp'].replace('Z','+00:00'))
        if NOW-t>timedelta(days=5):return None
        f=lambda k:round(float(j[k]),1) if j.get(k) is not None else None
        return dict(s=round(s,1),prev=f('previous_close'),w=f('previous_1_week'),m=f('previous_1_month'),at=t.astimezone(KST).strftime('%Y-%m-%d %H:%M'))
    except Exception as e:print('공포·탐욕 지수 확인 불가:',repr(e)[:120]);return None

IX={'^KS11':'KOSPI','^KQ11':'KOSDAQ','KRW=X':'KOSPI','^GSPC':'US','^IXIC':'US','^VIX':'US','DX-Y.NYB':'US','^TNX':'US'}
def market(ix,fg):
    def val(s,nd=2):
        f=ix.get(s)
        if f is None or len(f)<2:return None
        a,b=f.c.iloc[-1],f.c.iloc[-2];return dict(p=round(a,nd),ch=round(a-b,nd),g=round((a/b-1)*100,2),d=f.index[-1])
    st=lambda r:([n for n in(20,60,120,200) if r['p']>r['ma'][n]],[n for n in(20,60,120,200) if r['p']<=r['ma'][n]])
    j=lambda L:'·'.join(map(str,L))+'일선'
    def pos(name,r):
        u,d=st(r)
        return f"{name}는 "+('20·60·120·200일선 위입니다.' if not d else '20·60·120·200일선 아래입니다.' if not u else f'{j(u)} 위, {j(d)} 아래입니다.')
    def flip(name,r):
        u,d=st(r);t=[]
        if d:n=min(d,key=lambda n:r['ma'][n]);t.append(f"{name}가 {n}일선({r['ma'][n]:,.0f})을 넘으면 판단이 좋아지고")
        if u:n=max(u,key=lambda n:r['ma'][n]);t.append(f"{n}일선({r['ma'][n]:,.0f})을 내주면 나빠집니다.")
        if len(t)==2:return ', '.join(t)
        return t[0].replace('좋아지고','좋아집니다.') if d else name+'가 '+t[0]
    vd=lambda e:'매수 우위' if e>=13 else '중립' if e>=9 else '방어 우위'
    K,Q,S=(idxs(ix[s].c.values) for s in('^KS11','^KQ11','^GSPC'))
    c=ix['^KS11'].c;vol=float(np.log(c/c.shift()).iloc[-20:].std()*math.sqrt(252)*100)
    fx=val('KRW=X');f=ix.get('KRW=X');fxd=f.c.iloc[-1]<f.c.iloc[-6] if f is not None and len(f)>6 else None
    ke=(5 if vol<20 else 3 if vol<30 else 1 if vol<40 else 0)+(3 if fxd else 0)
    env={'KOSPI':K['pts']+ke,'KOSDAQ':Q['pts']+ke};ks=7 if vol<20 else 6 if vol<30 else 4 if vol<40 else 3
    vix,tnx,dxy=val('^VIX'),val('^TNX'),val('DX-Y.NYB')
    ue=0
    if vix:ue+=3 if vix['p']<15 else 2 if vix['p']<20 else 1 if vix['p']<25 else 0
    if tnx:ue+=3 if tnx['p']<4 else 2 if tnx['p']<4.5 else 1 if tnx['p']<5 else 0
    if dxy:x=ix['DX-Y.NYB'].c;ue+=2 if x.iloc[-1]<x.iloc[-20:].mean() else 0
    env['US']=S['pts']+ue
    if fg:z=fg['s'];us=4 if z<25 else 5 if z<45 else 7 if z<60 else 6 if z<=75 else 3
    else:v=vix['p'] if vix else 25;us=6 if v<20 else 4 if v<30 else 3
    kl='안정' if vol<20 else '보통' if vol<30 else '불안' if vol<40 else '공포 쪽'
    ul=('극단적 공포' if z<25 else '공포' if z<45 else '중립' if z<=55 else '탐욕' if z<=75 else '극단적 탐욕') if fg else ('VIX 기준 안정' if vix and vix['p']<20 else 'VIX 기준 불안' if vix else '확인 불가')
    kr=dict(d=ix['^KS11'].index[-1],ix=[['코스피',val('^KS11')],['코스닥',val('^KQ11')]],fx=fx,vol=round(vol,1),env=[env['KOSPI'],env['KOSDAQ']],v=vd(env['KOSPI']),mood=kl,
      text=pos('코스피',K)+' '+pos('코스닥',Q).replace('코스닥는','코스닥은')+f" 최근 20일 변동성은 연 {vol:.0f}%"+('이고, 원·달러 환율은 5거래일 전보다 '+('내렸습니다.' if fxd else '올랐습니다.') if fxd is not None else '입니다.')+' '+flip('코스피',K))
    u=dict(d=ix['^GSPC'].index[-1],ix=[['S&P 500',val('^GSPC')],['나스닥',val('^IXIC')]],vix=vix,dxy=dxy,tnx=tnx,fg=fg,env=env['US'],v=vd(env['US']),mood=ul,
      text=pos('S&P 500',S).replace('S&P 500는','S&P 500은')+(f" VIX는 {vix['p']:.1f}로 "+('안정적입니다.' if vix['p']<20 else '높은 편입니다.') if vix else '')+(f" 10년물 금리는 {tnx['p']:.2f}%로 "+('부담스러운 수준입니다.' if tnx['p']>=4.5 else '중간 수준입니다.' if tnx['p']>=4 else '부담이 덜합니다.') if tnx else '')+' '+flip('S&P 500',S).replace('S&P 500가','S&P 500이'))
    return dict(kr=kr,us=u),env,{'KOSPI':ks,'KOSDAQ':ks,'US':us}

def main():
    T=[r for r in csv.DictReader(open(os.path.join(ROOT,'tickers.csv'),encoding='utf-8-sig')) if r['code'].strip()]
    for r in T:
        r['market']=r['market'].strip().upper();r['code']=r['code'].strip().upper()
        if r['market']!='US':r['code']=r['code'].zfill(6)     # 엑셀이 앞자리 0을 지워도 복구
        if r['market'] not in('US','KOSPI','KOSDAQ'):sys.exit(f"tickers.csv 의 market 값이 잘못됨: {r}")
    seen=set();T=[r for r in T if not(r['code'] in seen or seen.add(r['code']))]
    ix=fetch(IX)
    for s in('^KS11','^KQ11','^GSPC','^IXIC'):
        if s not in ix or len(ix[s])<200:sys.exit(f'지수 {s} 자료를 받지 못해 중단합니다. 기존 앱은 그대로 유지됩니다.')
    mk,env,sent=market(ix,fear_greed())
    core=[r for r in T if r['group']!='검색용'];pool=[r for r in T if r['group']=='검색용']
    px=fetch({ysym(r['market'],r['code']):r['market'] for r in core})
    ref={'US':mk['us']['d'],'KOSPI':mk['kr']['d'],'KOSDAQ':mk['kr']['d']}
    def one(r,P):
        f=P.get(ysym(r['market'],r['code']))
        if f is None or len(f)<21:return None
        if (datetime.fromisoformat(ref[r['market']])-datetime.fromisoformat(f.index[-1])).days>7:return None   # 거래 정지·상장 폐지 등
        f=f.copy();f.loc[f.v<=0,'v']=np.nan
        try:z=calc(r['code'],r['name'],r['market'],f,env[r['market']],sent[r['market']])
        except Exception as e:print('계산 실패',r['code'],repr(e)[:80]);return None
        if any(z[k] is None for k in('rsi','atr','rr')):return None
        z['gp']='추가' if r['group']=='검색용' else r['group'];return z
    C=[];miss=[]
    for r in core:
        z=one(r,px);C.append(z) if z else miss.append(r['name'])
    fresh=sum(z['d']==ref[z['k']] for z in C)
    print(f'기본 종목 {len(C)}/{len(core)}, 기준일 일치 {fresh}');
    if len(miss)>max(3,len(core)*.1) or fresh<len(core)*.8:sys.exit('기본 종목 자료가 너무 많이 빠져 중단합니다: '+', '.join(miss))
    pp=fetch({ysym(r['market'],r['code']):r['market'] for r in pool});P=[z for z in(one(r,pp) for r in pool) if z]
    print(f'검색용 종목 {len(P)}/{len(pool)}')
    J=lambda o:json.dumps(clean(o),ensure_ascii=False,separators=(',',':'),allow_nan=False)
    sd=os.path.join(PUB,'s');shutil.rmtree(sd,ignore_errors=True);os.makedirs(sd)
    for z in P:open(os.path.join(sd,z['t']+'.json'),'w',encoding='utf-8').write(J(z))
    open(os.path.join(PUB,'pool.json'),'w',encoding='utf-8').write(J([{k:z[k] for k in('t','n','k','d','s','j')} for z in P]))
    cal={'KR':list(ix['^KS11'].index[-200:]),'US':list(ix['^GSPC'].index[-200:])}
    at=NOW.astimezone(KST).isoformat(timespec='minutes')
    open(os.path.join(PUB,'data.json'),'w',encoding='utf-8').write(J(dict(at=at,mk=mk,cal=cal,core=C,miss=miss)))
    os.makedirs(os.path.join(ROOT,'status'),exist_ok=True)
    open(os.path.join(ROOT,'status','last-run.txt'),'w',encoding='utf-8').write(f"{at} 국내 {mk['kr']['d']} 해외 {mk['us']['d']} 기본 {len(C)}/{len(core)} 검색 {len(P)}/{len(pool)}\n")
    print('완료',at,mk['kr']['d'],mk['us']['d'])
if __name__=='__main__':main()
