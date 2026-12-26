"""앱의 점수·판단·매매 계획을 과거에 그대로 적용해 성적을 낸다 → public/backtest.json
각 시점에는 그날 장 마감까지의 자료만 쓰고, 매수는 다음 거래일부터 가능하다고 본다.
계산이 길어 한 달에 한 번(또는 계산식이 바뀌었을 때)만 다시 돌린다."""
import hashlib,json,multiprocessing as mp,os,subprocess,sys,time,urllib.request
from datetime import datetime,timedelta
import numpy as np,pandas as pd
HERE=os.path.dirname(os.path.abspath(__file__))
STEP,WIN,WARM=10,490,260          # 10거래일마다, 앱과 같은 약 2년 창, 첫 1년은 준비 기간
HZ=(5,20,60);WAIT,HOLD=10,60      # 진입 주문은 10거래일, 보유는 최대 60거래일
COST={'kr':.003,'us':.002}        # 사고팔 때 드는 비용을 합친 가정
BANDS=[(80,101,'80점 이상'),(65,80,'65~79점'),(45,65,'45~64점'),(30,45,'30~44점'),(0,30,'30점 미만')]
def version():
    h=hashlib.sha256()
    for f in('engine.py','backtest.py'):h.update(open(os.path.join(HERE,f),'rb').read().replace(b'\r\n',b'\n'))
    return h.hexdigest()[:12]
side=lambda mk:'us' if mk=='US' else 'kr'

def sim(o,h,l,c,i,e,st,T,cost):
    """i일 마감 뒤 계획을 세워 그대로 매매. 반환: None(자료 부족) | 'miss'(체결 안 됨) | (수익률, 첫 체결일, 청산일, 끝난 이유, 투입 단위 1~2)
    - 1·2차 진입가에 같은 금액씩 지정가. 체결 전에 1차 목표에 닿으면 취소
    - 종가가 손절가 아래면 다음 날 시가에 모두 매도. 목표가에 닿으면 1차 절반, 2차 나머지
    - 체결된 날의 고가는 체결 전일 수 있어 목표 도달로 치지 않는다"""
    n=len(c)
    if i+WAIT+HOLD+2>=n:return None
    cash=0.;sh=0.;put=0.;got=[False,False];d0=None;half=False;why='기간 만료'
    for k in range(i+1,n):
        op=o[k] if o[k]>0 else c[k]
        prev=sh
        if prev>0:
            if not half and h[k]>=T[0]:
                q=sh/2;cash+=q*max(op,T[0]);sh-=q;half=True
            if half and h[k]>=T[1]:
                cash+=sh*max(op,T[1]);sh=0;why='목표 도달';return (cash*(1-cost)/put-1,d0,k,why,put)
        if k<=i+WAIT and not half:
            if d0 is None and h[k]>=T[0] and l[k]>e[0]:return 'miss'
            for z in(0,1):
                if not got[z] and l[k]<=e[z]:
                    got[z]=True;sh+=1/min(op,e[z]);put+=1
                    if d0 is None:d0=k
        if d0 is None:
            if k>=i+WAIT:return 'miss'
            continue
        if c[k]<st:
            x=o[k+1] if o[k+1]>0 else c[k+1]
            cash+=sh*x;return (cash*(1-cost)/put-1,d0,k+1,'1차 목표 뒤 손절' if half else '손절',put)
        if k-d0>=HOLD:
            cash+=sh*c[k];return (cash*(1-cost)/put-1,d0,k,why,put)
    return None

