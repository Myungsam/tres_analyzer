# 회귀 시험

프로그램을 고친 뒤 "전과 같아야 하는 것이 같은지, 고친 것이 고쳐졌는지"를 확인하는 스크립트들입니다. 시험 프레임워크 없이 각 파일이 스스로 `PASS` / `FAIL` 줄을 출력하고, 실패가 있으면 종료 코드 1로 끝납니다.

## 준비

1. **실행 환경.** 프로그램과 같은 가상 환경을 씁니다(`TCSPC_analysis.bat`을 한 번 실행하면 `%LOCALAPPDATA%\TCSPC_analysis\venv`에 만들어집니다).
2. **시료 측정 파일 두 개(와 세 번째 하나).** 측정 데이터는 저장소에 없습니다. `samples.example.json`을 `samples.json`으로 복사하고 `.phu` 파일의 경로를 적습니다(상대 경로는 프로젝트 폴더 기준). `samples.json`은 git에 올라가지 않습니다. 시험의 기대값은 다음과 같은 두 파일에 맞춰져 있습니다.

   | | 곡선 | 파장 | 시간 bin |
   |---|---|---|---|
   | A | 64개(첫 곡선이 IRF) | 435–750 nm, 5 nm 간격 | 4 ps |
   | B | 42개(첫 곡선이 IRF) | 첫 곡선 535 nm, 나머지 550–750 nm, 5 nm 간격 | 4 ps |

   `C`는 `test_v17.py`만 씁니다. 프로그램 README의 그림에 쓴 시료처럼 IRF 봉우리가 늦은 파일, 곧 봉우리에서 FWHM의 세 배를 뺀 곳이 기록 시작에서 10 ns보다 뒤인 파일이면 됩니다.

   다른 파일로 돌리면 곡선 수나 수치를 직접 적은 검사는 실패합니다.

## 실행

Git Bash에서:

```bash
bash tests/run_all.sh mylabel
```

모든 시험 파일을 차례로 돌리고 묶음별 통과·실패 수를 출력합니다. 출력 파일은 `tests/out/suite_mylabel/`에 남습니다(`tests/out/`은 git에 올라가지 않습니다). 화면에 창이 여러 번 뜨고 닫히며 10–20분 걸립니다. 도는 동안 마우스와 키보드로 그 창들을 건드리지 않습니다.

시험 하나만 돌릴 때는 Tcl/Tk 위치를 알려 줘야 합니다(런처가 하는 일과 같습니다).

```bash
VPY="$LOCALAPPDATA/TCSPC_analysis/venv/Scripts/python.exe"
BASE=$("$VPY" -c "import sys;print(sys.base_prefix.replace(chr(92),'/'))")
export TCL_LIBRARY="$BASE/tcl/tcl8.6" TK_LIBRARY="$BASE/tcl/tk8.6" PYTHONIOENCODING=utf-8
"$VPY" -B tests/test_g7.py          # 파일 전체
"$VPY" -B tests/test_g7.py A-13     # 한 항목만
```

## 무엇이 들어 있나

| 파일 | 확인하는 것 |
|---|---|
| `test_numeric.py`, `test_gui.py`, `test_slice.py`, `test_zoom.py` | 1.1–1.3에서 넣은 기능(solvent 차감, 시각별 스펙트럼, Crop 창의 확대)이 그대로인지 |
| `test_v14.py`, `test_v14_native.py`, `test_fatol.py` | 1.4의 멈춤 기록·스레드 피팅, 1.4.2의 종료 기준 |
| `test_facade.py`, `test_paths.py` | 패키지 구조, 프로그램이 쓰는 폴더 |
| `test_g1.py` – `test_g12.py`, `test_dpi.py` | 1.6에서 고친 리뷰 항목마다 한 구역(`section("A-13")`처럼 항목 ID로 고름). `test_g12.py`는 최종 리뷰의 지적 |
| `test_v17.py`, `ui_inventory.py` | 1.7에서 바꾼 것: 배경 구간의 기본값(`BG-…`), BIN 잠금(`BIN-…`), 새 화면(`UI-…`, `FLIM`). `UI-8`은 1.6의 창마다 모든 조작 요소와 그 변수·명령·이벤트 연결이 1.7에도 있는지 `ui_inventory.py`로 비교함(1.6 코드는 git의 `4dfd887`에서 꺼냄, `TCSPC_V16_ROOT`로 다른 폴더 지정 가능) |
| `test_scatter.py` | 용매 산란(Rayleigh·Raman) 제거, 밴드 종류, FFT 보기의 계산(시간축 산란 지수, 파장축 sharp 성분과 시간 모양) 판정과 용매 데이터베이스(`SC-…`). 합성 파일로 돌아 측정 파일이 필요 없음 |
| `test_pca.py` | 지도의 주성분 분석(`pca.py`)과 비음수 행렬 분해(`nmf.py`): 합성 지도에서 유의 성분 수, loading 부호, 복원, 마스크한 파장, NMF의 맞춤·비음수·시간 묶기·시작값 맞추기, Method NMF의 산란 찾기(선 제거율, 발광 손실, 사전 트리거, 성분 다시 만들기) |
| `test_solvent.py` | 용매 데이터베이스(`data_base/solvent`, 격자·들뜸 맞추기, Save solvent의 `.phu` 복사와 `.npz` FFT), 용매 옮기기(Fourier 시간·파장 이동)와 Fit all, FFT 빼기의 선형성, 본 화면 Solvent 묶음과 Subtract solvent 창(`SV-…`). 합성 파일로 돌고, 데이터베이스는 임시 폴더(`TCSPC_DATA_BASE`) |
| `test_pins.py` | 그림 아래의 Pin 줄(밴드 규칙, 고정한 decay, 용매 decay), 새 CSV 내보내기와 임시 저장, Origin 대역 객체로 돌리는 `.opju` 만들기, opju dataset info 창(`PIN-…`). 합성 파일로 돌고 Origin이 필요 없음 |
| `check_doc.py`, `sync_doc_ranges.py` | `ARCHITECTURE.md`가 코드와 맞는지 / 모듈을 고친 뒤 문서의 줄 수를 맞추는 도구(직접 실행. `run_all.sh`는 돌리지 않음) |
| `artefacts.py` | 여러 설정에서의 계산 배열, 내보낸 CSV, Origin에 넘기는 값, 창의 위젯과 그림을 한 폴더에 모으고 두 폴더를 비교 |
| `launcher_check.ps1`, `launcher_step.ps1`, `smoke_entry.py` | `TCSPC_analysis.bat`을 새 환경을 포함한 네 가지 환경에서 실제로 실행(PowerShell에서 실행) |
| `frozen_selftest4.py`, `start_time.py` | 빌드한 exe의 자가 점검, 시작 시간 |
| `results_probe.py`, `results_probe_a1.py` | 1.6에서 결과가 달라진 항목의 전후 수치 |
| `_harness.py`, `_versions.py` | 공통 도구: 창 만들기, 메시지 상자 기록, 버전 불러오기 |
| `baselines/TCSPC_analysis_1_4_1.py` | 1.4.2의 수정 전 소스(종료 기준 비교용) |

