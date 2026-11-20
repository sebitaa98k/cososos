# Corre las pruebas de Maestro y guarda las evidencias en pruebas_uso\evidencias\.
#
# Uso (desde esta carpeta):
#   .\correr.ps1                          -> corre todas las pruebas, una tras otra
#   .\correr.ps1 01_login_apoderado.yaml  -> corre solo esa prueba
#
# Cada ejecución queda en evidencias\<carpeta de la prueba>\<fecha_hora>\, con las capturas,
# los registros y, si algo falla, la foto del paso que falló.

param([string]$Prueba)

# Carpeta de evidencias de cada prueba.
$carpetas = @{
    '01_login_apoderado.yaml' = '02_login'
    '02_login_conductor.yaml' = '02_login'
    '03_login_delegado.yaml'  = '02_login'
    '04_login_incorrecto.yaml' = '02_login'
    '05_sin_conexion.yaml'    = '07_sin_conexion'
    '06_ubicacion_denegada.yaml'     = '03_permisos'
    '07_ubicacion_permitida.yaml'    = '03_permisos'
    '08_quitar_permiso_en_ruta.yaml' = '03_permisos'
    '09_camara_denegada.yaml'        = '03_permisos'
    '10_ausente_sin_ubicacion.yaml'  = '03_permisos'
    '11_gps_apagado.yaml'            = '03_permisos'
    '12_gps_simulador.yaml'          = '04_gps'
}

# Python del proyecto y backend, para preparar datos y vigilar el servidor durante la prueba de GPS.
$python = Join-Path $PSScriptRoot '..\..\.venv\Scripts\python.exe'
$backend = Join-Path $PSScriptRoot '..\..\backend'

# Comandos de adb que se ejecutan antes y después de una prueba (cosas que Maestro no puede hacer).
$antes = @{
    '11_gps_apagado.yaml' = 'shell cmd location set-location-enabled false'
}
$despues = @{
    '11_gps_apagado.yaml' = 'shell cmd location set-location-enabled true'
}

$aqui = $PSScriptRoot
$evidencias = Join-Path $aqui '..\evidencias'
$pruebas = if ($Prueba) { @($Prueba) } else { $carpetas.Keys | Sort-Object }
$resumen = @()

foreach ($archivo in $pruebas) {
    if (-not (Test-Path (Join-Path $aqui $archivo))) {
        Write-Host "No existe la prueba $archivo" -ForegroundColor Red
        continue
    }
    $carpeta = if ($carpetas.ContainsKey($archivo)) { $carpetas[$archivo] } else { 'otras' }
    $nombre = [IO.Path]::GetFileNameWithoutExtension($archivo)
    $fecha = Get-Date -Format 'yyyy-MM-dd_HHmm'
    # Una carpeta por ejecución, con el nombre de la prueba: evidencias\02_login\01_login_apoderado_2026-11-18_1208\
    $destino = Join-Path $evidencias "$carpeta\${nombre}_$fecha"
    $temporal = Join-Path $env:TEMP "maestro_${nombre}_$fecha"
    New-Item -ItemType Directory -Force -Path "$destino\detalle" | Out-Null

    Write-Host "`n=== $archivo -> $destino ===" -ForegroundColor Cyan
    if ($antes.ContainsKey($archivo)) {
        Write-Host "adb $($antes[$archivo])" -ForegroundColor DarkGray
        & adb $antes[$archivo].Split(' ') | Out-Null
    }
    $vigilante = $null
    if ($archivo -eq '12_gps_simulador.yaml') {
        # Deja la ruta lista (sin iniciar y con el simulador activo), como lo haría el administrador.
        $preparar = (Join-Path $aqui 'gps_preparar_ruta.py').Replace('\', '/')
        Push-Location $backend
        & $python manage.py shell -c "exec(open(r'$preparar', encoding='utf-8').read())" 2>$null | Where-Object { $_ -notmatch 'objects imported' }
        Pop-Location
        # En paralelo, registra cada 2 s la posición del furgón que recibe el servidor.
        $vigilante = Start-Process -FilePath $python -ArgumentList "`"$(Join-Path $aqui 'gps_vigilar.py')`" `"$destino`"" `
            -NoNewWindow -PassThru -RedirectStandardOutput "$destino\gps_vigilante_salida.txt"
    }

    maestro test --no-ansi --test-output-dir "$temporal" (Join-Path $aqui $archivo)
    $estado = if ($LASTEXITCODE -eq 0) { 'APROBADA' } else { 'FALLO' }

    if ($vigilante) {
        New-Item -ItemType File -Force -Path "$destino\detener" | Out-Null
        $vigilante.WaitForExit(30000) | Out-Null
        Remove-Item "$destino\detener" -ErrorAction SilentlyContinue
        Write-Host "`n--- Posición del furgón en el servidor ---" -ForegroundColor Cyan
        Get-Content "$destino\gps_resumen.txt" -ErrorAction SilentlyContinue
        # Se lee el resultado del resumen (el código de salida de Start-Process no siempre llega).
        if (-not (Select-String -Path "$destino\gps_resumen.txt" -Pattern 'RESULTADO: APROBADA' -Quiet -ErrorAction SilentlyContinue)) {
            $estado = 'FALLO'
        }
    }
    if ($despues.ContainsKey($archivo)) {
        Write-Host "adb $($despues[$archivo])" -ForegroundColor DarkGray
        & adb $despues[$archivo].Split(' ') | Out-Null
    }

    # Maestro guarda en <temporal>\<fecha>\<prueba>\: las capturas van arriba y lo demás a "detalle".
    $flujo = Get-ChildItem -Path $temporal -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq $nombre } | Select-Object -First 1
    if ($flujo) {
        Get-ChildItem -Path (Join-Path $flujo.FullName 'takeScreenshot') -Filter *.png -ErrorAction SilentlyContinue |
            Move-Item -Destination $destino -Force
        Get-ChildItem -Path $flujo.FullName | Where-Object { $_.Name -ne 'takeScreenshot' } |
            Move-Item -Destination "$destino\detalle" -Force
    }
    Remove-Item -Recurse -Force $temporal -ErrorAction SilentlyContinue
    $resumen += [pscustomobject]@{ Prueba = $archivo; Resultado = $estado; Evidencias = $destino }
}

Write-Host "`n===== RESUMEN =====" -ForegroundColor Yellow
$resumen | Format-Table -AutoSize
