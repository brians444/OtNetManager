import { isAxiosError } from "axios";

/** Mensaje del backend, o `fallback` si no mandó ninguno que se pueda mostrar. */
export function errorDetail(error: unknown, fallback: string): string {
  const detail = isAxiosError(error) ? error.response?.data?.detail : null;
  return typeof detail === "string" ? detail : fallback;
}
