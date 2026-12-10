# TCSPC_analysis 아키텍처

TCSPC_analysis는 PicoQuant PicoHarp 300 TCSPC 장비의 측정 파일을 후처리하는 데스크톱 GUI 프로그램이다. Tkinter 창 하나에 서로 독립적인 탭 두 개를 띄운다.

| 탭 | 입력 파일 | 하는 일 |
|---|---|---|
| PHU · TRES | `.phu` (파장별 감쇠 히스토그램) | 시간분해 발광 분광 2D 맵 표시, 전처리, 감쇠 피팅, Global analysis, 내보내기 |
| PTU · FLIM | `.ptu` (T3 TTTR 광자 기록) | 형광수명 이미징: 강도 이미지, 수명 맵, 픽셀별 감쇠 히스토그램 |

이 문서는 프로그램의 구성 요소와 그 사이의 데이터 흐름을 설명한다. 모든 다이어그램 아래에는 같은 내용을 표로 다시 적었다.

- 대상: `tcspc_analysis/` 패키지 (파일 46개, 15,155줄)
- 실행: 프로젝트 폴더에서 `python -m tcspc_analysis [file.phu]`, 또는 같은 일을 하는 스크립트 `run_tcspc_analysis.py`
- GUI: Tkinter(ttk) + matplotlib(TkAgg 백엔드)

## 1. 파일 구성

코드는 패키지 안의 모듈로 나뉘어 있다. 표에서 아래쪽 모듈이 위쪽 모듈을 사용한다.

| 모듈 | 줄 수 | 내용 | 주요 이름 |
|---|---|---|---|
| `__init__.py` | 163 | 프로그램 설명(모듈 docstring), matplotlib 백엔드 선택 | — |
| `__main__.py` | 5 | `python -m tcspc_analysis`로 실행할 때의 시작점 | — |
| `version.py` | 2 | 버전 문자열 | `APP_VERSION` |
| `paths.py` | 37 | 프로그램이 놓인 폴더(exe의 폴더, 또는 패키지의 부모 폴더)와 프로그램이 스스로 쓰는 폴더 찾기 | `program_dir`, `user_dir` |
| `phu.py` | 171 | `.phu` 리더: PQHISTO 태그 헤더와 히스토그램 블록 파싱 | `read_phu` |
| `util.py` | 102 | 헬퍼: 파장 → RGB 변환, 피크/FWHM 계산 | `wavelength_to_rgb`, `fwhm_of`, `short_name` |
| `fitting.py` | 851 | 피팅 커널: IRF 컨볼루션 지수 모델, 단일 곡선 피팅, 전역 피팅, EADS 변환 | `exp_irf_conv`, `stretched_irf_conv`, `build_ga_basis`, `fit_single_trace`, `fit_global_analysis`, `compute_eads_from_dads` |
| `scatter.py` | 909 | 용매 산란(Rayleigh, Raman) 모델: Gaussian 선 모양 × 측정 IRF(또는 Gaussian) 시간 모양의 밴드, 시료 발광과 함께 맞추는 전역 피팅, 밴드 지도, 밴드 종류(Rayleigh, Raman, instrument) 판정, 용매 데이터베이스(JSON) | `fit_scatter`, `detect_bands`, `spectrum_bands`, `scatter_map`, `band_line`, `removal_quality`, `band_kind`, `known_raman_lines`, `excitation_check`, `IRFProfile`, `irf_profile_of`, `SolventDB`, `entry_from_fit`, `bands_from_entry` |
| `scatter_fft.py` | 180 | 시간축 FFT로 본 산란 지수: 파장마다 펄스 모양으로 들어온 count를 발광 수명 모델 없이 구함(FFT 보기에서 보는 용도) | `scatter_index` |
| `map_style.py` | 42 | 지도를 그리는 방식: Display 묶음의 컬러맵·스타일 목록(TA_Analyzer_rev5처럼 Heatmap / Filled contour와 Levels), 창과 저장 이미지가 함께 쓰는 그리기 | `CMAPS`, `STYLES`, `DEFAULT_LEVELS`, `contour_levels`, `draw_map` |
| `pins.py` | 115 | 고정한 decay: 중심 파장 ± 밴드 폭/2 안에 있는 측정 곡선의 평균, 같은 밴드의 용매 decay, 내보낼 표 | `band_indices`, `band_label`, `sample_decay`, `solvent_decay`, `solvent_matrix`, `decay_table`, `pin_name` |
| `opju_builder.py` | 554 | Origin 프로젝트 만들기: 설치된 Origin을 COM(`comtypes`)으로 띄워 임시 저장한 CSV마다 Book1 시트와 그래프를 만들고 저장 (TA_Analyzer_rev5의 `ta_opju_builder.py` 방식) | `build`, `Origin`, `running_origin`, `load_comtypes`, `read_csv`, `make_graph`, `prepare_templates` |
| `solvent_fft.py` | 219 | 용매 옮기기와 FFT: 시간·파장 방향의 Fourier shift(끝값으로 채워 감싸 돌지 않게), 복소 FFT(시간축, 파장축), 이동·크기 최소제곱 맞춤, 용매 자리에 남은 RMS | `shift_time`, `shift_wavelength`, `moved_solvent`, `time_spectrum`, `wavelength_spectrum`, `fit_move_scale`, `residual_in_solvent`, `solvent_model` |
| `solvent_db.py` | 326 | 용매 데이터베이스(`data_base/solvent`): 레코드(.phu 사본 + 시간축·파장축 복소 FFT .npz) 찾기, 시료에 맞는 레코드 고르기(들뜸 파장, 이름, 같은 격자 먼저; 다른 격자는 `regrid` 표시), Save solvent(메모리 `SESSION`과 폴더) | `Entry`, `scan`, `candidates`, `save_solvent`, `fft_record`, `read_fft`, `data_base_dir`, `solvent_dir`, `SESSION` |
| `solvent_grid.py` | 178 | 다른 격자(시간 해상도·bin 수·파장 간격)의 용매를 시료 격자로 변환: 누적합을 단조 3차(PCHIP)로 읽어 시간 bin마다 counts 보존, 파장은 이웃 두 곡선의 직선 보간, IRF는 IRF로, 기록이 짧으면 배경으로 채움, 파장 범위 밖은 0 | `regrid_solvent`, `regrid_problems`, `rebin_time`, `interp_wavelength` |
| `scatter_lfft.py` | 621 | 파장축 FFT로 본 산란: 스펙트럼마다 넓은 발광(낮은 k)과 좁은 선(높은 k)을 나누고, 밴드의 시간 모양을 시간 모델 없이 재서 IRF 모양과 비교(FFT 보기에서 보는 용도). Scatter 창 Method λ-FFT line fit의 계산: 맞춘 밴드 선 모양을 높은 k에서 스펙트럼에 맞춰 지연 시간마다 count를 재고 선 중심을 다듬어 뺌 | `split_sharp`, `lambda_fft`, `band_time_shapes`, `line_fit`, `line_free`, `sharp_left`, `map_piece`, `piece_map` |
| `pca.py` | 114 | 지도의 주성분 분석(PCA): 지연 시간을 관측, 파장을 변수로 평균 스펙트럼을 빼고 파장마다 평균 count의 제곱근으로 나눈(Poisson 척도) 뒤 SVD. 성분 스펙트럼(loading), 시간 변화(score), 설명량, 측정 count 잡음만으로 모의한 잡음 경계와 그 위의 성분 수(본 화면 PCA 보기와 Global analysis의 성분 수 제안) | `tres_pca`, `noise_edge` |
| `nmf.py` | 397 | 지도의 비음수 행렬 분해(NMF): 음수를 0으로 둔 지도를 스펙트럼 × 시간 모양(모두 ≥ 0)으로 나눔. Poisson deviance(KL) 최소화, 지연 시간은 1000개 이하로 묶어 더함, 시작값 4개(고정 seed)를 돌려 가장 좋은 것에 나머지 성분을 맞춰 일치도를 냄(NMF 보기). Scatter 창 Method NMF의 산란 찾기: 사전 트리거 배경 빼기, IRF 고정 성분·희소성 선택, 시간 FWHM과 뾰족한 선으로 산란 성분 고르기, 저장한 성분을 다른 격자에 다시 만들기 | `tres_nmf`, `nmf_kl`, `nmf_kl_fixed`, `nmf_scatter`, `sharp_lines`, `component_map` |
| `model.py` | 496 | 모델: TRES 데이터의 리비닝, 자르기, solvent 차감(파장·시간으로 옮긴 solvent), 마스크, 산란 제거, 배경 제거. solvent 파일 호환성 검사, 지도의 파장 축 배치 | `TRESModel`, `solvent_mismatch`, `wavelength_grid`, `BG_WINDOW_PS` |
| `theme.py` | 238 | 색상 상수(버튼 역할 색 포함), 이름 붙인 글꼴, ttk 테마와 역할별 버튼 스타일, 그림 축 꾸미기, 화면 배율 처리 | `apply_theme`, `shade_wl_masks`, `style_plot_ax`, `preview_norm_cmap`, `dpi_aware`, `ui_scale`, `px`, `scaled_geometry`, `ROLES`, `UI_FONT`, `FIXED_FONT` |
| `ui.py` | 202 | 창들이 함께 쓰는 위젯 조각: 역할 색 버튼, 제목 있는 묶음, 화살표로 값을 바꾸는 숫자 칸, 그림 도구 막대 | `button`, `group`, `spin`, `NavToolbar`, `attach_toolbar` |
| `flim.py` | 566 | FLIM PTU 처리(T3 레코드 읽기, 픽셀별 감쇠 큐브, 이미지 계산, GPU 감지)와 FLIM 탭 화면 | `load_ptu_records`, `process_records_cpu`, `process_records_gpu`, `compute_intensity`, `compute_lifetime_map`, `detect_gpu`, `start_gpu_detection`, `FLIMViewer` |
| `dialogs/__init__.py` | 0 | (비어 있음) | — |
| `opju_export.py` | 314 | `.opju` 내보내기의 임시 저장(CSV 내보내기마다 사본을 둠)과 opju dataset info 창(저장 / 취소, 워커 스레드에서 `build`) | `OpjuStaging`, `OpjuDatasetDialog`, `SLOTS`, `stage` |
| `dialogs/common.py` | 520 | 팝업 창의 공통 기반, 두 피팅 창의 공통 기반, 성분 표 위젯, 피팅 결과 CSV 쓰기 | `ComponentTable`, `_AnalysisDialog`, `_FitDialog`, `write_fit_csv` |
| `dialogs/crop_view.py` | 158 | Crop 창의 일부: 지도의 확대·이동, 색 척도, 시간 척도 | `_CropView` |
| `dialogs/crop_slice.py` | 85 | Crop 창의 일부: 마우스 위치의 시각별 스펙트럼(보관한 그림 위에 얹어 그림) | `_CropSlice` |
| `dialogs/crop_solvent.py` | 26 | Crop 창의 일부: 본 화면의 solvent(이름, scale, 이동)를 보여 주는 줄. 1.9부터 solvent는 본 화면과 Subtract solvent 창에서 고름 | `_CropSolvent` |
| `dialogs/crop.py` | 619 | Crop 창 (범위 선택, 본 화면의 solvent로 차감한 미리보기, Apply). 위 세 모듈의 클래스를 물려받음 | `CropDialog` |
| `dialogs/solvent.py` | 634 | Subtract solvent 창: solvent를 파장·시간으로 옮기고 크기를 바꾸며 sample, 옮긴 solvent, 결과를 TRES 지도와 FFT(시간축 또는 파장축)로 실시간 비교. Fit all / Fit scale, Apply | `SolventDialog`, `RANGES` |
| `dialogs/mask.py` | 172 | Mask 창 | `MaskDialog` |
| `dialogs/kinetics.py` | 411 | Kinetics 창 | `KineticsDialog` |
| `dialogs/global_analysis.py` | 543 | Global analysis 창 | `GlobalAnalysisDialog` |
| `dialogs/scatter_nmf.py` | 331 | Scatter 창의 일부: Method NMF(설정 묶음, 작업 스레드 실행, 보고서, W·H·특이값 그림, 성분을 모델에 저장하는 Apply) | `_ScatterNMF` |
| `dialogs/scatter_lfit.py` | 204 | Scatter 창의 일부: Method λ-FFT line fit(설정 묶음, global fit 뒤에 `line_fit`, 두 방법을 나란히 적은 보고서, 밴드마다 선 모양과 잰 시간 모양을 모델에 저장하는 Apply) | `_ScatterLFit`, `LFIT_METHOD` |
| `dialogs/scatter.py` | 782 | Scatter 창: 밴드 찾기·불러오기, 산란 피팅, 밴드 종류 표시, 지도에서 빼기, 용매 데이터베이스 저장·삭제 | `ScatterDialog`, `BandTable` |
| `viewer_figure.py` | 964 | TRES 탭의 일부: 그림(지도, decay, spectrum, steady state, 컬러바)을 그리는 일과 마우스 조작(커서, 고정, 확대 사각형) | `_MapFigure` |
| `viewer_export.py` | 470 | TRES 탭의 일부: 지도 그림, TRES·pin CSV(각각 `.opju`용으로 임시 저장), 저장 창의 시작 폴더(`_save_dir`), 피팅 창의 내보내기가 거치는 경로, opju dataset info 창 열기 | `_Export`, `CSV_NUMBER` |
| `viewer_pins.py` | 200 | TRES 탭의 일부: 그림 아래의 Pin 줄(Pin, All of pin removed, λ·밴드 폭 칸)과 Decay 패널의 고정한 decay·용매 decay, 지도 위의 밴드 표시 | `_Pins` |
| `fft.py` | 102 | 지도의 시간축 FFT(창 함수, 평균 빼기, 0 채우기 선택. FFT 보기는 그대로의 진폭 `raw_amplitude`) | `time_fft`, `raw_amplitude`, `frequency_index` |
| `viewer_solvent.py` | 328 | TRES 탭의 일부: Solvent 묶음(위 Subtract solvent: Load file..., 체크박스, data_base 레코드 목록 / 아래 Remove scatter)과 Display 묶음의 Save solvent | `_SolventPanel` |
| `viewer_fft.py` | 654 | TRES 탭의 일부: FFT 보기(지도 오른쪽의 FFT 지도와 한 주파수의 단면). Scatter index를 켜면 `scatter_index`의 대역, 산란 지수, 밴드 종류와 Raman shift를 겹침. 축을 wavelength로 바꾸면 파장축 FFT의 sharp 성분 지도와 한 지연 시간의 스펙트럼과 그 k 스펙트럼 | `_FFTPanel` |
| `viewer_pca.py` | 235 | TRES 탭의 일부: FFT / PCA view의 축을 PCA로 두면 FFT 지도 자리에 성분 스펙트럼(loading, 설명량)과 특이값·잡음 경계 그림, 단면 자리에 score(시간). Global analysis 창의 성분 수 제안 문장. 축이 NMF면 성분 스펙트럼과 시간 모양을, 가장 좋은 시작값은 굵게 나머지는 얇게 | `_PCAPanel` |
| `viewer.py` | 615 | TRES 탭: 설정 줄, 파일 열기, 설정 적용, 팝업 창 관리. 위 여섯 모듈의 클래스를 물려받음 | `TRESViewer` |
| `freezelog.py` | 216 | 멈춤 기록 | `FreezeLog` |
| `app.py` | 84 | 창과 탭을 만들고 이벤트 루프 시작 | `main` |

