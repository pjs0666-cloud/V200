# V200 Frontier — research only

목표: 초기 100 USDT, KST 기준 전체 계좌 일일 비용 차감 순수익 +5% 이상을 완전한 각 달에 15일 이상. 최소 3개월 연속 독립 검증 및 불리한 체결비용 검증을 요구한다. 다종목 롱·숏 동시 운용. 실거래 금지. 수익 보장 없음.

24시간은 사용자가 지정한 개발 시간 예산이며, 무중단 실행이나 결과 보장이 아니다. 합격 기준을 완화하지 않고 미달 후보는 채택하지 않는다. 기존 연구 파일은 재현성과 감사 목적으로 원본을 보존한다. `research/rejected_retention.py`는 채택된 거래 엔진이 아니다. `reports/legacy_registry.json`은 기존 패키지의 미채택 목록이며 모두를 다시 실행했다는 뜻이 아니다.

## 실행
`python -m unittest discover -s tests -v`

`python acceptance.py path/to/base_daily.csv --stress path/to/stress_daily.csv`

입력 CSV는 `date` (KST 달력 날짜 YYYY-MM-DD)와 `return_pct` (5는 +5%)를 포함하고 무거래일도 연속적으로 기록한다. 숫자 기준을 통과해도 독립 검증의 출처, 실 펀딩비, 분봉 내 위험, 실제 청산·체결 조건을 별도 검증하기 전에는 채택하지 않는다. 원본 데이터·인증키는 Git에 올리지 않는다. GitHub 원격은 사용자가 연결한 뒤 설정한다.
