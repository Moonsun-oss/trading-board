"""시세를 받아 public/data.json, pool.json, s/*.json 을 만든다. 못 받은 값은 만들지 않는다."""
import collections,csv,json,math,os,shutil,sys,tempfile,time
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import numpy as np,pandas as pd,yfinance as yf
from engine import calc,idxs,clean
import backtest,econ,extra
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));PUB=os.path.join(ROOT,'public')
KST=ZoneInfo('Asia/Seoul');NY=ZoneInfo('America/New_York')
NOW=datetime.now(timezone.utc)
if os.environ.get('BUILD_NOW'):NOW=datetime.fromisoformat(os.environ['BUILD_NOW'])   # 시험용

yf.set_tz_cache_location(tempfile.mkdtemp())
def ysym(mk,code):return code.replace('.','-') if mk=='US' else code+('.KS' if mk=='KOSPI' else '.KQ')
def last_done(mk):
    """장이 끝난 가장 최근 날짜(그날 장이 아직 안 끝났으면 전날까지만 인정)"""
    z,h,m=(NY,16,20) if mk=='US' else (KST,15,50)
    n=NOW.astimezone(z);d=n.date()
    if (n.hour,n.minute)<(h,m):d-=timedelta(days=1)
    return d.isoformat()
def frame(x,mk,op=False):
    x=x.dropna(subset=['Close'])
    if not len(x):return None
    f=pd.DataFrame({'h':x['High'].values,'l':x['Low'].values,'c':x['Close'].values,'v':x['Volume'].values,**({'o':x['Open'].values} if op else {})},index=[d.strftime('%Y-%m-%d') for d in x.index]).astype(float)
    f=f[f.index<=last_done(mk)];f=f[~f.index.duplicated(keep='last')].sort_index()
    f=f[f.c>0]
    f['h']=f[['h','c']].max(axis=1);f['l']=f[['l','c']].min(axis=1)
    return f if len(f) else None
def fetch(sym_mk,start=None,op=False):
    """{심볼:시장} -> {심볼:DataFrame}. 100개씩 받고 빠진 것은 두 번까지 다시 시도"""
    out={}
    for attempt in range(3):
        todo=[s for s in sym_mk if s not in out]
        if not todo:break
        if attempt:print(f'다시 시도 {attempt}: {len(todo)}개');time.sleep(20*attempt)
        for i in range(0,len(todo),100):
            b=todo[i:i+100]
            try:r=yf.download(b,**(dict(start=start) if start else dict(period='2y')),interval='1d',auto_adjust=False,actions=False,group_by='ticker',threads=4 if len(b)>40 else False,progress=False)
            except Exception as e:print('받기 실패',repr(e)[:120]);continue
            if r is None or not len(r):continue
            have=set(r.columns.get_level_values(0))
            for s in b:
                if s in have:
                    f=frame(r[s],sym_mk[s],op)
                    if f is not None:out[s]=f
            time.sleep(1)
    return out
def catch_up(P,sym_mk):
    """일별 표에 최근 거래일이 아직 없으면, Yahoo가 함께 주는 '마지막 정규장 시세'로 그날을 채운다.
    시각이 확인된 실제 값만 쓰고, 중간에 빠진 거래일이 있으면 채우지 않는다."""
    n=0
    for s,mk in sym_mk.items():
        f=P.get(s)
        if f is None or f.index[-1]>=last_done(mk) or np.busday_count(f.index[-1],last_done(mk))<1:continue
        try:
            t=yf.Ticker(s);t.history(period='5d',interval='1d',auto_adjust=False);m=t.get_history_metadata()
            w=m.get('regularMarketTime');c=m.get('regularMarketPrice')
            if w is None or not c:continue
            w=pd.Timestamp(w,unit='s',tz='UTC') if isinstance(w,(int,float)) else pd.Timestamp(w)
            d=w.tz_convert(NY if mk=='US' else KST).strftime('%Y-%m-%d')
            if not f.index[-1]<d<=last_done(mk) or np.busday_count(f.index[-1],d)!=1:continue
            g=lambda k,o:float(m[k]) if m.get(k) else o
            f.loc[d]=[max(g('regularMarketDayHigh',c),c),min(g('regularMarketDayLow',c),c),float(c),g('regularMarketVolume',np.nan)];n+=1
        except Exception as e:print('마지막 시세 확인 실패',s,repr(e)[:80])
    if n:print(f'마지막 정규장 시세로 최근 거래일을 채운 항목 {n}개')