모듈 사이의 import는 모두 `from .phu import read_phu`처럼 이름을 직접 가져오는 형식이고, 방향은 아래 표에 있는 것뿐이다.

| 모듈 | 가져다 쓰는 모듈 |
|---|---|
| `version.py`, `paths.py`, `phu.py`, `util.py`, `fitting.py`, `theme.py`, `pins.py`, `map_style.py`, `fft.py` | (패키지의 다른 모듈을 쓰지 않음) |
| `opju_builder.py` | `paths.py` |
| `scatter.py` | `fitting.py`, `paths.py`, `solvent_db.py` |
| `scatter_fft.py` | `fitting.py`, `scatter.py` |
| `scatter_lfft.py` | `fitting.py`, `scatter.py` |
| `pca.py` | `fitting.py` |
| `nmf.py` | `fitting.py` |
| `model.py` | `util.py`, `nmf.py`, `scatter.py`, `scatter_lfft.py`, `solvent_fft.py` |
| `solvent_fft.py` | `model.py` |
| `solvent_db.py` | `paths.py`, `phu.py`, `solvent_grid.py` |
| `solvent_grid.py` | `solvent_db.py` |
| `ui.py` | `theme.py` |
| `flim.py` | `theme.py`, `ui.py` |
| `dialogs/common.py` | `fitting.py`, `theme.py`, `ui.py` |
| `dialogs/crop_view.py` | `theme.py` |
| `dialogs/crop_slice.py` | `theme.py` |
| `dialogs/crop_solvent.py` | `util.py` |
| `dialogs/crop.py` | `model.py`, `theme.py`, `ui.py`, `dialogs/common.py`, `dialogs/crop_view.py`, `dialogs/crop_slice.py`, `dialogs/crop_solvent.py` |
| `dialogs/mask.py` | `theme.py`, `ui.py`, `dialogs/common.py` |
| `dialogs/kinetics.py` | `fitting.py`, `theme.py`, `ui.py`, `dialogs/common.py` |
| `dialogs/global_analysis.py` | `fitting.py`, `model.py`, `theme.py`, `ui.py`, `dialogs/common.py` |
| `dialogs/scatter_nmf.py` | `fitting.py`, `nmf.py`, `pca.py`, `scatter.py`, `theme.py`, `ui.py`, `dialogs/common.py` |
| `dialogs/scatter_lfit.py` | `scatter.py`, `scatter_lfft.py`, `theme.py`, `ui.py`, `dialogs/common.py` |
| `dialogs/scatter.py` | `scatter.py`, `theme.py`, `ui.py`, `dialogs/common.py`, `dialogs/scatter_lfit.py`, `dialogs/scatter_nmf.py` |
| `dialogs/solvent.py` | `solvent_fft.py`, `theme.py`, `ui.py`, `dialogs/common.py` |
| `opju_export.py` | `opju_builder.py`, `theme.py`, `ui.py` |
| `viewer_figure.py` | `map_style.py`, `util.py`, `theme.py`, `ui.py` |
| `viewer_pins.py` | `pins.py`, `theme.py`, `ui.py` |
| `viewer_solvent.py` | `solvent_db.py`, `model.py`, `phu.py`, `solvent_fft.py`, `solvent_grid.py`, `theme.py`, `ui.py`, `util.py` |
| `viewer_fft.py` | `fft.py`, `fitting.py`, `scatter.py`, `scatter_fft.py`, `scatter_lfft.py`, `theme.py` |
| `viewer_pca.py` | `fitting.py`, `nmf.py`, `pca.py`, `theme.py` |
| `viewer_export.py` | `paths.py`, `map_style.py`, `model.py`, `theme.py`, `pins.py`, `opju_export.py` |
| `viewer.py` | `phu.py`, `util.py`, `model.py`, `theme.py`, `ui.py`, `opju_export.py`, `viewer_figure.py`, `viewer_export.py`, `viewer_pins.py`, `viewer_fft.py`, `viewer_pca.py`, `viewer_solvent.py`, `dialogs/crop.py`, `dialogs/mask.py`, `dialogs/kinetics.py`, `dialogs/global_analysis.py`, `dialogs/scatter.py`, `dialogs/solvent.py` |
| `freezelog.py` | `version.py`, `paths.py` |
| `app.py` | `version.py`, `paths.py`, `theme.py`, `flim.py`, `viewer.py`, `freezelog.py` |

패키지 밖에는 실행 스크립트 `run_tcspc_analysis.py`가 있다. `main`을 부르는 것이 전부이며, 런처(`TCSPC_analysis.bat`)와 exe 빌드가 이 파일에서 시작한다. 1.4까지의 버전은 버전마다 파일 하나(`TCSPC_analysis_1.0ver.py` ~ `TCSPC_analysis_1.4ver.py`)로 저장소에 그대로 남아 있고, 이 패키지는 1.4.2의 코드를 내용 변경 없이 모듈로 나눈 것이다(`tools/split_1_4.py`).

## 2. 계층 구조

프로그램은 네 계층으로 나뉜다. 계산·입출력 계층의 함수들은 Tk 위젯을 참조하지 않고, 화면 계층이 이들을 호출한다. 모델은 `read_phu`를 직접 부르지 않고 `TRESViewer`가 읽어 넘겨준 dict를 받는다.

```mermaid
flowchart TD
    subgraph APP["애플리케이션"]
        main["main()"]
    end
    subgraph UI["화면 계층"]
        TV["TRESViewer"]
        FV["FLIMViewer"]
        DLG["다이얼로그 4종"]
    end
    subgraph MODEL["모델 계층"]
        TM["TRESModel"]
    end
    subgraph CALC["계산·입출력 계층"]
        RD["read_phu"]
        FIT["피팅 커널"]
        PTU["FLIM PTU 처리"]
        ORG["opju_builder"]
    end
    main --> TV
    main --> FV
    TV --> DLG
    TV --> TM
    DLG --> TM
    TV --> RD
    DLG --> TV
    DLG --> RD
    DLG --> FIT
    TV --> ORG
    FV --> PTU
```

| 계층 | 구성 요소 | 책임 | 사용하는 대상 |
|---|---|---|---|
| 애플리케이션 | `main`, `FreezeLog` | Tk 창, 테마, 탭 두 개 생성. 주 루프가 멈춘 위치와 콜백 예외를 로그 파일에 기록 | `TRESViewer`, `FLIMViewer`, `apply_theme` |
| 화면 | `TRESViewer` | TRES 탭의 위젯, 그림, 마우스 이벤트, 내보내기 | `TRESModel`, `read_phu`, `OpjuDatasetDialog`(→ `build`), 다이얼로그 |
| 화면 | `FLIMViewer` | FLIM 탭의 위젯, 그림, 워커 스레드 관리 | FLIM PTU 처리 함수 |
| 화면 | `CropDialog`, `MaskDialog`, `KineticsDialog`, `GlobalAnalysisDialog` | 전처리·분석 팝업 창 | `TRESModel`, 피팅 커널, `read_phu`와 `solvent_mismatch`(solvent 파일 열기), `TRESViewer`의 `redraw`와 내보내기 메서드 |
| 모델 | `TRESModel` | 원본 배열에서 표시용 행렬을 만들어 모든 패널에 제공 | `read_phu`가 돌려준 dict, `fwhm_of` |
| 계산·입출력 | `read_phu`, 피팅 커널, FLIM PTU 처리, `build` | 파일 파싱, 수치 계산, 외부 프로그램 출력 | numpy, scipy, tensorflow, comtypes |

두 탭은 코드를 공유하지 않는다. 공통으로 쓰는 것은 색상 상수(`BG`, `PANEL`, `INK`, `ACCENT` 등)와 `apply_theme`가 설정한 ttk 스타일뿐이다.

## 3. 클래스 관계

```mermaid
classDiagram
    class TRESModel {
        phu
        rebin
        masks
        solvent
        E
        wls
        times
        rebuild()
        subtract_background()
        copy_settings_from()
        locate()
    }
    class TRESViewer {
        model
        cursor
        view
        clim
        load()
        apply_params()
        redraw()
        update_cursor()
        pin_decay()
        export_tres_csv()
        export_analysis()
    }
    class FLIMViewer {
        hist
        intensity
        lifetime
        on_process()
        _process_worker()
        _poll_queue()
        _draw_images()
    }
    class _AnalysisDialog {
        app
        win
        alive
        model
        lift_and_refresh()
    }
    class CropDialog
    class MaskDialog
    class KineticsDialog {
        table
        run_fit()
        export_results()
    }
    class GlobalAnalysisDialog {
        table
        run_fit()
        stop_fit()
        export_results()
    }
    class ComponentTable {
        set_n()
        read()
    }
    TRESViewer --> TRESModel : 소유
    TRESViewer --> CropDialog : 생성
    TRESViewer --> MaskDialog : 생성
    TRESViewer --> KineticsDialog : 생성
    TRESViewer --> GlobalAnalysisDialog : 생성
    _AnalysisDialog <|-- CropDialog
    _AnalysisDialog <|-- MaskDialog
    _AnalysisDialog <|-- KineticsDialog
    _AnalysisDialog <|-- GlobalAnalysisDialog
    _AnalysisDialog --> TRESViewer : app
    KineticsDialog --> ComponentTable : 포함
    GlobalAnalysisDialog --> ComponentTable : 포함
    CropDialog --> TRESModel : 미리보기용 사본
```

| 클래스 | 상속 | 역할 | 관계 |
|---|---|---|---|
| `TRESModel` | 없음 | `.phu` dict와 처리 설정을 보관하고 표시용 행렬 `E`를 계산 | `TRESViewer`가 하나를 소유. `CropDialog`가 미리보기용으로 둘을 더 만듦 |
| `TRESViewer` | 없음 | TRES 탭 전체. 모델을 만들고 설정을 바꾸며 그림을 다시 그림 | 다이얼로그 네 종류를 종류별로 최대 하나씩 띄움 |
| `FLIMViewer` | 없음 | FLIM 탭 전체 | 다른 클래스와 관계 없음 |
| `_AnalysisDialog` | 없음 | 팝업 창의 공통 기반. `Toplevel` 생성, 열림 상태(`alive`) 추적, `app.model` 접근 제공 | `app` 속성으로 `TRESViewer`를 참조 |
| `CropDialog` | `_AnalysisDialog` | 파장·시간 사각 영역 선택, solvent 파일 불러오기와 차감 비율 조절 | 모델의 `crop_wl`, `t_min_ps`, `t_max_ps`, `solvent`, `solvent_scale`, `solvent_sub`를 설정 |
| `MaskDialog` | `_AnalysisDialog` | 제외할 파장 대역 추가·삭제 | 모델의 `masks`를 설정 |
| `KineticsDialog` | `_AnalysisDialog` | 한 파장의 감쇠 피팅 | 워커 스레드에서 `fit_single_trace` 호출 |
| `GlobalAnalysisDialog` | `_AnalysisDialog` | 맵 전체의 전역 피팅 | `fit_global_analysis`, `compute_eads_from_dads` 호출 |
| `ComponentTable` | `ttk.Frame` | 성분별 τ 초기값, 고정 여부, stretched 여부, β를 입력받는 표 위젯 | 두 피팅 다이얼로그가 하나씩 포함 |

