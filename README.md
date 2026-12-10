# tres_analyzer

**한국어** | [English](README.en.md)

PicoQuant PicoHarp 300 TCSPC 측정 파일을 후처리하는 Windows용 GUI 프로그램입니다. `.phu`(TRES: 파장별 시간 분해 형광)와 `.ptu`(FLIM)를 한 창의 두 탭에서 다룹니다.

- TRES 지도(파장 × 시간)와 steady-state 스펙트럼 보기, 배경 빼기, 파장 보정
- 파장·시간 범위 자르기(Crop), solvent 측정 차감, 파장 대역 가리기(Mask)
- 한 파장의 감쇠 피팅(Kinetics), 지도 전체의 global analysis(DADS·EADS)
- 지도에서 고른 파장의 감쇠를 밴드 평균으로 고정(Pin)해 비교
- CSV와 Origin `.opju`로 내보내기

![본 화면](docs/images/00_overview.png)

최신 버전은 **1.7**입니다. 버전마다 달라진 것은 [아래의 버전 표](#버전)와 [CHANGELOG.md](CHANGELOG.md)에 있습니다.

## 목차

- [설치](#설치)
- [사용법: 시료와 solvent 측정으로 따라 하기](#사용법-시료와-solvent-측정으로-따라-하기)
- [마우스·키 조작](#마우스키-조작)
- [자주 묻는 질문](#자주-묻는-질문)
- [용어](#용어)
- [프로그램이 멈췄을 때](#프로그램이-멈췄을-때)
- [PTU · FLIM 탭](#ptu--flim-탭)
- [버전](#버전)
- [라이선스](#라이선스)

## 설치

두 가지 방법이 있습니다. Python을 모르면 **실행 파일**을 쓰세요.

### 방법 1. 실행 파일 (Python 필요 없음)

1. [Releases](https://github.com/Myungsam/tres_analyzer/releases) 페이지에서 최신 버전의 `TCSPC_analysis_1.7.zip`을 받습니다.
2. 풀기 전에 zip 파일을 오른쪽 클릭 → **속성** → 아래쪽의 **차단 해제**를 체크하고 확인을 누릅니다. 이렇게 하지 않으면 Windows가 풀린 파일마다 "인터넷에서 받은 파일" 표시를 붙여 첫 실행 때 하나하나 검사합니다.
3. zip 파일을 오른쪽 클릭해 **모두 압축 풀기**로 풉니다. 풀 곳은 **OneDrive 등으로 동기화되지 않는 로컬 폴더**로 하세요(예: `C:\Programs`). zip 안에 `TCSPC_analysis` 폴더가 들어 있어, 이 예라면 `C:\Programs\TCSPC_analysis\TCSPC_analysis.exe`가 생깁니다. 동기화되는 폴더에 두면 파일이 많아 동기화가 느려지고, 실행할 때 파일을 내려받느라 시작이 늦어질 수 있습니다.
4. 그 폴더 안의 `TCSPC_analysis.exe`를 실행합니다. 폴더 안의 다른 파일(`_internal` 폴더 등)은 exe가 쓰므로 옮기거나 지우지 마세요. 바탕 화면에 아이콘을 두려면 exe를 오른쪽 클릭 → **보내기** → **바탕 화면에 바로 가기 만들기**.
5. 처음 실행할 때 "Windows의 PC 보호" 창이 뜨면 **추가 정보**를 누른 뒤 **실행**을 누릅니다(서명하지 않은 프로그램이라 뜨는 경고입니다).
6. 실행 파일은 내보낸 파일의 기본 폴더(`Data`)와 멈춤 기록을 `문서\TCSPC_analysis` 아래에 만듭니다.

새 버전으로 바꿀 때는 이전 폴더를 지우고 새 zip을 같은 방법으로 풀면 됩니다. `문서\TCSPC_analysis`의 파일은 그대로 남습니다.

### 방법 2. 소스에서 실행 (Python 3.9 이상)

1. [python.org](https://www.python.org/downloads/)에서 Python 3.9 이상을 설치합니다. 설치 첫 화면에서 **Add python.exe to PATH**를 체크하세요.
2. 이 저장소를 받습니다. 저장소 첫 화면의 **Code** → **Download ZIP**으로 받아 풀거나, `git clone https://github.com/Myungsam/tres_analyzer`로 받습니다.
3. 받은 폴더의 `TCSPC_analysis.bat`을 더블 클릭합니다. 첫 실행 때는 인터넷이 연결되어 있어야 하며, 다음을 자동으로 합니다(몇 분 걸립니다).
   - 설치된 Python을 찾음
   - `%LOCALAPPDATA%\TCSPC_analysis\venv`에 이 프로그램 전용 가상 환경을 만듦
   - 시험에 쓴 버전의 패키지(`requirements-lock.txt`: numpy, scipy, matplotlib)와 `.opju` 내보내기용 패키지를 설치
   - 프로그램을 띄움
4. 두 번째부터는 바로 시작합니다. 바탕 화면 아이콘이 필요하면 `TCSPC_analysis.bat`을 오른쪽 클릭 → **보내기** → **바탕 화면에 바로 가기 만들기**로 만드세요(다른 PC에서 복사한 바로 가기는 그 PC의 폴더를 가리킵니다).

명령 줄에서는 이 폴더에서 `python -B run_tcspc_analysis.py [파일.phu]`로 실행합니다. `-B`는 이 폴더에 `__pycache__`가 생기지 않게 합니다. 가상 환경 문제, 패키지 목록, 실행 파일 빌드 방법은 [SETUP.md](SETUP.md)에 있습니다.

## 사용법: 시료와 solvent 측정으로 따라 하기

아래 그림은 405 nm로 여기한 시료 용액의 측정(`sample_ex405nm.phu`)과 같은 조건으로 잰 용매만의 측정(`solvent_ex405nm.phu`)으로 만들었습니다. 시료 측정에는 시료의 형광과 함께 용매의 레이저 산란광(400 nm 부근)과 라만 신호(455 nm 부근)가 들어 있고, solvent 측정으로 이것을 빼는 것이 이 예의 중심입니다.

> 그림에 나오는 값(Bin 32 ps, crop 범위, solvent 배율 0.2, mask 392–410 nm, 성분 수)은 **사용법을 보이기 위한 예시**입니다. 알맞은 값은 측정마다 다르니 자신의 데이터를 보고 정하세요.

순서는 다음과 같습니다.

1. [파일 열기와 본 화면 설정](#1-파일-열기와-본-화면-설정)
2. [Crop: 범위 자르기](#2-crop-범위-자르기)
3. [Subtract solvent: solvent 빼기](#3-subtract-solvent-solvent-빼기)
4. [Mask: 남은 산란광 가리기](#4-mask-남은-산란광-가리기)
5. [Kinetics: 한 파장의 감쇠 피팅](#5-kinetics-한-파장의-감쇠-피팅)
6. [Global analysis: 지도 전체 피팅](#6-global-analysis-지도-전체-피팅)
7. [내보내기](#7-내보내기)

### 1. 파일 열기와 본 화면 설정

![본 화면](docs/images/01_main.png)

맨 위에 버튼이 한 줄로 있습니다. 차례로 Open file, Crop, Mask, Scatter, Subtract solvent, 분석 창(보라색), 파일을 쓰는 버튼(파란색)입니다. 그 아래에 **Data**, **Background**, **Solvent**, **Display** 묶음이 있고, 맨 아래 상태 표시줄은 두 줄로 경로와 측정 정보, 마우스 사용법을 보여 줍니다.

1. <b>Open file...</b>을 눌러 시료의 `.phu`를 엽니다. 상태 표시줄에 경로와 측정 정보(장비, 곡선 수, 첫 곡선과 마지막 곡선의 파장, bin 수와 폭, 곡선당 측정 시간)가 나옵니다. 앞의 파장은 파일의 첫 곡선의 파장이고, IRF가 있으면 그것이 IRF입니다(예에서는 455 nm). 그래서 지도의 범위와 다를 수 있습니다. 두 파장 모두 <b>Offset:</b>을 적용하기 전의 값입니다.
2. **Bin:** 시간 bin 몇 개를 하나로 합칠지 고릅니다. 파일을 열기 전에는 회색으로 잠겨 있고, 파일을 열면 목록에 그 파일의 해상도 × 1, 2, 4 … 64가 나옵니다(4 ps 해상도 파일이면 4, 8, 16 ps … 256 ps). 그래서 해상도보다 작은 값은 고를 수 없습니다. 예에서는 잡음을 줄이려고 32 ps로 했습니다. <b>Time end:</b>는 지도가 끝나는 지점으로, **t0 at IRF peak**와 상관없이 기록 시작부터의 ps로 적습니다. t0 at IRF peak를 켜면 지도의 시간축은 t0만큼 낮은 값에서 끝납니다(예에서는 칸에 100024, 축에는 약 86500).
3. **First curve is IRF**: 파일의 첫 곡선이 IRF(장비 응답) 측정이면 켭니다(기본값). 켜면 그 곡선은 지도에서 빠지고, IRF의 봉우리 위치와 폭(FWHM)을 재는 데만 쓰입니다. **t0 at IRF peak**를 켜면 시간축의 0이 IRF 봉우리로 옮겨 갑니다. 예에서는 켰습니다.
4. **Subtract background**: 곡선마다 **BG window:**(ps) 구간의 평균을 배경으로 보고 뺍니다. 기본 구간은 기록 시작부터 0–10,000 ps입니다. 구간은 펄스 앞에서 멈춥니다. IRF 봉우리보다 IRF 폭(FWHM)의 세 배(최소 시간 bin 하나) 앞선 지점이 10,000 ps보다 앞이면 거기서 끝나고, 정보 줄에 "(ends before IRF peak)"가 나옵니다. IRF가 없으면(곡선이 하나뿐이거나, 파일을 열 때 **First curve is IRF**가 꺼져 있거나, IRF 봉우리를 잴 수 없으면) 구간은 0–10,000 ps 그대로이고 펄스와 겹칠 수 있으니, 이런 파일에서는 구간을 확인하세요. 펄스 전 시간이 거의 남지 않으면 정보 줄에 경고("no pre-pulse region")가 나오니, 이때는 구간을 직접 적으세요. 직접 적은 구간이 가리키는 범위는 프로그램이 바꾸지 않으며, 다른 파일을 열면 다시 기본값에서 시작합니다. **t0 at IRF peak**를 켜면 칸에는 같은 구간이 옮겨진 숫자로 나옵니다(예에서는 −13496에서 −3496). 칸 아래의 주황색 정보 줄에 실제로 쓰인 구간(시간 bin 단위, 예에서는 `bg -13,496--3,480 ps`)과 평균값이 나옵니다. 레이저 펄스가 오기 전, 신호가 없는 구간을 고르세요. 구간에서 시료 자체의 배경(solvent를 빼기 전)이 1 count/bin 이상인데 지도의 60 % 넘게 0 아래로 내려가면, 같은 줄에 구간이 신호 위에 있는 것 같다는 경고가 나옵니다. solvent를 켠 상태라면 solvent 배율이 너무 큰 경우도 함께 짚습니다("solvent scale too high, or window on signal?"). 줄에 나오는 평균은 solvent를 뺀 뒤의 값이라 이보다 낮을 수 있습니다.
5. **Offset:** 파일에 적힌 파장을 몇 nm 옮길지(분광기 보정) 정하고 **Apply offset**을 누릅니다. 기본값은 −50 nm이며, 값은 항상 파일의 파장에서부터 셉니다(두 번 눌러도 두 번 옮겨지지 않음).
6. 가운데가 **TRES 지도**(가로 파장, 세로 시간, 색 = 카운트)입니다. 마우스를 올리면 그 자리의 감쇠(왼쪽 Decay)와 스펙트럼(아래 Spectrum)이 나오고, 클릭하면 그 자리에 고정됩니다(다시 클릭하면 풀림). 왼쪽 아래는 모든 시각을 더한 steady-state 스펙트럼입니다. 지도에서 드래그하면 확대, 오른쪽 클릭하면 원래대로 돌아갑니다.
7. 그림 아래의 **Pin** 줄: 지도를 클릭하면 그 파장이 **λ:** 칸에 들어갑니다. 지도의 위치는 대략적이므로 칸에서 정확한 파장을 고치고, 옆의 **Band width:**(기본 10 nm)로 평균할 폭을 정합니다. **Pin**을 누르면 그 감쇠가 왼쪽 Decay 그림에 이름표(`550 nm (BW 10)`)와 함께 더해지고, **All of pin removed**는 고정한 감쇠를 모두 지웁니다. 자세한 것은 [7. 내보내기](#7-내보내기)의 Pin 설명을 보세요.

<b>Colormap:</b>과 **Log color**는 색만 바꿉니다. **Style:**에서 **Heatmap**(점마다 한 칸)과 **Filled contour**(등고선 면, 단계 수는 **Levels:**)를 고를 수 있고, **Z min:**, **Z max:**에 색 범위를 직접 적을 수 있습니다(TA_Analyzer와 같은 방식). **Save map image...**도 고른 스타일로 저장합니다. 오른쪽 색 막대를 위아래로 드래그하면 대비가 바뀌고, **Auto contrast**나 색 막대 오른쪽 클릭으로 되돌립니다.

이 창과 다른 창의 모든 그림 위에는 도구 막대가 하나씩 있습니다. **Home**, **Back**, **Forward**, **Pan**, **Zoom**, **Subplots**, **Save** 버튼입니다. **Home**은 전체 보기로 돌아가고, **Reset zoom**은 본 화면의 모든 그림에 같은 일을 합니다. **Pan**이나 **Zoom**이 켜져 있는 동안에는 프로그램 자체의 마우스 조작(본 화면 지도의 드래그 확대, 클릭 고정, 오른쪽 클릭 초기화, 색 막대 드래그)이 잠시 멈추고, 마우스 위치의 값 표시는 계속 동작합니다. 버튼을 다시 누르면 꺼집니다. **Save**는 그림 전체를, <b>Save map image...</b>는 지도만 저장합니다.

숫자 칸의 화살표(위·아래 방향키도 같음)는 값을 한 단계씩 바꾸고, 마우스 휠은 아무 일도 하지 않습니다. 값이 바로 반영되는 칸은 마지막으로 누른 뒤 잠시 후에 반영됩니다. 직접 적은 값은 전과 같이 적용됩니다.

### 2. Crop: 범위 자르기

맨 위 줄의 <b>Crop...</b>을 누르면 Crop 창이 열립니다. 이 창은 기록 전체를 보여 주고, 남길 범위는 파란 상자로 표시합니다. 바깥은 어둡게 보입니다.

![Crop 창: 범위](docs/images/02_crop_box.png)

1. **Range** 묶음의 **λ:** … to … nm와 **t:** … to … ps에 남길 범위를 적습니다. 시간은 **기록 시작부터의 ps**입니다(t0 at IRF peak와 상관없음). 지도에서 두 모서리를 차례로 클릭해도 상자가 정해지고, 첫 클릭 뒤 Esc를 누르면 취소됩니다. **Full λ**, **Full t**는 전체 범위로 되돌립니다.
2. 지도는 휠로 확대(Ctrl: 시간만, Shift: 파장만), 오른쪽 드래그로 이동합니다. **View** 묶음의 **Log color**, **Auto color**, **Log time**, **Fit view**는 보는 방식만 바꾸며 결과에는 영향이 없습니다.

예에서는 형광이 없는 300–380 nm와 신호가 끝난 50 ns 뒤를 빼고 380–700 nm, 0–50,000 ps를 남겼습니다.

> **시간 범위의 시작을 자를 때 주의**: 기본 배경 구간을 쓰려면 기록의 처음 10 ns를 남겨야 합니다. 남긴 범위가 구간 안쪽에서 시작하면 남은 부분만 씁니다. 구간이 범위 밖에 있으면 프로그램은 남긴 범위의 가장자리 bin(구간이 범위 앞에 있으면 첫 bin)을 배경으로 씁니다. 그 자리에 신호(앞 펄스의 꼬리 등)가 있으면 배경을 너무 많이 빼게 됩니다. 이 예에서는 시간을 0부터 남겼으므로 기본 구간이 모두 쓰입니다. Apply 뒤에는 본 화면의 주황색 정보 줄로 실제 배경 구간을 확인하세요.

이 그림의 아래 칸에는 아직 시료(sample)의 steady-state만 있고, 400 nm의 큰 봉우리가 레이저 산란광입니다.

### 3. Subtract solvent: solvent 빼기

용매만 잰 측정을 시료에서 뺍니다. 용매 측정은 프로그램 폴더의 `data_base\solvent` 폴더에 두고 씁니다.

**용매 데이터베이스.** `data_base\solvent`에는 용매 측정의 `.phu`와, 같은 이름의 `.npz`(그 측정의 시간축·파장축 FFT, 실수부와 허수부 모두)가 들어 있습니다. 파일 이름은 `용매_ex들뜸파장nm`(예: `toluene_ex405nm.phu`)으로 합니다. 용매 측정을 열고 **Display** 묶음의 **Save solvent**를 누르면 이름을 물은 뒤(기본은 파일 이름) 그 파일을 이번 실행 동안 메모리에 두고, `.phu`를 폴더로 복사하고 `.npz`를 씁니다. 폴더에 손으로 넣은 `.phu`도 쓰이며, `.npz`는 처음 쓸 때 만들어집니다. `data_base` 폴더는 측정 데이터라서 git에 올라가지 않습니다(`.gitignore`). Scatter 창의 밴드 데이터베이스 `solvent_scatter_db.json`도 이 폴더에 둡니다.

**본 화면의 Solvent 묶음**은 위아래 두 칸입니다. 위 **Subtract solvent** 칸에서 용매를 빼고, 아래 **Remove scatter** 칸에서 Scatter 창이 맞춘 산란을 뺍니다([4a](#4a-scatter-용매의-rayleighraman-산란-빼기)).

1. 시료를 열면 `data_base\solvent`에서 파일 이름의 들뜸 파장이 같은 측정을 찾아 목록에 넣습니다. 시료 파일 이름에 용매 이름이 있으면(예: `naphophen_toluene_ex405nm` → toluene) 그 용매가 맨 앞이고, 그다음은 격자(곡선 수, 파장, bin 수, 시간 해상도)가 시료와 같은 것입니다. 격자가 다른 측정은 `(DB, resampled)`로 표시되고, 쓸 때 시료 격자로 바뀝니다(아래 **격자가 다른 용매**). 하나라도 있으면 **Subtract solvent** 체크박스를 켤 수 있게 되고, 체크는 꺼진 채로 둡니다. 켜면 목록에서 고른 용매를 뺍니다.
2. 다른 곳에 있는 용매 측정은 체크박스 왼쪽의 <b>Load file...</b>로 엽니다. 목록에 `(file)`로 들어가고 데이터베이스의 용매 대신 쓰이며, 체크는 꺼집니다(아래 창에서 맞춘 뒤 켭니다). 격자가 다르면 시료 격자로 바꾸고 무엇을 바꿨는지 알려 줍니다. 측정 시간이 다르면 경고가 뜹니다(배율로 맞춥니다).

**격자가 다른 용매.** 빼기는 bin끼리 하므로, 시간 해상도(bin 폭), bin 수(기록 길이), 파장 간격이나 범위가 시료와 다른 용매는 쓰기 전에 시료 격자로 바꿉니다. 시간축은 counts를 누적한 곡선을 시료 bin 경계에서 읽어(단조 3차 보간) 차이를 내므로 어느 시간 구간의 counts 합이 그대로이고, 시료 bin이 더 굵으면 합쳐지고 더 가늘면 나뉩니다. 시료 기록이 용매보다 길면 남는 시간은 용매의 배경(기록 앞 10 ns의 평균)으로 채웁니다. 파장축은 이웃한 두 용매 곡선을 직선으로 섞습니다(곡선 하나는 그 파장의 세기이므로). 용매 파장 범위 밖의 곡선은 0으로 두어 빼지 않고, 첫 곡선이 IRF면 IRF끼리 맞춥니다. 겹치는 파장이 하나도 없으면 쓸 수 없다는 오류가 납니다. 바꾼 용매는 Solvent 묶음의 상태 줄에 `(resampled)`, Subtract solvent 창의 출처 칸에 바꾼 내용, 내보내기의 처리 조건 줄에 `resampled to the sample grid`로 적힙니다. 두 측정의 시간 0이나 파장 눈금이 어긋난 것은 바꾸지 않으니 Subtract solvent 창의 이동으로 맞추세요. 좁은 Raman 선을 굵은 파장 간격으로 잰 용매는 직선 보간으로 봉우리가 낮아질 수 있습니다.

**Subtract solvent 창.** 맨 위 줄의 <b>Subtract solvent...</b>(또는 Crop 창의 같은 버튼)를 누르면 별도 창이 열립니다. 용매 측정은 시료와 위치(파장, 시간)와 크기가 조금 다를 수 있어서, 이 창에서 세 숫자를 바꾸며 결과를 바로 봅니다.

![Subtract solvent 창](docs/images/03_subtract_solvent.png)

1. **Move and scale the solvent** 묶음: **Wavelength shift (nm):**(용매를 붉은 쪽으로 옮길 양), **Time shift (ps):**(늦출 양), **Scale:**(곱할 배율). 막대(파장 ±10 nm, 시간 ±300 ps, 배율 0–2)나 칸(그 밖의 값도 됨)으로 바꾸면 바로 다시 그립니다. 옮기기는 Fourier 위상으로 하므로 bin이나 곡선 간격의 일부만큼도 옮길 수 있습니다.
2. **Fit all**은 세 숫자를, **Fit scale**은 배율만 최소제곱으로 맞춥니다. 용매가 강한 곡선의 펄스 부근(−2 ns ~ +6 ns)만 보므로 거기에 있는 시료의 발광도 함께 영향을 줍니다. 출발점으로 쓰고 그림을 보며 고치세요. 예에서는 Fit all이 −0.06 nm, −11.9 ps, 0.195를 주었습니다. **Reset**은 0, 0, 1로, **Back to applied**는 본 화면에 적용된 값으로 되돌립니다.
3. 위 줄은 TRES 지도로 본 **Sample**, 옮기고 배율을 곱한 **Solvent**, **Result**(= sample − solvent)입니다. 셋 다 본 화면처럼 배경 구간의 평균을 뺀 값이고, 색 범위는 sample의 것 하나입니다.
4. 가운데 줄은 같은 셋의 FFT입니다. **FFT axis:**가 `time`이면 곡선마다 시간축 FFT(가로 파장, 세로 주파수 GHz, 20 GHz까지), `wavelength`면 시각마다 파장축 FFT(가로 k, 세로 시간)입니다. **FFT result:**가 `Complex difference`면 결과의 FFT = sample의 FFT − solvent의 FFT(복소수)의 크기이고, 이것은 시간 영역에서 뺀 결과의 FFT와 같습니다(FFT는 선형). `Amplitude difference`는 진폭끼리 뺀 |F(sample)| − |F(solvent)|로, 되돌릴 수 없는 보기 전용입니다.
5. 아래 줄은 커서 파장의 decay, 커서 시각의 스펙트럼, 커서 주파수(또는 k)의 FFT 단면이고, 각각 sample(검정), solvent(주황), result(파랑) 세 선입니다. 지도를 클릭하면 커서가 옮겨 갑니다. 처음 커서는 용매가 가장 센 곳입니다.
6. 왼쪽 아래에 결과에서 0 아래인 bin의 비율과, 용매가 강한 칸에 남은 RMS(용매의 RMS 대비, 낮을수록 잘 빠짐)가 나옵니다.
7. **Apply**를 누르면 세 숫자가 본 화면에 적용되고 빼기가 켜집니다. Apply 없이 **Close**하면 본 화면은 그대로입니다.

Crop 창의 **Solvent** 줄은 지금 쓰는 용매의 이름, 배율, 이동을 보여 주고, Crop 창의 미리보기(아래 칸의 **sample**, **s x solvent**, **subtracted**와 한 시각의 굵은 선)는 그 용매를 뺀 모습입니다. Crop 창의 Apply는 범위만 바꾸고 용매는 건드리지 않습니다.

Subtract solvent 창에서 Apply한 뒤의 본 화면입니다(그림은 1.8 화면이고, 지금은 Solvent 묶음이 위아래 두 칸입니다).

![solvent를 뺀 본 화면](docs/images/04_main_solvent.png)

1. **Subtract solvent**가 켜지고, 그 아래에 배율, 이동(있으면), solvent 파일 이름, 0보다 작은 bin의 비율이 나옵니다. 이 체크를 끄면 빼기 전의 데이터로 돌아가 비교할 수 있습니다(solvent는 기억함). 비율이 35 %로 큰 것은 신호가 없는 펄스 전 구간의 잡음이 0 주위에 흩어져 있기 때문입니다.
2. 배경 구간이 남긴 범위 안에 있는지 확인합니다. 주황색 정보 줄의 구간이 **BG window:** 칸의 구간과 같으면 됩니다(시간 bin 단위로 넓혀 표시됩니다).
3. 지도와 steady-state 스펙트럼에서 455 nm 부근의 라만 봉우리가 거의 사라졌습니다. 400 nm 부근에는 산란광이 다 빠지지 않은 자국(steady-state의 위아래로 튀는 부분)이 남아, 다음 단계에서 가립니다.

### 4. Mask: 남은 산란광 가리기

맨 위 줄의 <b>Mask λ...</b>를 누르면 Mask 창이 열립니다. 가린 파장은 지도, 합한 스펙트럼, 피팅에서 빠지고(값이 비게 됨) 축에는 빈 띠로 남습니다.

![Mask 창](docs/images/05_mask.png)

1. **Region** 묶음의 **From:**, <b>To:</b>에 가릴 파장(nm)을 적고 **Add region**을 누릅니다. 지도에서 시작 파장과 끝 파장을 차례로 클릭해도 칸이 채워집니다.
2. **Masked regions** 묶음의 목록에 가린 대역이 쌓입니다. 고른 대역은 **Remove selected**, 전부는 **Clear all**로 지웁니다.
3. 가린 대역은 지도에 빗금으로 보입니다.

예에서는 392–410 nm를 가렸습니다. 그러면 본 화면의 0보다 작은 bin 비율은 36 %가 됩니다.

### 4a. Scatter: 용매의 Rayleigh·Raman 산란 빼기

맨 위 줄의 <b>Scatter...</b>를 누르면 Scatter 창이 열립니다. 용매의 산란은 파장으로 좁고(FWHM 10 nm 미만) 시간으로 펄스만큼만 지속되므로, 밴드마다 Gaussian 선 모양 × 측정한 IRF 모양으로 보고 시료의 발광(IRF로 시작하는 지수 감쇠)과 함께 지도 전체를 한 번에 맞춥니다(전역 피팅). 밴드의 시간 폭은 IRF FWHM의 ±10 % 안에서만 움직입니다. solvent 파일을 통째로 빼는 3단계와 달리, 용매를 따로 측정하지 않은 시료에도 데이터베이스의 값을 불러와 쓸 수 있습니다.

**순수 용매로 데이터베이스 만들기**

1. 순수 용매의 `.phu`(예: DMSO, 405 nm 들뜸)를 엽니다. **First curve is IRF**가 켜져 있어야 측정 IRF 모양을 씁니다.
2. **Excitation (nm):**을 확인합니다(기본값은 IRF 곡선의 파장. 지도 축의 nm로 적습니다).
3. **Detect in this map**을 누르면 펄스 동안에만 있는 좁은 봉우리가 표에 채워집니다. 필요하면 **use**를 끄거나 **Add band**로 더합니다.
   표의 **kind**는 위치로 자동으로 정해집니다. 들뜸 ±5 nm는 `rayleigh`, 붉은 쪽 4000 cm⁻¹까지는 `raman`, 푸른 쪽이나 그보다 먼 곳은 `instrument`(분광기의 유령선 같은 장비 신호)입니다. 지금까지의 DMSO·toluene 기록에서 레이저보다 약 67–73 nm 짧은 쪽의 약한 밴드가 `instrument`입니다.
4. 용매 자체의 약한 발광이 있으면 **τ start (ps):**에 시작 수명을 적습니다(없으면 칸을 비움). **Run fit**을 누릅니다.
5. 보고서의 밴드 표(중심, FWHM, IRF 대비 시간 위치 Δt와 폭 w/IRF, Raman shift)와 오른쪽 그림(데이터, 산란 모델, 뺀 뒤)을 확인합니다. 아래 스펙트럼 그림은 **Spectrum axis:**로 가로축을 Raman shift(cm⁻¹)로 바꿀 수 있습니다. 보고서의 **labels**에는 밴드마다 종류와 shift, **Solvent:** 이름이 표에 있는 용매(DMSO, toluene, water, methanol, ethanol, acetonitrile, cyclohexane, chloroform)면 그 밴드가 덮는 알려진 Raman 선이 나옵니다. 같은 용매를 다른 들뜸 파장으로 저장해 두었으면, 밴드가 같은 Raman shift에 다시 나오는지(Raman) 레이저에서 같은 nm 거리에 나오는지(instrument)도 비교해 적습니다.
6. **Solvent:**에 이름을 적고 **Save fit**을 누르면 `solvent_scatter_db.json`(프로그램 폴더)에 저장됩니다. 같은 이름과 들뜸 파장의 항목은 덮어씁니다.

**시료에 적용하기**

1. 시료의 `.phu`를 열고 Scatter 창을 엽니다.
2. **Database:**에서 용매를 고르고 **Load**를 누릅니다. 밴드가 시료의 IRF에 맞춰 채워지고, 중심 파장은 측정마다 조금씩 다를 수 있어 피팅에서 ±3 nm 안에서 다시 맞추고(**Centre may move by ±**), FWHM은 고정됩니다. 들뜸 파장이 다르면 Raman 밴드는 저장된 Raman shift 자리로 옮겨집니다.
3. **τ start (ps):**에 시료 발광의 시작 수명을 적고 **Run fit**을 누릅니다. 산란의 세기(진폭)는 시료마다 새로 맞춥니다. **Line shape:**는 Load하면 `measured (from database)`가 됩니다. 용매를 맞출 때 잰 실제 선 모양(분광기 슬릿 함수와 날개 포함)을 그대로 옮겨 쓰므로 Gaussian보다 잘 빠집니다. **Weighting:**의 Poisson은 약한 밴드에 무게를 더 주지만, 지금까지의 용매 데이터에서는 오히려 덜 빠져서 기본값은 none입니다.
4. 보고서의 **removal** 표에서 밴드마다 빠진 비율(removed), 잡음 때문에 그 이상은 뺄 수 없는 한계(noise allows), 뺀 뒤 스펙트럼이 0 아래로 처진 정도(dip below 0)를 확인합니다. removed가 한계보다 많이 낮거나 처짐이 2 %를 넘으면 경고가 함께 나옵니다.
5. **Apply removal**을 누르면 본 화면의 지도에서 산란이 빠집니다. 본 화면 Solvent 묶음의 **Remove scatter**로 켜고 끌 수 있고, BIN, Crop, Offset을 바꿔도 같은 밴드가 새 격자에서 다시 계산됩니다. 내보낸 파일의 처리 조건 줄에 뺀 밴드의 파장이 적힙니다.

**Method: NMF.** 창 맨 위의 **Method**를 `NMF`로 바꾸면 밴드 표 대신 NMF 설정이 나옵니다. Run fit을 누르면 다음 순서로 산란을 찾습니다.

1. 펄스 앞 구간의 평균을 빼고 음수를 0으로 둡니다.
2. 특이값(오른쪽 아래 작은 그림)을 보고 성분 수를 정합니다. auto는 PCA 성분 수를 씁니다.
3. Poisson NMF로 나눕니다. 첫 성분의 시간 모양을 측정 IRF로 고정할 수 있고, 스펙트럼 희소성(alpha_W, l1_ratio)도 줄 수 있습니다.
4. 시간 모양이 IRF만큼 짧고 뾰족한 선이 있는 성분을 산란으로 골라 데이터에서 뺍니다.

**Sharp lines only**(기본)는 그 성분의 뾰족한 선만 빼고 넓은 부분은 남깁니다. 이 시료들처럼 발광이 IRF만큼 빠르면 넓은 부분에 발광이 섞여 있기 때문입니다. 보고서에서 선마다 뺀 비율, 선 밖에서 빠진 발광의 비율, 시작값끼리의 차이를 확인하세요. 시작값끼리 20 % 넘게 다르면 경고가 나옵니다.

**Method: λ-FFT line fit.** 밴드는 global fit과 같이 정하고(Detect 또는 데이터베이스), Run fit이 global fit 뒤에 밴드마다 지연 시간별 count를 스펙트럼의 뾰족한 성분(파장축 FFT의 높은 k)에서 다시 잽니다. 넓은 발광은 높은 k에 거의 없어서 산란선만 맞춰지고, 산란의 시간 모양을 가정하지 않습니다. 선 중심은 ±1.5 nm 안에서 다듬습니다. 보고서 아래쪽에 두 방법의 제거율과 남은 sharp 성분이 나란히 나옵니다(sharp left가 100 %를 넘으면 너무 많이 뺀 것). 곡선 간격이 2 nm인 측정에서는 global fit보다 나았고(naphophen의 Raman 과다 제거가 없어짐), 간격이 3 nm를 넘으면 맞지 않아 경고가 나옵니다. 선 바로 옆에 폭 12 nm 이하의 좁은 발광 구조가 있으면 그것도 산란으로 잡으니 보고서의 r IRF(시간 모양과 IRF의 상관)를 확인하세요. **Line shape**를 `free (no shape assumed)`로 바꾸면 선 모양(Gaussian이나 데이터베이스 모양)을 가정하지 않고, 선 자리 ±2 FWHM 안에서 스펙트럼 FFT의 봉우리와 양옆 골 패턴에 맞는 0 이상의 산란을 지연 시간마다 구해 뺍니다. 용매와 naphophen에서는 Rayleigh·instrument 선이 더 깨끗하게 빠졌고(남은 sharp 성분 1–2 %), 뺀 스펙트럼이 0 아래로 내려가지 않습니다. **Raman lines follow this map's Rayleigh time shape**(기본 켜짐)는 신호가 약한 Raman 선의 시간 모양을 같은 시료의 Rayleigh 선 시간 모양에 묶습니다. 배율·시간 이동·봉우리 눌림(γ)은 자동으로 맞추고 보고서 아래에 적습니다. Raman이 잡음에 묻힐수록 효과가 큽니다.

### 5. Kinetics: 한 파장의 감쇠 피팅

맨 위 줄의 <b>Kinetics...</b>를 누르면 한 파장의 감쇠를 IRF와 합성곱한 지수 함수의 합으로 피팅하는 창이 열립니다.

![Kinetics 창](docs/images/06_kinetics.png)

왼쪽 칸에 **Fit setup** 묶음, **Export** 묶음, 결과 보고서가 차례로 있습니다.

1. **λ (nm):** 피팅할 파장입니다. <b>± half-width (nm):</b>를 0보다 크게 하면 그 범위의 곡선을 평균합니다. **Use cursor λ**는 본 화면 지도에 고정한 커서의 파장을 가져옵니다.
2. **Components:** 성분 수(1–4)입니다. 표에서 성분마다 τ 시작값(τ_init), 고정(fix), stretched 지수 사용(stretch)과 그 β를 정합니다. **Include τ = ∞ offset**은 상수 성분을 더합니다.
3. **IRF (Gaussian)**: IRF를 가우시안으로 보고 쓰는 t₀와 FWHM입니다. 기본값은 IRF 곡선에서 잰 값이고 "fixed"가 켜져 있습니다. 끄면 함께 피팅합니다. <b>Stretched-IRF mode:</b>는 stretch를 켠 성분에만 쓰입니다. numerical은 IRF와 수치로 합성곱하고, skip은 합성곱하지 않는 대신 IRF 아래의 지연을 피팅에서 뺍니다.
4. **Fit range (ps)**: 피팅에 쓸 시간 구간입니다. **Full**은 전체 구간입니다.
5. **Run fit**(초록색)으로 피팅을 시작합니다. 피팅은 따로 돌기 때문에 그동안 창을 써도 되고, **Stop**(빨간색)으로 멈출 수 있습니다. **Reset**은 설정을 기본값으로 되돌립니다. <b>Time scale:</b>은 그래프의 시간축(Log/Linear)입니다.
6. **Export** 묶음의 **Export results**(파란색): 데이터, 피팅, 잔차를 CSV로 내보내고, `.opju`용으로 임시 저장합니다([7. 내보내기](#7-내보내기)).
7. 결과 보고서: 수렴 여부, RMS, 성분별 τ와 진폭(A)이 나옵니다. τ가 허용 범위의 끝에 걸렸거나 진폭끼리 상쇄하는 등 주의할 점이 있으면 여기와 상태 줄에 적힙니다.

예에서는 520 nm를 성분 3개로 피팅했습니다. RMS는 75.9, τ는 35.29, 270.1, 3335 ps입니다.

### 6. Global analysis: 지도 전체 피팅

맨 위 줄의 <b>Global analysis...</b>를 누르면 모든 파장을 공통의 τ로 한꺼번에 피팅하는 창이 열립니다.

![Global analysis 창](docs/images/07_global.png)

Kinetics 창처럼 왼쪽 칸에 **Fit setup** 묶음, **Export** 묶음, 결과 보고서가 있고, 가운데에 **Results** 묶음이 있습니다.

1. **Components:** 성분 수(1–5, 기본 3)와 성분별 τ 시작값입니다. 표는 Kinetics 창과 같습니다. 그 아래의 <b>Optimizer:</b>는 TRF (fast)와 Nelder-Mead 중에서 고르며, **Stretched-IRF mode:**, IRF, Fit range는 Kinetics 창과 같습니다. Fit range 아래에는 피팅에 쓰일 시간 점의 수가 나옵니다.
2. **Run fit** / **Stop** / **Reset**: Kinetics 창과 같습니다.
3. 결과 보고서: RMS, 반복 수, 성분별 τ.
4. **data**, **global fit**, **residual** 지도: 데이터, 피팅으로 다시 만든 지도, 그 차이입니다. 가린 대역은 빈 띠로 남습니다.
5. **DADS**(성분별 진폭 스펙트럼)와 **EADS**(순차 모델의 성분 스펙트럼), 오른쪽은 각각을 정규화한 그림(norm.)입니다.
6. <b>λ (nm):</b>와 **Use cursor λ**: 아래 감쇠 그림의 파장을 고릅니다. 위의 세 지도 가운데 하나를 클릭해도 그 파장으로 바뀝니다. 옆의 <b>Time scale:</b>은 그 그림의 시간축(Log/Linear)입니다.
7. 고른 파장의 데이터와 피팅 곡선입니다.

예에서는 성분 3개로 피팅했습니다. RMS는 36.94, τ는 37.42, 315.72, 5890 ps입니다.

Components 아래의 회색 문장은 지도의 주성분 분석(PCA)이 측정 count 잡음 위에서 찾은 성분 수입니다(예: `PCA suggests 4 components above the counting noise`). 성분 수를 정할 때 첫 짐작으로 쓰고, 산란과 IRF 어긋남도 성분으로 세므로 산란을 빼지 않은 지도에서는 수명 수보다 많게 나올 수 있습니다. 본 화면 Display 묶음의 **FFT / PCA view**를 켜고 축을 `PCA`로 고르면 TRES map 오른쪽에 성분 스펙트럼(loading, 설명량), 특이값과 잡음 경계, 그 아래에 성분별 시간 변화(score)가 나옵니다. 축을 `NMF`로 고르면 지도를 음수 없는 스펙트럼과 시간 모양으로 나눈 결과(비음수 행렬 분해)가 나옵니다. 성분 수는 옆의 **NMF k**(auto는 PCA 성분 수)입니다. NMF는 답이 하나로 정해지지 않을 수 있어 시작값 4개의 결과를 모두 그립니다. 굵은 선이 가장 잘 맞는 것이고, 얇은 선이 굵은 선과 갈라지는 성분은 데이터만으로 정해지지 않는 성분입니다. 둘 다 보는 용도이며 산란 빼기에는 쓰지 않습니다.

**Export** 묶음의 **Export results**는 EADS와 DADS를 CSV로 내보냅니다. 이때 쓴 CSV는 Origin 프로젝트용으로도 임시 저장되므로, 창을 닫은 뒤 본 화면의 **Export OPJU...**로 `.opju`에 넣을 수 있습니다.

### 7. 내보내기

맨 위 줄 오른쪽에 내보내기 버튼이 있습니다. **Export TRES CSV**, **Export pins CSV**(파란색)와 분석 창의 **Export results**는 각각 CSV를 쓰고, 그 CSV를 Origin 프로젝트용으로 임시 저장합니다. **Export OPJU...**(주황색)는 임시 저장한 데이터로 새 `.opju`를 만듭니다. 1.7까지의 **Export data...**와 CSV, .opju 체크는 이 버튼들로 바뀌었습니다.

**Pin: 고정한 감쇠.** 그림 아래 줄에서 **λ:**는 감쇠를 잡을 중심 파장, **Band width:**는 평균할 폭(nm)입니다. 측정 곡선은 분광기의 파장 격자(예: offset −50 nm를 적용한 2 nm 간격의 짝수 파장)에만 있으므로, 실제로 평균하는 곡선은 λ ± 폭/2 안에 있는 격자의 곡선입니다. 그래서 10 nm로 550 nm를 잡으면 546–554 nm의 곡선 5개(545, 555 nm는 측정되지 않음), 425 nm를 잡으면 420–430 nm의 곡선 6개를 평균합니다. 칸 옆의 주황색 글이 실제로 쓰는 범위와 곡선 수를 알려 주고, 지도에는 그 범위가 옅은 띠로, 고정한 파장은 위쪽 가장자리의 삼각형으로 나옵니다. 안에 곡선이 없을 만큼 좁으면 가장 가까운 곡선 하나를 쓰고, Mask로 가린 곡선은 빼고 평균합니다. Crop 창에서 solvent를 불러와 있으면, 같은 밴드의 solvent 감쇠(배율을 곱하고 배경을 뺀 값, 회색)가 늘 함께 나오며 **All of pin removed**로 지워지지 않습니다. 고정한 감쇠는 BIN이나 배경을 바꾸면 따라 바뀌고, OFFSET을 바꾸면 같은 곡선에 남도록 함께 옮겨지며, 다른 파일을 열면 지워집니다.

| 버튼 | 파일 | 내용 | opju 시트 |
|---|---|---|---|
| Export TRES CSV | `이름_TRESmap.csv`, `이름_steadystate.csv` | 첫 열이 시간(ps), 첫 줄이 파장(nm)인 지도(화면 확대와 상관없이 전체 범위). steady-state는 `wavelength_nm, counts_sum, counts_norm` | TRES_map(contour 그래프), Steady_state |
| Export pins CSV | `이름_pinned_decays.csv` | `time_ps`, solvent(있으면), 고정한 감쇠마다 한 열(열 이름 `550 nm (BW 10)`), IRF. 머리말에 열마다 실제 평균한 범위와 곡선 수 | Decays |
| Global analysis의 Export results | `이름_EADS.csv`, `이름_DADS.csv` | 첫 열이 파장, 그다음 열이 성분별 스펙트럼(열 이름에 τ) | EADS, DADS |
| Kinetics의 Export results | `이름_kinetics.csv` | `delay_ps, data, fit, residual` | Kinetics_fit(있을 때만) |

이름을 정하는 창에 적은 이름(예: `sample_ex405nm`)에 뒤붙이를 붙여 파일이 만들어집니다. 저장 창은 **Open file**로 연 데이터 파일의 폴더에서 열립니다. 모든 CSV는 `#`으로 시작하는 머리말 줄에 원본 파일의 전체 경로와 설정(bin, 배경 구간, offset, crop, mask, solvent와 배율)을 적습니다. 머리말을 건너뛰고 읽으려면 예를 들어 `pandas.read_csv(경로, comment="#")`를 쓰세요. <b>Save map image...</b>는 지금 화면에 보이는(확대한 상태 그대로의) 지도를 PNG, PDF 또는 SVG로 저장합니다.

**Export OPJU...** 는 TA_Analyzer와 같은 방식입니다. **opju dataset info** 창이 열리고, 표에 시트마다 임시 저장된 CSV(Saved)와 아직 없는 것(그 데이터를 내보내는 버튼)이 나옵니다. **Save**를 누르고 저장할 이름을 정하면 설치된 Origin을 보이지 않게 띄워 새 프로젝트를 만듭니다. `Book1`에 시트 다섯 개(TRES_map, Steady_state, Decays, EADS, DADS, Kinetics fit을 내보냈으면 Kinetics_fit도)가 생기고, 데이터가 있는 시트마다 그래프가 만들어집니다. 데이터가 없는 시트는 비어 있습니다. 진행 상황은 창 아래에 나오고, 끝나면 창이 닫힙니다. **Cancel**은 임시 저장을 그대로 두고 창만 닫습니다. 임시 저장은 같은 항목을 다시 내보내면 마지막 것으로 바뀌고, 다른 `.phu`를 열면 비워집니다.

- **OriginLab Origin(2018 이상)이 설치된 PC**와 `comtypes` 패키지가 필요합니다(`TCSPC_analysis.bat`이 설치합니다). Origin이 실행 중이면 저장하지 않으니, 작업을 저장하고 Origin을 모두 닫은 뒤 누르세요.
- 그래프 모양: 프로그램 폴더의 `Data\data_format.opju`가 있으면 그 파일의 그래프 모양을 따릅니다. 시트와 데이터 구성은 그대로입니다. TRES map은 Graph1(contour map) 모양으로 그리고, 고정한 decay와 EADS는 Graph2처럼 한 그래프의 위(decay)와 아래(EADS) 층에 그립니다. DADS는 따로 그래프를 만듭니다. 글꼴, 색, 팔레트, 층 배치, log 축은 그 파일을 따르고, 축 범위와 색 단계, 축 제목은 내보내는 데이터에 맞춥니다(색 막대 제목은 Counts). 그 파일에서 그래프를 가져오지 못하면 저장 완료 창에 이유를 적고 아래 기본 모양으로 그립니다.
- 그래프 모양: 기본은 Origin 자체의 contour, line 템플릿입니다. Origin에서 그래프를 원하는 모양으로 만든 뒤 그래프 템플릿(`.otpu`)으로 저장해 `tcspc_analysis\origin_templates\`에 `TRES_map.otpu`, `TRES_steady_state.otpu`, `TRES_decays.otpu`, `TRES_EADS.otpu`, `TRES_DADS.otpu`, `TRES_kinetics_fit.otpu`라는 이름으로 두면 그 템플릿을 씁니다.

## 마우스·키 조작

| 창 | 조작 | 동작 |
|---|---|---|
| 본 화면 지도 | 마우스 올리기 | 그 자리의 감쇠와 스펙트럼 표시 |
| | 클릭 | 커서 고정 / 풀기 |
| | 드래그 | 그 범위로 확대 |
| | 오른쪽 클릭 | 확대 해제 (Reset zoom과 같음) |
| 본 화면 색 막대 | 위아래 드래그 | 그 범위로 대비 조절 |
| | 오른쪽 클릭 | 자동 대비 (Auto contrast와 같음) |
| 본 화면 입력 칸 | Enter | **Time end:**, **BG window:**, **Offset:** 값 적용 (Time end:와 BG window:는 다른 곳을 클릭해도 적용) |
| 숫자 칸 | 화살표, 위·아래 방향키 | 값을 한 단계씩 바꿈 (마우스 휠은 아무 일도 하지 않음) |
| Crop 지도 | 클릭 두 번 | 남길 상자의 두 모서리 |
| | Esc | 첫 모서리 취소 |
| | 더블 클릭 | 아래 칸의 한 시각 스펙트럼을 고정 / 풀기 |
| | 휠 | 마우스 위치를 중심으로 확대·축소 (Ctrl: 시간만, Shift: 파장만) |
| | 오른쪽 드래그 | 보는 범위 이동 |
| Mask 지도 | 클릭 | 처음엔 From, 다음엔 To 파장 |
| Global analysis 지도 | 클릭 | 아래 감쇠 그림의 파장 선택 |
| 모든 그림 | 위쪽 도구 막대 | Home(전체 보기), Back, Forward, Pan, Zoom, Subplots, Save(그림 전체). Pan이나 Zoom이 켜져 있는 동안에는 그 그림에서 창 자체의 클릭, 드래그, 휠, 오른쪽 클릭이 멈추고, 마우스 위치의 값 표시는 계속 동작 |

## 자주 묻는 질문

**피팅 보고서에 τ가 하한에 걸렸다는 경고가 나옵니다.**
1.6부터 두 피팅은 τ를 시간 bin의 1/10부터 피팅 구간의 100배까지만 허용합니다. 하한에 걸린 성분은 IRF보다 훨씬 빠른, IRF 모양의 성분(산란광 등)이라는 뜻이고, 그 성분은 진폭 × τ만 의미가 있습니다. 산란광이 원인이면 solvent를 빼거나 그 파장을 Mask로 가리고 다시 피팅하세요.

**solvent 배율은 어떻게 정하나요?**
Subtract solvent 창에서 **Fit scale**(또는 **Fit all**)로 출발점을 얻은 뒤, Result 지도와 아래 줄의 result 선에서 산란광(여기 파장 부근)과 라만 봉우리가 평평해질 때까지 **Scale**을 조절합니다. 값은 1과 크게 다를 수 있습니다(이 예에서는 0.2). 측정 시간이나 레이저 세기가 다르면 그 비율만큼 달라지고, 시료 용액이 빛을 흡수하면 용매의 산란광과 라만 신호도 약해지기 때문입니다. 너무 크게 빼면 그 파장이 0 아래로 내려가고, 창 왼쪽 아래의 0 아래 bin 비율이 커집니다. 다만 그 비율에는 신호가 없는 곳의 잡음도 들어가므로 0이 될 필요는 없습니다.

**solvent 파일을 불러오면 "Solvent does not match the sample" 오류가 납니다.**
격자가 다른 solvent는 시료 격자로 바꿔 씁니다(3단계의 **격자가 다른 용매**). 이 오류는 시료와 겹치는 파장이 하나도 없을 때(다른 파장 범위를 잰 측정 등)만 납니다. 시료의 파장 범위를 덮는 solvent를 쓰세요.

**파일이 열리지 않거나 오래 걸립니다.**
손상된 `.phu`나 곡선마다 시간 해상도·bin 수가 다른 `.phu`는 이유를 적은 오류로 알리고 열지 않습니다. OneDrive에서 "온라인 전용"인 파일은 Windows가 먼저 내려받아야 해서, 그동안 "Reading …"이 표시됩니다.

**새 파일을 열었더니 Crop, Mask, Kinetics, Global analysis 창이 닫혔습니다.**
이 창들은 연 파일의 데이터에 묶여 있어 새 파일을 열면 닫힙니다. 남겨야 할 피팅 결과는 새 파일을 열기 전에 내보내세요. Load file...로 연 solvent도 새 파일에서는 다시 불러와야 합니다(`data_base\solvent`의 용매는 새 파일에 맞는 것이 다시 목록에 들어옵니다).

**같은 파일인데 1.6과 값이 다릅니다.**
배경 구간의 기본값이 바뀌었습니다. 1.6은 기록의 처음 100 ps를 썼고, 1.7은 0–10,000 ps를 쓰되 펄스 앞에서 멈춥니다. IRF 봉우리보다 IRF 폭(FWHM)의 세 배(최소 시간 bin 하나) 앞선 지점이 10,000 ps보다 앞이면 거기서 끝납니다. IRF가 없으면 구간은 0–10,000 ps 그대로이니, 이런 파일에서는 구간을 확인하세요. 그래서 배경값과 지도, 피팅 결과가 달라질 수 있습니다. <b>BG window:</b>에 예전 구간(기록 시간으로 0–100 ps)을 적으면 1.6과 같아집니다. t0 at IRF peak가 켜져 있으면 두 숫자에서 t0를 빼서 적으세요. 자세한 것은 [CHANGELOG.md](CHANGELOG.md)에 있습니다.

**글자가 흐리거나 창이 이상한 크기로 보입니다.**
1.6부터 Windows 화면 배율(125 %, 150 %)을 직접 처리합니다. 문제가 있으면 환경 변수 `TCSPC_DPI_AWARE=0`을 설정하고 실행하세요. 설정 방법은 [SETUP.md](SETUP.md)의 Troubleshooting에 있습니다.

**`.opju` 내보내기가 실패합니다.**
Origin(2018 이상)이 설치되어 있어야 하고, 저장할 때 Origin이 실행 중이면 안 됩니다. opju dataset info 창 아래의 기록에 실패한 단계가 나옵니다. Origin이 없는 PC에서는 CSV로 내보내세요.

## 용어

| 용어 | 뜻 |
|---|---|
| TCSPC | 시간 상관 단일 광자 계수(time-correlated single photon counting). 광자가 레이저 펄스 뒤 언제 왔는지를 세어 감쇠 곡선을 만드는 측정법 |
| TRES | 시간 분해 방출 스펙트럼(time-resolved emission spectra). 파장마다 잰 감쇠 곡선을 모은 파장 × 시간 지도 |
| bin | 시간축의 한 칸. PicoHarp 300의 기본 해상도는 4 ps이고, <b>Bin:</b>으로 여러 칸을 합칠 수 있음 |
| IRF | 장비 응답 함수(instrument response function). 무한히 짧은 빛에 장비가 내는 신호의 모양 |
| FWHM | 반치폭(full width at half maximum). 여기서는 IRF의 폭 |
| t₀ | 시간의 기준점. t0 at IRF peak를 켜면 IRF 봉우리가 0 |
| steady-state 스펙트럼 | 모든 시각의 카운트를 파장마다 더한 스펙트럼 |
| 배경(background) | 레이저 펄스와 상관없이 들어오는 카운트. **BG window:** 구간의 평균으로 잼 |
| Offset | 분광기 파장 보정. 파일의 파장에 더하는 nm |
| solvent 빼기 | 용매만 잰 측정에 배율을 곱해 시료 측정에서 빼는 것. 산란광과 라만 신호를 없앰 |
| Crop / Mask | 남길 파장·시간 범위 / 분석에서 뺄 파장 대역 |
| DADS | decay-associated (difference) spectra. 성분마다 그 진폭을 파장에 대해 그린 스펙트럼 |
| EADS | evolution-associated (difference) spectra. 같은 결과를 순차 모델(1 → 2 → 3 …)의 성분 스펙트럼으로 바꾼 것 |
| RMS | 피팅의 잔차 제곱 평균의 제곱근. 작을수록 피팅이 데이터에 가까움 |

## 프로그램이 멈췄을 때

1.4부터는 창이 5초 이상 응답하지 않거나 내부 오류가 나면, 그때 실행 중이던 코드 위치를 `TCSPC_analysis_freeze.log`에 남깁니다. 이 파일은 실행 파일(1.6부터)로 쓰면 `문서\TCSPC_analysis\`에, 소스에서 실행하면 `run_tcspc_analysis.py` 옆에 있습니다(1.4.2까지의 실행 파일은 exe 옆). 측정 값은 기록하지 않고 열려 있던 파일의 이름만 적습니다. 문제를 알릴 때 이 파일을 함께 보내 주세요. 오래 걸리지만 정상인 작업(`.opju` 내보내기에서 Origin이 시작될 때 등)도 같은 방식으로 기록되며, 이런 기록은 오류가 아닙니다.

## PTU · FLIM 탭

`.ptu`(PicoHarp 300 T3 기록)에서 강도 이미지, 수명 맵, 픽셀별 감쇠 히스토그램을 만듭니다. 이 탭의 계산은 1.0에서 옮겨 온 그대로이며(1.7에서는 묶음, 숫자 칸, 그림 위 도구 막대, 초록색 **Process** 등 겉모습만 바뀌었습니다) 다음을 전제로 합니다.

- 기록 안의 마커 1을 픽셀 클럭, 마커 2를 라인 끝으로 읽습니다. 스캐너가 다른 마커를 내면 이미지가 맞지 않습니다.
- 이미지 크기의 기본값은 X 99, Y 100, 시간 bin 4,096개입니다. 값을 고친 뒤에는 **Apply size**를 눌러야 다음 Process에 반영됩니다.
- 첫 프레임(처음 Y줄)만 사용합니다.
- 강도 이미지는 0–2 카운트 범위로 표시되고, 수명 맵의 값은 bin 단위입니다.
- 이미지 위로 마우스를 옮기면 그 픽셀의 감쇠 히스토그램이 보입니다.
- GPU 사용은 선택이며 없어도 CPU로 동작합니다(`SETUP.md`).

FLIM 탭의 정비는 별도 계획으로 남아 있습니다.

## 버전

1.4까지는 버전마다 소스 파일 하나입니다. 1.5부터는 `tcspc_analysis/` 패키지 하나를 고쳐 나가고, 버전은 git 태그(`v1.5`, …)로 구분합니다. 이전 버전의 파일은 그대로 남겨 둡니다.

| 버전 | 파일 | 추가된 것 |
|---|---|---|
| 1.0 | `TCSPC_analysis_1.0ver.py` | 기본 프로그램: TRES 맵, Crop, Mask, Kinetics, Global analysis, FLIM, CSV/.opju 내보내기 |
| 1.1 | `TCSPC_analysis_1.1ver.py` | Crop 창의 solvent 차감 (solvent `.phu` 불러오기, 비율 조절, 실시간 미리보기) |
| 1.2 | `TCSPC_analysis_1.2ver.py` | Crop 창의 시각별 스펙트럼 (마우스 위치의 시간 bin, 더블 클릭으로 고정) |
| 1.3 | `TCSPC_analysis_1.3ver.py` | Crop 창의 확대/이동 (휠, 오른쪽 드래그), 색·시간축 linear/log 전환, Auto color |
| 1.4 | `TCSPC_analysis_1.4ver.py` | 멈춤 기록(`TCSPC_analysis_freeze.log`), Kinetics 피팅을 별도 스레드로, 새 파일을 열면 분석 창 자동 닫기 |
| 1.4.2 | `TCSPC_analysis_1.4ver.py` (같은 파일) | Kinetics 피팅과 Global analysis(Nelder-Mead)의 종료 기준을 데이터 크기에 맞춤. 피팅이 반복 한도까지 돌며 수 초씩 걸리던 문제 해결 |
| 1.5 | `tcspc_analysis/` (패키지), `run_tcspc_analysis.py` | 기능 변화 없음. 1.4.2의 코드를 내용 그대로 여러 모듈로 나눔 |
| 1.6 | `tcspc_analysis/` (태그 `v1.6`) | 코드 리뷰에서 나온 결함 수정과 화면 정리. 일부 피팅·내보내기 결과가 1.5와 달라짐([CHANGELOG.md](CHANGELOG.md)) |
| 1.7 | `tcspc_analysis/` (태그 `v1.7`) | 새 화면: 묶음으로 정리한 설정, 색으로 구분한 버튼, 숫자 칸, 모든 그림의 도구 막대. 파일을 열기 전에는 Bin: 잠금. 배경 구간의 기본값이 바뀌어 지도와 피팅 결과가 1.6과 달라질 수 있음([CHANGELOG.md](CHANGELOG.md)) |

`TCSPC_analysis.bat`과 문서(`SETUP.md`, `ARCHITECTURE.md`)는 패키지를 기준으로 합니다. 1.5에는 실행 파일을 따로 올리지 않았습니다(계산 결과는 1.4.2와 같습니다). 1.4까지의 버전을 직접 실행하려면 `python TCSPC_analysis_1.2ver.py [file.phu]`처럼 파일을 지정합니다.

프로그램 구조는 [ARCHITECTURE.md](ARCHITECTURE.md), 회귀 시험과 돌리는 방법은 [tests/README.md](tests/README.md)에 있습니다(측정 파일이 따로 필요합니다).

## 라이선스

이 프로그램은 [MIT 라이선스](LICENSE)로 배포합니다. 이전 버전(1.0–1.6)도 같은 조건입니다. 저작권 표시와 라이선스 문구를 함께 두는 한, 누구나 자유롭게 쓰고 고치고 다시 배포할 수 있으며, 프로그램은 아무 보증 없이 제공됩니다.

실행 파일(zip)에는 Python, Tcl/Tk, numpy, scipy, matplotlib, pywin32, originpro 등 다른 사람이 만든 소프트웨어가 함께 들어 있고, 각각은 자기 라이선스를 따릅니다. 그 목록과 라이선스 전문은 1.7부터 zip 안의 `THIRD-PARTY-NOTICES.txt`에 넣습니다.
