@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python -m unittest -v test_accounts verify test_v4 test_v5 test_v6 test_v7 test_v8 test_v81 test_v82 test_v9 test_v91 test_v92 test_v93 test_v931 test_v10 test_v101 test_v102 test_v11 test_v111 test_v112 test_v113 test_v114 test_v115 test_v116 test_v117) else (py -3 -m unittest -v test_accounts verify test_v4 test_v5 test_v6 test_v7 test_v8 test_v81 test_v82 test_v9 test_v91 test_v92 test_v93 test_v931 test_v10 test_v101 test_v102 test_v11 test_v111 test_v112 test_v113 test_v114 test_v115 test_v116 test_v117)
pause