다이얼로그는 측정 데이터를 `_AnalysisDialog.model` 프로퍼티로 읽는다. 이 프로퍼티가 `app.model`을 돌려주므로 항상 현재 로드된 파일의 모델을 본다. 다이얼로그가 직접 보관하는 것은 작업용 상태뿐이다: `CropDialog`의 미리보기 모델 둘(히트맵용 `_full`, steady-state용 `_pv`)과 아직 반영하지 않은 solvent와 비율(`_solvent`, `_scale`), 시각별 스펙트럼용 원시 카운트(`_raw0`)와 고른 시간 bin(`_slice_ti`, `_slice_pinned`), 맵을 보는 방식(`var_zlog`, `var_auto`, `var_tlog`, 드래그 중인 `_pan`), 두 피팅 다이얼로그의 마지막 피팅 결과(`_last`), `GlobalAnalysisDialog`가 피팅에 넘긴 데이터 사본(`_fit_D`, `_fit_t`, `_fit_wls`).

## 4. TRES 탭 파이프라인

### 4.1 데이터 흐름

```mermaid
flowchart LR
    F[".phu 파일"] --> R["read_phu"]
    R --> D["phu dict"]
    D --> M["TRESModel.rebuild"]
    M --> E["E 행렬 (파장 x 시간)"]
    E --> V["TRESViewer.redraw"]
    E --> K["KineticsDialog"]
    E --> G["GlobalAnalysisDialog"]
    C["CropDialog"] --> M
    X["MaskDialog"] --> M
    P["컨트롤 바"] --> M
    E --> X2["TRESViewer 내보내기 메서드"]
    K --> X2
    G --> X2
    X2 --> IMG["맵 이미지"]
    X2 --> OUT["CSV / .opju"]
```

| 단계 | 담당 | 입력 | 출력 |
|---|---|---|---|
| 파일 읽기 | `read_phu` | `.phu` 경로 | dict: `counts`(곡선 x bin), `wls`, `res_ps`, `nbins`, `ncurves`와 장비 메타데이터 |
| 모델 생성 | `TRESViewer.load` | phu dict, 컨트롤 바의 현재 값 | `TRESModel` 인스턴스 |
| 모델 재구성 | `TRESModel.rebuild` | phu dict + 처리 설정 (+ solvent의 phu dict) | `E_raw`, `S_raw`, `wls`, IRF 정보, 이어서 `subtract_background` 호출 |
| 배경 제거와 요약 | `TRESModel.subtract_background` | `E_raw`, 배경 구간 | `E`, `bg_spec`, `neg_frac`, `vmax`, `spec_total`, `decay_total` |
| 화면 그리기 | `TRESViewer.redraw`, `update_cursor` | `E`와 요약 배열 | 2D 맵, 감쇠, 스펙트럼, 정상상태 스펙트럼 |
| 전처리 | `CropDialog`, `MaskDialog` | 사용자 입력 | 모델 설정 변경 후 `rebuild`와 `redraw` |
| 분석 | `KineticsDialog`, `GlobalAnalysisDialog` | `E`, `times`, `wls` | 피팅 결과 dict |
| 내보내기 | `TRESViewer`의 내보내기 메서드 | `E`, 요약 배열, 피팅 결과 | PNG/PDF/SVG, CSV, `.opju` |

### 4.2 TRESModel

모델은 원본 `phu` dict를 변경하지 않는다. 설정이 바뀔 때마다 `rebuild`가 원본에서 파생 배열을 처음부터 다시 만든다.

| 구분 | 속성 | 의미 |
|---|---|---|
| 설정 | `rebin` | 합칠 시간 bin 개수 |
| 설정 | `t_min_ps`, `t_max_ps` | 사용할 시간 구간 |
| 설정 | `first_is_irf` | 첫 곡선을 IRF로 취급할지 여부 |
| 설정 | `t0_align` | 시간 원점을 IRF 피크에 맞출지 여부 |
| 설정 | `bg_sub`, `bg_lo_ps`, `bg_hi_ps` | 배경 제거 여부와 배경 구간. 파일을 열 때의 기본값은 `default_bg_window`(기록 시간 0–10000 ps, IRF 봉우리에서 FWHM의 세 배 앞에서 끝남) |
| 설정 | `wl_offset` | 파장 축 이동량(nm) |
| 설정 | `crop_wl`, `masks` | 파장 자르기 범위, 마스크 대역 목록 |
| 설정 | `solvent`, `solvent_scale`, `solvent_sub` | solvent 측정의 phu dict, 차감 비율, 차감 사용 여부 |
| 설정 | `solvent_dwl_nm`, `solvent_dt_ps`, `solvent_origin` | 빼기 전에 solvent를 옮기는 양(파장 nm, 시간 ps, `moved_solvent`), solvent를 가져온 곳(`db`, `memory`, `file`). `set_solvent`가 새 solvent와 함께 비율 1, 이동 0, 차감 꺼짐으로 둠 |
| 설정 | `scatter`, `scatter_shape`, `scatter_sub` | Scatter 창에서 맞춘 산란 밴드 목록(중심은 파일의 nm, 시간은 기록 시간 ps, 진폭 포함), 밴드의 시간 모양(`irf` 또는 `gaussian`), 제거 사용 여부 |
| 파생 | `S_scatter` | 제거가 켜져 있을 때 지도에서 뺀 산란 행렬(`scatter_model`). 꺼져 있으면 `None` |
| 파생 | `E_raw`, `E` | 배경 제거 전·후의 (파장 x 시간) 행렬. solvent 차감이 켜져 있으면 차감이 반영된 값 |
| 파생 | `S_block`, `S_raw` | 샘플과 같은 곡선·구간·리비닝으로 자른 solvent 행렬(`S_block`)과 그것을 `solvent_dwl_nm`, `solvent_dt_ps`만큼 옮긴 행렬(`S_raw`, 차감에 쓰는 것). 둘 다 비율을 곱하기 전. solvent가 없으면 `None` |
| 파생 | `neg_frac` | 0보다 작은 bin의 비율 (solvent 차감 뒤의 음수는 자르지 않고 둠) |
| 파생 | `wls`, `n_w`, `n_t`, `t_off_ps` | 축 정보 |
| 파생 | `irf`, `irf_wl`, `irf_peak_ps`, `irf_fwhm_ps` | IRF 곡선과 그 피크, 폭 |
| 파생 | `bg_spec`, `bg_window_ps`, `neg_frac`, `vmax` | 배경 스펙트럼과 색상 범위 정보 |
| 파생 | `spec_total`, `decay_total` | 시간 합산 스펙트럼, 파장 합산 감쇠 |
| 프로퍼티 | `times`, `t_lo`, `t_hi`, `dt_ps`, `t0`, `wl_edges`, `t_full_ps`, `t_data_ps` | 축과 범위 계산 |
| 프로퍼티 | `solvent_active` | solvent가 있고 차감이 켜져 있는지 |
| 메서드 | `decay_at`, `spectrum_at`, `locate` | 한 파장의 감쇠, 한 시각의 스펙트럼, 좌표 → 인덱스 변환 |
| 메서드 | `copy_settings_from` | 다른 모델의 설정을 모두 복사. 복사할 설정 이름은 클래스 상수 `SETTINGS`에 모여 있음 |
| 메서드 | `set_scatter`, `scatter_model`, `scatter_bands_shown`, `t_edges_record` | 맞춘 밴드 저장(보이는 nm → 파일 nm), 현재 격자 위의 산란 행렬, 보이는 nm의 밴드, 기록 시간의 bin 경계 |
| 메서드 | `solvent_spectrum` | 샘플과 같은 방식(배경 구간 평균 제거, 시간 합산)으로 계산한 solvent의 정상상태 스펙트럼 (비율을 곱하기 전) |

`rebuild`의 처리 순서는 다음과 같다.

```mermaid
flowchart TD
    A["곡선 선택: first_is_irf이면 첫 곡선 제외, crop_wl 범위 적용"] --> B["시간 구간 선택과 리비닝 → E_raw"]
    B --> C["파장 오프셋 적용 → wls"]
    C --> S["solvent가 있으면 같은 곡선과 구간으로 S_raw 생성, 차감이 켜져 있으면 E_raw에서 solvent_scale x S_raw를 뺌"]
    S --> D["마스크 대역의 행을 NaN으로 설정"]
    D --> E["first_is_irf이면 IRF 곡선 리비닝, 피크와 FWHM 계산"]
    E --> F["subtract_background: 산란 행렬(scatter_sub), 배경 스펙트럼을 빼서 E 생성"]
    F --> G["subtract_background 안에서 neg_frac, vmax, spec_total, decay_total 계산"]
```

| 순서 | 처리 | 결과 |
|---|---|---|
| 1 | `first_is_irf`가 켜져 있으면 첫 곡선을 빼고, `crop_wl` 범위 안의 곡선만 선택 | 사용할 곡선 인덱스 |
| 2 | `t_min_ps`~`t_max_ps` 구간을 `rebin` 단위로 합산 | `E_raw`, `t_off_ps` |
| 3 | 파일의 파장에 `wl_offset`을 더함 | `wls` |
| 4 | `solvent`가 있으면 그 `counts`를 1, 2단계와 같은 곡선·구간·`rebin`으로 잘라 합산(`S_block`), 이동이 있으면 옮김(`S_raw`). `solvent_sub`가 켜져 있으면 `E_raw`에서 `solvent_scale` × `S_raw`를 뺌 | `S_raw`, 차감된 `E_raw` |
| 5 | `masks`에 해당하는 행을 NaN으로 설정 (`E_raw`와 `S_raw` 모두) | `mask_rows` |
| 6 | `first_is_irf`가 켜져 있으면 샘플의 IRF 곡선을 같은 구간으로 리비닝하고 `fwhm_of`로 피크와 폭 계산 | `irf`, `irf_peak_ps`, `irf_fwhm_ps` |
| 7 | `subtract_background` 호출: 산란 제거가 켜져 있으면 먼저 `scatter_model`의 행렬을 빼고, 그 결과에서 배경 구간의 평균 스펙트럼을 모든 시간 bin에서 뺌 | `S_scatter`, `E`, `bg_spec` |
| 8 | `subtract_background` 안에서 음수 bin의 비율, 색상 범위, 합산 배열 계산. solvent 차감 뒤에 남은 음수는 자르지 않음(1.5까지는 0으로 잘랐음) | `neg_frac`, `vmax`, `spec_total`, `decay_total` |

`TRESViewer._set_bg_window`는 배경 구간을 옮길 때 `rebuild` 없이 7~8단계(`subtract_background`)만 다시 실행한다.

solvent 차감은 4단계에서만 일어난다. solvent의 곡선은 샘플과 같은 인덱스로 고르므로 두 파일의 격자가 같아야 하며, 이 조건은 파일을 열 때 `solvent_mismatch`가 검사한다. `solvent`가 없거나 `solvent_sub`가 꺼져 있으면 4단계의 뺄셈은 실행되지 않는다.

### 4.3 TRESViewer

화면은 파일 바, 컨트롤 바 세 줄, matplotlib 그림 하나로 구성된다. 컨트롤 바의 셋째 줄에는 solvent 차감을 켜고 끄는 Subtract solvent 체크박스와 현재 비율·파일 이름·잘린 bin 비율을 보여 주는 라벨이 있다. 그림은 `GridSpec` 3x3으로 여섯 축을 배치한다.

| 축 | 내용 | 공유 축 |
|---|---|---|
| `ax_map` | TRES 2D 맵 (x: 파장, y: 시간) | 기준 |
| `ax_hist` | 커서 파장의 감쇠 곡선, IRF | y축을 맵과 공유 |
| `ax_spec` | 커서 시각의 스펙트럼 | x축을 맵과 공유 |
| `ax_ss` | 정상상태 스펙트럼 (`spec_total`) | 없음 |
| `ax_rib` | 파장 색상 띠 | x축을 맵과 공유 |
| `cax` | 컬러바 | 없음 |

그리기는 두 경로로 나뉜다.

| 경로 | 메서드 | 실행 시점 | 방식 |
|---|---|---|---|
| 전체 다시 그리기 | `redraw` | 파일 로드, 설정 변경(확대는 `_reframe`, 컬러맵·Log color·대비는 `_recolor`가 있는 그림을 고쳐서 처리) | `_sync_solvent_ui`로 solvent 체크박스와 라벨을 모델에 맞춘 뒤 모든 축을 지우고 새로 그림 |
| 커서 갱신 | `update_cursor` | 마우스 이동, 고정/해제 | `on_draw`가 저장한 배경 위에 움직이는 선만 블리팅 |

입력이 모델과 화면에 반영되는 경로는 다음과 같다.

| 입력 | 처리 메서드 | 바뀌는 대상 |
|---|---|---|
| 파일 열기 | `open_dialog` → `load_async`(작업 스레드에서 읽음) → `_show_loaded` | 새 `TRESModel` 생성. solvent 설정은 새 모델에 넘어가지 않음 |
| Time end, Bin, IRF·t0·배경 체크박스, BG window | `apply_params` | 모델 설정 → `rebuild` |
| Subtract solvent 체크박스 | `apply_params` | `solvent_sub` → `rebuild`. 체크박스와 라벨은 `redraw`가 부르는 `_sync_solvent_ui`가 모델 상태에 맞춤 |
| Offset | `apply_offset` | `wl_offset` → `rebuild` |
| 컬러맵, Log color, Z min / Z max | `_recolor` (Filled contour이면 `redraw`) | 화면만 |
| Style, Levels | `_on_style` → `redraw` (`draw_map`) | 화면과 Save map image |
| 맵 위 마우스 이동·클릭 | `on_motion`, `on_release`, `_toggle_pin` | `cursor`, `pinned` |
| 맵 드래그, 우클릭 | `on_press`, `on_release`, `reset_view` | `view` (확대 영역) |
| 컬러바 드래그, 우클릭 | `on_press`, `on_release`, `reset_contrast` | `clim` (대비 범위) |

