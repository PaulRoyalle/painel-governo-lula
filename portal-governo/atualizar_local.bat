@echo off
REM Plano B: roda a coleta no seu PC e envia para o GitHub.
REM Use se o GitHub Actions for bloqueado por alguma fonte. Agende no Agendador de Tarefas do Windows.
cd /d "%~dp0"
git pull --quiet
python coletar.py >> coleta.log 2>&1
git add site/dados.json site/noticias.json
git diff --cached --quiet || git commit -m "Dados atualizados (PC)" && git push
