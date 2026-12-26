@echo off
setlocal
set "framework=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319"
set "destination=%~dp0Alam Voice Studio.exe"
if not "%~1"=="" set "destination=%~1"
"%framework%\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ ^
  "/out:%destination%" "/resource:%~dp0Studio.xaml,Studio.xaml" ^
  "/reference:%framework%\WPF\PresentationFramework.dll" ^
  "/reference:%framework%\WPF\PresentationCore.dll" ^
  "/reference:%framework%\WPF\WindowsBase.dll" ^
  "/reference:%framework%\System.Xaml.dll" ^
  "/reference:%framework%\System.Web.Extensions.dll" "%~dp0Studio.cs"
