import axios from "axios";

import { API_URL } from "@/lib/env";

// Render's free tier sleeps after inactivity; the first request can take
// ~30-50s while the container boots. Keep well above that but still bounded.
const REQUEST_TIMEOUT_MS = 120_000;

// Do NOT pin Content-Type here. axios converts FormData to JSON when a JSON
// content type is present, and an explicit `multipart/form-data` header stops
// the browser from adding the required boundary. Let axios set JSON for object
// bodies and let the browser set multipart for FormData.
export const api = axios.create({
  baseURL: API_URL,
  timeout: REQUEST_TIMEOUT_MS,
});

function normalizeErrorMessage(error: unknown): string | null {
  if (!axios.isAxiosError(error)) return null;

  if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
    return "The server took too long to respond. It may be waking up — please retry.";
  }

  if (error.response) {
    const data = error.response.data as
      | { message?: string; detail?: string }
      | string
      | undefined;
    if (typeof data === "string" && data.trim()) return data;
    if (data && typeof data === "object") {
      if (data.message) return data.message;
      if (data.detail) return data.detail;
    }
    return `Request failed with status ${error.response.status}.`;
  }

  if (error.code === "ERR_NETWORK") {
    return `Cannot reach the API at ${API_URL}. Check that the backend is running and that this origin is allowed by CORS.`;
  }

  return null;
}

// ── JWT interceptor: attach token from localStorage ──
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// ── Error interceptor: handle 401 and turn opaque network failures into
// ── messages that tell the user (and us) what to check.
api.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      localStorage.removeItem("token");
      localStorage.removeItem("user");
      // Avoid redirect loops — only redirect if not already on /login
      if (!window.location.pathname.startsWith("/login")) {
        window.location.href = "/login";
      }
    }

    const message = normalizeErrorMessage(error);
    if (message && error instanceof Error) {
      error.message = message;
    }

    if (axios.isAxiosError(error) && (error.response?.status ?? 0) >= 500) {
      console.error("[API] server error:", message ?? error.message, error.response?.data);
    } else if (!axios.isAxiosError(error) || !error.response) {
      console.error("[API] request failed:", message ?? String(error));
    }

    return Promise.reject(error);
  },
);
