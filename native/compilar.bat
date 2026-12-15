@echo off
rem Compila o gerador de quadros (rl_framegen.dll) e a janela de teste.
rem Precisa das "Ferramentas de Build do Visual Studio 2022" com a carga "Desenvolvimento para desktop com C++".
setlocal
cd /d "%~dp0"
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (echo Visual Studio Build Tools nao encontrado. & exit /b 1)
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR (echo Compilador C++ nao encontrado. & exit /b 1)
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1

if not exist obj mkdir obj
for %%s in (CS_LumaCor CS_LumaReduz CS_Fluxo CS_Propaga CS_Filtro) do (
  fxc /nologo /O3 /T cs_5_0 /E %%s /Vn g_%%s /Fh obj\%%s.h shaders.hlsl >nul || exit /b 1
)
fxc /nologo /O3 /T vs_5_0 /E VS_Tela /Vn g_VS_Tela /Fh obj\VS_Tela.h shaders.hlsl >nul || exit /b 1
for %%s in (PS_Copia PS_Mistura PS_Movimento PS_Nitidez PS_Escala PS_Recorte PS_Cursor) do (
  fxc /nologo /O3 %RL_FXC% /T ps_5_0 /E %%s /Vn g_%%s /Fh obj\%%s.h shaders.hlsl >nul || exit /b 1
)

rem AMD FSR 1 (ampliacao e nitidez) e NVIDIA Image Scaling (ampliacao e so nitidez), ambos MIT
for %%s in (PS_Easu PS_Rcas) do (
  fxc /nologo /O3 /T ps_5_0 /E %%s /Vn g_%%s /Fh obj\%%s.h fsr.hlsl >nul || exit /b 1
)
fxc /nologo /O3 /T cs_5_0 /D NIS_SCALER=1 /E main /Vn g_CS_Nis /Fh obj\CS_Nis.h terceiros\nis\NIS_Main.hlsl >nul || exit /b 1
fxc /nologo /O3 /T cs_5_0 /D NIS_SCALER=0 /E main /Vn g_CS_NisNitidez /Fh obj\CS_NisNitidez.h terceiros\nis\NIS_Main.hlsl >nul || exit /b 1

rem /MT: a DLL nao depende do "Visual C++ Redistributable" no PC do usuario
set "OPC=/nologo /std:c++20 /O2 /MT /EHsc /W4 /utf-8 /DUNICODE /D_UNICODE /DNOMINMAX /DWIN32_LEAN_AND_MEAN /guard:cf /Iobj /Foobj\"
cl %OPC% /LD rl_framegen.cpp /Fe:..\rl_framegen.dll /link /guard:cf /DYNAMICBASE /NXCOMPAT /IMPLIB:obj\rl_framegen.lib || exit /b 1
cl %OPC% teste\janela_teste.cpp /Fe:teste\janela_teste.exe /link /SUBSYSTEM:WINDOWS || exit /b 1
echo OK: rl_framegen.dll e teste\janela_teste.exe
