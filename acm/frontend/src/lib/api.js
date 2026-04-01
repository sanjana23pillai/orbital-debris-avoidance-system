const REQUEST_TIMEOUT_MS = 12000;

function candidateBases() {
  if (typeof window === 'undefined') {
    return [''];
  }
  const candidates = [];
  const protocol = window.location.protocol || 'http:';
  const hostname = window.location.hostname || 'localhost';

  if (window.location.port !== '8000') {
    candidates.push(`${protocol}//${hostname}:8000`);
    candidates.push('http://127.0.0.1:8000');
    candidates.push('http://localhost:8000');
  }

  candidates.push('');

  return [...new Set(candidates)];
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
      const contentType = response.headers.get('content-type') || '';
      if (!contentType.toLowerCase().includes('application/json')) {
        throw new Error(`Non-JSON response from ${base || 'same-origin'}${path}`);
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
