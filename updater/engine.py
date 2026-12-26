"""지표·점수·가격 계산. 규칙은 앱의 '기준과 한계' 설명과 같습니다."""
import math
import numpy as np, pandas as pd

STRONG=('지표 매우 강함','지표 강함','반등 조짐')
def clean(x):
    if isinstance(x,dict):return {k:clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [clean(v) for v in x]
    if isinstance(x,np.generic):x=x.item()
    if isinstance(x,float) and not math.isfinite(x):return None
    return x
ma=lambda a,n:a[-n:].mean() if len(a)>=n else None
def ema(a,n):
    k=2/(n+1);o=[a[0]]
    for x in a[1:]:o.append(x*k+o[-1]*(1-k))
    return np.array(o)
def rsi(c,n=14):
    d=np.diff(c);g=np.where(d>0,d,0);l=np.where(d<0,-d,0)
    if len(d)<n+1:return np.array([np.nan])
    G=g[:n].mean();L=l[:n].mean();o=[]
    for i in range(n,len(d)):
        G=(G*(n-1)+g[i])/n;L=(L*(n-1)+l[i])/n;o.append(100-100/(1+G/L) if L else 100)
    return np.array(o)
def tick(p,mk,dn=True):
    if mk!='US':
        t=1 if p<2000 else 5 if p<5000 else 10 if p<20000 else 50 if p<50000 else 100 if p<200000 else 500 if p<500000 else 1000
        return int(round(p/t)*t)
    return round(float(p),2 if p>=5 or True else 3)
def idxs(a):
    a=np.asarray(a,float);p=a[-1];r={}
    r['ma']={n:ma(a,n) for n in(20,60,120,200)};r['pts']=sum(3 for n in(20,60,120,200) if p>r['ma'][n]);r['p']=p;r['rsi']=rsi(a)[-1];return r
def sig(x,h):
    if len(x)<34+0: return '확인 불가'
    s=np.sign(h[-4:]);
    if h[-1]>0 and (s[:-1]<=0).any(): return '골든크로스(최근 3일)'
    if h[-1]<0 and (s[:-1]>=0).any(): return '데드크로스(최근 3일)'
    if h[-1]>0: return '상승 우위·확대' if h[-1]>h[-2] else '상승 우위·둔화'
    return '하락 우위·둔화' if h[-1]>h[-2] else '하락 우위·확대'
def calc(t,name,mk,df,env,sent):
    """df: 날짜 인덱스, 열 h l c v (장이 끝난 날만)"""
    o={'mk':mk,'name':name}
    c=df.c.values.astype(float);n=len(c);p=c[-1];full=df
    fh,fl,fc,fv=full.h.values,full.l.values,full.c.values,full.v
    R=rsi(c);r=R[-1]
    A={k:ma(c,k) for k in(5,20,60,120,200)}
    e=ema(c,12)-ema(c,26);sg=ema(e,9);h=e-sg;hasM=n>=35
    sd=c[-20:].std();bu,bl_=A[20]+2*sd,A[20]-2*sd;pb=(p-bl_)/(bu-bl_)
    pc=np.r_[fc[0],fc[:-1]];tr=np.maximum(fh-fl,np.maximum(abs(fh-pc),abs(fl-pc)))
    k=full.v.notna().values;tr=tr[np.argmax(k):] if k.any() else tr
    a=tr[:14].mean()
    for x in tr[14:]:a=(a*13+x)/14
    v=fv.dropna();vl=float(fv.iloc[-1]) if pd.notna(fv.iloc[-1]) else None
    w=fv.iloc[-21:-1].dropna();av=w.mean() if len(w)>=8 else None;vr=vl/av if vl and av else None
    dn=np.sign(np.diff(fc))[-20:];vv=fv.values[-20:];g=~np.isnan(vv.astype(float));dn=dn[-len(vv):] if len(dn)>=len(vv) else np.r_[np.zeros(len(vv)-len(dn)),dn]
    uv=vv[g&(dn>0)].sum();dv=vv[g&(dn<0)].sum();us=uv/(uv+dv) if uv+dv else .5
    y=df.iloc[-252:];H=float(max(y.h.max(),p));L=float(min(y.l.min(),p));pos=(p-L)/(H-L)*100
    # score
    tw={5:2,20:3,60:4,120:4,200:4};got=sum(x for q,x in tw.items() if A[q] and p>A[q]);mx=sum(x for q,x in tw.items() if A[q])
    if n>=25: mx+=3;got+=3*(A[20]>c[-25:-5].mean())
    tr_=got/mx*20
    if r>=70:m=4
    elif r>=65:m=6
    elif r>=50:m=8
    elif r>=40:m=5
    elif r>=30:m=3
    else:m=4
    mm=8
    if hasM: m+=4*(h[-1]>0)+3*(h[-1]>h[-2])+2*(e[-1]>0);mm+=9
    m+=3*(p>c[-21]);mm+=3;mo=m/mm*20
    up=fc[-1]>=fc[-2]
    if vr is None: v1=4
    elif up:v1=8 if vr>=1.5 else 6 if vr>=1 else 4
    else:v1=0 if vr>=1.5 else 2 if vr>=1 else 4
    v2=12 if us>=.6 else 10 if us>=.55 else 8 if us>=.5 else 5 if us>=.45 else 3 if us>=.4 else 1
    vo=v1+v2;me=env
    s1=5 if .5<=pb<=.9 else 3 if .9<pb<=1 or .2<=pb<.5 else 2
    s2=4 if pos>95 else 5 if pos>=60 else 4 if pos>=40 else 2 if pos>=20 else 1
    se=sent+s1+s2;sc=[round(x) for x in(tr_,mo,vo,me,se)];S=sum(sc)
    # levels
    N=min(250,len(full));hh,ll=fh[-N:],fl[-N:];cand=[]
    for i in range(3,N-3):
        if hh[i]==hh[i-3:i+4].max():cand.append((hh[i],'전고점'))
        if ll[i]==ll[i-3:i+4].min():cand.append((ll[i],'전저점'))
    for q in(20,60,120,200):
        if A[q]:cand.append((A[q],f'{q}일선'))
    cand+=[(bu,'볼린저 상단'),(bl_,'볼린저 하단'),(H,'52주 고가'),(L,'52주 저가')]
    def pick(z,dirn):
        z=sorted([x for x in z if (x[0]-p)*dirn>=.25*a],key=lambda x:abs(x[0]-p));out=[]
        for x in z:
            if not out or abs(x[0]-out[-1][0])>=1.0*a: out.append(x)
            if len(out)==2:break
        while len(out)<2:
            b=out[-1][0] if out else p;out.append((max(b+dirn*2*a,p*.2),'ATR 2배 '+('확장' if dirn>0 else '하단')))
        return out
    Su,Re=pick(cand,-1),pick(cand,1)
    if p-Su[0][0]<=2*a:e1,b1=Su[0][0],f'1차 지지({Su[0][1]})'
    else:e1,b1=p-a,'현재가−ATR 1배'
    if .5*a<=e1-Su[1][0]<=2*a:e2,b2=Su[1][0],f'2차 지지({Su[1][1]})'
    elif .5*a<=e1-Su[0][0]<=2*a:e2,b2=Su[0][0],f'1차 지지({Su[0][1]})'
    else:e2,b2=e1-a,'1차 진입가−ATR 1배'
    st=max(e2-.7*a,p*.1);T1=min(Re[0][0],p+3*a);T2=min(Re[1][0],p+5*a);tb=['1차 저항('+Re[0][1]+')' if T1==Re[0][0] else '현재가+ATR 3배(저항이 멀어 상한 적용)','2차 저항('+Re[1][1]+')' if T2==Re[1][0] else '현재가+ATR 5배(저항이 멀어 상한 적용)']
    f=lambda x:tick(x,o['mk']);e1,e2,st,T1,T2=map(f,(e1,e2,st,T1,T2));avg=(e1+e2)/2
    lo=(st/avg-1)*100;g1=(T1/avg-1)*100;g2=(T2/avg-1)*100;rr=g1/-lo;rr2=g2/-lo
    base='지표 매우 강함' if S>=80 else '지표 강함' if S>=65 else '중립' if S>=45 else '지표 약함' if S>=30 else '지표 매우 약함'
    v_,adj=base,''
    near=(Re[0][0]-p)/a
    if S>=65:
        w_=[]
        if n<60:w_.append(f'상장 후 거래일 {n}일로 중장기 지표 계산 불가')
        if rr<1.2:w_.append(f'1차 목표 손익비 {rr:.2f} (기준 1.2 미만)')
        if near<.6:w_.append(f'1차 저항선까지 ATR {near:.2f}배(기준 0.6배 미만)로 근접')
        if w_:v_,adj='중립','점수 기준 '+base+' → 중립: '+', '.join(w_)
        elif S>=80 and (rr<1.5 or near<1):v_,adj='지표 강함',f'점수 기준 지표 매우 강함 → 지표 강함: 1차 손익비 {rr:.2f}, 저항선까지 ATR {near:.2f}배로 더 오를 여지가 작음'
    elif S<45:
        if (p-Su[0][0])/a<=1 and hasM and h[-1]>h[-2] and p>A[5] and len(R)>1 and R[-1]>R[-2] and rr>=1.5:
            v_,adj='반등 조짐',f'점수 기준 {base} → 반등 조짐: 1차 지지 근접 + MACD·RSI 반등 신호 + 손익비 {rr:.2f}'
    T=lambda q:None if not A[q] else p>A[q]
    sh='상승' if p>A[5] and p>A[20] else '하락' if p<A[5] and p<A[20] else '혼조'
    mi='확인 불가' if not A[60] else '상승' if p>A[60] and A[20]>A[60] else '하락' if p<A[60] and A[20]<A[60] else '혼조'
    lg='확인 불가' if not A[200] else '상승' if p>A[200] and A[60]>A[200] else '하락' if p<A[200] and A[60]<A[200] else '혼조'
    ms=sig(c,h) if hasM else '확인 불가'
    # one-liners
    ab=[f'{q}일' for q in(20,60,120,200) if T(q)];be=[f'{q}일' for q in(20,60,120,200) if T(q) is False]
    why=(f"{'·'.join(ab)}선 위" if ab else '주요 이동평균선 모두 아래')+(f", {'·'.join(be)}선 아래" if ab and be else '')+f"; RSI {r:.0f}, MACD {ms}; 20일 상승일 거래량 비중 {us*100:.0f}%"
    rk=[]
    if r>=70:rk.append((9,f'RSI {r:.0f} 과열 — 단기 되돌림 가능'))
    if pb>1:rk.append((8,f'볼린저 상단을 벗어난 상태 — 평균 회귀 조정 위험'))
    if a/p>.07:rk.append((7,f'하루 변동폭(ATR)이 주가의 {a/p*100:.1f}% — 손절 폭이 커지고 급변동 위험'))
    if T(200) is False:rk.append((6,f'200일선({f(A[200]):,}) 아래 — 장기 하락 추세 속 반등일 수 있음'))
    if pos<20:rk.append((5,f'52주 범위 하위 {pos:.0f}% — 저가 재이탈 시 추가 하락'))
    if near<1:rk.append((5,f'1차 저항({f(Re[0][0]):,})이 가까워 상승 여력 제한'))
    if us<.45:rk.append((4,'하락일에 거래량이 몰려 매물 부담'))
    rk.append((1,f'1차 지지({f(Su[0][0]):,}) 이탈 시 하락 폭 확대 가능'))
    risk=sorted(rk,key=lambda x:-x[0])[0][1]
    if n<60: risk=f'상장 {n}거래일째로 과거 데이터가 부족하고, 하루 변동폭(ATR)이 주가의 {a/p*100:.1f}%'
    inv=f"종가 {st:,} 이탈" if v_ in(*STRONG,'중립') else f"종가 {T1:,} 상향 돌파"
    inv+=' 또는 '+(f'20일선({f(A[20]):,}) 이탈과 MACD 음전환 동시 발생' if v_ in STRONG else f'거래량 1.5배 이상을 동반한 {T1:,} 돌파(상향 무효)' if v_=='중립' else 'MACD 골든크로스와 20일선 회복 동시 발생')
    q=lambda x,d=2:None if x is None or (isinstance(x,float) and math.isnan(x)) else (round(float(x)) if o['mk']!='US' and d==2 else round(float(x),d))
    lastv=df.v.iloc[-1]
    return clean(dict(t=t,n=o['name'],k=mk,d=df.index[-1],p=q(p),g=round((c[-1]/c[-2]-1)*100,2),v=None if pd.isna(lastv) else int(lastv),fd=full.index[-1],fv=int(vl) if vl else None,av=int(av) if av else None,vr=None if vr is None else round(float(vr),2),avn=int(len(w)),
      h52=q(H),l52=q(L),pos=round(pos),hy=int((y.h!=y.l).sum()),ma=[q(A[x]) for x in(5,20,60,120,200)],tr=[sh,mi,lg],rsi=q(r,1),macd=ms,mv=[q(e[-1],2 if o['mk']=='US' else 0),q(sg[-1],2 if o['mk']=='US' else 0),q(h[-1],2 if o['mk']=='US' else 0)] if hasM else None,
      bb=[q(bu),q(bl_),round(pb*100)],atr=q(a),atp=round(a/p*100,1),us=round(us*100),S=[[f(x[0]),x[1]] for x in Su],R=[[f(x[0]),x[1]] for x in Re],e=[e1,e2],eb=[b1,b2],st=st,T=[T1,T2],tb=tb,near=round(near,2),lo=round(lo,1),g1=round(g1,1),g2=round(g2,1),rr=round(rr,2),rr2=round(rr2,2),sc=sc,s=S,b=base,j=v_,adj=adj,why=why,risk=risk,inv=inv,nd=n,
      c=[q(float(x)) for x in c[-320:]]))

