@echo off
chcp 65001 >nul
title Minanfarm PC Helper
if not exist "%~dp0helper.ps1" (
  echo.
  echo   압축을 먼저 풀어 주세요. 받은 파일을 오른쪽 클릭하고 "압축 풀기"를 누르세요.
  echo.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0helper.ps1" -Uninstall
echo.
pause