### 4.4 전처리·분석 다이얼로그

네 창 모두 `TRESViewer`의 버튼으로 열리고, 종류별로 하나만 유지된다. 이미 열려 있으면 `lift_and_refresh`로 앞으로 가져온다. 새 파일을 열면 `TRESViewer.load`가 `_close_dialogs`로 네 창을 모두 닫는다. 각 창의 미리보기, 시간 범위, 피팅 결과가 열 때의 파일에 묶여 있기 때문이며, `GlobalAnalysisDialog`는 닫히면서 돌고 있던 피팅에 중단 신호를 보낸다. `CropDialog`와 `MaskDialog`는 모델 설정을 바꾼 뒤 `TRESViewer.redraw`를 불러 본 화면을 갱신하고, `CropDialog`는 열려 있는 `MaskDialog`의 미리보기도 함께 갱신한다.

| 창 | 여는 메서드 | 하는 일 | 모델과의 관계 | 사용하는 계산 함수 |
|---|---|---|---|---|
| `CropDialog` | `open_crop` | 전체 맵 미리보기 위에서 남길 파장·시간 범위 지정. 본 화면의 solvent(이름, 비율, 이동)를 보여 주고 그것을 뺀 미리보기. 맵에서 고른 시각의 스펙트럼 표시. 맵의 확대·이동과 색·시간축 스케일 전환(보기 전용) | Apply 때 `crop_wl`, `t_min_ps`, `t_max_ps` 설정 후 `rebuild`. solvent는 건드리지 않음 | 없음 |
| `SolventDialog` | `open_solvent` | solvent를 파장·시간으로 옮기고 크기를 바꾸며 결과를 TRES 지도와 FFT로 실시간 확인(4.8) | Apply 때 `solvent_dwl_nm`, `solvent_dt_ps`, `solvent_scale`, `solvent_sub` 설정 후 `rebuild` | `moved_solvent`, `time_spectrum`, `wavelength_spectrum`, `fit_move_scale` |
| `MaskDialog` | `open_mask` | 제외할 파장 대역 목록 편집 | `masks` 설정 후 `rebuild` | 없음 |
| `KineticsDialog` | `open_kinetics` | 한 파장 또는 평균 대역의 감쇠를 피팅하고 데이터·피팅·잔차 표시 | `E`, `times`, `wls` 읽기 | `fit_single_trace` |
| `GlobalAnalysisDialog` | `open_global_analysis` | 맵 전체를 공통 수명으로 피팅하고 데이터·피팅·잔차 맵, DADS, EADS, kinetics 표시 | `E`, `times`, `wls`의 사본으로 계산 | `fit_global_analysis`, `compute_eads_from_dads` |

`CropDialog`의 solvent 차감 미리보기와 맵 보기 조작은 다음과 같이 구성된다.

```mermaid
flowchart TD
    L["본 모델의 solvent: _sync_solvent_controls"] --> ST["다이얼로그 상태: _solvent, _scale"]
    BOX["파장·시간 범위 입력"] --> UP["_update_overlay → _update_preview"]
    ST --> UP
    UP --> HM["_full.rebuild → 히트맵 (차감 후, 배경 제거 전)"]
    UP --> PV["_pv: copy_settings_from(본 모델) + _configure → rebuild"]
    PV --> SS["steady-state 패널: sample, s x solvent, subtracted"]
    AP["Apply"] --> CF["_configure(본 모델) → rebuild → redraw"]
    ST --> CF
    MV["맵 위 마우스 이동: _on_motion"] --> TI["고른 시간 bin: _slice_ti, _slice_pinned"]
    DC["맵 더블 클릭: _on_click"] --> TI
    TI --> DS["_draw_slice → 오른쪽 축의 굵은 선 3개, 맵의 시각 표시선"]
    UP --> DS
    WH["휠: _on_scroll"] --> MVD["_moved → 새 보기 범위"]
    RD["오른쪽 버튼 드래그: _on_click, _on_motion, _on_release"] --> MVD
    MVD --> SV["_set_view → 축 범위, _fit_y"]
    FIT["Fit 버튼: _fit_view"] --> SV
    SV -->|"Auto color가 켜져 있을 때"| RC["_recolor → 맵의 norm (Auto color면 _view_max)"]
    VC["Log color, Auto color: _on_color"] --> RC
    UP --> RC
    VT["Log time: _on_tscale"] --> YS["맵 y축 스케일"]
    VT --> UP
```

| 요소 | 담당 | 내용 |
|---|---|---|
| solvent 줄 | `_sync_solvent_controls` | 본 모델의 solvent와 비율을 `_solvent`, `_scale`에 받아 이름, 비율, 이동, 차감 여부를 보여 줌(창을 열 때와 `model_changed`). solvent를 고르고 옮기고 크기를 바꾸는 일은 본 화면의 Solvent 묶음과 Subtract solvent 창이 함(1.8까지는 이 창의 Load solvent, Clear, SCALE) |
| 히트맵 | `_update_preview`, `_full` | 전체 레코드에서 비율 × solvent를 뺀 맵. 배경 제거 전 값이며 색상 범위는 기본적으로 차감 전 맵의 최댓값(`_vmax0`)으로 고정. solvent나 비율이 바뀔 때만 다시 계산하고, 그때 `_recolor`로 색을 다시 입힘 |
| steady-state 패널 | `_update_preview`, `_pv` | 차감 전(`sample`), 비율 × solvent(`s x solvent`), 차감 후(`subtracted`) 세 선. 왼쪽 y축에 반투명(alpha 0.5)으로 그림. `_pv`는 본 모델의 설정을 복사한 뒤 `_configure`로 현재 범위와 solvent를 넣어 계산하므로, `subtracted` 선은 Apply 후 본 화면의 정상상태 스펙트럼과 같은 값 |
| 설정 쓰기 | `_configure` | 범위(미리보기에는 solvent까지)를 모델에 쓰는 유일한 함수. 미리보기(`_pv`)와 Apply(본 모델)가 함께 사용 |
| 반영 | `_apply` | 본 모델에 범위를 쓰고 `rebuild`, `redraw`. solvent와 차감 여부는 그대로 |
| 범위 초기화 | `_reset` | 범위만 전체로 되돌려 반영 |
| 시각 선택 | `_on_motion`, `_on_leave`, `_on_click`, `_time_bin` | 맵 위에서 마우스가 가리키는 시간 bin을 `_slice_ti`에 둠. 맵을 벗어나면(다른 축으로 옮길 때의 `axes_leave_event`와 캔버스를 벗어날 때의 `figure_leave_event` 모두) 비움. 더블 클릭은 `_slice_pinned`를 뒤집어 그 시각에 고정하거나 풀며, 고정된 동안에는 마우스 이동을 무시 |
| 시각별 스펙트럼 | `_draw_slice`, `ax_t` | 고른 시간 bin의 스펙트럼을 아래 패널의 오른쪽 보조 y축(`ax_t`)에 굵은 실선으로 그림. sample은 `_raw0`의 한 열, `s x solvent`는 비율 × `_full.S_raw`의 한 열, 차감 선은 그 둘의 차. 배경 제거 전 원시 카운트이며 0으로 자르지 않음. solvent가 없으면 sample 선만 그림. `_update_preview`가 끝에서 다시 불러 비율 변경을 따라감. 두 y축의 범위는 `_fit_y`가 보이는 파장 범위 안의 값으로 맞춤 |
| 클릭 구분 | `_on_click`, `_crop_state`, `_undo_click` | 왼쪽 버튼만 해당. 클릭 한 번은 범위 상자의 모서리 지정, 더블 클릭은 시각 고정. 더블 클릭은 클릭 한 번 뒤에 오므로, 바로 앞의 클릭이 맵 안에서 바꾼 범위 상태를 `_undo_click`으로 되돌린 뒤 고정을 처리. 마지막 전환 후 0.5초 안에 온 더블 클릭은 무시(`_pin_time`) |
| 보기 범위 | `_on_scroll`, `_zoomed`, `_on_click`, `_on_motion`, `_on_release`, `_moved`, `_set_view`, `_fit_view`, `_view_full` | 맵 축의 범위가 곧 보기 범위. 휠은 포인터 위치를 중심으로 `ZOOM_STEP` 배씩 확대·축소(Ctrl은 시간축만, Shift는 파장축만). 오른쪽 버튼을 누르면 그때의 범위를 `_pan`에 두고, 누른 채 움직이면 그만큼 옮기며, 떼면 비움. `_pan`이 있는 동안에는 휠과 왼쪽 클릭을 받지 않음. 버튼을 뗀 이벤트를 받지 못한 경우에는 버튼이 눌려 있지 않은 이동 이벤트에서 `_pan`을 비움. `_zoomed`는 최소 범위(곡선 2개, 시간 bin 4개)보다 좁아지는 확대 입력을 들어맞는 만큼만 적용하고, 축소 입력은 그대로 적용. `_moved`가 새 범위를 계산해 전체 범위(`_view_full`) 안에 두고, 로그 시간축에서는 로그 값으로 계산. 아래 패널은 파장축을 공유하므로 같은 파장 범위를 따름. 범위 상자와 Apply에는 쓰이지 않음 |
| 색 스케일 | `var_zlog`, `var_auto`, `_on_color`, `_recolor`, `_view_max` | `var_zlog`는 linear/log 선택으로, 창을 열 때 본 화면의 `var_log` 값에서 시작하고 본 화면에는 되쓰지 않음. `_recolor`가 `preview_norm_cmap`으로 맵의 norm을 다시 만듦. 색 범위의 최댓값은 `var_auto`가 꺼져 있으면 `_vmax0`, 켜져 있으면 보이는 범위 안 최댓값(`_view_max`)이며 보기 범위나 solvent가 바뀔 때마다 다시 계산 |
| 시간축 스케일 | `var_tlog`, `_on_tscale` | 맵 y축을 linear/log로 전환. 시간 값은 그대로(기록 시작이 0)이고, 로그축의 아래 끝은 첫 시간 bin의 가운데. 전환 뒤 `_update_overlay`를 불러 범위 상자와 덮개를 새 축에 맞춰 다시 그림 |

범위 입력과 슬라이더 이동은 `_schedule`이 130 ms 뒤로 미룬 `_update_overlay`에서 한 번에 처리된다. 마우스 이동에 따른 시각별 스펙트럼 갱신은 이 지연을 거치지 않고, 시간 bin이 바뀔 때마다 `_draw_slice` 뒤 `_show_slice`로, 마지막 전체 그리기 때 보관한 그림 위에 얹어 그린다. 휠과 드래그에 따른 보기 범위 변경도 `_set_view`에서 바로 `draw_idle`로 그린다. 보기 범위와 두 스케일은 다이얼로그 객체에만 있어서 창을 닫으면 사라진다.

### 4.5 피팅 커널

```mermaid
flowchart TD
    KD["KineticsDialog.run_fit → _worker"] --> FS["fit_single_trace"]
    GD["GlobalAnalysisDialog._worker"] --> FG["fit_global_analysis"]
    GD2["GlobalAnalysisDialog._on_done"] --> EA["compute_eads_from_dads"]
    FS --> EX["exp_irf_conv"]
    FS --> ST["stretched_irf_conv"]
    FG --> BB["build_ga_basis"]
    FG --> ST
    FG --> EX
    BB --> EX
    FS --> LS["_lsqminnorm"]
    FG --> LS
    EX --> SC["_ensure_scipy"]
    FS --> SC
    FG --> SC
```

| 함수 | 역할 | 호출하는 쪽 |
|---|---|---|
| `exp_irf_conv` | 가우시안 IRF와 컨볼루션한 지수 감쇠. τ = ∞이면 계단 응답 | `fit_single_trace`, `fit_global_analysis`, `build_ga_basis` |
| `stretched_irf_conv` | stretched exponential. IRF를 수치 컨볼루션하거나 생략 | `fit_single_trace`, `fit_global_analysis` |
| `build_ga_basis` | 여러 τ에 대한 기저 행렬 (시간 x 성분) | `fit_global_analysis` |
| `_lsqminnorm` | 선형 최소제곱으로 진폭 계산 | 두 피팅 함수 |
| `fit_single_trace` | 곡선 하나 피팅. 비선형 파라미터는 Nelder-Mead, 진폭은 선형 풀이 | `KineticsDialog._worker` |
| `_nm_fatol` | Nelder-Mead의 손실 종료 허용값을 데이터의 제곱합에 비례해 정함(최소 1e-10) | `fit_single_trace`, `fit_global_analysis` |
| `fit_global_analysis` | 맵 전체 피팅. 비선형 파라미터는 TRF 또는 Nelder-Mead, 파장별 진폭은 선형 풀이 | `GlobalAnalysisDialog._worker` |
| `compute_eads_from_dads` | 병렬 모델의 DADS를 순차 모델의 EADS로 변환 | `GlobalAnalysisDialog._on_done` |
| `_ensure_scipy` | scipy를 처음 필요할 때 로드 | `exp_irf_conv`, `fit_single_trace`, `fit_global_analysis` |

두 피팅 함수는 결과를 dict로 돌려준다. 공통 키는 `tau`, `beta`, `t0`, `fwhm`, `A`, `fit`, `info`이다.

### 4.6 내보내기

