@echo off
setlocal enabledelayedexpansion
chcp 65001 > nul
title DAEWOO E^&C 건축구조 기술지원 통합 플랫폼
echo ============================================================
echo   DAEWOO E^&C 건축구조 기술지원 통합 플랫폼 (사내 공유 서버)
echo ============================================================
echo.
echo [사내 공용 접속 주소]
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set "ip=%%a"
    set "ip=!ip: =!"
    if not "!ip!"=="" (
        echo   -^> http://!ip!:8501
    )
)
echo   -^> http://localhost:8501 (로컬 접속)
echo.
echo [보안 설정 안내]
echo   * 공용 접근 코드 변경 : 환경변수 APP_ACCESS_CODE 설정
echo   * 담당자 보안코드 변경: 환경변수 ADMIN_PRECISION_CODE 설정
echo.
echo ※ 다른 PC에서 접속이 안 될 경우 Windows 방화벽에서 8501 포트(인바운드)를 허용해 주세요.
echo ============================================================
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -m streamlit run "%~dp0app.py" --server.address 0.0.0.0 --server.port 8501 --server.maxUploadSize 200
) else (
    python -m streamlit run "%~dp0app.py" --server.address 0.0.0.0 --server.port 8501 --server.maxUploadSize 200
)
pause
