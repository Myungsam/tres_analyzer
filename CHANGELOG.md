# 변경 기록

버전마다 추가된 것의 요약은 [README의 버전 표](README.md#버전)에 있습니다. 여기에는 결과가 이전 버전과 달라질 수 있는 변경을 자세히 적습니다.

## 다음 버전(미배포)에서 달라진 것

결과가 1.7과 같은 변경(새 기능을 쓰지 않으면 값은 그대로):

- Scatter 창(<b>Scatter...</b>): 용매의 Rayleigh·Raman 산란을 Gaussian 밴드 × 측정 IRF 모양(시간 폭은 IRF FWHM ±10 %)으로 시료 발광과 함께 전역 피팅하고 지도에서 뺌. 순수 용매의 피팅 결과(중심, Raman shift, FWHM, IRF 대비 시간 위치·폭, 상대 진폭)를 용매별 데이터베이스(`solvent_scatter_db.json`)에 저장하고, 시료에서 불러와 진폭만 새로 맞춰 뺌.
- Scatter 창: 데이터베이스에 각 밴드의 측정한 선 모양을 함께 저장하고 시료에 그 모양을 씀(Line shape), Poisson 가중 선택(Weighting, 기본 none), 밴드마다 제거율·잡음 한계·음수 처짐을 보고서에 표시.
- Scatter 창: 밴드 종류에 `instrument`(레이저보다 짧은 쪽이나 4000 cm⁻¹보다 먼 선) 추가, 보고서에 종류·알려진 용매 Raman 선·다른 들뜸 파장 항목과의 비교, 스펙트럼 그림의 Raman shift 축(Spectrum axis).
- 본 화면 Solvent 묶음에 **Remove scatter** 체크박스. 켜면 산란을 뺀 뒤 배경을 뺌. 처리 조건 줄에 뺀 밴드의 파장을 적음.
- 그림 아래 **Pin** 줄: 지도를 클릭하면 그 파장이 λ 칸에 들어가고, **Pin**이 λ ± Band width/2 안의 측정 곡선을 평균한 감쇠를 Decay 그림에 이름표와 함께 고정. **All of pin removed**로 모두 지움. solvent를 불러와 있으면 같은 밴드의 solvent 감쇠가 늘 함께 나옴.
- 내보내기를 바꿈: **Export data...**와 CSV / .opju 체크 대신 **Export TRES CSV**(`_TRESmap`, `_steadystate`, 이전과 같은 파일), **Export pins CSV**(`_pinned_decays`, 새 파일), **Export OPJU...**. EADS·DADS는 Global analysis 창의 Export results가 CSV로 쓰면서 `.opju`용으로도 임시 저장함(본 화면에 따로 EADS 버튼 없음). CSV와 `.opju` 저장 창은 Open file로 연 데이터의 폴더에서 열림. `.opju`의 그래프는 `Data\data_format.opju`가 있으면 그 모양을 따름(데이터 구성은 그대로): TRES map은 Graph1, decay와 EADS는 Graph2처럼 한 그래프의 위·아래 층, DADS는 따로. 축 범위·색 단계·제목은 데이터에 맞춤, 색 막대 제목은 Counts. 화면 map의 Display 묶음에 Style(Heatmap / Filled contour), Levels, Z min / Z max를 추가하고 컬러맵에 jet, hot, cool을 더함(TA_Analyzer_rev5 참고).
- `.opju`: TA_Analyzer_rev5와 같은 방식으로, 내보낸 CSV를 임시 저장했다가 opju dataset info 창의 Save로 Origin(COM, `comtypes`)이 새 프로젝트를 만듦. Book1의 시트 이름이 `이름_TRESmap` 같은 형식에서 TRES_map, Steady_state, Decays, EADS, DADS(, Kinetics_fit)로 바뀌고, 시트마다 그래프가 생김. 있는 `.opju`에 더하는 기능은 없어짐. originpro / pywin32 대신 comtypes가 필요.
- Display 묶음에 **FFT view**(와 **FFT log**): 켜면 TRES map 오른쪽에 시간축 FFT map(가로 파장, 세로 주파수 GHz, 색은 진폭), 그 아래에 한 주파수의 진폭 단면(파장별)이 나옴. FFT map 위에서 마우스를 움직이면 단면의 주파수가 따라가고, 클릭하면 그 주파수에 고정(다시 클릭하면 풀림). 입력은 화면 map과 같은 곡선·시간 범위·Bin의 측정 counts 그대로(용매·산란·배경 빼기 전), 각 곡선 전체를 평균 빼기·창 함수·zero-padding 없이 FFT(`tcspc_analysis/fft.py`). 진폭은 한쪽 스펙트럼 기준(사인 진폭 a → 봉우리 a, 0 주파수 = 평균). 색 범위는 0 주파수를 뺀 나머지에 맞춤. 컬러맵은 TRES map과 같음.
- FFT view에 **Scatter index**와 **cm-1 axis**: 켜면 FFT map에 산란 지수가 쓰는 주파수 대역(점선)과 찾은 밴드의 종류(Rayleigh, Raman, instr.)·Raman shift, 단면에 산란 지수(단면 크기에 맞춘 점선), 단면 아래쪽에 Raman shift 눈금과 읽기 칸의 shift. 산란 지수는 같은 원본 counts의 IRF 봉우리 −3 ns ~ +10 ns에서 구함. 두 번째 그리기에서 멈추던 FFT view 오류(커서 파장이 없을 때)를 고침.
- FFT view에 축 선택(time / wavelength): wavelength면 스펙트럼마다 파장축으로 FFT해 넓은 발광(k < 0.05/nm)을 덜어 낸 sharp 성분 지도(가로 파장, 세로 지연 시간), 그 아래에 한 지연 시간의 스펙트럼과 sharp 성분, 안쪽에 |F(k)|. 마우스가 지연 시간을 고르고 클릭하면 고정. Scatter index도 켜면 밴드 라벨과, 밴드마다 파장축 FFT로 잰 시간 모양을 IRF와 비교한 작은 그림(상관값). FFT는 보기 전용이고 Scatter 창의 산란 찾기·빼기에는 쓰지 않음.
- FFT view를 **FFT / PCA view**로 바꾸고 축 선택에 `PCA` 추가: 화면 map(용매·산란·배경을 뺀 뒤)의 Poisson 척도 주성분 분석. FFT map 자리에 성분 스펙트럼(loading, 설명량, 잡음 아래 성분은 점선)과 특이값·잡음 경계 그림, 단면 자리에 성분별 시간 변화(score). 잡음 경계는 측정 counts의 Poisson 잡음만으로 모의해 구함. Global analysis 창의 Components 아래에 잡음 위 성분 수를 제안하는 문장. 축 `NMF`(성분 수는 **NMF k**, auto = PCA 성분 수): Poisson 비음수 행렬 분해의 성분 스펙트럼과 시간 모양. 시작값 4개를 모두 그려(가장 좋은 것 굵게) 결과가 유일하지 않은 곳을 보여 줌. 보기 전용이고 피팅 결과는 그대로.
- Scatter 창에 **Method**(global fit (bands) / NMF). NMF는 사전 트리거 배경을 빼고 음수를 0으로 한 뒤, Poisson(KL) NMF(첫 시간 모양을 측정 IRF로 고정, 희소성 alpha_W·l1_ratio 선택)로 나누고, 시간 FWHM이 IRF 수준이고 뾰족한 선이 있는 성분만 산란으로 골라 데이터에서 뺌(기본은 그 성분의 뾰족한 선만). 보고서에 성분 표, 선마다 제거율, 선 밖 발광 손실, 시작값끼리의 차이. Apply와 Remove scatter, 내보내기 표시는 global fit과 같음. 기본 방법은 그대로 global fit이고 그 결과는 이전과 같음.
- Scatter 창 Method에 **λ-FFT line fit (bands)**: global fit으로 밴드를 얻은 뒤, 스펙트럼을 파장축으로 고역 필터한 sharp 성분에 밴드 선 모양을 맞춰 지연 시간마다 count를 재고(시간 모양 모델 없음) 선 중심을 ±1.5 nm 안에서 다듬어 뺌. 보고서에 global fit과 나란히 제거율과 남은 sharp 성분. 곡선 간격이 3 nm를 넘으면 경고(5 nm 간격에서는 맞지 않음). 데이터베이스 저장은 global fit에서만. λ-FFT 묶음의 **Line shape**를 `free`로 두면 선 모양을 가정하지 않고, 선 자리 창 안에서 sharp 성분(봉우리와 양옆의 음의 골)이 같아지는 0 이상의 산란을 지연 시간마다 구해 뺌(보고서에 fitted / free / global 나란히). 기본은 전체 시간 구간에서 빼고, **Only from … to … ps**를 켜면 옆 칸에 넣은 시간 구간에서만 뺌(기본 칸 값은 IRF 봉우리 −3 FWHM ~ +4 FWHM). **Raman lines follow this map's Rayleigh time shape**(기본 켜짐): 약한 Raman 선의 지연 시간별 count를 그 지도의 Rayleigh count로 대신함(c × Rayleigh(t − Δt)^γ, c·Δt·γ는 자동 맞춤, 보고서에 표시). fitted와 free 모두.

- 용매 데이터베이스 `data_base/solvent`(프로그램 폴더, git에 올리지 않음): 용매 측정 `.phu`와 같은 이름의 `.npz`(시간축·파장축 복소 FFT와 설정). Display 묶음의 **Save solvent**가 연 측정을 이름(기본 파일 이름)을 물은 뒤 이번 실행의 메모리와 이 폴더에 저장. Scatter 창의 `solvent_scatter_db.json`도 `data_base/`에 두고, 프로그램 폴더에만 있으면 그것을 읽음.
- 본 화면 Solvent 묶음을 위 **Subtract solvent**(Load file..., 체크박스, 용매 목록)와 아래 **Remove scatter** 두 칸으로 나눔. 시료를 열면 격자와 들뜸 파장이 같은 데이터베이스 용매를 찾아 체크박스를 켤 수 있게 함(체크는 꺼둠, 시료 이름에 든 용매가 먼저). **Load file...**로 연 용매는 데이터베이스 용매 대신 쓰이고 체크가 꺼짐.
- **Subtract solvent...** 창(새): 용매를 파장(nm)·시간(ps)으로 옮기고(Fourier 위상) 배율을 곱해 빼며, 막대와 칸으로 바꾸면 바로 다시 그림. 위 줄 TRES 지도 3개(sample, 옮긴 solvent, result), 가운데 줄 FFT 3개(time / wavelength 축, Complex difference 또는 Amplitude difference), 아래 줄 커서 단면. Fit all / Fit scale(펄스 부근 최소제곱), Reset, Back to applied, Apply. 옮기지 않으면(0 nm, 0 ps) 빼기 결과는 이전과 같음.
- 격자가 다른 용매(시간 해상도, bin 수, 파장 간격·범위)를 거절하지 않고 시료 격자로 바꿔 씀(`solvent_grid`): 시간은 누적 counts를 단조 3차 보간으로 읽어 구간마다 counts 보존, 남는 시간은 용매 배경, 파장은 이웃 곡선의 직선 보간, 범위 밖은 0, IRF는 IRF로. 목록에 `(DB, resampled)`, 상태 줄과 내보내기 조건 줄에 resampled. 겹치는 파장이 없을 때만 거절. 격자가 같으면 이전과 같음.
- Crop 창의 solvent 불러오기·배율 칸을 없애고, 지금 쓰는 용매의 이름·배율·이동과 **Subtract solvent...** 버튼을 둠. Crop 창의 Apply는 용매를 바꾸지 않음. 내보내기의 처리 조건 줄에 용매 이동(`moved +0.1 nm -12 ps`)을 적음.

## 1.7에서 달라진 것

결과가 1.6과 같은 변경:

- 화면: 설정을 묶음으로 정리(본 화면 Data, Background, Solvent, Display / Crop Range, Solvent, View / Mask Region, Masked regions / Kinetics, Global analysis Fit setup, Export). 버튼 이름은 그대로이고, 설정 이름은 `Bin:`, `Time end:`, `BG window:`처럼 콜론을 붙인 표기로 통일. 분석 창 버튼은 보라색, 내보내기 버튼은 파란색(`.opju`를 체크하면 주황색), Run fit은 초록색, Stop은 빨간색.
- 도구 막대: 모든 그림 위에 하나씩(Home, Back, Forward, Pan, Zoom, Subplots, Save). Home은 전체 보기로 돌아감. Pan이나 Zoom이 켜져 있는 동안에는 프로그램 자체의 드래그, 클릭, 오른쪽 클릭, 휠 조작이 멈추고, 마우스 위치의 값 표시는 계속 동작.
- Bin: 파일을 열기 전에는 잠겨 있고, 목록은 그 파일의 해상도 × 1, 2, 4 … 64.
- 글꼴: 한글 Windows에서 굴림으로 나오던 글자를 Segoe UI와 Consolas로 통일.
- 숫자 칸: 화살표로 값을 바꾸고, 마우스 휠로는 바뀌지 않음.
- 그림 배치: 본 화면 그림의 여백을 창과 글자 크기에 맞춰 자동으로 잡음.
- 상태 표시줄: 맨 아래 두 줄에 경로와 측정 정보, 마우스 사용법을 표시.
- FLIM: Process 버튼을 초록색으로, 설정을 묶음과 숫자 칸으로 정리. 계산은 그대로.
- 지도의 대부분이 0 아래라는 경고: 구간에서 시료 자체의 배경(solvent를 빼기 전)이 1 count/bin 이상일 때만 표시(그보다 낮으면 비어 있는 bin이 0 아래로 내려갈 뿐이라 구간의 문제를 뜻하지 않음). 정보 줄의 평균은 solvent를 뺀 뒤의 값이라 이보다 낮을 수 있음.

결과가 1.6과 달라지는 변경(같은 파일을 1.6과 1.7로 처리하면 값이 다를 수 있습니다):

| 무엇 | 1.6 | 1.7 |
|---|---|---|
| 배경 구간(BG window)의 기본값 | 기록의 처음 100 ps | 기록의 0–10,000 ps. 펄스 앞에서 멈춤: IRF 봉우리보다 IRF 폭(FWHM)의 세 배(최소 시간 bin 하나) 앞선 지점이 10,000 ps보다 앞이면 거기서 끝남. IRF가 없으면(곡선이 하나뿐이거나, 파일을 열 때 First curve is IRF가 꺼져 있거나, IRF 봉우리를 잴 수 없으면) 0–10,000 ps 그대로이므로, 이런 파일에서는 구간을 확인할 것. 배경값이 달라지므로 지도, steady-state 스펙트럼, 피팅 결과도 달라질 수 있음. 예전 구간(기록 시간으로 0–100 ps)을 직접 적으면 1.6과 같은 결과 |

## 1.6에서 달라진 것

결과가 1.5와 같은 변경:

- 피팅: Kinetics 창에 Stop 버튼. 한계에 걸린 τ, bin보다 짧은 τ, 서로 상쇄하는 진폭, 수렴하지 못한 피팅을 보고서와 상태 줄에 표시. 계산할 수 없는 입력은 0으로 채운 결과 대신 이유를 적은 오류로 알림.
- 파일: 손상된 `.phu`를 열 때 멈추지 않고 오류로 알림. 파일 읽기와 `.opju` 내보내기 동안 진행 표시. 한글로 적은 파일 주석을 읽음.
- 내보내기: 덮어쓰기 확인을 실제로 쓰이는 파일 이름으로 물음. 일부만 쓰인 경우 무엇이 쓰였는지 알림.
- 화면: 좁은 창에서 잘리던 버튼과 설정 줄 정리, 문구 통일, 창 제목에 버전 표시, 색·대비·확대를 바꿀 때의 다시 그리기 시간 약 40 % 단축. Crop 창에서 마우스를 움직일 때 그림 전체를 다시 그리지 않음(약 80 ms → 14 ms).
- 화면 배율: Windows의 배율(125 %, 150 %)을 프로그램이 직접 처리해 글자가 흐릿하지 않고, 창 크기가 배율을 따름. 문제가 있으면 환경 변수 `TCSPC_DPI_AWARE=0`으로 끌 수 있음(`SETUP.md`).
- 지도: 파장 간격이 고르지 않은 파일(첫 곡선을 IRF로 빼지 않은 경우 등)에서도 각 곡선이 제 파장 자리에 그려짐. Global 창의 세 지도는 mask한 대역을 빈 띠로 남기고 제 파장에 그림.
- `.opju` 내보내기에 pandas가 필요 없어짐(Origin에 넘기는 값은 같음).
- 실행 파일: 폴더 형태(zip)로 바뀌어 시작이 6.2초에서 1.7초로 줄었고, 기본 `Data` 폴더와 멈춤 기록은 `문서\TCSPC_analysis`에 둠.

결과가 1.5와 달라지는 변경(같은 파일을 1.5와 1.6으로 처리하면 값이 다를 수 있습니다):

| 무엇 | 1.5 | 1.6 |
|---|---|---|
| IRF 폭(FWHM) | 반높이 아래로 내려간 bin까지 세어 넓게 읽음(예: 308 ps) | 기준선(봉우리에서 떨어진 bin들의 중앙값)을 빼고 반높이 지점을 보간(같은 곡선이 301.7 ps). 지도 제목, 내보내기 머리말, 두 피팅 창의 기본 FWHM이 이 값을 씀 |
| 피팅의 τ 범위 | Global은 FWHM/9.42보다 짧은 τ를 허용하지 않음. Kinetics는 제한 없음(τ가 1e-10 ps까지 갈 수 있었음) | 두 피팅 모두 시간 bin의 1/10 – 피팅 구간의 100배. 하한에 걸린 τ는 IRF 모양의 성분(산란광 등)으로, 진폭 × τ만 의미가 있다는 경고가 붙음 |
| Global 피팅(TRF) | τ가 한계에 닿으면 최소점이 아닌 곳에서 멈출 수 있었음 | 한계를 최적화기에 경계로 알려 줘 Nelder-Mead와 같은 답으로 수렴 |
| Global의 진폭 한계 | 1e10 카운트 고정 | 데이터 최댓값의 100만 배 |
| Global, stretched + IRF 모드 skip + t₀/FWHM 자유 | 피팅이 데이터를 가려 손실을 줄일 수 있었음 | 손실에 넣는 지연 구간을 시작값으로 고정 |
| 기본·Full 피팅 구간 | 끝의 1–2점이 빠질 수 있었음 | 첫 지연과 마지막 지연까지 포함 |
| solvent 차감 뒤의 음수 | 0으로 자름(합과 피팅 입력이 올라감) | 자르지 않음. 지도의 색은 0 미만을 0으로 표시 |
| 본 화면에서 solvent 차감을 끈 뒤 Crop의 Apply | 차감이 다시 켜짐 | 꺼진 채 유지 |
| OFFSET을 바꿀 때의 crop 범위와 mask | nm 숫자가 그대로라 다른 곡선을 가리킴 | 함께 옮겨 같은 곡선을 유지 |
| 지도·steady-state CSV의 숫자 | 6자리 | 8자리 |
| Kinetics·DADS·EADS CSV의 머리말 | 설정 줄이 solvent 사용 시에만, 내보내는 순간의 값으로 적힘 | 피팅을 시작할 때의 설정 줄, 피팅 구간, 고정한 파라미터를 항상 적음(줄 2개 추가) |
| `_TRES`, `_steady`로 끝나는 `.phu`의 내보내기 이름 | 그 부분이 잘림(`sample_TRES.phu` → `sample_TRESmap.csv`) | 유지(`sample_TRES_TRESmap.csv`) |
| Origin steady-state 시트의 Counts 열 단위 | nm | counts |
| Global, stretched + IRF 모드 skip의 RMS(화면, DADS·EADS CSV 머리말) | 손실에 넣지 않은 지연까지 센 개수로 나눔(예: 14.42) | 손실에 넣은 지연만으로 나눔(같은 τ와 스펙트럼에 대해 15.58) |
| Global, stretched 성분 + skip 모드에서 IRF 뒤에 남는 지연이 성분 수 이하일 때 | 말없이 전체 구간으로 피팅 | 피팅하지 않고 이유를 알림 |
| 파장을 내림차순으로 측정한 파일 | 측정한 순서대로 | 파장 오름차순으로 보관: 지도·steady-state CSV와 Origin의 열·행 순서가 바뀜 |
| 곡선마다 시간 해상도나 bin 수가 다른 `.phu` | 첫 곡선의 시간축으로 열림 | 열지 않고 이유를 알림 |
| Crop의 Apply 뒤 시간 bin 수 | 본 화면 입력 칸에서 포커스가 나갈 때 한 줄 줄어들 수 있었음(320 → 319) | 그대로 |