모든 내보내기는 `TRESViewer`를 거친다. 분석 창은 자기 표를 쓰는 함수만 만들어 `export_analysis`에 넘긴다. CSV를 쓰는 내보내기는 모두 그 CSV의 사본을 `OpjuStaging`에 임시 저장하고(`stage`, 같은 항목은 마지막 것만), **Export OPJU...**가 여는 opju dataset info 창(`OpjuDatasetDialog`)이 그 사본으로 `.opju`를 새로 만든다. TA_Analyzer_rev5의 `ta_opju_export.py` / `ta_opju_builder.py`와 같은 과정이다. 다른 `.phu`를 열면 임시 저장은 비워진다. CSV와 `.opju` 저장 창은 Open file로 연 파일의 폴더에서 시작한다(`_save_dir`; 그 폴더가 없으면 `_default_data_dir`).

```mermaid
flowchart LR
    B1["Save map image"] --> S1["save_map_image"]
    B2["Export TRES CSV"] --> S2["export_tres_csv"]
    B5["Export pins CSV"] --> S5["export_pins_csv"]
    B3["Kinetics: Export results"] --> S3["export_analysis"]
    B4["Global: Export results"] --> S3
    S1 --> W1["_write_map_image"]
    S2 --> W2["_write_map_csv"]
    S2 --> W3["_write_steady_state_csv"]
    S5 --> W4["_write_decays_csv"]
    S3 --> W5["다이얼로그가 넘긴 CSV 함수"]
    W2 --> ST["OpjuStaging"]
    W3 --> ST
    W4 --> ST
    W5 --> ST
    B7["Export OPJU"] --> D["OpjuDatasetDialog"]
    ST --> D
    D --> O["build"]
```

| 버튼 | 진입 메서드 | 산출물 | 임시 저장 항목 → opju 시트 |
|---|---|---|---|
| Save map image | `save_map_image` | PNG/PDF/SVG 한 장 (현재 확대 영역, `_export_region`) | — |
| Export TRES CSV | `export_tres_csv` | `{이름}_TRESmap.csv`, `{이름}_steadystate.csv` (전체 레코드, `_map_arrays_full`, `_steady_arrays`) | `TRES_map` → TRES_map, `steady_state` → Steady_state |
| Export pins CSV | `export_pins_csv` | `{이름}_pinned_decays.csv`: 시간, 용매(불러와 있으면, 상자의 밴드), 고정한 decay, IRF (`decay_table`) | `pinned_decays` → Decays |
| Kinetics의 Export results | `KineticsDialog.export_results` → `export_analysis` | `{이름}_kinetics.csv` | `kinetics_fit` → Kinetics_fit (있을 때만 만드는 시트) |
| Global analysis의 Export results | `GlobalAnalysisDialog.export_results` → `export_analysis` | `{이름}_EADS.csv`, `{이름}_DADS.csv` (본 화면에는 EADS 버튼이 없음) | `EADS` → EADS, `DADS` → DADS |
| Export OPJU... | `open_opju_window` → `OpjuDatasetDialog.save` → `build` | 새 `.opju`: Book1에 시트 다섯 개(+ Kinetics_fit), 데이터가 있는 시트마다 그래프 | — |

`build`는 실행 중인 Origin이 있으면 시작하지 않는다(`running_origin`). Origin을 COM으로 새로 띄워 새 프로젝트에 시트를 만들고(`PutWorksheet`, NaN은 Origin의 결측값으로), 열 이름·단위·주석을 붙이고, 다시 읽어 CSV와 같은지 확인한 뒤 그래프를 만든다. 그래프 모양은 `Data\data_format.opju`가 있으면 그 파일을 따른다(데이터 구성은 그대로, 모양만; `style_project`, `Origin.style_templates`, `STYLE_GRAPHS`): 새 프로젝트를 만들기 전에 그 파일을 열어 Graph1(contour map)과 Graph2(위 decay, 아래 EADS)를 `template_saveas`로 임시 `.otpu`로 저장한다. TRES map은 Graph1 모양으로 그리고, 고정한 decay는 Graph2 모양의 그래프 1층에, EADS는 같은 그래프 2층에 그린다(`make_decay_eads_graph`). DADS는 따로 그래프를 만든다. 글꼴·색·팔레트·층 배치·log/linear는 템플릿 것을 쓰고, 축 범위·색 단계·축 제목은 이 데이터에 맞춘다(`layer -a`, `layer.cmap.updateScale()`, 색 막대 제목 Counts). 저장하지 못한 그래프가 있으면 로그와 저장 완료 창에 적고 아래 순서로 넘어간다. 그 밖의 그래프 모양은 `origin_templates/`의 `.otpu` 템플릿(`TRES_map`, `TRES_decays` 등)이 있으면 그것을, 없으면 Origin 기본 템플릿(지도는 contour, 나머지는 line)을 쓴다. 처리 조건 한 줄(`_export_note`)이 이미지와 CSV 머리말에 함께 기록된다. solvent 차감이 켜져 있으면 이 줄에 solvent 파일 이름, 비율, 잘린 bin의 비율이 들어가고, 피팅 결과 CSV(`_kinetics`, `_DADS`, `_EADS`)의 머리말에도 같은 줄이 추가된다.

### 4.6.1 고정한 decay (Pin)

그림 아래 줄의 λ 칸은 지도를 클릭해 고정하면 그 파장으로 채워지고(`set_pin_wavelength`), 직접 고칠 수도 있다. **Pin**(`pin_decay`)은 (λ, 밴드 폭)을 `pins` 목록에 더하고, **All of pin removed**(`clear_pins`)는 목록을 비운다. 그리는 곡선은 매번 현재 모델에서 계산하므로(`_draw_pins`) BIN, 배경, 마스크를 바꾸면 따라 바뀐다. OFFSET을 바꾸면 pin과 λ 칸이 함께 움직인다.

평균하는 곡선은 `band_indices`가 고른다: 파장이 λ ± 밴드 폭/2 안에 있는 측정 곡선(경계 포함, 마스크한 곡선 제외). 측정 격자가 2 nm 간격의 짝수 파장이면 10 nm 밴드는 550 nm에서 546–554 nm(545, 555 nm는 측정되지 않음), 425 nm에서 420–430 nm가 된다. 안에 곡선이 없으면 가장 가까운 곡선 하나를 쓴다. 용매를 불러와 있으면 같은 밴드의 용매 decay(scale × 기록, 배경 구간의 평균을 뺀 것, `solvent_matrix`)가 늘 함께 그려지고 내보내지며, All of pin removed로 지워지지 않는다.

### 4.7 용매 산란 제거

용매의 Rayleigh·Raman 산란은 파장으로는 폭이 좁고(FWHM 10 nm 미만) 시간으로는 들뜸 펄스만큼만 지속된다. `scatter.py`가 이 신호를 모델로 맞추고, `TRESModel`이 그 모델을 지도에서 뺀다. 계산은 Tk를 쓰지 않으며, `ScatterDialog`가 입력과 표시를 맡는다.

| 가정 | 내용 |
|---|---|
| 선 모양 | 순수 용매를 맞출 때는 밴드마다 Gaussian(`band_spectrum`, 지수 2). FWHM의 상한은 `MAX_BAND_FWHM_NM`(10 nm, 창에서 바꿀 수 있음). "Flat-top shape"를 켜면 지수가 2에서 `MAX_SHAPE`까지 움직임. 피팅이 끝나면 맞춘 선에 그 밴드의 시간 모양으로 남은 잔차를 더해 실제 선 모양(분광기 슬릿 함수, 날개 포함)을 재고(`_measured_lines`), 데이터베이스에 함께 저장. 시료에서는 그 모양을 중심만 옮겨 씀(`band_line`, PCHIP 보간) |
| 가중 | 기본은 모든 칸 같은 무게. `weighting="poisson"`이면 칸마다 1/√(count+1)이고, 곡선마다 발광 기저의 사영이 달라짐(배치 QR). DMSO·toluene 기록에서는 오히려 덜 빠져서 기본값이 아님 |
| 제거율 | `removal_quality`: 밴드 ±max(8 nm, 1.5 FWHM), IRF 봉우리 ±3 FWHM 칸에서 1 − (D − S − F의 절댓값 합) / (D − F의 절댓값 합), 같은 칸의 Poisson 잡음만으로 남는 몫(`noise_floor`), 펄스 동안 스펙트럼이 0 아래로 처지는 정도(`undershoot`). 보고서에 밴드마다 표시하고, 낮으면 경고 |
| 시간 모양 | 기본은 측정한 IRF 곡선(`IRFProfile`): 펄스 앞의 배경을 빼고 봉우리 앞 5 FWHM부터 뒤 30 ns까지. IRF가 없으면 Gaussian. 밴드마다 위치(IRF 봉우리 ± 설정값)와 폭(IRF FWHM × (1 ± `WIDTH_TOL`), 기본 ±10 %)을 맞춤 |
| 시료 발광 | IRF로 시작하는 지수 감쇠의 합(`taus`, 측정 IRF와 컨볼루션). 성분마다 파장별 진폭(DAS)이 자유. 가장 짧은 τ의 기본값은 IRF FWHM: 그보다 짧고 스펙트럼이 자유로운 성분은 산란과 구별되지 않음 |
| 진폭 | 밴드 진폭은 밴드 중심에서 시간 전체에 걸친 count 합. 0 이상(`nnls`). 파장·시간의 bin과 무관하므로 `scatter_map`이 어떤 BIN, crop, offset에서도 같은 밴드를 다시 그림 |

`fit_scatter`는 전역 피팅이다. 밴드의 중심·폭·시간 위치·시간 폭과 발광의 τ는 지도 전체가 공유하는 비선형 변수로 `least_squares`(경계 있음)가 맞추고, 발광의 DAS와 밴드 진폭은 매 단계 선형으로 푼다(variable projection: 발광 기저에 직교하는 성분으로 밴드 진폭을 구한 뒤 DAS를 구함). 마스크된 행은 빠진다.

```mermaid
flowchart TD
    SV["순수 용매 TRES"] --> DT["detect_bands: 펄스 동안의 스펙트럼 - 직후 스펙트럼의 좁은 봉우리"]
    DT --> FS["fit_scatter (밴드 변수 자유)"]
    FS --> EN["entry_from_fit: 중심, Raman shift, FWHM, IRF 대비 시간 위치와 폭, 상대 진폭"]
    EN --> DB["SolventDB: solvent_scatter_db.json"]
    DB --> BE["bands_from_entry: 시료의 IRF와 들뜸 파장으로 밴드 재구성"]
    SM["시료 TRES"] --> FT["fit_scatter (좁은 범위: 중심 ±3 nm DB_CENTER_TOL_NM, FWHM 고정, 진폭 자유)"]
    BE --> FT
    FT --> ST["TRESModel.set_scatter, scatter_sub"]
    ST --> SB["subtract_background: E에서 scatter_model 차감"]
```

| 단계 | 담당 | 내용 |
|---|---|---|
| 시작값 | `detect_bands`, `spectrum_bands` | IRF 봉우리 ±1.5 FWHM의 합에서 3–6 FWHM 뒤의 평균(같은 bin 수로 환산)을 뺀 스펙트럼의 봉우리 중, 가장 큰 것의 0.2 % 이상 두드러지고 반높이 폭이 FWHM 상한의 두 배 이하인 것. |
| 밴드 종류 | `band_kind` | 들뜸 ±5 nm면 `rayleigh`, 붉은 쪽으로 `RAMAN_MAX_CM1`(4000 cm⁻¹)까지면 `raman`, 그 밖(푸른 쪽, 또는 그보다 먼 곳)은 `instrument`. 상온에서 용매 C–H 선의 anti-Stokes Raman은 보이지 않을 만큼 약하므로 푸른 쪽 선은 분광기의 유령선 같은 장비 신호로 봄 |
| 종류 확인 | `known_raman_lines`, `excitation_check` | 용매 이름이 `KNOWN_RAMAN_CM1` 표에 있으면 Raman 밴드가 덮는 알려진 선(밴드 폭의 절반 + 50 cm⁻¹ 안)을 보고. 같은 용매의 다른 들뜸 항목이 데이터베이스에 있으면, 밴드가 같은 Raman shift 자리와 레이저에서 같은 nm 거리 자리 중 어디에 다시 나타나는지로 `raman`과 `instrument`를 가림(가까운 쪽이 max(8 nm, FWHM) 안이고 다른 쪽보다 두 배 이상 가까울 때) |
| 데이터베이스 항목 | `entry_from_fit` | 용매 이름, 들뜸 파장, 밴드마다 종류(들뜸 ±5 nm면 `rayleigh`), 중심, Raman shift(cm⁻¹), FWHM, 선 모양 지수, 측정한 선 모양(`line_dx`, `line_y`), IRF 봉우리 대비 시간 위치, 시간 폭과 그 IRF 대비 비율, 상대 진폭. 진폭이 0인 밴드는 저장하지 않음 |
| 저장 | `SolventDB` | JSON 파일 하나(`default_db_path`: 환경 변수 `TCSPC_SOLVENT_DB`, 없으면 프로그램 폴더의 `solvent_scatter_db.json`). 같은 용매 이름(대소문자 무시)과 들뜸 파장(0.5 nm 안)은 덮어씀. 읽을 수 없는 파일은 덮어쓰지 않음(`open_or_empty`) |
| 시료에 적용 | `bands_from_entry` | 같은 들뜸이면 저장된 중심 그대로, 다른 들뜸이면 Raman 밴드는 같은 shift 자리로, `instrument` 밴드는 레이저에서 같은 nm 거리로 이동. 종류가 저장되기 전의 항목에서 푸른 쪽 `raman`은 `instrument`로 읽음. 시간 폭은 저장된 비율 × 시료의 IRF FWHM(±10 % 안으로 자름) |
| 지도에서 빼기 | `TRESModel.set_scatter`, `scatter_model`, `subtract_background` | 밴드는 파일의 nm와 기록 시간으로 보관하고 다시 그릴 때마다 현재 격자에 계산. 본 화면 Solvent 묶음의 Remove scatter 체크박스가 `scatter_sub`를 켜고 끔. 처리 조건 줄(`_export_note`)에 제거한 밴드의 파장이 들어감 |

