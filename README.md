# 국내·해외 매매 판단판 (매일 자동 갱신)

GitHub Actions가 시세를 받아 계산하고 GitHub Pages에 배포합니다. 서버와 데이터베이스가 필요 없습니다. API 키는 경제지표 탭에만 쓰며, 없어도 나머지는 모두 동작합니다.

## 처음 설정
1. GitHub에 공개(public) 저장소를 만들고 이 폴더의 내용을 최상위에 올립니다. 기본 브랜치는 `main`입니다. 숨김 폴더 `.github`도 꼭 포함합니다.
2. Settings → Pages → Source를 **GitHub Actions**로 바꿉니다.
3. Actions → "시세 갱신과 배포" → Run workflow로 첫 실행을 합니다. 끝나면 Pages 주소가 나옵니다.

## 갱신 시각 (한국 시간)
- 화~토 07:17: 미국장 마감 후
- 월~금 16:47: 국내장 마감 후

GitHub 사정으로 늦게 시작하거나 드물게 건너뛸 수 있습니다. 시각은 `.github/workflows/update.yml`에서 바꿉니다(UTC 기준).

## 종목 넣고 빼기
- 앱 화면: "검색"의 추가 버튼과 ×. 그 기기에만 저장됩니다.
- 모든 기기에 적용: `tickers.csv`에 한 줄을 넣거나 지웁니다. `group`이 `검색용`이면 검색에만 나오고, `국내`·`관심종목` 등이면 기본 목록에 나옵니다. `market`은 KOSPI, KOSDAQ, US 중 하나입니다.

## 경제지표 (무료 API 키 필요)
1. 미국: https://fred.stlouisfed.org 에 가입하고 My Account → API Keys에서 키를 신청합니다.
2. 한국: https://ecos.bok.or.kr/api/ 에서 인증키를 신청합니다.
3. GitHub 저장소의 Settings → Secrets and variables → Actions → New repository secret에서 아래 이름으로 하나씩 넣습니다.
   - `FRED_API_KEY`
   - `ECOS_API_KEY`
4. Actions → "시세 갱신과 배포" → Run workflow를 누릅니다.

키를 파일, 커밋, 채팅에 적지 마세요(공개 저장소입니다). 하나만 넣으면 그 나라 지표만 나옵니다. 받지 못한 지표는 화면에 이름을 알리고, 이유는 Actions 기록의 "경제지표 받기 실패" 줄에 남습니다.
This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.

## 스크리너
- "스크리너" 탭에서 `tickers.csv`의 모든 종목을 점수, RSI, 추세, MACD, 거래량, 거래대금 등으로 거릅니다.
- 조건은 그 기기에 저장됩니다. 자료는 `public/pool.json`이며 매일 갱신 때 함께 만들어집니다.

## 가치평가 계산기
- 종목 상세 화면의 "가치평가" 버튼으로 엽니다. DCF와 PER 두 방식이 있고, 재무 숫자는 직접 넣습니다.
- 입력한 값은 그 기기에만 저장되며 "내 자산"의 백업에 함께 담깁니다.

## 내 자산
- "내 자산" 탭에서 보유 수량, 평균 단가, 손절가, 현금, 종목당 비중 한도를 넣습니다.
- 입력한 내용은 그 기기의 브라우저에만 저장되고 GitHub에 올라가지 않습니다. `tickers.csv`나 저장소 파일에는 보유 내역을 적지 마세요(공개 저장소입니다).
- 브라우저 자료를 지우거나 앱 주소가 바뀌면 사라집니다. "현금·한도·백업"에서 백업을 복사해 두세요.

## 자료를 받지 못했을 때
- 지수나 기본 종목이 많이 빠지면 배포하지 않고 이전 화면을 유지합니다. 실패는 Actions 탭에서 확인합니다.
- 일부만 빠지면 화면 위에 종목 이름을 알립니다. 4일 넘게 갱신이 없으면 화면에 경고가 나옵니다.
- 지수나 환율이 종목보다 늦게 들어오면 배포는 하고 숫자 옆에 그 날짜를 표시합니다.
- 공포·탐욕 지수는 공개 시세로 직접 계산한 값이며 CNN 지수가 아닙니다.
- 값을 추정해 채우지 않습니다.

## 주의
yfinance는 Yahoo의 공식 제품이 아니며 Yahoo 자료는 개인적 사용을 위한 것입니다. 여러 사람에게 서비스하려면 정식 시세 API로 바꾸세요.
투자 참고 자료이며 수익을 보장하지 않습니다.
