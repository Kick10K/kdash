# 기관 수급 레이더

사모·연기금·투신 수급, 선택 기관 동시수급, 매집 추적, 섹터 패턴, 증시자금을 날짜별로 보는 대시보드입니다.
PC와 모바일에서 볼 수 있고, 상단에서 날짜를 고르면 모든 화면이 그 날짜 기준으로 바뀝니다.

```
collector/      수집·계산 (Python)
  run.py          실행기
  kiwoom.py       국내주식 키움 REST API
  collect_kiwoom_flow.py  원 단위 통합 수급·일별 자료 검증 및 저장
  fetch_krx.py    금융투자협회 증시자금 수집
  analyze.py      강도·동시수급·연속수급·매집추적·섹터진단 계산
  build_industry_classification.py KIND 주요제품·WICS 업종 → 단일 주력 산업 등록부
  apply_industry_review.py 기업별 관리대장의 수정 업종코드 반영
  config.py       모든 기준값 (여기서 숫자 조정)
sectors/        산업분류 등록부 및 계층 (industry_classification.csv, industry_taxonomy.csv)
data/raw/       날짜별 원천 데이터 (자동 누적)
docs/           대시보드 (index.html + data/*.js)
```

## 1. 처음 한 번 설정

### Mac에서 실행

미국 탭은 업종 ETF MMT를 별도 화면에 표시합니다. 새 복사본에서는 `bash run_daily.sh --us-only`를 한 번 실행해 로컬에 2년치 일봉을 받으면, 이후 일반 일일 수집 시 미국 탭도 함께 갱신됩니다. Market History의 일봉 게시 시점이 기준이며 무료 이력 요청 간 간격 때문에 초기 수집에는 시간이 걸립니다.

계정과 옵션은 `settings.sh`에 저장합니다. 아래 실행 파일들은 이 설정을 자동으로 읽으므로
수집 전에 직접 `source settings.sh`를 실행할 필요는 없습니다.

```zsh
cd /Users/kyungjunkim/Documents/kdash_share
bash setup_mac.sh                  # 처음 한 번: Python 패키지 설치
bash run_daily.sh                  # 설정 읽기 + 최근 누락 데이터 수집 + 계산
bash open_dashboard.sh             # 브라우저에서 대시보드 열기
```

`setup_mac.command`, `run_daily.command`, `open_dashboard.command`를 Finder에서 더블클릭해도 됩니다.
각 `.command`는 같은 이름의 `.sh`를 실행합니다. Python 3.10 이상이 필요하며,
설치된 Python 3.11 등을 찾아 폴더 안 `.venv`에 필요한 패키지를 설치합니다.

계정·텔레그램·업로드 옵션은 **`settings.sh`**에서 수정하세요. 비밀번호 등의 값은 작은따옴표로
감싸세요. 새 복사본에 개인 설정 파일이 없으면 `setup_mac.sh`가 `settings.example.sh`를 복사하므로
계정을 다시 입력해야 합니다. `settings.sh`와 `.venv`는 Git 업로드 대상에서 제외됩니다.

추가 명령:

```zsh
bash run_daily.sh --us-only         # 미국 ETF MMT만 갱신
bash run_daily.sh --backfill 70     # 과거 70영업일 수집
bash run_daily.sh --rebuild         # 저장된 원천 데이터로 다시 계산
bash run_daily.sh --sample --no-notify  # 가상 데이터로 화면 시험
.venv/bin/python collector/industry_registry.py  # 등록부 기반 분류 계층 갱신
bash publish_setup.sh              # GitHub 저장소 연결 + 첫 업로드
bash register_task.sh              # 기존 Mac용 예약 등록 (키움 수집에는 사용하지 않음)
bash unregister_task.sh            # 자동 실행 등록 해제
```

`publish_setup.command`, `register_task.command`, `unregister_task.command`도 더블클릭할 수 있습니다.
GitHub Pages 설정은 아래 모바일 안내와 같고, Mac의 자동 업로드 설정은 `settings.sh`의
`export PUBLISH=1`입니다. `run_daily.sh`는 수집 프로그램이 오류로 종료되면 업로드를 진행하지 않습니다.
도움말(`--help`), 가상 데이터 시험(`--sample`), 증시자금 응답 확인(`--debug-funds`)도 업로드하지 않습니다.

Mac 자동 실행은 `launchd`를 사용하며 **Mac 시스템 시간대 기준 평일 18:40**에 실행됩니다.
한국 시간 18:40에 실행하려면 Mac의 시간대를 서울로 설정하세요. 등록 직후에는 수집을 시작하지 않습니다.
잠자기 중 지나간 예약은 깨어난 뒤 처리하지만, 전원이 꺼져 있거나 로그아웃한 동안은 실행되지 않습니다.
다음 수집 시 최근 5영업일 중 빠진 날짜를 채웁니다.
자동 실행 기록은 `data/launchd.log`, 오류는 `data/launchd_error.log`에서 확인합니다.
예약은 `~/Library/LaunchAgents/com.kdash.daily.plist`에 저장됩니다.
문서 폴더 접근 거부가 실제로 발생하면 Mac의 개인정보 보호 설정에서 실행 주체의 접근 권한을 확인하세요.
예약 동작 참고: [Apple의 launchd 예약 작업 안내](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html).