#### FFT 산란 지수

`scatter_index`는 시간축 FFT로 파장마다 펄스 모양으로 들어온 count(산란 지수)를 구한다. 산란의 FFT는 IRF의 FFT를 그대로 갖고, 발광은 1/f로 줄어든다. 그래서 고주파 대역에서는 발광 수명을 모르더라도, 같은 펄스로 시작하는 계단 응답과 느린 감쇠 하나(`_pulse_decays`, 창 길이의 1/4)의 조합이 어떤 긴 수명의 발광도 나타낸다.

| 항목 | 내용 |
|---|---|
| 모델 | 행마다 FFT 값 = a × 펄스 + c₁ × 계단 응답 + c₂ × 느린 감쇠 + 끝과 처음의 차이(FFT가 행을 주기로 보므로 생기는 1/(1 − e^(−iωΔt)) 항). a가 산란 지수(시간 전체 count) |
| 대역 | 아래 끝 1/(π τ_min)(2πf τ_min = 2, τ_min 기본 IRF FWHM), 위 끝은 IRF 스펙트럼이 0 주파수의 1 %로 떨어지는 곳. 쓸 주파수가 4개 미만이거나 펄스가 시간 범위 밖이면 `FitInputError` |
| 공유 변수 | 펄스의 시간 이동(IRF FWHM의 ±0.5배)과 폭(IRF FWHM × (1 ± `WIDTH_TOL`)). 격자로 찾고 한 번 더 좁혀 찾음. 발광 기저도 같은 펄스로 시작 |
| 가중 | Poisson 잡음은 한 행의 모든 주파수에서 그 행의 총 count만큼이므로 행마다 1/count. `amp_err`는 a의 1σ 잡음 |
| 쓰임 | 본 화면 FFT 보기의 표시와 밴드 라벨. 측정 IRF FWHM이 240–360 ps인 기록에서는 쓸 대역이 약 1–5 GHz뿐이라 약한 밴드는 `fit_scatter`보다 덜 빠지므로, 산란을 찾거나 빼는 데는 쓰지 않음(Scatter 창은 FFT를 쓰지 않음) |
| 섞임 | 발광이 펄스보다 δ만큼 늦거나 이르게 시작하면 그 발광의 약 δ/τ가 산란 지수에 섞임(시험 기록에서 4 ps, 2.5 ns: 0.16 %). 발광이 산란보다 수백 배 센 파장에서는 산란 지수가 산란을 가리키지 않음 |

FFT 보기(`viewer_fft.py`)의 Scatter index는 같은 원본 count(`E_counts`)의 IRF 봉우리 −3 ns ~ +10 ns(`INDEX_BEFORE_PS`, `INDEX_AFTER_PS`)에서 `scatter_index`를 구해 모델 상태마다 한 번 보관하고(`fft_scatter_index`), `spectrum_bands`로 찾은 밴드의 종류와 Raman shift를 FFT 지도에 적는다. cm-1 axis는 단면이 지도와 파장 축을 함께 쓰므로 축을 바꾸지 않고 단면 아래쪽 안에 shift 눈금을 그린다.

FFT 보기의 축 선택(`FFT_AXES`)을 `wavelength`로 바꾸면 같은 원본 count를 파장축으로 나눈다(`split_sharp`, k_c = `K_CUT`). 위 그림은 sharp 성분 지도(가로 파장, 세로 지연 시간, TRES map과 같은 축, 빨강·파랑 대칭 색, log면 0 근처만 선형인 symlog), 아래 그림은 한 지연 시간의 스펙트럼(회색)과 그 sharp 성분, 안쪽의 작은 그림은 그 스펙트럼의 FFT 진폭 |F(k)|(k_c 위를 칠함)다. 지연 시간은 지도 위 마우스를 따라가고 클릭하면 고정된다. 처음에는 sharp 성분이 가장 큰 지연 시간을 보인다. Scatter index도 켜면 산란 지수로 찾은 밴드의 종류와 shift를 지도 위에 적고, 지도 왼쪽 위 작은 그림에 밴드마다 파장축 FFT로 잰 시간 모양(`band_time_shapes`, S/N 10 이상)을 IRF와 함께 그리고 범례에 IRF와의 상관을 적는다. 차단은 1 − exp(−2(k/k_c)²)로, 그 보완이 스펙트럼의 Gaussian 흐림(σ = 1/(π k_c), 6.4 nm)이라 센 선 옆에 오목한 자리만 남고 스펙트럼 전체에 물결이 생기지 않는다.

#### 파장축 FFT

`scatter_lfft.py`는 한 지연 시간의 스펙트럼을 파장축으로 FFT한다(k, 1/nm). 시료 발광은 수십 nm 폭이라 k ≲ 1/폭(실측 FWHM 66 nm: k ≲ 0.05/nm)에만 있고, 폭 몇 nm의 산란선은 k ~ 1/폭까지 퍼진다(곡선 간격 2 nm면 k는 0.25/nm까지). 그래서 차단 k_c(`K_CUT`, 기본 0.05/nm) 위에는 산란선의 가장자리와 잡음만 남는다.

| 항목 | 내용 |
|---|---|
| 나누기 | `split_sharp`: 스펙트럼마다 양 끝을 잇는 직선을 빼고(FFT가 스펙트럼을 주기로 보므로) 1 − exp(−2(k/k_c)²)로 나눔(k_c에서 86 % 통과. 그 보완은 σ = 1/(π k_c)의 Gaussian 흐림이라 센 선 옆에 물결이 생기지 않음). smooth + sharp = 원래 지도. 가려진 곡선은 이웃 곡선 사이 직선으로 채워 계산하고 결과에서는 NaN |
| 시간 모양 | `band_time_shapes`: 지연 시간마다 k_c–최대 k에서 밴드 선 모양(`band_line`, 맞춘 중심)의 FFT를 스펙트럼의 FFT에 실수부·허수부 최소제곱으로 맞춤. 시간 모델 없이 밴드마다 bin별 count와 오차를 얻음. 게이트(t_ps − 3 FWHM부터 4 FWHM 또는 IRF가 봉우리의 1 %로 떨어지는 곳까지) 안에서 S/N, 맞춘 시간 모양(IRF 모양)과의 상관, FWHM 비, 봉우리 위치, t_ps + 2 FWHM 뒤 몫의 차(late)를 구함 |
| 실측(2026-12-09) | Rayleigh 시간 모양은 375·405 nm에서 IRF 모양과 상관 0.998–0.999, 485 nm에서는 0.91–0.95. 잰 모양으로 빼 보았을 때 전역 피팅보다 낫지 않아(−2.5~+0.6 %p, 485 nm는 11–15 %p 나쁨) 빼는 데는 쓰지 않음. 약한 Raman·instrument 선은 k_c 위 성분이 적어 S/N 2–54 |

Scatter 창의 피팅은 Global analysis 창처럼 작업 스레드에서 돌고(`_FitDialog`의 큐와 Stop), 결과는 데이터, 산란 모델, 차감 후 지도, 펄스 동안의 스펙트럼, 가장 센 밴드의 감쇠로 보여 준다. 펄스 동안의 스펙트럼 그림은 가로축을 파장과 Raman shift(cm⁻¹, 맞춘 Rayleigh 중심 기준) 사이에서 바꿀 수 있으며, 밴드마다 종류와 shift를 적는다. 보고서에는 밴드 종류, 알려진 용매 선, 다른 들뜸 항목과의 비교(`excitation_check`)가 나온다. 산란을 찾고 빼는 데에는 FFT를 쓰지 않는다(FFT 결과는 본 화면의 FFT 보기에서 본다). 피팅에 넘기는 지도는 이미 뺀 산란을 되돌린 값(`E + S_scatter`)이므로 제거를 켠 채 다시 맞춰도 같은 데이터를 본다.

#### Scatter 창의 Method λ-FFT line fit

Method를 `λ-FFT line fit (bands)`로 두면 global fit의 밴드·제약·발광 묶음에 더해 λ-FFT 묶음(k_c, 중심 이동 범위, 펄스 근처만)이 나온다(`dialogs/scatter_lfit.py`). Run fit은 먼저 global fit으로 밴드(중심, 폭, 선 모양)를 얻고, 이어서 `scatter_lfft.line_fit`을 돌린다.

| 단계 | 내용 |
|---|---|
| 맞춤 | 밴드 선 모양(`band_line`, 봉우리 1)과 지도를 같은 `split_sharp` 고역 필터에 통과시켜 a = lstsq(선의 sharp, 지도의 sharp)를 모든 지연 시간에 한 번에 풂. a(t)가 밴드마다 선 봉우리의 count(시간 모델 없음) |
| 중심 | 밴드마다 차례로, 두 번 돌며 ±1.5 nm(0.1 nm 간격) 안에서 sharp 잔차가 가장 작은 이동을 고름 |
| 빼기 | S = Σ 선 모양 × a(t). 펄스 근처(t − 3 IRF FWHM ~ max(t + 4 FWHM, 맞춘 시간 모양이 봉우리의 1 %로 떨어지는 곳)) 밖의 a는 0(체크박스 Only from을 켰을 때. 기본은 꺼짐: naphophen에서 IRF 꼬리 쪽 창 뒤에 Rayleigh count의 0.8 %, Raman의 2.2 %가 있어 창을 두면 남음). 체크박스 옆 시작·끝 칸(지도 시간축 ps, 기본 IRF 봉우리 −3 ~ +4 FWHM, t0를 옮기면 따라감)으로 구간을 직접 정하며, 함수에는 기록 시간 (lo, hi)로 넘김. free도 같은 체크를 따름. Apply는 밴드마다 선 모양(기록 nm, 0.2 nm 간격)과 a(t)를 `nmf_w`/`nmf_h` 항목(`source: "lfft"`, 종류는 rayleigh·raman·instrument 그대로)으로 저장하고 `scatter_model`이 `component_map`으로 다시 만듦. 데이터베이스 저장은 global fit 결과로만 |
| 보고서 | global fit 보고서 아래에 밴드마다 중심 이동, a(t)와 IRF 모양의 상관, 제거율(λ-FFT / global, `removal_quality`), 남은 sharp 성분(`sharp_left`: 발광 모델 없이 펄스 동안 선 자리의 고역 성분이 얼마나 남았는지, 100 % 넘으면 과다 제거) |
| Line shape free | `line_free`: line fit이 다듬은 중심에서 ±max(4 nm, 2 FWHM) 창 안에만 0 이상인 산란 x를 두고, 펄스 근처의 지연 시간마다 x의 sharp 성분이 지도의 sharp 성분(선 봉우리와 양옆의 음의 골)과 같도록 NNLS로 구함(2차 차분 벌점 mu = 0.01 × 고역 필터의 최대 특이값). 창 밖의 골이 x의 넓이를 정함. 선 모양 가정 없음. Apply는 밴드마다(가장 가까운 중심의 행) 지도 조각(`map_piece`: 기록 nm·ps, bin 폭)으로 저장하고 `scatter_model`이 `piece_map`(이웃 행 사이 직선 보간, bin 폭 비)으로 다시 만듦. 보고서는 fitted / free / global 세 방법을 나란히 |
| Raman 연동 | 체크박스 "Raman lines follow this map's Rayleigh time shape"(기본 켜짐, 입력칸 없음). `line_fit`의 `tie`(`TIE_KINDS` = raman): 같은 지도의 가장 센 Rayleigh 밴드 a_R(t)로 Raman a(t) = c × max(a_R, 0)^γ(t − Δt). c는 닫힌 식, Δt는 ±0.5 IRF FWHM(1/50 FWHM 또는 bin 간격), γ는 0.6–1(0.025 간격) 격자에서 높은 k 전체 잔차가 가장 작은 값(`_fit_c_dt`), 나머지 밴드를 다시 맞추며 두 번 돎. c ≤ 0이면 연동하지 않음. γ를 두는 이유: toluene 405 용매에서 Raman/Rayleigh count 비가 Rayleigh 봉우리에서 0.009, 옆에서 0.014–0.027로 Rayleigh 봉우리가 눌려 있고, a_R^0.85가 Raman을 남은 제곱합 0.33 %로 따름(그대로 0.94 %, Gaussian 흐림 0.60 %). free는 `tied`로 그 밴드 창을 스펙트럼 s ≥ 0 × 그 a(t) 하나로 두고 s를 모든 지연 시간에 한 번에 NNLS로 구함 |
| 경고 | 곡선 간격 3 nm 초과(`MAX_STEP_NM`), 중심이 이동 범위 끝에 닿음, a(t)가 펄스를 따르지 않음(상관 0.9 미만), 지도 밖 밴드는 빼고 맞춤 |
| 실측(2026-12-09) | 실제 toluene 405 산란 + 알려진 발광의 합성 지도: instrument 89 %, Rayleigh 88–92 %, Raman 74–83 % 복원, 발광 손실 0(global fit 77 / 91 / 38–81 %, NMF 48–83 / 87–94 / 0–53 %). 중심이 1 nm 어긋나면 다듬기 없이 66–79 %, 다듬으면 75–92 %. naphophen(2 nm 간격): 남은 sharp 성분 instrument 13 %, Rayleigh 8 %, Raman 27 %(global fit 20 / 14 / 147 %, Raman 과다 제거). Salophen(5 nm 간격)은 Raman a(t)가 IRF와 반대(상관 −0.99)로 실패. 선 옆에 폭 12 nm 이하의 발광 구조가 있으면 그것을 산란으로 잡음(폭 20 nm 이상은 문제 없음). free: 같은 합성 지도에서 Rayleigh 98.6 %, Raman 78–89 % 복원, 남은 sharp 성분 naphophen 2 / 1 / 34 %, toluene 2 / 1 / 5 %(fitted 13 / 8 / 27, 8 / 10 / 12 %), 뺀 스펙트럼이 0 아래로 내려가지 않음. 5 nm 간격에서는 free도 Rayleigh 1 %만 뺌. Raman 연동: toluene 산란을 이항 분할한 절반으로 맞추고 다른 절반과 비교(같은 기댓값)했을 때 Raman이 약할수록 이득(산란 ×0.1·발광 ×10: fitted 0.236 → 0.156, free 0.555 → 0.167; ×0.03: 0.418 → 0.252, 0.985 → 0.244), Raman이 셀 때는 0.007–0.015 나빠짐. 실측 sharp left는 연동하면 지연별 잡음을 빼지 않아 조금 높게 나옴(naphophen Raman 27 → 27 %, free 34 → 37 %). 선 옆 발광이 Raman보다 3000배 넘게 세면 발광의 고역 누출이 c·Δt·γ를 끌어감 선 중심의 1·2차 미분 항(지연 시간별 이동·폭)을 더하는 방법은 0–2 %p만 나아져 넣지 않음 |

