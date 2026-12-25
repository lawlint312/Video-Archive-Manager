@echo off
setlocal
title Video Archive Manager - stop

echo.
echo   Stopping Video Archive Manager...
echo.

call :kill 8301 server
REM 443 only when it is Caddy: on someone else's PC it can be anything else
call :kill 443 "caddy (https)" caddy.exe
REM 5173 only exists while start-dev.bat is running; harmless otherwise.
call :kill 5173 "vite (dev)"

REM the launcher's console windows, if they are still sitting there.
REM cmd.exe only: by title alone this closed ANY window whose title starts
REM with VAM - a browser tab, an Explorer window, an app working on VAM.
taskkill /f /fi "IMAGENAME eq cmd.exe" /fi "WINDOWTITLE eq VAM*" >nul 2>&1

echo.
echo   done.
ping -n 4 127.0.0.1 >nul
exit /b 0

REM ---- helper: kill whatever listens on port %1 ------------------------
REM      (%3, if given: only when that process is this program)
:kill
set FOUND=0
for /f "tokens=5" %%p in ('netstat -ano -p tcp ^| findstr /c:":%1 " ^| findstr /c:"LISTENING"') do (
    call :killpid %%p %1 %2 %3
)
if "%FOUND%"=="0" echo   [--]  %2  was not running  ^(port %1^)
exit /b 0

:killpid
REM no ( ) blocks here: the name in %3 has parentheses of its own
set FOUND=1
if "%~4"=="" goto :killnow
tasklist /fi "PID eq %1" /fo csv /nh | findstr /i /c:"\"%~4\"" >nul && goto :killnow
echo   [--]  %~3  port %2 is used by another program, left alone
exit /b 0
:killnow
taskkill /f /t /pid %1 >nul 2>&1
echo   [ok]  %~3  stopped  ^(port %2, pid %1^)
exit /b 0
