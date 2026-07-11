import axios from 'axios';
import { getApiKey, notifyUnauthorized } from './authKey';

const api = axios.create({
  baseURL: '/api',
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor — attach the API key to every call. Single
// enforcement point on the frontend, mirroring the backend middleware.
api.interceptors.request.use(
  (config) => {
    const key = getApiKey();
    if (key) {
      config.headers.set('X-Api-Key', key);
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor
api.interceptors.response.use(
  (response) => response,
  (error) => {
    console.error('[API Error]', error.response?.status, error.config?.url);
    if (error.response?.status === 401) {
      notifyUnauthorized();
    }
    return Promise.reject(error);
  }
);

export default api;
