// Requests to the local server (interface/server.py).
const key = new URLSearchParams(location.search).get('k') ?? '';

export async function call(path, body) {
  let response;
  try {
    response = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Key': key }, body: body && JSON.stringify(body) });
  } catch { throw new Error('The interface has stopped. Start it again with gui.py.'); }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

/** Address of a file of a run */
export const addressOf = (run, path) => `/output/${encodeURIComponent(run)}/${path.split('/').map(encodeURIComponent).join('/')}?k=${encodeURIComponent(key)}`;