G={}
def work(t):
    """한 종목의 모든 시점: [(날짜, 점수, 판단, 5·20·60일 수익률), ...], [(신호일, 결과), ...]"""
    from engine import calc,STRONG
    mk,f=G['px'][t];sd=side(mk);D=G['dates'][sd];idx={d:i for i,d in enumerate(f.index)}
    g=f.copy();g.loc[g.v<=0,'v']=np.nan;o,h,l,c=(f[k].values for k in'ohlc');n=len(c)
    r=np.r_[0,c[1:]/c[:-1]-1];bad=np.abs(r)>.31 if sd=='kr' else (r>2)|(r<-.75)   # 가격제한폭을 넘는 변동은 분할 등 자료 오류로 본다
    cb=np.cumsum(bad);R=[];T=[];busy=-1
    for d,env,sent in D:
        i=idx.get(d)
        if i is None or i<20 or i+1>=n:continue
        try:z=calc(t,t,mk,g.iloc[max(0,i+1-WIN):i+1],env[mk],sent[mk])
        except Exception:continue
        if any(z[k] is None for k in('rsi','atr','rr')):continue
        en=o[i+1] if o[i+1]>0 else None;fw=[]
        for q in HZ:fw.append(c[i+q]/en-1 if en and i+q<n and cb[i+q]==cb[i] else np.nan)
        R.append((d,z['s'],z['j'],*fw))
        if z['j'] in STRONG and i>busy:
            e=min(i+WAIT+HOLD+2,n-1)
            if cb[e]!=cb[i]:continue
            x=sim(o,h,l,c,i,z['e'],z['st'],z['T'],COST[sd])
            if x is None:continue
            if x=='miss':T.append((d,None,None,None,None,None))
            else:busy=x[2];T.append((d,x[0],f.index[x[1]-1],f.index[x[2]],x[3],x[4]))
    return t,R,T

def tstat(x):
    x=np.asarray(x,float);x=x[~np.isnan(x)]
    return None if len(x)<8 or x.std(ddof=1)==0 else float(x.mean()/(x.std(ddof=1)/np.sqrt(len(x))))
def boot(num,den,block=7,B=4000,seed=7):
    """거래 결과(시장과의 차이)의 신뢰도. num/den: 신호일 순서대로 (차이×투입액 합, 투입액 합).
    같은 때 산 종목은 함께 오르내리고 보유 기간도 겹치므로, 거래 하나하나가 아니라 이웃한 신호일 묶음(약 70거래일)을 통째로 다시 뽑는다."""
    num,den=np.asarray(num,float),np.asarray(den,float);n=len(num)
    if n<block*8 or den.sum()<=0:return None
    g=np.random.default_rng(seed);k=int(np.ceil(n/block));ix=(g.integers(0,n,(B,k))[:,:,None]+np.arange(block))%n
    ix=ix.reshape(B,-1)[:,:n];D=den[ix].sum(1);e=num[ix].sum(1)[D>0]/D[D>0];est=num.sum()/den.sum();se=e.std(ddof=1)*np.sqrt(k/(k-1))
    if not se>0:return None
    q=2.25+2.6/k                    # 묶음 수가 적은 만큼 넓게 잡은 95% 구간
    return est,est/se,est-q*se,est+q*se
def stats(g):
    p=lambda x:None if pd.isna(x) else round(float(x)*100,2)
    return dict(n=int(len(g)),r=[p(g[f'r{q}'].mean()) for q in HZ],x=[p(g[f'x{q}'].mean()) for q in HZ],med=p(g.r20.median()),win=p((g.r20.dropna()>0).mean()) if g.r20.notna().any() else None)
