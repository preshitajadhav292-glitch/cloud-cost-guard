const API_URL = import.meta.env.VITE_API_URL

export async function getReadiness() {
  const response = await fetch(`${API_URL}/readyz`)
  if (!response.ok) throw new Error(`API answered ${response.status}`)
  return response.json()
}
