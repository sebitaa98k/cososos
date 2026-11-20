# Pruebas que necesitan DOS teléfonos: el del conductor (A) y el del apoderado (B).
#
# Uso (desde esta carpeta, con los dos teléfonos conectados por USB):
#   .\correr_dos_telefonos.ps1 qr     -> escaneo del QR de Tomás (necesita que acerques los teléfonos)
#   .\correr_dos_telefonos.ps1 push   -> notificación al apoderado con la app cerrada (100% automática)
#
# Las evidencias quedan en evidencias\05_qr\ o evidencias\06_push\, en una carpeta por ejecución.

param([Parameter(Mandatory = $true)][ValidateSet('qr', 'push')][string]$Prueba)

# Número de cada teléfono (el que muestra "adb devices").
$A = 'AGRY6R3C22009197'   # HONOR CRT-NX3 -> conductor
$B = 'R58M735E9GK'        # Samsung A70 (SM-A705MN) -> apoderado

$aqui = $PSScriptRoot
$python = Join-Path $aqui '..\..\.venv\Scripts\python.exe'
$backend = Join-Path $aqui '..\..\backend'
$fecha = Get-Date -Format 'yyyy-MM-dd_HHmm'
$carpeta = if ($Prueba -eq 'qr') { '05_qr\13_qr' } else { '06_push\14_push' }
$destino = Join-Path $aqui "..\evidencias\${carpeta}_$fecha"
New-Item -ItemType Directory -Force -Path "$destino\detalle" | Out-Null

function Preparar-Ruta {
    # Deja la ruta de conductor1 sin iniciar y con el simulador activo (como lo haría el administrador).
    $preparar = (Join-Path $aqui 'gps_preparar_ruta.py').Replace('\', '/')
    Push-Location $backend
    & $python manage.py shell -c "exec(open(r'$preparar', encoding='utf-8').read())" 2>$null |
        Where-Object { $_ -notmatch 'objects imported' }
    Pop-Location
}

function Comando-Maestro($telefono, $archivo, $nombre) {
    $temporal = Join-Path $env:TEMP "maestro_${nombre}_$fecha"
    return @{
        Temporal = $temporal
        Linea    = "maestro --device $telefono test --no-ansi --test-output-dir `"$temporal`" `"$(Join-Path $aqui $archivo)`""
    }
}

function Guardar-Evidencias($temporal, $nombre) {
    # Las capturas van arriba de la carpeta de evidencias; los registros de Maestro, a "detalle\<flujo>".
    Get-ChildItem -Path $temporal -Recurse -Filter *.png -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq 'takeScreenshot' } | Move-Item -Destination $destino -Force
    $flujo = Get-ChildItem -Path $temporal -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq $nombre } | Select-Object -First 1
    if ($flujo) { Move-Item -Path $flujo.FullName -Destination "$destino\detalle\$nombre" -Force }
    Remove-Item -Recurse -Force $temporal -ErrorAction SilentlyContinue | Out-Null
}

function Correr($telefono, $archivo) {
    $nombre = [IO.Path]::GetFileNameWithoutExtension($archivo)
    $c = Comando-Maestro $telefono $archivo $nombre
    Write-Host "`n--- $archivo en $telefono ---" -ForegroundColor Cyan
    # Out-Host: la salida de Maestro va a la pantalla y NO al valor que devuelve la función
    # (si no, la función devolvía texto + $ok, y PowerShell lo tomaba como "verdadero" aunque fallara).
    cmd /c "chcp 65001 >nul & $($c.Linea)" | Out-Host
    $ok = ($LASTEXITCODE -eq 0)
    Guardar-Evidencias $c.Temporal $nombre
    return $ok
}

# Mantiene las pantallas encendidas mientras estén conectadas por USB (para que el QR no se apague).
adb -s $A shell svc power stayon usb | Out-Null
adb -s $B shell svc power stayon usb | Out-Null

$resultado = @()

