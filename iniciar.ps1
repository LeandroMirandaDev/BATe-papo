# Abre a BATe-papo. O app sobe a API sozinho usando o .venv desta pasta.
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Ambiente nao encontrado. Rode instalar.bat primeiro." -ForegroundColor Red; Read-Host "Enter para sair"; exit 1
}
if (-not (Select-String -Path ".env" -Pattern "^ANTHROPIC_API_KEY=.+" -Quiet -ErrorAction SilentlyContinue)) {
    Write-Host "Aviso: sem ANTHROPIC_API_KEY no .env; o app vai funcionar com os textos padrao (sem IA)." -ForegroundColor Yellow
}
Push-Location desktop
npm start
Pop-Location
