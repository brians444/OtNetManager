import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  { ignores: [".next/**", "node_modules/**"] },
  ...nextCoreWebVitals,
  {
    rules: {
      // Este proyecto hidrata estado (tema, layout, idioma, preferencias de
      // columnas) desde localStorage en un useEffect de montaje a proposito,
      // para evitar mismatches de hidratacion SSR (no se puede leer
      // localStorage durante el render ni en un lazy initializer sin que el
      // server y el cliente difieran). La regla asume que todo setState en
      // un effect es un code smell del futuro React Compiler, pero este
      // patron es el recomendado por React para sincronizar con
      // localStorage en el montaje.
      "react-hooks/set-state-in-effect": "off",
    },
  },
];

export default config;