if ($Prueba -eq 'qr') {
    Preparar-Ruta
    # El apoderado (B) abre el QR en segundo plano, mientras el conductor (A) lleva el furgón a la casa de Tomás.
    $ap = Comando-Maestro $B '13_qr_apoderado.yaml' '13_qr_apoderado'
    $proceso = Start-Process -FilePath 'cmd.exe' -ArgumentList "/c chcp 65001 >nul & $($ap.Linea) > `"$destino\detalle\apoderado_salida.txt`" 2>&1" `
        -WindowStyle Hidden -PassThru
    $null = $proceso.Handle   # para poder leer el código de salida al final

    Write-Host "`n>>> Cuando el teléfono A (conductor) abra la CÁMARA, acércalo a la pantalla del teléfono B (QR de Tomás)." -ForegroundColor Yellow
    Write-Host ">>> Después de '¡Registro Confirmado!', acércalo OTRA VEZ al mismo QR (debe rechazarlo)." -ForegroundColor Yellow
    $okConductor = Correr $A '13_qr_conductor.yaml'

    $proceso.WaitForExit()
    $okApoderado = ($proceso.ExitCode -eq 0)
    Guardar-Evidencias $ap.Temporal '13_qr_apoderado'
    $resultado += [pscustomobject]@{ Telefono = 'B apoderado'; Paso = 'Mostrar el QR de Tomás'; Resultado = $(if ($okApoderado) { 'APROBADA' } else { 'FALLO' }) }
    $resultado += [pscustomobject]@{ Telefono = 'A conductor'; Paso = 'Escanear (válido y repetido)'; Resultado = $(if ($okConductor) { 'APROBADA' } else { 'FALLO' }) }
}
else {
    Preparar-Ruta
    # Limpia las notificaciones viejas del apoderado para no confundirlas con la nueva.
    adb -s $B shell cmd notification cancel_all 2>$null | Out-Null
    $okPreparar = Correr $B '14_push_apoderado_preparar.yaml'
    $okConductor = Correr $A '14_push_conductor.yaml'

    # Verificación automática: el PC le pregunta al teléfono B qué notificaciones tiene.
    Start-Sleep -Seconds 8
    # adb entrega UTF-8; sin esto PowerShell rompe las tildes ("present├│") y la búsqueda falla.
    $codificacionAnterior = [Console]::OutputEncoding
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $notificaciones = adb -s $B shell dumpsys notification --noredact
    [Console]::OutputEncoding = $codificacionAnterior
    $notificaciones | Out-File -Encoding utf8 "$destino\detalle\notificaciones_telefono_B.txt"
    # Se busca un trozo sin tildes, por si acaso la codificación vuelve a fallar.
    $llego = ($notificaciones | Select-String 'pkg=cl.capstone.rutas' -Quiet) -and
             ($notificaciones | Select-String 'al furg' -Quiet)
    "Notificación de Rutas Seguras con el texto 'No se presentó al furgón' en el teléfono B: $(if ($llego) { 'SÍ' } else { 'NO' })" |
        Out-File -Encoding utf8 "$destino\push_resumen.txt"

    $okVerificar = Correr $B '14_push_apoderado_verificar.yaml'
    $resultado += [pscustomobject]@{ Telefono = 'B apoderado'; Paso = 'Iniciar sesión y cerrar la app'; Resultado = $(if ($okPreparar) { 'APROBADA' } else { 'FALLO' }) }
    $resultado += [pscustomobject]@{ Telefono = 'A conductor'; Paso = 'Marcar a Tomás ausente'; Resultado = $(if ($okConductor) { 'APROBADA' } else { 'FALLO' }) }
    $resultado += [pscustomobject]@{ Telefono = 'B (adb)'; Paso = 'Notificación registrada en el teléfono'; Resultado = $(if ($llego) { 'APROBADA' } else { 'FALLO' }) }
    $resultado += [pscustomobject]@{ Telefono = 'B apoderado'; Paso = 'Notificación visible en la barra'; Resultado = $(if ($okVerificar) { 'APROBADA' } else { 'FALLO' }) }
}

adb -s $A shell svc power stayon false | Out-Null
adb -s $B shell svc power stayon false | Out-Null

Write-Host "`n===== RESUMEN ($Prueba) =====" -ForegroundColor Yellow
$resultado | Format-Table -AutoSize
Write-Host "Evidencias: $destino"