#### Scatter 창의 Method NMF

Scatter 창 맨 위의 Method를 NMF로 두면 밴드·제약·발광 묶음 대신 NMF 묶음이 나오고(`dialogs/scatter_nmf.py`), Run fit이 `nmf.nmf_scatter`를 작업 스레드에서 돌린다. 순서는 사용자가 정한 파이프라인을 따른다.

| 단계 | 내용 |
|---|---|
| 전처리 | 맞춤 범위에서 IRF 봉우리 − 3 FWHM 앞의 지연 시간 평균을 파장마다 빼고 음수를 0으로(5개 미만이면 빼지 않음) |
| 성분 수 | 특이값(그림의 scree). k auto는 PCA 유의 성분 수(2–6) |
| NMF | Poisson(KL) 곱셈 갱신, 첫 시간 모양을 측정 IRF로 고정(선택), W의 elastic-net(`alpha_W`, `l1_ratio`, scikit-learn처럼 지연 시간 수로 곱함), 시작값 3개 중 deviance가 가장 작은 것 |
| 산란 고르기 | 시간 모양 FWHM ≤ 1.5 × IRF FWHM. Sharp lines only(기본)면 그 성분 스펙트럼에서 30 nm 이동 중앙값 위로 솟은 선(봉우리의 0.5 % 이상, 꼭대기가 그 아래 넓은 수준의 3배 이상 위)만 남김. 끄면 ±10 nm 안에 스펙트럼의 50 % 이상인 성분 전체 |
| 빼기 | 산란 S = Σ W_s H_s를 데이터에서 뺌(재구성 지도를 쓰지 않음). Apply는 성분마다 스펙트럼(기록 nm)과 시간 모양(기록 ps)을 `kind: "nmf"` 항목으로 `m.scatter`에 저장하고, `scatter_model`이 `component_map`으로 지금 격자에 다시 만듦(bin 폭 비로 count 보존) |
| 실측(2026-12-09) | 실제 toluene 산란 + 알려진 발광의 합성 지도에서 Rayleigh 87–94 %, Raman 42–55 %, instrument 49–83 % 복원, 발광 손실 0(global fit 91 %, 39–78 %, 77 %). Sharp lines only를 끄면 발광의 15–65 %가 함께 빠짐. naphophen 실측은 Rayleigh 97 % 제거(global fit 95 %), Raman·instrument 선은 못 찾음 |

#### PCA·NMF 보기

`pca.py`의 `tres_pca`는 화면 지도(`m.E`, 용매·산란·배경을 뺀 뒤)를 지연 시간이 관측, 파장이 변수인 행렬로 보고 평균 스펙트럼을 뺀 뒤 파장마다 측정 count(`E_counts`) 평균의 제곱근으로 나누어(Poisson 척도) SVD한다. 마스크한 파장과 NaN이 있는 지연 시간은 빠진다. 성분 스펙트럼(loading)은 길이 1, 가장 큰 값이 양수가 되게 부호를 맞춘다.

| 항목 | 내용 |
|---|---|
| 잡음 경계 | `noise_edge`: 칸마다 분산이 그 count(최소 1)인 Gaussian 잡음을 지도와 같이 나누고 평균을 빼서 SVD한 가장 큰 특이값(고정 seed, 2번 중 큰 값). 교과서 경계 √n_t + √n_w는 분산이 고르다고 보는데, 감쇠에서는 펄스 부근 칸의 잡음이 평균보다 훨씬 커서 실측 지도에서 실제 경계의 절반쯤으로 나와 모든 성분이 유의하게 보였다. 특이값이 `NOISE_MARGIN`(1.1) × 경계보다 크면 유의 성분 |
| 보기 | `viewer_pca.py`: FFT / PCA view의 축이 PCA면 FFT 지도 자리(`ax_fft`, 지도와 파장 축 공유)에 성분 스펙트럼(최대값으로 나눔, 설명량, 잡음 아래 성분은 점선)과 특이값 그림, 단면 자리에 따로 만든 `ax_psc`(시간 축)에 score. score의 시간 범위는 지도를 확대했으면 그 범위, 아니면 앞 두 성분이 중앙값에서 봉우리의 3 % 넘게 벗어나는 구간. 커서와 클릭은 없음 |
| Global analysis | 창의 Components 아래에 `pca_hint`(유의 성분 수, 산란과 IRF 어긋남도 성분으로 셈). 모델 상태마다 한 번 계산해 보관(`pca_result`) |
| NMF | `nmf.py`의 `tres_nmf`: 같은 화면 지도(음수는 0)를 Poisson deviance로 나눔. 성분 수는 NMF k 칸(auto = PCA 유의 성분 수, 2–5). 지연 시간은 1000개 이하가 되게 이웃끼리 더함(4 ps 전체 지도는 20 s 걸렸음). 해가 유일하지 않아(떨어진 Gaussian 스펙트럼 3개의 합성 지도에서 다른 스펙트럼이 같은 deviance 45,275, 정답 45,277) 시작값 4개를 모두 그리고, 가장 좋은 것과 스펙트럼 상관(`match`, 헝가리안 배정)과 deviance 차이를 적음 |
| 실측(2026-12-09) | 원본 지도에서 naphophen 4개, Salophen 4개, toluene 405 용매 7개, DMSO 375 용매 5개. 발광이 IRF 수준으로 빨라 첫 성분이 산란과 발광의 펄스를 함께 가져가므로 산란 분리에는 쓰지 않음 |

### 4.8 용매 데이터베이스와 Subtract solvent 창

순수 용매 측정은 프로그램 폴더의 `data_base/solvent/`에 둔다(`solvent_dir`, 환경 변수 `TCSPC_DATA_BASE`로 다른 곳 지정 가능). 레코드 하나는 측정 그대로의 `.phu` 사본과 같은 이름의 `.npz`(`fft_record`: 지도에 보이는 counts의 시간축 복소 FFT `time_fft`, 파장축 복소 FFT `wavelength_fft`, 두 축, 만들 때의 설정, 격자)로 이루어진다. Scatter 창의 밴드 데이터베이스 `solvent_scatter_db.json`도 `data_base/`에 두며, 프로그램 폴더에 예전 파일만 있으면 그것을 읽는다(`default_db_path`).

| 요소 | 담당 | 내용 |
|---|---|---|
| 레코드 찾기 | `scan` | 폴더의 `.phu`와 이번 실행에서 저장한 것(`SESSION`). 이름에서 용매(`solvent_of`)와 들뜸 파장(`excitation_of`, `..._ex405nm`)을 읽음 |
| 맞는 레코드 | `candidates` | 둘 다 이름에 들뜸 파장이 있으면 1 nm 안으로 같고, 격자가 시료와 같거나(`grid_matches`) 파장이 겹쳐 변환할 수 있는 것(`regrid` 표시, 목록에 `resampled`). 같은 격자가 먼저. 시료 파일 이름에 용매 이름이 든 것이 앞(예: `naphophen_toluene_ex405nm` → toluene). 격자는 `.npz`에서 읽고, 없으면 `.phu`를 한 번 읽어 기억 |
| Save solvent | `_SolventPanel.save_solvent`, `save_solvent` | Display 묶음의 버튼. 지금 열린 파일을 이름(기본은 파일 이름)을 물어 메모리(`SESSION`)에 두고, `.phu`를 폴더로 복사하고 `.npz`를 씀. 폴더에 쓰지 못하면 메모리에만 두고 이유를 알림 |
| 격자 맞추기 | `regrid_solvent`, `_SolventPanel._on_sample_grid` | 쓰기 직전에 용매를 시료 격자로 변환(`solvent_grid`). 시간: 누적 counts를 단조 3차 보간(PCHIP)으로 시료 bin 경계에서 읽어 차분, 시간 구간마다 counts 보존(해상도·bin 수가 달라도). 시료 기록이 더 길면 용매 배경(앞 10 ns, 기록의 1/5 이하) 비율로 채움. 파장: 이웃 두 곡선의 직선 보간(곡선은 그 파장의 세기), 범위 밖 곡선은 0. 첫 곡선이 IRF면 IRF끼리. 겹치는 파장이 없으면 거절. 변환한 레코드는 `regridded`(무엇을 바꿨는지)와 `grid_src`를 갖고, 상태 줄·창·내보내기 조건 줄에 resampled로 적음 |
| FFT 기록 | `ensure_fft` | 손으로 넣은 `.phu`처럼 `.npz`가 없는 레코드는 처음 쓸 때 시료의 설정으로 만든 모델(`solvent_model`)에서 씀 |

본 화면의 Solvent 묶음은 위아래 두 칸이다. 위 Subtract solvent 칸은 Load file... 버튼, Subtract solvent 체크박스, 레코드 목록, 상태 줄이고, 아래 Remove scatter 칸은 산란 제거 체크박스다(`_build_solvent_panel`). 파일을 열면 `_refresh_solvent_choices`가 맞는 레코드를 목록에 넣고, 하나 이상이면 체크박스를 켤 수 있게 하되 꺼 둔다. 체크하면 목록의 첫 레코드를 읽어 뺀다(`_take_first_choice`). 목록에서 다른 것을 고르면 그 레코드를 비율 1, 이동 0으로 쓴다(`_on_solvent_pick`). Load file...(`load_solvent_file`)은 다른 곳의 `.phu`를 `solvent_mismatch`로 검사해 받고, 목록에 `(file)`로 넣으며 차감은 끈다. 다른 파일을 열면 solvent는 넘어가지 않는다.

Subtract solvent 창(`SolventDialog`)은 파일 바의 Subtract solvent... 버튼(`open_solvent`)이나 Crop 창의 같은 버튼으로 연다. solvent가 아직 없으면 목록의 첫 레코드를 쓰고, 맞는 것이 없으면 안내만 한다.

```mermaid
flowchart TD
    N["파장 이동, 시간 이동, 비율: 슬라이더와 입력 칸"] --> D["_schedule: 60 ms 뒤 _update"]
    F["Fit all, Fit scale: fit_move_scale"] --> D
    D --> C["_compute: moved_solvent(S_block), 결과 = E_counts - 옮긴 solvent"]
    C --> M["TRES 지도 3개: 배경 구간 평균을 뺀 sample, solvent, 결과"]
    C --> T["FFT 지도 3개: time_spectrum 또는 wavelength_spectrum, 결과는 복소 차의 크기 또는 진폭 차"]
    C --> S["단면: 커서 파장의 decay, 커서 시각의 스펙트럼, 커서 주파수(k)의 FFT 단면"]
    A["Apply"] --> R["solvent_dwl_nm, solvent_dt_ps, solvent_scale, solvent_sub → rebuild → redraw"]
```

| 요소 | 담당 | 내용 |
|---|---|---|
| 옮기기 | `shift_time`, `shift_wavelength`, `moved_solvent` | 시간과 파장 모두 Fourier 위상(e^(-i2πfd))으로 옮겨 bin·곡선 간격의 일부도 그대로 옮김. 끝값으로 채우고 마지막 값에서 첫 값으로 이어지는 직선을 덧대어 반대쪽 끝이 감겨 들어오거나 울림이 생기지 않게 함. 간격이 고르지 않은 파장 격자는 직선 보간 |
| FFT | `time_spectrum`, `wavelength_spectrum` | 본 화면 FFT 보기와 같은 변환(평균 빼기·창·0 채우기 없음)의 복소값. 선형이므로 결과의 FFT = sample의 FFT − 옮긴 solvent의 FFT이고, 이것을 되돌리면 시간 영역에서 뺀 결과와 같음. "Amplitude difference"는 abs(F(sample)) − abs(F(solvent))를 보여 주며 되돌릴 수 없는 보기 전용 |
| 그리기 | `_draw_all`, `_update`, `_blocks` | 세 TRES 지도는 sample의 색 범위 하나, 세 FFT 지도도 하나로 그림. 그리는 행은 `MAX_ROWS`(500)개 이하로 묶어 평균하고, 시간축 FFT 지도는 `F_MAX_GHZ`(20 GHz)까지. 숫자가 바뀌면 이미지 데이터만 바꿔 다시 그림 |
| 맞춤 | `fit_move_scale` | 용매가 강한 곡선(봉우리가 최댓값의 10 % 이상, 양옆 한 곡선 포함)의 펄스 −2 ns ~ +6 ns에서 sample − 비율 × 옮긴 solvent의 제곱합을 최소화(`least_squares`). 시료의 발광도 함께 들어가므로 출발점 |
| 안내 | `residual_in_solvent`, `_update_info` | 결과에서 0 아래 bin의 비율, 용매가 강한 칸에서 남은 RMS(용매 RMS 대비), 본 화면에 반영됐는지 |
| 반영 | `apply` | 세 숫자를 본 모델에 쓰고 차감을 켠 뒤 `rebuild`, `redraw`, 다른 창에 알림. Close만 하면 본 화면은 그대로 |

