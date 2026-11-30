@echo off
cd /d "C:\Users\Administrator.USER-20260705OC\WorkBuddy\2026-11-29-17-03-13\TypographyCollageStudio"
"C:\Users\Administrator.USER-20260705OC\WorkBuddy\2026-11-29-17-03-13\TypographyCollageStudio\.venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
