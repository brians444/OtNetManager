/** JWT sin firma valida (el frontend no la verifica), con el exp pedido. */
export function fakeJwt(expSecondsFromNow: number, claims: object = {}): string {
  const b64url = (obj: object) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const exp = Math.floor(Date.now() / 1000) + expSecondsFromNow;
  return `${b64url({ alg: "HS256", typ: "JWT" })}.${b64url({ sub: "admin", exp, ...claims })}.firma`;
}
