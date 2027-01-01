# 2026년 하반기 보유 CSV 교차검증

새 파일은 진단에만 사용했다. 원본 수정, 네트워크 조회, 외부 수집기 실행, 전략 재최적화 및 재생 원장 변경은 없었다.

Downloads 아래 다음 네 경로의 funding 폴더에서 각각 BTC-USDT, ETH-USDT, SOL-USDT의 종목별 CSV를 읽었다. files.csv는 Downloads 기준 경로, SHA-256, 실제 최초·최종 시각 및 대조 결과다.

|폴더|UTC 날짜|종목당 행 수|
|---|---|---:|
|OKX_Multi_Exchange_Data_Collector_V4/OKX_DATA_V4_EXTRA|09-28~11-26|180|
|OKX_Data_Collector_V3/OKX_DATA_V3|11-27~12-26|90|
|OKX_Data_Collector_V2/OKX_DATA_V2|12-01~12-08|24|
|OKX_Public_Data_Downloader/OKX_DATA|12-01~12-07|21|

파일명 외에도 instId, instType, fundingTime(UTC 밀리초), fundingRate, realizedRate, formulaType, method 스키마와 8시간 간격을 확인했다. fundingRate와 realizedRate는 945행 모두 같았다. 실현 비율만 관측값으로 취급하고 누락을 다른 비율이나 0으로 치환하지 않는다. 비교 기준은 OKX_V160/user_data/data/okx/futures의 1h-funding_rate Feather 및 기존 okx_lab/public.json의 realizedRate다. 서로 다른 파일의 수치 비교 허용 오차는 1e-12다. 로컬 파일의 외부 생성 과정은 인증하지 못했다.

각 종목 315행 중 겹치는 45행을 제외하면 2026-09-28 00시부터 12-26 16시까지 270개 고유 시각이다. 파일 내부 결측, 역순, 중복, 출처 간 충돌은 없었다. Feather 중복 264건과 일치하며 12월 25~26일 6건만 추가된다. 2026-12-01 이전 검증 기간에 새로 채울 수 있는 결측은 없다. 세 종목 모두 기존 공개 스냅샷과 270건 전부 일치했다.

12월 3~30일 재생의 종목별 정산 격자 84개 중 CSV가 72개를 확인하며 27~30일 12개는 CSV에 없다. 기존 공개 스냅샷은 84개 모두 포함하므로 새 정산 관측과 비용 변경은 없다. 이 수는 보유 여부와 무관한 정산 시각 수다. timestamps.csv는 공란을 유지한 시각별 대조표이고 summary.csv는 종목별 요약이다. 다른 세 매매 종목은 이번 대상이 아니다.

프로젝트 루트에서 실행할 때는 기존 PyArrow가 있는 Python 3.15를 사용한다. 새 검사 코드만 실행하고 이 폴더의 진단 CSV를 갱신한다.

```powershell
Set-Location okx_lab\csv_audit
$py = "$HOME\AppData\Local\Python\pythoncore-3.15-64\python.exe"
& $py -I audit.py
& $py -I -S check.py
```

출처별 통계, 정산 시각 정렬과 비율, 재생 범위의 세 테스트가 통과했다.
