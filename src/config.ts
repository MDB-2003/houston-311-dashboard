// The assistant needs the FastAPI server, so a static build hides it unless one is configured.
export const assistantEnabled =
  import.meta.env.DEV || Boolean(import.meta.env.VITE_API_BASE_URL);