def mood_series(ix,us):
    """자체 심리 지수 0~100. CNN 지수가 아니다. 다섯 항목(최근 1년 안에서의 위치)의 평균이며 네 개 이상 있어야 계산한다."""
    pct=lambda x:x.rolling(252,min_periods=120).apply(lambda a:(a<=a[-1]).mean()*100,raw=True)
    c={k:f.c for k,f in ix.items()};L=[];sp=c['^GSPC'];rd=lambda a,b:(a/a.shift(20)-b/b.shift(20)).dropna()
    al=lambda x:x.reindex(sp.index,method='ffill',limit=3)
    L.append(pct(sp/sp.rolling(125).mean()))
    if '^VIX' in c:v=al(c['^VIX']);L.append(pct(-(v/v.rolling(50).mean())))
    if 'TLT' in c:L.append(pct(rd(sp,al(c['TLT']))))
    if 'HYG' in c and 'LQD' in c:L.append(pct(rd(al(c['HYG']),al(c['LQD']))))
    if len(us)>=100:
        A=pd.DataFrame({k:f.c for k,f in us.items()}).reindex(sp.index);m=A.rolling(50).mean();ok=A.notna()&m.notna()
        L.append(((A>m)&ok).sum(axis=1)/ok.sum(axis=1).where(ok.sum(axis=1)>=100)*100)
    M=pd.concat([x.reindex(sp.index) for x in L],axis=1);z=M.mean(axis=1).where(M.notna().sum(axis=1)>=4)
    return z,M
def mood_at(zm,d=None):
    z,M=zm;z=z if d is None else z.loc[:d]
    if not len(z):return None
    if pd.isna(z.iloc[-1]) and len(z)>1 and pd.notna(z.iloc[-2]):z=z.iloc[:-1]
    if pd.isna(z.iloc[-1]):
        if d is None:print('자체 심리 지수 확인 불가: 항목 부족')
        return None
    g=lambda n:None if len(z)<=n or pd.isna(z.iloc[-1-n]) else round(float(z.iloc[-1-n]),1)
    return dict(s=g(0),prev=g(1),w=g(5),m=g(21),at=z.index[-1],n=int(M.loc[z.index[-1]].notna().sum()))
def mood_index(ix,us):return mood_at(mood_series(ix,us))

IX={'^KS11':'KOSPI','^KQ11':'KOSDAQ','KRW=X':'KOSPI','^GSPC':'US','^IXIC':'US','^VIX':'US','DX-Y.NYB':'US','^TNX':'US','TLT':'US','HYG':'US','LQD':'US'}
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
    vd=lambda e:'강세' if e>=13 else '중립' if e>=9 else '약세'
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

def back(z):
    """21·63·250거래일 전과 비교한 수익률(%)"""
    c=z['c'];return {k:round((c[-1]/c[-1-n]-1)*100,1) if len(c)>n and c[-1-n] else None for k,n in(('m1',21),('m3',63),('y1',250))}
def tickers():
    T=[r for r in csv.DictReader(open(os.path.join(ROOT,'tickers.csv'),encoding='utf-8-sig')) if r['code'].strip()]
    for r in T:
        r['market']=r['market'].strip().upper();r['code']=r['code'].strip().upper()
        if r['market']!='US':r['code']=r['code'].zfill(6)     # 엑셀이 앞자리 0을 지워도 복구
        if r['market'] not in('US','KOSPI','KOSDAQ'):sys.exit(f"tickers.csv 의 market 값이 잘못됨: {r}")
    seen=set();return [r for r in T if not(r['code'] in seen or seen.add(r['code']))]
