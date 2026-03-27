const REQUEST_TIMEOUT_MS = 5000;

function candidateBases() {
  if (typeof window === 'undefined') {
    return [''];
  }
  const localBackend = 'http://localhost:8000';
  if (window.location.port === '8000') {
    return [''];
  }
  return ['', localBackend];
}

export async function apiFetchJson(path, options = {}) {
  let lastError = null;

  for (const base of candidateBases()) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch(`${base}${path}`, {
        ...options,
        signal: controller.signal,
      });
      if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      lastError = error?.name === 'AbortError'
        ? new Error(`Request timed out for ${base || 'same-origin'}${path}`)
        : error;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  throw lastError || new Error(`Request failed for ${path}`);
}
