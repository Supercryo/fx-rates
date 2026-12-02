# fx-rates

아이폰 Scriptable 환율 앱(`환율계산기.js`)이 읽는 기준금리 데이터.

앱이 읽는 주소: `https://raw.githubusercontent.com/Supercryo/fx-rates/main/rates.json`

## 누가 무엇을 갱신하나

| 필드 | 담당 | 시각 (KST) |
|---|---|---|
| `now`, `nowL`, `nowAsOf`, `nowErrors` | GitHub Actions (`scripts/update_now.py`) — 공식 데이터 | 월~토 07:50 |
| `exp`, `expL`, `note`, `asOf` | Claude 예약 작업 — 시장 기대·기사 조사 | 월~토 08:40 |

## 현재 금리 출처

| 통화 | 출처 |
|---|---|
| USD | FRED `DFEDTARL` / `DFEDTARU` |
| AED | FRED `IORB` (UAE 기준금리는 IORB에 연동) |
| KRW | 한국은행 홈페이지 기준금리 표 (실패 시 ECOS `722Y001` 일별) |
| RUB | 러시아 중앙은행 Key Rate 페이지 |
| CHF | SNB 데이터 포털 `snbgwdzid` (`LZ`) |
| JPY | 일본은행 최신 Statement on Monetary Policy |

조회에 실패한 통화는 이전 값을 유지하고 `nowErrors`에 사유가 남으며, 워크플로가 실패로 끝나 GitHub이 메일을 보낸다.

## 필요한 Secrets

Settings → Secrets and variables → Actions → New repository secret

- `FRED_API_KEY` — https://fred.stlouisfed.org/docs/api/api_key.html
- `ECOS_API_KEY` — https://ecos.bok.or.kr/api/ (인증키 신청)

수동 실행: Actions 탭 → Update current policy rates → Run workflow
