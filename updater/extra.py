"""2.0 화면(public/v2/)에 쓰는 자료: meta(시가총액·업종), fin(재무제표), guru(13F), shock(과거 급락 때 수익률).
자료마다 주기가 다르고, 주기가 안 됐거나 받지 못하면 지금 배포된 파일을 그대로 다시 쓴다. 실패해도 시세 배포를 막지 않는다."""
import io,json,os,re,subprocess,sys,time,urllib.error,urllib.parse,urllib.request,xml.etree.ElementTree as ET,zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
HERE=os.path.dirname(os.path.abspath(__file__))
VER={'meta':1,'fin':1,'guru':1,'shock':1};EVERY={'meta':1,'fin':7,'guru':3,'shock':30}      # 형식 번호, 새로 받는 간격(일)
REPO=os.environ.get('GITHUB_REPOSITORY','')
UA=f'trading-board personal dashboard (https://github.com/{REPO or "personal/board"}; {(REPO.split("/")[0] or "owner")}@users.noreply.github.com)'

class Bad(Exception):pass
def get(u,raw=False,tries=3,quiet404=False,t=30):
    """예외에 주소(키가 들어 있을 수 있음)를 싣지 않는다"""
    why=''
    for k in range(tries):
        if k:time.sleep(2*k*k)
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA,'Accept-Encoding':'identity'}),timeout=t) as r:b=r.read()
            return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            why=f'HTTP {e.code}'
            if e.code==404:
                if quiet404:return None
                break
        except Exception as e:why=type(e).__name__
    raise Bad(why) from None
_last=[0.]
def sec(u,**k):
    d=.13-(time.time()-_last[0])      # SEC 접속 제한(초당 10회)보다 느리게
    if d>0:time.sleep(d)
    _last[0]=time.time();return get(u,**k)

# ── 시가총액과 업종: Yahoo 종목 검색을 업종별로 훑는다 ─────────────────────
SEC=['Technology','Communication Services','Consumer Cyclical','Consumer Defensive','Healthcare','Financial Services','Industrials','Basic Materials','Energy','Utilities','Real Estate']
def meta(T,old,now):
    import yfinance as yf;from yfinance import EquityQuery as Q
    from build import ysym
    want={ysym(r['market'],r['code']):r['code'] for r in T};out={}
    for rg in('kr','us'):
        for i,s in enumerate(SEC):
            for pg in range(6):
                q=None
                for k in range(3):
                    try:q=yf.screen(Q('and',[Q('eq',['region',rg]),Q('eq',['sector',s])]),offset=pg*250,size=250,sortField='intradaymarketcap',sortAsc=False);break
                    except Exception as e:err=type(e).__name__;time.sleep(3*(k+1))
                if q is None:print('업종 받기 실패',rg,s,err);break
                L=q.get('quotes') or []
                for x in L:
                    t=want.get(x.get('symbol'));c=x.get('marketCap')
                    if t and c:out[t]=[int(c),i]
                if len(L)<250:break
                time.sleep(.3)
    if len(out)<len(T)*.35:raise Bad(f'업종을 확인한 종목이 너무 적음 {len(out)}/{len(T)}')
    for t,v in (old.get('m') or {}).items():
        if t not in out:out[t]=v
    return dict(m=out)

