/* ── api.js — TeleVault API client with memory-only JWT ── */
const API_BASE = '/api';

// Token and user live in module-level variables.
// They are NEVER written to localStorage or sessionStorage.
// Clearing on page close is automatic — no explicit cleanup needed.
let _token = null;
let _user  = null;

const Auth = {
  getToken()   { return _token; },
  setToken(t)  { _token = t; },
  clearToken() { _token = null; _user = null; },
  getUser()    { return _user; },
  setUser(u)   { _user = u; },
  isLoggedIn() { return !!_token; },
  isAdmin()    { return _user?.role === 'admin'; },
  isPaid()     { return _user?.tier === 'paid'; },
};

async function apiFetch(path, opts = {}) {
  const token = Auth.getToken();
  const headers = { ...(opts.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  // Don't set Content-Type for FormData — browser sets it with boundary
  if (!(opts.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(API_BASE + path, { ...opts, headers });

  if (res.status === 204) return null;

  let data;
  try { data = await res.json(); } catch { data = {}; }

  if (!res.ok) {
    const msg = data?.detail || data?.error || `HTTP ${res.status}`;
    throw new Error(Array.isArray(msg) ? msg.map(e => e.msg).join(', ') : String(msg));
  }
  return data;
}

const api = {
  // Auth — access-code based (no passwords, no registration)
  redeem:   (code) => apiFetch('/auth/redeem', { method: 'POST', body: JSON.stringify({ code }) }),
  me:       ()     => apiFetch('/auth/me'),
  updateMe: (d)    => apiFetch('/auth/me', { method: 'PUT', body: JSON.stringify(d) }),

  // Admin — issue an access code for a user
  issueCode: (userId, tier = 'free', days = 365) =>
    apiFetch(`/auth/access-code/issue?user_id=${userId}&tier=${tier}&days=${days}`, { method: 'POST' }),

  // Feed
  latest:    (p = 1, pp = 24) => apiFetch(`/feed/latest?page=${p}&per_page=${pp}`),
  trending:  (p = 1, pp = 24) => apiFetch(`/feed/trending?page=${p}&per_page=${pp}`),
  popular:   (p = 1, pp = 24) => apiFetch(`/feed/popular?page=${p}&per_page=${pp}`),
  following: (p = 1, pp = 24) => apiFetch(`/feed/following?page=${p}&per_page=${pp}`),

  // Search
  search: (params) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, v); });
    return apiFetch(`/search?${q}`);
  },
  tagAutocomplete: (q) => apiFetch(`/search/tags/autocomplete?q=${encodeURIComponent(q)}`),

  // Media
  getMedia:     (id)       => apiFetch(`/media/${id}`),
  updateMedia:  (id, d)    => apiFetch(`/media/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  deleteMedia:  (id)       => apiFetch(`/media/${id}`, { method: 'DELETE' }),
  relatedMedia: (id)       => apiFetch(`/media/${id}/related`),
  likeMedia:    (id)       => apiFetch(`/media/${id}/like`, { method: 'POST' }),
  unlikeMedia:  (id)       => apiFetch(`/media/${id}/like`, { method: 'DELETE' }),
  bookmarkMedia:(id)       => apiFetch(`/media/${id}/bookmark`, { method: 'POST' }),
  unbookmarkMedia:(id)     => apiFetch(`/media/${id}/bookmark`, { method: 'DELETE' }),
  getComments:  (id, p)    => apiFetch(`/media/${id}/comments?page=${p}&per_page=20`),
  addComment:   (id, d)    => apiFetch(`/media/${id}/comment`, { method: 'POST', body: JSON.stringify(d) }),
  deleteComment:(id)       => apiFetch(`/media/comments/${id}`, { method: 'DELETE' }),
  reportMedia:  (id, d)    => apiFetch(`/media/${id}/report`, { method: 'POST', body: JSON.stringify(d) }),
  bulkAction:   (d)        => apiFetch('/media/bulk', { method: 'POST', body: JSON.stringify(d) }),
  myBookmarks:  (p = 1)    => apiFetch(`/media/me/bookmarks?page=${p}`),

  // Upload — uses FormData
  uploadMedia: (formData) => apiFetch('/media/upload', { method: 'POST', body: formData }),

  // Users
  getProfile:    (u)     => apiFetch(`/users/${u}`),
  getUserMedia:  (u, p)  => apiFetch(`/users/${u}/media?page=${p}`),
  followUser:    (u)     => apiFetch(`/users/${u}/follow`, { method: 'POST' }),
  unfollowUser:  (u)     => apiFetch(`/users/${u}/follow`, { method: 'DELETE' }),
  getFollowers:  (u, p)  => apiFetch(`/users/${u}/followers?page=${p}`),
  getFollowing:  (u, p)  => apiFetch(`/users/${u}/following?page=${p}`),

  // Collections
  getCollections:    ()     => apiFetch('/collections/me'),
  createCollection:  (d)    => apiFetch('/collections', { method: 'POST', body: JSON.stringify(d) }),
  getCollection:     (id)   => apiFetch(`/collections/${id}`),
  updateCollection:  (id,d) => apiFetch(`/collections/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  deleteCollection:  (id)   => apiFetch(`/collections/${id}`, { method: 'DELETE' }),
  addToCollection:   (id,d) => apiFetch(`/collections/${id}/items`, { method: 'POST', body: JSON.stringify(d) }),
  removeFromCollection:(id, mid) => apiFetch(`/collections/${id}/items/${mid}`, { method: 'DELETE' }),
  getCollectionItems:(id,p) => apiFetch(`/collections/${id}/items?page=${p}`),

  // Folders
  getFolders:    ()       => apiFetch('/folders/me'),
  createFolder:  (d)      => apiFetch('/folders', { method: 'POST', body: JSON.stringify(d) }),
  deleteFolder:  (id)     => apiFetch(`/folders/${id}`, { method: 'DELETE' }),
  addToFolder:   (id,ids) => apiFetch(`/folders/${id}/items`, { method: 'POST', body: JSON.stringify(ids) }),
  getFolderItems:(id,p)   => apiFetch(`/folders/${id}/items?page=${p}`),

  // Tags & Categories
  getTags:       () => apiFetch('/tags'),
  getTag:        (s) => apiFetch(`/tags/${s}`),
  getCategories: () => apiFetch('/categories'),
  getCategory:   (s) => apiFetch(`/categories/${s}`),

  // Admin
  adminStats:    ()      => apiFetch('/admin/stats'),
  adminUsers:    (p)     => apiFetch(`/admin/users?page=${p}`),
  adminUpdateUser:(id,d) => apiFetch(`/admin/users/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  adminDeleteUser:(id)   => apiFetch(`/admin/users/${id}`, { method: 'DELETE' }),
  adminMedia:    (p, del)=> apiFetch(`/admin/media?page=${p}&deleted=${del}`),
  adminDeleteMedia:(id)  => apiFetch(`/admin/media/${id}`, { method: 'DELETE' }),
  adminRestoreMedia:(id) => apiFetch(`/admin/media/${id}/restore`, { method: 'POST' }),
  adminReports:  (p)     => apiFetch(`/admin/reports?page=${p}`),
  adminResolveReport:(id,d) => apiFetch(`/admin/reports/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  adminCreateCategory:(d) => apiFetch('/categories', { method: 'POST', body: JSON.stringify(d) }),
  adminUpdateCategory:(id,d) => apiFetch(`/categories/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  adminDeleteCategory:(id) => apiFetch(`/categories/${id}`, { method: 'DELETE' }),
  // Channel admin
  updateChannel: (id, d) => apiFetch(`/channels/admin/${id}`, { method: 'PUT', body: JSON.stringify(d) }),
  deleteChannel: (id, purgeMedia = false) =>
    apiFetch(`/channels/admin/${id}?purge_media=${purgeMedia ? 'true' : 'false'}`, { method: 'DELETE' }),
  autoSortMedia: (forceContent = false) =>
    apiFetch(`/channels/admin/auto-sort?force_content=${forceContent ? 'true' : 'false'}`, { method: 'POST' }),
};
