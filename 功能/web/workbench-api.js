// Reads belong to a page. Job submissions and draft saves have their own lifetimes.
export async function readJSON(url, signal) {
  const response = await fetch(url, {signal, cache: 'no-store'});
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = new Error(data?.error || '读取本地记录失败');
    error.status = response.status;
    throw error;
  }
  return response.json();
}

export function readProject(id, signal) {
  return readJSON(id ? '/api/projects/' + encodeURIComponent(id) : '/api/projects', signal);
}