### 처음 데이터 준비

1. `bash setup_mac.sh`로 필요한 패키지를 설치합니다.
2. **키움 REST API**: 등록한 VM 공인 IP에서 환경변수 KIWOOM_APP_KEY와 KIWOOM_APP_SECRET을 설정합니다.
3. 저장된 산업분류 등록부를 사용합니다. 신규 종목과 분류 변경은 기업별 산업분류 관리대장에서 검토합니다.
4. 과거 데이터 채우기 (추적·섹터 계산에 최소 40거래일 필요):
   ```
   bash run_daily.sh --backfill 70
   ```
   종목 수가 많아 하루치에 1~2분 걸립니다.
5. `docs/index.html`을 더블클릭하면 열립니다. 데이터가 없으면 샘플 화면이 나옵니다.

## 2. 매일 자동 수집 · 모바일

**설정 파일**: `settings.sh`에 키움 환경변수, 텔레그램, 업로드 여부를 적습니다. (GitHub에 올라가지 않음)

**자동 실행 등록**: `register_task.command`를 한 번 더블클릭 → Mac 시스템 시간대 기준
평일 18:40에 `run_daily.sh`가 실행됩니다. 잠자기 중 놓친 실행은 깨어난 뒤 처리합니다.
전원이 꺼져 있거나 로그아웃한 동안은 실행되지 않으며, 다음 수집 때 최근 5영업일 중 빠진 날짜를 채웁니다.
(KRX 당일 확정 투자자별 수급은 18시 이후에 나옵니다.)

**모바일 (GitHub Pages)**
1. Git 설치 (git-scm.com), GitHub 가입, 새 저장소 만들기 (Public, 빈 저장소)
2. `publish_setup.command` 실행 → 저장소 주소 붙여넣기 → GitHub 인증이 필요하면 안내에 따라 로그인
3. GitHub 저장소 Settings → Pages → Branch `main`, 폴더 `/docs` → Save
4. `settings.sh`에서 `export PUBLISH=1`로 바꾸고 저장
5. 휴대폰에서 `https://<아이디>.github.io/<저장소이름>/` 접속 (홈 화면에 추가 권장)

Public 저장소라 주소를 아는 사람은 볼 수 있습니다. 올라가는 것은 공개 시장 데이터와 계산 결과이며,
계정·토큰이 든 `settings.sh`는 올라가지 않습니다.

**업로드 후 웹 화면 갱신**: GitHub Pages 배포가 끝나면 화면 상단의 `최신 데이터`를 누르세요.
페이지와 날짜별 데이터를 다시 읽어 최신 거래일을 표시합니다. 최신 날짜를 볼 때는 주소에 날짜를
고정하지 않으므로 이후 새로고침에도 최신 날짜가 선택됩니다. 과거 날짜를 직접 선택하면
주소의 `date=YYYY-MM-DD`가 해당 날짜를 유지합니다. 한국-시장과 한국-섹터 사이를 이동해도 선택한 날짜가 이어집니다.

## 3. 계산 기준 (config.py 에서 변경)

| 항목 | 기준 |
|---|---|
| 매수강도 | 순매수 ÷ 시가총액 × 100 |
| 3기관 합산강도 | 사모 + 연기금 + 투신 강도 |
| 동시수급 | 사모·연기금·투신 중 두 곳 또는 세 곳을 선택. 당일·5·20거래일 누적 순매수 종목 또는 기관별 강도 상위 20개 교집합 확인 |
| 연속수급 | 기관합계 순매수 3–4일 = 초입, 5일 이상 = 지속 확인 |
| 섹터 | 시총 상위 12종목 동일가중 지수, 시장(코스피/코스닥) 대비 초과수익 |
| 섹터 간 이동 | 실제 수급은 매수대금−매도대금으로 순매수·순매도를 표시. 시장 대비 차이는 별도 보기에서 실제 순매수대금−시장 배분액으로 표시. 당일·5·20거래일 및 대분류·중분류 선택 가능. 연결선은 표시 금액의 비례 배분 추정치 |
| 상승확산 | 섹터 종목 중 20일 이동평균 위에 있는 비율 |
| 패턴진단 | 1개월·1주·3일 수익률 + 확산 + 20일선 위치로 강한지속/상승피로/건강한 눌림/하락전환 위험 등 |
| 시장 위험도 | 반대매매 비중·급증, 미수금·신용 급증, 예탁금 이탈을 점수화 |

섹터 패턴은 상대강도(RS)·시장폭(breadth)·20일선 추세를 함께 봅니다.

### 키움 REST API 운영