def main():
    T=tickers()
    ix=fetch(IX)
    for s in('^KS11','^KQ11','^GSPC','^IXIC'):
        if s not in ix or len(ix[s])<200:sys.exit(f'지수 {s} 자료를 받지 못해 중단합니다. 기존 앱은 그대로 유지됩니다.')
    core=[r for r in T if r['group']!='검색용'];pool=[r for r in T if r['group']=='검색용']
    cs={ysym(r['market'],r['code']):r['market'] for r in core}
    px=fetch(cs);catch_up(ix,{k:v for k,v in IX.items() if k!='KRW=X'});catch_up(px,cs)
    pp=fetch({ysym(r['market'],r['code']):r['market'] for r in pool})
    # 기준일은 기본 종목 다수가 가진 마지막 거래일. 지수 자료가 하루 늦어도 종목 배포를 막지 않는다
    ref={}
    for n,ms,i in(('국내',('KOSPI','KOSDAQ'),'^KS11'),('해외',('US',),'^GSPC')):
        k=collections.Counter(px[x].index[-1] for x,m in cs.items() if m in ms and x in px)
        print(f'{n} 종목 마지막 날짜 {dict(k)}, 지수 {ix[i].index[-1]}')
        for m in ms:ref[m]=k.most_common(1)[0][0] if k else ix[i].index[-1]
    usf={k:f for k,f in {**px,**pp}.items() if not k.endswith(('.KS','.KQ'))}
    mk,env,sent=market(ix,mood_index(ix,usf));mk['kr']['d']=ref['KOSPI'];mk['us']['d']=ref['US']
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
    if len(miss)>max(3,len(core)*.1):sys.exit('기본 종목 자료가 너무 많이 빠져 중단합니다: '+', '.join(miss))
    if fresh<len(core)*.8:sys.exit('기본 종목의 마지막 날짜가 제각각이라 중단합니다: '+', '.join(f"{z['n']} {z['d']}" for z in C if z['d']!=ref[z['k']]))
    P=[z for z in(one(r,pp) for r in pool) if z]
    print(f'검색용 종목 {len(P)}/{len(pool)}')
    J=lambda o:json.dumps(clean(o),ensure_ascii=False,separators=(',',':'),allow_nan=False)
    sd=os.path.join(PUB,'s');shutil.rmtree(sd,ignore_errors=True);os.makedirs(sd)
    for z in P:open(os.path.join(sd,z['t']+'.json'),'w',encoding='utf-8').write(J(z))
    open(os.path.join(PUB,'pool.json'),'w',encoding='utf-8').write(J([{k:z[k] for k in('t','n','k','d','s','j','p','g','rsi','tr','macd','vr','av','pos','rr')}|back(z) for z in P]))
    cal={'KR':sorted(set().union(*[px[k].index for k,m in cs.items() if m!='US' and k in px],ix['^KS11'].index))[-320:],'US':sorted(set().union(*[px[k].index for k,m in cs.items() if m=='US' and k in px],ix['^GSPC'].index))[-320:]}
    at=NOW.astimezone(KST).isoformat(timespec='minutes')
    open(os.path.join(PUB,'data.json'),'w',encoding='utf-8').write(J(dict(at=at,mk=mk,cal=cal,core=[z|back(z) for z in C],miss=miss)))
    econ.write(PUB,NOW.astimezone(KST))
    os.makedirs(os.path.join(ROOT,'status'),exist_ok=True)
    open(os.path.join(ROOT,'status','last-run.txt'),'w',encoding='utf-8').write(f"{at} 국내 {mk['kr']['d']} 해외 {mk['us']['d']} 기본 {len(C)}/{len(core)} 검색 {len(P)}/{len(pool)}\n")
    extra.refresh(PUB)
    backtest.refresh(PUB,NOW)
    print('완료',at,mk['kr']['d'],mk['us']['d'])
if __name__=='__main__':main()
