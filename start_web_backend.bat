@echo off
cd /d "%~dp0"
echo === SinoRus TradeLite Unified Web + Mobile API (sinorus_tradelite_web) ===
echo Web Portal:  http://127.0.0.1:8000/
echo Mobile API:  http://0.0.0.0:8000/api/v1/ (LAN: http://192.168.0.108:8000/api/v1/)
.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
pause