VM의 /opt/kdash에 main을 체크아웃하고 kdash 계정에 작업 폴더와 GitHub push 권한을 부여합니다.
가상환경 .venv에 requirements.txt를 설치하고 /etc/kdash/kiwoom.env에 KIWOOM_APP_KEY와 KIWOOM_APP_SECRET을 설정합니다.
과거 시세가 필요한 경우에만 DATA_GO_KR_SERVICE_KEY를 추가합니다. 환경 파일은 Git 외부에서 권한 600으로 보관합니다.
deploy/kdash.service와 deploy/kdash.timer를 /etc/systemd/system/에 설치하고 systemctl daemon-reload 후
systemctl enable --now kdash.timer로 평일 20:10 KST 실행을 등록합니다. 휴장일은 건너뜁니다.
기존 Mac 예약과 중복 실행하지 않습니다. 최초 실수집은 등록한 VM에서 수행합니다.

ka10066 통합 순매수는 연속조회하며 외국인·기관계 순매수 합계 절댓값 상위 20개 종목의 12개 항목을
같은 날짜 ka10059 통합 자료와 대조합니다. 차이가 있으면 저장하지 않습니다.
data/raw/kiwoom의 flow_YYYYMMDD.json은 원 단위이며 latest.json과 manifest.json은 최신 거래일을 가리킵니다.
기존 KDASH 계산 파일은 백만원 단위입니다. 과거 누락일은 --date YYYY-MM-DD로 지정해 ka10059로 복원합니다.
전 종목 조회는 2,800개 기준 호출 간격만 약 19분입니다. 과거 시총과 종목 목록은 금융위원회 시세를 사용합니다.
키움 순매수 자료에는 매수·매도 총액이 없으므로 해당 차트는 순매수만 표시합니다.
ETF 가격은 ka40003, 지수는 ka20006, 종목 목록은 ka10099, 통합 시세는 ka10095를 사용합니다.
액티브 ETF 납입자산 구성은 운용사 공시를 사용합니다.

### 금융위원회 주식시세 V3

개인 설정 파일 settings.sh의 DATA_GO_KR_SERVICE_KEY에 공공데이터포털 일반 인증키(Decoding)를 설정합니다.
`bash run_daily.sh --prices-only`는 한국시간 오후 1시 이후 공개되는 직전 거래일의 시세를 work/stock-prices에 저장합니다.
`--date YYYY-MM-DD`로 날짜를 지정할 수 있습니다. 전체 갱신에는 별도의 투자자별 순매수대금과 지수가 필요합니다.

## 4. 기업별 산업분류 관리

한국 주식은 KRICS 공개 산업분류 구조를 사용해 세분화한 KDASH 주력 업종에 종목당 하나만 배정합니다.
별도 관리대장에는 KIND 업종·주요제품, WICS 업종, 현재 분류, 수정 업종코드 및 검토 상태를 저장합니다.
기존 테마 자동매핑 파일은 참고용이며 계산에는 사용하지 않습니다.

Google Sheets 관리대장에서 기업별 분류의 수정 업종코드와 검토 메모를 입력하고 CSV로 내보낸 후:

```sh
python collector/apply_industry_review.py export.csv --check
python collector/apply_industry_review.py export.csv
python collector/run.py --rebuild --no-notify
python collector/backfill_sector_ranks.py --start 2015-01-02 --end 2022-12-16 --cache-only --extended-archive
python collector/backfill_sector_ranks.py --start 2022-12-19 --end 2026-06-23 --cache-only
```

전체 과거 시세 캐시는 `work/krics/full-prices`에 저장합니다. 공개 연도별 marcap parquet를
`work/krics/marcap`에 확보한 뒤 `collector/import_industry_prices.py`로 기존 거래소/캐시 자료와 대조하여
전체 코스피·코스닥 일별 시세를 복원합니다. 분류 변경 시 장기간 이력도 같은 분류로 재계산합니다.
과거 순위는 현재 분류와 현재 분류 대상 종목을 소급 적용한 값으로, 당시 상장폐지 기업과 업종의 완전한 스냅샷은 아닙니다.

## 5. 증시자금이 안 나올 때

금융투자협회(FreeSIS) 응답 형식은 바뀔 수 있습니다. `python collector/run.py --debug-funds` 로 원본을 보고
`fetch_krx.py`의 `FUNDS_OBJ` 필드 매핑을 고치세요. 급할 때는 `data/manual/funds_manual.csv`
(date,deposit,credit_total,credit_kospi,credit_kosdaq,misu,bandae,bandae_ratio · 단위 백만원)에 직접 넣어도 됩니다.

## 6. 자주 쓰는 명령

```
python collector/run.py                 오늘(18시 전이면 전 거래일) 수집 + 계산
python collector/run.py --date 2026-10-08
python collector/run.py --rebuild       기준을 바꾼 뒤 전체 날짜 다시 계산
python collector/run.py --sample        가상 데이터로 화면 시험 (docs/sample)
```

투자 판단의 참고용이며, 수치는 각 데이터 제공처 기준으로 실제와 차이가 있을 수 있습니다.
