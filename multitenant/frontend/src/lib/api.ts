import axios from "axios";
import { getApiUrl } from "@/lib/config";

const api = axios.create({
  headers: {
    "Content-Type": "application/json",
  },
});

api.interceptors.request.use(
  (config) => {
    config.baseURL = getApiUrl();
    const token = localStorage.getItem("access_token");
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // Skip refresh logic for login endpoint - login failures should just fail
    const isLoginEndpoint = originalRequest.url?.includes('/api/auth/login');

    // El rol exige doble factor y todavia no esta activo: el backend solo
    // permite configurarlo
    if (
      error.response?.status === 403 &&
      error.response?.data?.detail === "two_factor_setup_required" &&
      typeof window !== "undefined" &&
      window.location.pathname !== "/security"
    ) {
      window.location.href = "/security";
      return Promise.reject(error);
    }

    // Administrador de plataforma sin tenant: solo puede administrar empresas
    if (
      error.response?.status === 403 &&
      error.response?.data?.detail === "tenant_required" &&
      typeof window !== "undefined" &&
      window.location.pathname !== "/platform"
    ) {
      window.location.href = "/platform";
      return Promise.reject(error);
    }

    if (error.response?.status === 401 && !originalRequest._retry && !isLoginEndpoint) {
      originalRequest._retry = true;

      try {
        const refreshToken = localStorage.getItem("refresh_token");

        if (!refreshToken) {
          throw new Error("No refresh token available");
        }

        const params = new URLSearchParams();
        params.append("refresh_token", refreshToken);

        const response = await axios.post(
          `${getApiUrl()}/api/auth/refresh`,
          params,
          {
            headers: {
              "Content-Type": "application/x-www-form-urlencoded",
            },
          }
        );

        const { access_token, refresh_token } = response.data;
        localStorage.setItem("access_token", access_token);
        localStorage.setItem("refresh_token", refresh_token);

        originalRequest.headers.Authorization = `Bearer ${access_token}`;
        return api(originalRequest);
      } catch (refreshError) {
        localStorage.removeItem("access_token");
        localStorage.removeItem("refresh_token");
        // Only redirect if not already on login page
        if (!window.location.pathname.includes('/login')) {
          window.location.href = "/login";
        }
        return Promise.reject(refreshError);
      }
    }

    return Promise.reject(error);
  }
);

export default api;
