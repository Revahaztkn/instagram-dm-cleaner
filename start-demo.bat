@echo off
rem Örnek sohbetlerle dener, Instagram'a bağlanmaz. / Uses sample chats, never contacts Instagram.
set IDC_DEMO=1
if not defined IDC_PORT set IDC_PORT=8766
call "%~dp0start.bat"