def summary(sd,rows,trades,ew):
    from engine import STRONG
    f=pd.DataFrame(rows,columns=['d','s','j']+[f'r{q}' for q in HZ])
    if len(f)<500:return None
    for q in HZ:f[f'x{q}']=f[f'r{q}']-f.groupby('d')[f'r{q}'].transform('mean')      # 같은 날 같은 시장 평균과의 차이
    grp=np.select([f.j.isin(STRONG),f.j=='중립'],['지표 강함','중립'],'지표 약함')
    buy=f[grp=='지표 강함'];per=buy.dropna(subset=['x20']).groupby('d').x20.mean().sort_index()
    allD=sorted(f.d.unique());alt=[per.reindex(allD[a::2]) for a in(0,1)]          # 20일 구간이 겹치지 않게 하나 걸러 본다
    ts=[t for t in map(tstat,alt) if t is not None]
    ic=f.dropna(subset=['r20']).groupby('d')[['s','r20']].apply(lambda g:g.s.rank().corr(g.r20.rank()) if len(g)>=20 else np.nan).dropna()
    y=[]
    for k,g in buy.groupby(buy.d.str[:4]):
        if g.x20.notna().any():y.append(dict(y=k,n=int(g.x20.notna().sum()),r=round(float(g.r20.mean())*100,2),x=round(float(g.x20.mean())*100,2)))
    out=dict(frm=allD[0],to=allD[-1],dates=len(allD),n=len(f),bands=[dict(k=nm,**stats(f[(f.s>=a)&(f.s<b)])) for a,b,nm in BANDS],
      judge=[dict(k=k,**stats(f[grp==k])) for k in('지표 강함','중립','지표 약함')],all=stats(f),
      t=round(float(np.mean(ts)),2) if ts else None,pos=round(float((per>0).mean())*100) if len(per) else None,npos=int(len(per)),ic=round(float(ic.mean()),3) if len(ic) else None,years=y)
    T=pd.DataFrame(trades,columns=['d','r','a','b','w','u']);done=T.dropna(subset=['r']).copy()
    if len(done)>=30:
        done['m']=[ew.get(b,np.nan)/ew.get(a,np.nan)-1 for a,b in zip(done.a,done.b)]
        ok=done.m.notna();wa=lambda v:float((v[ok]*done.u[ok]).sum()/done.u[ok].sum())
        # 손실 거래일수록 2차까지 체결돼 돈이 더 들어간다. 거래 수로 평균하면 성적이 부풀려지므로 투입 금액으로 평균한다
        W,L=done.r[done.r>0],done.r[done.r<=0];pc=lambda x:None if pd.isna(x) else round(float(x)*100,2)
        E=done[ok].assign(x=(done.r-done.m)*done.u).groupby('d')[['x','u']].sum().reindex(allD,fill_value=0);last=E.index[E.u>0].max();E=E.loc[:last];bt=boot(E.x,E.u)
        out['tr']=dict(sig=len(T),n=len(done),fill=round(len(done)/len(T)*100),win=pc((done.r>0).mean()),avg=pc(wa(done.r)),med=pc(done.r.median()),aw=pc(W.mean()),al=pc(L.mean()),mk=pc(wa(done.m)),**({} if bt is None else dict(dx=pc(bt[0]),t=round(bt[1],2),lo=pc(bt[2]),hi=pc(bt[3]))),worst=pc(done.r.min()),
          days=round(float(np.mean([np.busday_count(a,b) for a,b in zip(done.a,done.b)]))),why={k:round(v*100) for k,v in done.w.value_counts(normalize=True).items()})
    return out