## 5. FLIM 탭 파이프라인

### 5.1 데이터 흐름

```mermaid
flowchart LR
    F[".ptu 파일"] --> L["load_ptu_records"]
    L --> R["uint32 레코드 배열"]
    R --> C["process_records_cpu"]
    R --> G["process_records_gpu"]
    C --> H["hist 큐브 (x, y, dtime)"]
    G --> H
    H --> I["compute_intensity"]
    H --> T["compute_lifetime_map"]
    I --> D["FLIMViewer._draw_images"]
    T --> D
    H --> M["on_cursor_move: 픽셀 감쇠"]
```

| 단계 | 담당 | 입력 | 출력 |
|---|---|---|---|
| 레코드 읽기 | `load_ptu_records` | `.ptu` 경로 | 32비트 레코드 배열 (헤더가 있으면 건너뜀) |
| 큐브 생성 (CPU) | `process_records_cpu` | 레코드, `nx`, `ny`, `n_bins` | `hist[x, y, dtime]` |
| 큐브 생성 (GPU) | `process_records_gpu` | 같음 | 같음. 광자 좌표는 CPU에서 구하고 히스토그램 누적만 TensorFlow로 수행 |
| 강도 이미지 | `compute_intensity` | `hist` | 픽셀별 광자 수 |
| 수명 맵 | `compute_lifetime_map` | `hist` | 픽셀별 수명 값, 전체 피크 bin |
| 화면 | `FLIMViewer._draw_images`, `on_cursor_move` | 위 결과 | 강도 이미지, 수명 맵, 커서 픽셀의 dtime 히스토그램 |

레코드 해석은 상태 기계로 이루어진다. 레코드 하나는 채널(상위 4비트), dtime(12비트), nsync(16비트)로 나뉜다. 채널 1은 광자이고 채널 15는 마커이며, 마커 값에 따라 스캔 위치가 바뀐다. 상태 변수는 `x_pixel`, `y_line`, `direction`(스캔 방향), `line_active`(현재 라인이 시작되었는지) 네 개다.

| 레코드 | 조건 | 상태 변화 |
|---|---|---|
| 마커: 픽셀 클럭 (라인의 첫 클럭) | 채널 15, 마커 1, `line_active`가 꺼짐 | `line_active`를 켜고 x를 라인 시작점으로 설정 (정방향이면 0, 역방향이면 `nx - 1`) |
| 마커: 픽셀 클럭 (이후 클럭) | 채널 15, 마커 1, `line_active`가 켜짐 | x를 한 칸 이동 (정방향이면 증가, 역방향이면 감소) |
| 마커: 라인 끝 | 채널 15, 마커 2 | y를 한 줄 올리고, 스캔 방향을 반전하고, `line_active`를 끔 |
| 마커: 오버플로 | 채널 15, 마커 0 | 변화 없음 |
| 광자 | 채널 1 | x, y, dtime이 모두 큐브 범위 안이면 `hist[x, y, dtime]`에 1을 더함 |

### 5.2 FLIMViewer

`FLIMViewer`는 모델 클래스를 따로 두지 않고 결과 배열을 직접 속성으로 보관한다.

| 속성 | 내용 |
|---|---|
| `records`, `hist`, `intensity`, `lifetime`, `peak_bin` | 처리 결과 |
| `cur_nx`, `cur_ny`, `cur_nbins` | 다음 처리에 쓸 이미지 크기 (`on_apply_size`가 설정) |
| `use_gpu` | Use GPU 체크박스에 연결된 값 |
| `gpu_active` | 실제 처리에 GPU를 쓸지 여부 (`on_activate_gpu`가 `use_gpu`를 읽어 설정) |
| `_q`, `_worker` | 워커 스레드와 통신용 큐 |

화면은 왼쪽 설정 패널(연산 장치, 이미지 크기, 처리 요약)과 오른쪽 그림(강도 이미지 `ax_int`, 수명 맵 `ax_life`, 감쇠 히스토그램 `ax_hist`)으로 나뉜다.

## 6. 스레드 구조

Tk와 matplotlib 호출은 모두 메인 스레드에서만 일어난다. 오래 걸리는 계산은 워커 스레드에서 돌고, 결과는 `queue.Queue`에 넣은 뒤 메인 스레드가 `after()` 타이머로 주기적으로 꺼낸다.

```mermaid
sequenceDiagram
    participant U as 사용자
    participant M as 메인 스레드 (Tk)
    participant W as 워커 스레드
    U->>M: Process 또는 Run Fit 클릭
    M->>W: Thread 시작
    loop 계산 중
        W-->>M: 큐에 진행 메시지 (FLIM 처리만)
        M->>M: after() 폴링으로 큐 확인, 화면 갱신
    end
    W-->>M: 큐에 종료 메시지
    M->>M: 결과 저장 후 그림 다시 그리기
```

다이어그램은 아래 작업들에 공통인 골격이다. 워커에 넘기는 입력과 큐 메시지 종류는 작업마다 다르며 아래 표에 적었다.

| 작업 | 시작 지점 | 워커 함수 | 워커에 넘기는 입력 | 큐 메시지 | 폴링 | 중단 수단 |
|---|---|---|---|---|---|---|
| FLIM 레코드 처리 | `FLIMViewer.on_process` | `_process_worker` | 파일 경로 (워커가 직접 읽음) | `status`, `progress`, `error`, `done` | `_poll_queue`, 100 ms | 없음 |
| Global analysis 피팅 | `GlobalAnalysisDialog.run_fit` | `_worker` | 피팅 구간으로 자르고 마스크된 파장을 뺀 `E`, `times`의 사본과 피팅 설정 | `done`, `stopped`, `error` | `_poll_queue`, 150 ms | `_stop` 이벤트. 목적 함수가 `stop_check`를 확인하고 `GlobalAnalysisStopped`를 던짐 |
| Kinetics 피팅 | `KineticsDialog.run_fit` | `_worker` | 피팅 구간의 시간과 곡선 사본, 피팅 설정, 결과 표시에 쓸 값(전체 곡선, 파장, 보고서 항목), 작업 번호 `_job` | `done`, `stopped`, `error` | `_poll_queue`, 100 ms | 실행마다 만드는 `_stop` 이벤트. 목적 함수가 `stop_check`를 확인하고 `FitStopped`를 던짐. Stop 버튼, Reset, 창 닫기가 신호를 보내고, 피팅 중 파장을 바꾸면 `_job`이 달라져 결과를 표시하지 않음 |
| 파일 읽기 (Open 버튼) | `TRESViewer.load_async` | `read_phu` | 파일 경로 | 큐 없음. 스레드가 끝났는지를 확인 | `load_async` 안의 `poll`, 50 ms | 없음. 읽는 동안 Open, 내보내기, 그림 저장을 받지 않음 |
| GPU 감지 | `start_gpu_detection` | `detect_gpu` | 없음 | 큐 없음. `_GPU_DONE` 이벤트로 완료 표시 | `FLIMViewer._poll_gpu`, 200 ms | 없음 |

`.opju` 쓰기는 opju dataset info 창의 워커 스레드에서 실행된다(`OpjuDatasetDialog._start`, 80 ms마다 `_poll`). 워커는 임시 저장의 사본(`snapshot`)만 읽으므로 그동안 새 파일을 열거나 다시 내보내도 된다. 도는 동안 창은 닫히지 않는다. 명령줄 인자로 받은 파일과 `load`는 스레드 없이 바로 읽는다.

이와 별도로 `FreezeLog`가 감시 스레드 하나를 둔다. 메인 스레드는 `_beat`에서 0.5초마다 시각을 적고, 감시 스레드(`_watch`)는 그 시각이 `LIMIT_S`(5초) 넘게 갱신되지 않으면 `sys._current_frames`로 모든 스레드의 호출 스택을 읽어 로그에 쓴다. 감시 스레드는 Tk를 건드리지 않는다.

| 기록 | 쓰는 쪽 | 조건 |
|---|---|---|
| 멈춘 위치 | `_watch` (감시 스레드) | 콜백 실행 중 메인 루프가 `LIMIT_S` 넘게 조용함. 콜백 없이 Tk 자체 루프에 있을 때는 `IDLE_S`(30초)부터. 한 번의 멈춤에 한 번 |
| 복귀 | `_beat` (메인 스레드) | 기록된 멈춤 뒤 메인 루프가 다시 돎 |
| 콜백 예외 | `_callback_error` (`report_callback_exception`으로 등록) | Tk 콜백에서 예외 발생 |
| 인터프리터 덤프 | `faulthandler` | 메인 루프가 `HARD_S`(60초) 조용함. `_beat`가 매번 다시 예약 |

로그 파일(`TCSPC_analysis_freeze.log`)은 `_open`이 `user_dir`이 돌려주는 폴더(소스에서 실행하면 프로그램 폴더, exe로 실행하면 문서 폴더 아래의 TCSPC_analysis. 내보내기의 기본 Data 폴더도 이 아래)에 열고, 쓸 수 없으면 `%LOCALAPPDATA%\TCSPC_analysis`에 연다. `write`는 사용자 홈 폴더 경로를 `~`로 바꿔 적는다. `_callback_error`는 콘솔이 있으면 예외를 콘솔에도 출력한다.

## 7. 외부 의존성

필수 패키지만 각 모듈의 최상단에서 import한다. 선택 패키지는 아래 표의 시점에 함수 안에서 로드하므로, 설치되어 있지 않아도 나머지 기능은 동작한다.

| 패키지 | 구분 | 로드 시점 | 로드 위치 | 쓰이는 기능 |
|---|---|---|---|---|
| numpy | 필수 | 시작 시 | 모듈 최상단 | 전체 |
| matplotlib | 필수 | 시작 시 | 모듈 최상단 | 모든 그림 |
| tkinter | 필수 | 시작 시 | 모듈 최상단 | 모든 창과 위젯 |
| scipy | 선택 | 첫 피팅 실행 시 | `_ensure_scipy`, `fit_scatter`, `detect_bands` | Kinetics, Global analysis, Scatter |
| tensorflow | 선택 | FLIM 탭 생성 직후 백그라운드에서 | `detect_gpu` | FLIM GPU 가속 |
| comtypes | 선택 | `.opju` 저장 시 | `load_comtypes` | `.opju` 내보내기 (Origin 2018 이상 설치 필요) |

표준 라이브러리는 `struct`(바이너리 파싱), `threading`과 `queue`(워커 스레드), `os`, `shutil`, `tempfile`, `csv`(파일 경로, `.opju`용 임시 저장), `subprocess`(실행 중인 Origin 확인), `warnings`, `faulthandler`와 `traceback`(멈춤 기록)을 쓴다.

## 8. 코드 출처

이 프로그램은 같은 폴더에 있는 세 프로그램에서 필요한 부분을 옮겨 와 합친 것이다. 원본 폴더를 import하지 않으므로 `tcspc_analysis/` 패키지만으로 실행된다.

| 원본 | 옮겨 온 위치 | 옮겨 온 내용 |
|---|---|---|
| `FLIM_Post_Process/flim_viewer.py` | `flim.py` | T3 레코드 처리 함수와 `FLIMViewer` |
| `TA_Analyzer_rev5/ta_core.py` | `fitting.py` | IRF 컨볼루션 모델, `fit_single_trace`, `fit_global_analysis`, `compute_eads_from_dads` |
| `TA_Analyzer_rev5/ta_opju_export.py`, `add_function/ta_opju_builder.py` | `opju_export.py`, `opju_builder.py` | CSV 임시 저장, opju dataset info 창, Origin COM으로 새 프로젝트 만들기(시트·라벨·결측값·검증·그래프) |

## 9. 진입점

`main`은 `app.py`에 있고 `__main__.py`와 `run_tcspc_analysis.py`가 부른다. 하는 일은 다음 순서로 끝난다.

| 순서 | 동작 |
|---|---|
| 1 | `dpi_aware`로 화면 배율을 직접 처리한다고 선언. 명령줄에서 경로를 읽고 파일이 있는지 확인(`.ptu`면 FLIM 탭에 넘김) |
| 2 | `tk.Tk` 창을 만들고 `apply_theme`로 테마 적용 |
| 3 | `ttk.Notebook`에 탭 프레임 두 개 추가 |
| 4 | `FreezeLog`를 만들어 로그 파일을 열고 감시 시작 |
| 5 | 첫 탭에 `TRESViewer`를 만들고 경로가 있으면 바로 로드 |
| 6 | 둘째 탭에 `FLIMViewer`를 만듦 (이때 GPU 감지 스레드 시작) |
| 7 | `mainloop` 진입. 창이 닫히면 `FreezeLog.close` |
