/**
 * Restricción para abrir la otra cámara del dispositivo, o null si solo tiene una.
 * En celulares alterna frontal/trasera; en PC, donde las cámaras no informan
 * su orientación, pasa a la siguiente de la lista.
 */
export async function restriccionOtraCamara(
  actual: MediaStreamTrack | undefined,
  base: MediaTrackConstraints = {}
): Promise<MediaTrackConstraints | null> {
  const camaras = (await navigator.mediaDevices.enumerateDevices())
    .filter(dispositivo => dispositivo.kind === 'videoinput');
  if (camaras.length < 2) return null;

  const ajustes = actual?.getSettings();
  if (ajustes?.facingMode === 'user' || ajustes?.facingMode === 'environment') {
    return { ...base, facingMode: { ideal: ajustes.facingMode === 'user' ? 'environment' : 'user' } };
  }
  const indice = camaras.findIndex(camara => camara.deviceId === ajustes?.deviceId);
  return { ...base, deviceId: { exact: camaras[(indice + 1) % camaras.length].deviceId } };
}