## 이전 버전과 비교하는 방법

`_versions.py`가 버전을 불러옵니다. 1.4까지는 `TCSPC_analysis_<버전>ver.py` 파일을, 그 뒤는 `tcspc_analysis/` 패키지를 한 이름공간처럼 다룹니다.

1.6은 일부 결과를 일부러 바꿨습니다(피팅 한계, IRF 폭 재는 법 등, `CHANGELOG.md`의 "1.6에서 달라진 것"). 이전 버전과 값을 비교하는 시험은 `_versions.rules_of_1_5(NEW)`로 그 규칙들을 1.5의 것으로 되돌린 뒤 비교합니다. 그렇게 해서 "일부러 바꾼 것 말고는 달라지지 않았다"를 확인합니다. `run_all.sh`의 마지막 단계도 같은 방식으로 1.4.2의 산출물(`tests/out/ref_1.4.2/`, 처음 실행 때 `TCSPC_analysis_1.4ver.py`에서 만듦)과 비교하며, 남는 차이는 `rules_of_1_5`의 설명에 적힌 것(피팅 CSV 머리말의 두 줄, Origin의 단위 한 곳, solvent를 쓰는 경우)뿐이어야 합니다.

## 이 PC에서 확인할 수 없는 것

- 실제 Origin에서의 `.opju` 쓰기: 기록만 하는 대역 모듈로 호출과 넘기는 값을 확인합니다.
- 실제 `.ptu`(FLIM): 합성 레코드로만 확인합니다.
- 실제 125 % / 150 % 화면: `test_dpi.py`가 Tk에 그 해상도를 알려 주는 방식으로 흉내 냅니다.

## 측정 파일 없이 도는 시험

`test_scatter.py`는 합성 `.phu`를 스스로 만들어 산란 모델, 밴드 종류(SC-10), FFT 보기가 쓰는 시간축 산란 지수와 파장축 sharp 성분·시간 모양(SC-12), λ-FFT line fit의 제거·중심 찾기·간격 경고와 free 선 모양·지도 조각 저장·Raman의 Rayleigh 연동(SC-13), 용매 데이터베이스, `TRESModel`의 산란 제거, Scatter 창(SC-7, Tk 화면이 있을 때)을 확인합니다. `samples.json`이 필요 없고, 데이터베이스는 임시 폴더에 씁니다(`TCSPC_SOLVENT_DB`).

`test_solvent.py`도 합성 `.phu`(시료와 같은 격자의 용매)로 돌고, 데이터베이스는 임시 폴더(`TCSPC_DATA_BASE`)에 씁니다.

`test_pca.py`는 스펙트럼 1–3개에 Poisson 잡음을 넣은 합성 지도로 PCA의 유의 성분 수, 부호, 복원, 마스크 처리와 NMF의 맞춤, 비음수, 시간 묶기, 시작값 맞추기를 확인합니다(PCA·NMF 보기와 Global analysis의 제안 문장은 `test_scatter.py` SC-7).

`test_pins.py`도 합성 `.phu`로 돌고, `.opju` 만들기는 Origin의 COM 객체 대신 받은 명령을 기록하는 대역에 대해 확인합니다(실제 Origin에서의 확인은 따로 필요합니다).

```bash
python -B tests/test_scatter.py
python -B tests/test_pca.py
python -B tests/test_solvent.py
python -B tests/test_pins.py
```

1.8에서 "Export data..."와 CSV / .opju 체크, originpro로 쓰던 Origin 내보내기를 새 내보내기로 바꾸면서, 그 기능만 확인하던 항목(B-8, B-11, A-12, B-23, S-2, B-9, B-19, Q-2, B-20, D-27, FC-4)은 `_harness.RETIRED`에 이유와 함께 적어 `SKIP`으로 건너뜁니다.