# ── 재무제표 ──────────────────────────────────────────────────────
REV=['Revenues','RevenueFromContractWithCustomerExcludingAssessedTax','RevenueFromContractWithCustomerIncludingAssessedTax','SalesRevenueNet','RevenuesNetOfInterestExpense']
FLOW={'op':['OperatingIncomeLoss'],'ni':['NetIncomeLoss','ProfitLoss'],'cfo':['NetCashProvidedByUsedInOperatingActivities','NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],'cx':['PaymentsToAcquirePropertyPlantAndEquipment','PaymentsToAcquireProductiveAssets'],'rev':REV}
INST=['StockholdersEquity','Liabilities','CashAndCashEquivalentsAtCarryingValue','ShortTermInvestments','MarketableSecuritiesCurrent','LongTermDebtNoncurrent','LongTermDebtCurrent','DebtCurrent','LongTermDebt','ShortTermBorrowings','CommercialPaper']
def merge(cands):
    """여러 항목 이름 가운데 최근 해가 있고 햇수가 가장 많은 것을 쓰고, 빠진 해만 다른 이름으로 채운다"""
    L=[c for c in cands if c]
    if not L:return {}
    top=max(max(c) for c in L);L.sort(key=lambda c:(max(c)==top,len(c)),reverse=True);o=dict(L[0])
    for c in L[1:]:
        for y,v in c.items():o.setdefault(y,v)
    return o
def us_fin(codes,now):
    j=sec('https://www.sec.gov/files/company_tickers.json');cik={}
    for r in j.values():cik.setdefault(r['ticker'].upper(),int(r['cik_str']))
    want={t:cik.get(t.replace('.','-')) for t in codes};ids={c for c in want.values() if c};Y=range(now.year-6,now.year+1);F={}
    def frame(tag,per):
        d=sec(f'https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{per}.json',quiet404=True)
        return {r['cik']:(r['val'],r.get('end')) for r in (d or {}).get('data',[]) if r['cik'] in ids}
    for tag in {t for L in FLOW.values() for t in L}:
        for y in Y:
            for c,(v,e) in frame(tag,f'CY{y}').items():F.setdefault(c,{}).setdefault(tag,{})[y]=v
    I={}
    for y,q in [(y,q) for y in(now.year-1,now.year) for q in(1,2,3,4) if (y,q)<=(now.year,(now.month-1)//3+1)]:
        for tag in INST:
            for c,(v,e) in frame(tag,f'CY{y}Q{q}I').items():I.setdefault(c,{}).setdefault((y,q),{})[tag]=(v,e)
    out={}
    for t,c in want.items():
        if c not in F:continue
        S={k:merge([F[c].get(tag) for tag in L]) for k,L in FLOW.items()};ys=sorted(set(S['rev'])|set(S['ni']))[-6:]
        if len(ys)<2:continue
        m=lambda v:None if v is None else round(v/1e6,1)
        o=dict(c='USD',y=ys,**{k:[m(S[k].get(y)) for y in ys] for k in S});B=I.get(c,{});q=next((k for k in sorted(B,reverse=True) if 'StockholdersEquity' in B[k]),None)
        if q:
            b=B[q];g=lambda *k:next((b[x][0] for x in k if x in b),None);z=lambda v:v or 0
            nc,cu,ltd,stb=g('LongTermDebtNoncurrent'),g('DebtCurrent'),g('LongTermDebt'),g('ShortTermBorrowings','CommercialPaper')
            debt=None
            if nc is not None:debt=nc+(cu if cu is not None else z(g('LongTermDebtCurrent'))+z(stb))
            elif ltd is not None:debt=ltd+z(stb)
            elif cu is not None or stb is not None:debt=z(cu) or z(stb)
            cash=g('CashAndCashEquivalentsAtCarryingValue');cash=None if cash is None else cash+z(g('ShortTermInvestments','MarketableSecuritiesCurrent'))
            o.update(bd=b['StockholdersEquity'][1],eq=m(g('StockholdersEquity')),li=m(g('Liabilities')),cash=m(cash),debt=m(debt))
        out[t]=o
    return out
AMT=lambda s:None if s in(None,'','-') else float(str(s).replace(',',''))
def dart(p,key,**q):
    j=get(f'https://opendart.fss.or.kr/api/{p}.json?'+urllib.parse.urlencode(dict(crtfc_key=key,**q)))
    if j.get('status')=='013':return []
    if j.get('status')!='000':raise Bad('DART '+str(j.get('status')))
    return j.get('list') or []
def kr_fin(codes,key,now,limit=420):
    b=get('https://opendart.fss.or.kr/api/corpCode.xml?'+urllib.parse.urlencode(dict(crtfc_key=key)),raw=True,t=60)
    if b[:2]!=b'PK':raise Bad('DART 키 확인 필요')
    cc={}
    for e in ET.fromstring(zipfile.ZipFile(io.BytesIO(b)).read('CORPCODE.xml')).iter('list'):
        s=(e.findtext('stock_code') or '').strip()
        if s:cc[s]=e.findtext('corp_code').strip()
    want={t:cc[t] for t in codes if t in cc};inv={v:t for t,v in want.items()};ids=list(inv);A={}
    top=now.year-1 if now.month>=4 else now.year-2;NM={'매출액':'rev','영업수익':'rev','영업이익':'op','당기순이익':'ni','자본총계':'eq','부채총계':'li'}
    for base in(top-3,top):
        for i in range(0,len(ids),100):
            for r in dart('fnlttMultiAcnt',key,corp_code=','.join(ids[i:i+100]),bsns_year=base,reprt_code='11011'):
                k=NM.get(re.sub(r'\(.*?\)|\s','',r.get('account_nm','')));t=inv.get(r.get('corp_code'))
                if not k or not t:continue
                for f,y in(('thstrm_amount',base),('frmtrm_amount',base-1),('bfefrmtrm_amount',base-2)):
                    v=AMT(r.get(f))
                    if v is not None:A.setdefault(t,{}).setdefault(r.get('fs_div','CFS'),{}).setdefault(k,{}).setdefault(y,v)
    t0=time.time();CF={}
    def one(t):
        if time.time()-t0>limit:return
        for fs in(('CFS','OFS') if 'CFS' in A.get(t,{}) else ('OFS',)):
            try:L=dart('fnlttSinglAcntAll',key,corp_code=want[t],bsns_year=top,reprt_code='11011',fs_div=fs)
            except Bad as e:
                if '020' in str(e):return
                continue
            if not L:continue
            o={'cfo':{},'cx':{}};cash=debt=None
            for r in L:
                a,n,s=r.get('account_id',''),re.sub(r'\s','',r.get('account_nm','')),r.get('sj_div')
                k='cfo' if s=='CF' and a.endswith('CashFlowsFromUsedInOperatingActivities') else 'cx' if s=='CF' and a.endswith('PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities') else None
                if k:
                    for f,y in(('thstrm_amount',top),('frmtrm_amount',top-1),('bfefrmtrm_amount',top-2)):
                        v=AMT(r.get(f))
                        if v is not None:o[k].setdefault(y,abs(v) if k=='cx' else v)
                v=AMT(r.get('thstrm_amount'))
                if s=='BS' and v is not None:
                    if a.endswith('_CashAndCashEquivalents'):cash=(cash or 0)+v
                    elif re.search('단기금융상품|단기금융자산',n) and not '사용제한' in n:cash=(cash or 0)+v
                    elif re.search('차입금|사채|유동성장기부채',n) and not re.search('할인|상환할증|전환권|신주인수권|리스',n):debt=(debt or 0)+v
            CF[t]=(o,cash,debt);return
    with ThreadPoolExecutor(4) as p:list(p.map(one,want))
    out={};m=lambda v:None if v is None else round(v/1e8)
    for t,D in A.items():
        S=D.get('CFS') or D.get('OFS');ys=sorted(set(S.get('rev',{}))|set(S.get('ni',{})))[-6:]
        if len(ys)<2:continue
        o,cash,debt=CF.get(t,({'cfo':{},'cx':{}},None,None));last=ys[-1]
        out[t]=dict(c='KRW',y=ys,**{k:[m(S.get(k,{}).get(y)) for y in ys] for k in('rev','op','ni')},**{k:[m(o[k].get(y)) for y in ys] for k in('cfo','cx')},bd=f'{last}-12-31',eq=m(S.get('eq',{}).get(last)),li=m(S.get('li',{}).get(last)),cash=m(cash),debt=m(debt) if debt is not None else (0 if cash is not None else None))
    return out
def fin(T,old,now):
    F=dict(old.get('f') or {});key=str(os.environ.get('DART_API_KEY') or '').strip();st={};got=0
    for nm,run in(('us',lambda:us_fin([r['code'] for r in T if r['market']=='US'],now)),('kr',lambda:kr_fin([r['code'] for r in T if r['market']!='US'],key,now))):
        if nm=='kr' and not key:st[nm]='키 없음';continue
        try:
            o=run()
            if len(o)<30:raise Bad(f'회사 수가 너무 적음 {len(o)}')
            F.update(o);got+=1;st[nm]=len(o)
        except Exception as e:st[nm]='실패';print('재무제표 받기 실패',nm,e if isinstance(e,Bad) else type(e).__name__)
    if not got and not (st.get('kr')=='키 없음' and F):raise Bad('재무제표 없음')
    print('재무제표',st);return dict(f=F,st=st)

# ── 거장 13F ──────────────────────────────────────────────────────
# (CIK, 화면 이름, 회사 이름에 들어 있어야 하는 말). 말이 다르면 엉뚱한 곳이므로 쓰지 않는다
GURU=[(1067983,'워런 버핏','버크셔 해서웨이','berkshire'),(1536411,'스탠리 드러켄밀러','듀케인 패밀리 오피스','duquesne'),(1350694,'레이 달리오가 세운 회사','브리지워터','bridgewater'),(1562087,'피터 틸','틸 매크로','thiel'),
 (1336528,'빌 애크먼','퍼싱 스퀘어','pershing'),(1656456,'데이비드 테퍼','아팔루사','appaloosa'),(1061768,'세스 클라먼','바우포스트','baupost'),(1040273,'대니얼 롭','서드 포인트','third point'),(1709323,'리루','히말라야 캐피털','himalaya'),
 (1167483,'체이스 콜먼','타이거 글로벌','tiger global'),(1135730,'필리프 라퐁','코튜','coatue'),(1079114,'데이비드 아인혼','그린라이트','greenlight'),(1029160,'조지 소로스가 세운 회사','소로스 펀드','soros')]
SFX=re.compile(r"\b(inc|incorporated|corp|corporation|co|company|companies|ltd|limited|plc|nv|sa|ag|lp|llc|holdings?|hldgs?|group|grp|the|class|cl|com|new|del|de|common|stock|shs|ord|sponsored|ads|adr|trust|tr|a|b|c)\b")
norm=lambda s:re.sub(r'[^a-z0-9]','',SFX.sub(' ',re.sub(r"[.']",'',re.sub(r'[/\\,&()-]',' ',s.lower()))))
def table(cik,acc):
    a=acc.replace('-','');d=sec(f'https://www.sec.gov/Archives/edgar/data/{cik}/{a}/index.json');H={}
    fs=[x['name'] for x in d['directory']['item'] if x['name'].lower().endswith('.xml') and 'primary_doc' not in x['name'].lower()]
    for f in fs:
        r=ET.fromstring(sec(f'https://www.sec.gov/Archives/edgar/data/{cik}/{a}/{f}',raw=True));tg=lambda e:e.tag.split('}')[-1]
        if tg(r)!='informationTable':continue
        for e in r:
            x={tg(k):(k.text or '').strip() for k in e.iter()}
            if x.get('putCall') or x.get('sshPrnamtType')!='SH':continue           # 옵션과 채권은 뺀다
            h=H.setdefault(x['cusip'].upper(),[x['nameOfIssuer'],0.,0.]);h[1]+=float(x['value']);h[2]+=float(x['sshPrnamt'])
        break
    return H
def guru(T,old,now):
    j=sec('https://www.sec.gov/files/company_tickers.json');ours={r['code'].replace('.','-'):r['code'] for r in T if r['market']=='US'};N={}
    for r in j.values():
        k=norm(r['title'])
        if r['ticker'] in ours and k:N.setdefault(k,ours[r['ticker']])
    ALT={'alphabet':'GOOGL','berkshirehathaway':'BRK.B','metaplatforms':'META','spdrsp500etf':'SPY'};G=[]
    for cik,who,firm,must in GURU:
        try:
            s=sec(f'https://data.sec.gov/submissions/CIK{cik:010d}.json')
            if must not in s.get('name','').lower():print('13F 이름이 다름',cik,s.get('name','')[:40]);continue
            R=s['filings']['recent'];seen={}
            for f,a,rd,fd in zip(R['form'],R['accessionNumber'],R['reportDate'],R['filingDate']):
                if f=='13F-HR' and rd not in seen:seen[rd]=(a,fd)
            q=sorted(seen,reverse=True)[:2]
            if not q or (now.date()-datetime.fromisoformat(q[0]).date()).days>300:print('최근 13F 없음',firm);continue
            A=table(cik,seen[q[0]][0]);near=len(q)>1 and (datetime.fromisoformat(q[0])-datetime.fromisoformat(q[1])).days<100;B=table(cik,seen[q[1]][0]) if near else {}
            tot=sum(h[1] for h in A.values());tb=sum(h[1] for h in B.values())
            if not tot:continue
            def tk(n):
                k=norm(n);t=N.get(k) or ALT.get(k)
                if not t and len(k)>=6:
                    c={v for x,v in N.items() if len(x)>=6 and (x.startswith(k) or k.startswith(x))};t=c.pop() if len(c)==1 else None
                return t if t in ours.values() else None
            row=lambda u,h:[h[0].title(),tk(h[0]),round(h[1]/tot*100,2),None if not B else round((h[2]/B[u][2]-1)*100,1) if u in B and B[u][2] else 'new']
            top=sorted(A.items(),key=lambda x:-x[1][1]);out=sorted([(u,h) for u,h in B.items() if u not in A],key=lambda x:-x[1][1])
            G.append(dict(who=who,firm=firm,q=q[0],fd=seen[q[0]][1],n=len(A),v=round(tot/1e6),h=[row(u,h) for u,h in top[:60]],out=[[h[0].title(),tk(h[0]),round(h[1]/tb*100,2)] for u,h in out[:15]]))
        except Exception as e:print('13F 실패',firm,e if isinstance(e,Bad) else type(e).__name__)
    if len(G)<3:raise Bad(f'13F를 {len(G)}곳만 받음')
    print('13F',len(G),'곳');return dict(g=G)

# ── 과거 급락 ─────────────────────────────────────────────────────
SH=[('2020-02-19','2020-03-23','2020년 코로나'),('2022-01-03','2022-10-12','2022년 금리 인상'),('2024-07-11','2024-08-05','2024년 8월 급락'),('2025-02-19','2025-04-08','2025년 관세 충격')]
def shock(T,old,now):
    import build
    m={build.ysym(r['market'],r['code']):r for r in T};a='2020-01-20';ix=build.fetch({k:build.IX[k] for k in('^KS11','^GSPC','KRW=X')},start=a);px=build.fetch({k:r['market'] for k,r in m.items()},start=a)
    def ret(f):
        o=[]
        for s,e,_ in SH:
            x,y=f.c.loc[:s],f.c.loc[:e]
            fresh=lambda z,d:len(z) and (datetime.fromisoformat(d)-datetime.fromisoformat(z.index[-1])).days<=10
            v=round((y.iloc[-1]/x.iloc[-1]-1)*100,1) if fresh(x,s) and fresh(y,e) else None
            o.append(v if v is None or -99<v<300 else None)
        return o
    if '^KS11' not in ix or '^GSPC' not in ix or len(px)<len(T)*.6:raise Bad('과거 시세 부족')
    return dict(w=SH,r={m[k]['code']:ret(f) for k,f in px.items()},kr=ret(ix['^KS11']),us=ret(ix['^GSPC']),fx=ret(ix['KRW=X']) if 'KRW=X' in ix else None)

def site(name):
    if '/' not in REPO:return {}
    w,n=REPO.split('/',1);w=w.lower();u=f'https://{w}.github.io/'+('' if n.lower()==w+'.github.io' else n+'/')+f'v2/{name}.json'
    try:j=get(u,tries=2,quiet404=True);return j if isinstance(j,dict) else {}
    except Bad:return {}
def main(out,names):
    import build
    T=build.tickers();now=build.NOW
    for n in names:
        old=site(n);same=old.get('ver')==VER[n];key='kr' if n=='fin' and os.environ.get('DART_API_KEY') else None
        age=(now-datetime.fromisoformat(old['at'])).total_seconds()/86400 if old.get('at') else 999
        need=not same or age>EVERY[n]-.3 or (key and (old.get('st') or {}).get('kr')=='키 없음');res=old
        if need:
            t0=time.time()
            try:
                res=globals()[n](T,old if same else {},now);res.update(at=now.isoformat(timespec='minutes'),ver=VER[n]);print(f'{n} 새로 받음 {time.time()-t0:.0f}초')
            except Exception as e:print(f'{n} 실패, 이전 자료 사용:',e if isinstance(e,Bad) else type(e).__name__);res=old
        p=os.path.join(out,n+'.json')
        with open(p+'.tmp','w',encoding='utf-8') as f:json.dump(res,f,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        os.replace(p+'.tmp',p)
def refresh(pub,limit=1080):
    """따로 돌려서 실패하거나 오래 걸려도 배포를 막지 않는다"""
    out=os.path.join(pub,'v2');os.makedirs(out,exist_ok=True)
    try:subprocess.run([sys.executable,os.path.abspath(__file__),out],timeout=limit)
    except subprocess.TimeoutExpired:print('2.0 자료 받기가 오래 걸려 중단')
    except Exception as e:print('2.0 자료 건너뜀',type(e).__name__)
    for n in VER:
        p=os.path.join(out,n+'.json')
        if not os.path.exists(p):json.dump(site(n),open(p,'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
if __name__=='__main__':main(sys.argv[1],sys.argv[2:] or list(VER))
