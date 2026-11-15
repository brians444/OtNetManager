// Configuracion en tiempo de ejecucion del frontend.
// install.bat / set-backend-url.bat reescriben este archivo con la URL real
// del backend. Se sirve sin cache (ver next.config.js) para que un cambio de
// URL o de esquema (http/https) llegue a los navegadores sin limpiar cache.
window.__RUNTIME_CONFIG__ = {
  apiUrl: "http://BACKEND_URL_PLACEHOLDER",
};
