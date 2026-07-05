import axios from "axios";
import { useAuthStore } from "@/stores/auth-store";
import { useCompanyStore } from "@/stores/company-store";

const configuredBaseUrl = process.env.NEXT_PUBLIC_API_URL?.trim();
const fallbackBaseUrl = "http://127.0.0.1:8011";

const apiClient = axios.create({
  baseURL: configuredBaseUrl || fallbackBaseUrl,
  timeout: 10000,
  headers: {
    "Content-Type": "application/json",
  },
});

// Interceptor for JWT and Company ID injection
apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  const companyId = useCompanyStore.getState().activeCompany?.id;
  if (companyId && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(companyId)) {
    config.headers["X-Company-ID"] = companyId;
  }

  const fyId = useCompanyStore.getState().activeFY?.id;
  if (fyId && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(fyId)) {
    config.headers["X-Financial-Year-ID"] = fyId;
  }

  return config;
});

// Interceptor for standardized error handling and token refresh
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // If error is 401 and it's not a refresh request itself
    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/auth/refresh")
    ) {
      originalRequest._retry = true;
      try {
        await useAuthStore.getState().refreshSession();
        const newToken = useAuthStore.getState().accessToken;
        if (newToken) {
          originalRequest.headers.Authorization = `Bearer ${newToken}`;
          return apiClient(originalRequest);
        }
      } catch (refreshError) {
        // Refresh failed, logout will be handled by store/provider if needed
        return Promise.reject(refreshError);
      }
    }

    // Standardized error extraction
    const message = error.response?.data?.message || error.response?.data?.detail || "An unexpected error occurred";

    // Handle invalid company/FY (likely due to DB reset or session expiration)
    if (message === "Invalid company ID" || message === "Invalid financial year ID") {
      useCompanyStore.setState({ activeCompany: null, activeFY: null });
      if (typeof window !== "undefined") {
        window.localStorage.removeItem("company-storage");
        window.location.href = "/company/select";
      }
    }

    return Promise.reject(new Error(message));
  }
);

export default apiClient;
