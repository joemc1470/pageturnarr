interface ErrorWithResponse {
  message?: string;
  response?: { data?: { detail?: string; message?: string } };
}

export function errorDetail(error: unknown, fallback: string): string {
  if (typeof error === 'object' && error !== null) {
    const candidate = error as ErrorWithResponse;
    return candidate.response?.data?.detail ?? candidate.message ?? fallback;
  }
  return fallback;
}

export function errorMessage(error: unknown, fallback: string): string {
  if (typeof error === 'object' && error !== null) {
    const candidate = error as ErrorWithResponse;
    return candidate.response?.data?.message ?? candidate.message ?? fallback;
  }
  return fallback;
}
