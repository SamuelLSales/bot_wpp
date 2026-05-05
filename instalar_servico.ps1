# instalar_servico.ps1
# Execute como Administrador para registrar o bot no Task Scheduler do Windows
# Ele iniciará automaticamente ao ligar o computador (sem precisar fazer login)

$BotDir   = "C:\Users\samue\bot_wpp"
$BatFile  = "$BotDir\iniciar_bot.bat"
$TaskName = "BotWPP_MT5"

# Remove tarefa antiga se existir
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue

$action  = New-ScheduledTaskAction -Execute $BatFile -WorkingDirectory $BotDir
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action   $action `
    -Trigger  $trigger `
    -Settings $settings `
    -RunLevel Highest `
    -Description "Bot WhatsApp -> MT5 - Inicia automaticamente ao fazer login"

Write-Host ""
Write-Host "✅ Tarefa '$TaskName' registrada com sucesso!"
Write-Host "   O bot iniciará automaticamente ao fazer login no Windows."
Write-Host ""
Write-Host "Para iniciar agora sem reiniciar:"
Write-Host "   Start-ScheduledTask -TaskName '$TaskName'"
