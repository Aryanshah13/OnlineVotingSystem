// Backend address. Set REACT_APP_API_URL when building for production (e.g. on Vercel).
export const API_URL = (process.env.REACT_APP_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