def run(px,ix,procs=None):
    """px: {코드:(시장,DataFrame o h l c v)}, ix: 지수 {심볼:DataFrame}"""
    import build
    us={t:f for t,(m,f) in px.items() if m=='US'};z=build.mood_series(ix,us);D={}
    for sd,s in(('kr','^KS11'),('us','^GSPC')):
        cal=list(ix[s].index);L=[]
        for i in range(WARM,len(cal)-1,STEP):
            d=cal[i];cut={k:f.loc[:d] for k,f in ix.items()}
            if any(len(cut[k])<200 for k in('^KS11','^KQ11','^GSPC','^IXIC')):continue
            try:_,env,sent=build.market({k:f for k,f in cut.items() if len(f)},build.mood_at(z,d))
            except Exception as e:print('시장 판단 실패',d,type(e).__name__);continue
            L.append((d,env,sent))
        D[sd]=L
    G.update(px=px,dates=D);rows={'kr':[],'us':[]};tr={'kr':[],'us':[]}
    with mp.get_context('fork').Pool(procs or os.cpu_count()) as p:
        for t,R,T in p.imap_unordered(work,list(px),chunksize=8):
            sd=side(px[t][0]);rows[sd]+=R;tr[sd]+=T
    out={}
    for sd in('kr','us'):
        C=pd.DataFrame({t:f.c for t,(m,f) in px.items() if side(m)==sd}).sort_index()
        if not C.shape[1]:continue
        r=C.pct_change(fill_method=None);r=r.where(r.abs()<=.31) if sd=='kr' else r.where((r<=2)&(r>=-.75))
        ew=(1+r.mean(axis=1).fillna(0)).cumprod().to_dict();q=summary(sd,rows[sd],tr[sd],ew)
        if q:q['stocks']=C.shape[1];q['cost']=COST[sd]*100;out[sd]=q
    return out

def main():
    import build
    t0=time.time();T=build.tickers()
    a=(build.NOW-timedelta(days=int(365.25*6))).date().isoformat()
    ix=build.fetch(build.IX,start=a)
    for s in('^KS11','^KQ11','^GSPC','^IXIC'):
        if s not in ix or len(ix[s])<WARM+200:sys.exit('지수 과거 자료 부족: '+s)
    m={build.ysym(r['market'],r['code']):r for r in T};px=build.fetch({k:r['market'] for k,r in m.items()},start=a,op=True)
    px={m[k]['code']:(m[k]['market'],f) for k,f in px.items() if len(f)>=60}
    if len(px)<len(T)*.7:sys.exit(f'과거 시세가 너무 많이 빠짐: {len(px)}/{len(T)}')
    print(f'성적표: 자료 {len(px)}/{len(T)}개, {time.time()-t0:.0f}초');o=run(px,ix)
    if not o:sys.exit('표본 부족')
    json.dump(dict(build.clean(o),ran=build.NOW.isoformat(timespec='minutes'),ver=version()),open(sys.argv[1],'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print(f'성적표 완료 {time.time()-t0:.0f}초')
def previous():
    """지금 배포된 성적표를 가져온다(계산을 한 달에 한 번만 하려고)"""
    rp=os.environ.get('GITHUB_REPOSITORY','')
    if '/' not in rp:return None
    w,n=rp.split('/',1);w=w.lower();u=f'https://{w}.github.io/'+('' if n.lower()==w+'.github.io' else n+'/')+'backtest.json'
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'trading-board/1.0','Cache-Control':'no-cache'}),timeout=20) as r:j=json.load(r)
        return j if isinstance(j,dict) else None
    except Exception as e:print('이전 성적표 없음',type(e).__name__);return None
def refresh(pub,now,limit=1200):
    """시세 갱신과 따로 돌려서, 실패하거나 오래 걸려도 배포를 막지 않는다"""
    out=os.path.join(pub,'backtest.json')
    try:
        old=previous() or {};ver=version();age=lambda k:(now-datetime.fromisoformat(old[k])).days if old.get(k) else 999
        ok=old.get('ver')==ver and age('ran')<30;wait=old.get('tv')==ver and age('tried')<3
        if not ok and not wait:
            if os.path.exists(out):os.remove(out)
            try:
                rc=subprocess.run([sys.executable,os.path.join(HERE,'backtest.py'),out],timeout=limit).returncode
                if rc==0 and os.path.exists(out):return
                print('성적표 계산 실패, 3일 뒤 다시 시도')
            except subprocess.TimeoutExpired:print('성적표 계산이 너무 오래 걸려 중단, 3일 뒤 다시 시도')
            old.update(tried=now.isoformat(timespec='minutes'),tv=ver)
        json.dump(old,open(out,'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    except Exception as e:print('성적표 건너뜀',type(e).__name__)
if __name__=='__main__':main()
