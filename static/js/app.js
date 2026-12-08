/* app.js - SPA router, nav, card HTML, toast, sidebar */

/* ======= State ======= */
var AppState = { route: '/', categories: [], tags: [] };

/* ======= Helpers ======= */
function $(id) { return document.getElementById(id); }

function escHtml(s) {
  return String(s)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;')
    .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function formatNumber(n) {
  if (n >= 1e6) return (n/1e6).toFixed(1)+'M';
  if (n >= 1e3) return (n/1e3).toFixed(1)+'K';
  return String(n);
}

function timeAgo(dateStr) {
  var diff = (Date.now() - new Date(dateStr)) / 1000;
  if (diff < 60)    return 'just now';
  if (diff < 3600)  return Math.floor(diff/60)+'m ago';
  if (diff < 86400) return Math.floor(diff/3600)+'h ago';
  if (diff < 604800)return Math.floor(diff/86400)+'d ago';
  return new Date(dateStr).toLocaleDateString();
}

function avatarEl(user, size) {
  size = size || 'sm';
  if (user && user.avatar) return '<img src="'+escHtml(user.avatar)+'" alt="" class="avatar avatar-'+size+'" />';
  var initial = (user && user.username) ? user.username[0].toUpperCase() : '?';
  var s = size==='xl'?96 : size==='lg'?64 : size==='md'?40 : 28;
  return '<div class="avatar-placeholder avatar-'+size+'" style="width:'+s+'px;height:'+s+'px;font-size:'+Math.round(s*0.4)+'px">'+initial+'</div>';
}

function typeBadge(type) {
  var labels = {image:'IMG',video:'VID',gif:'GIF',pdf:'PDF',zip:'ZIP',document:'DOC',audio:'AUD',other:'...'};
  return '<span class="feed-card-type-badge badge-'+type+'">'+(labels[type]||type.toUpperCase())+'</span>';
}

function typeIcon(type) {
  var icons = {pdf:'&#128196;',zip:'&#128209;',document:'&#128203;',audio:'&#127925;',video:'&#127909;',gif:'&#127910;',other:'&#128230;'};
  return '<span style="font-size:2.4rem">'+(icons[type]||'&#128193;')+'</span>';
}

function playIcon() {
  return '<svg width="20" height="20" viewBox="0 0 24 24" fill="white"><polygon points="5 3 19 12 5 21 5 3"/></svg>';
}

/* ======= Card HTML (po.py polaroid structure) ======= */
function mediaCardHtml(item) {
  var isVideo = item.file_type === 'video' || item.file_type === 'gif';
  var fullSrc = item.stream_url || ('/api/media/' + item.id + '/download');
  var cardSrc = item.card_url || ((item.file_type === 'image' || item.file_type === 'gif')
    ? ('/api/media/' + item.id + '/thumb')
    : fullSrc);
  var tgUrl   = item.telegram_url || null;

  /* Only blur/lazy-swap tiny Telethon base64 thumbnails; load CDN URLs directly */
  var hasDataThumb = !!(item.thumbnail && item.thumbnail.indexOf('data:') === 0);
  var imgSrc  = item.thumbnail || cardSrc;
  var imgHtml = '<img class="gallery-image lazy-img' + (hasDataThumb ? ' blurred' : '') + '"' +
    ' src="' + escHtml(imgSrc) + '"' +
    (hasDataThumb ? ' data-src="' + escHtml(cardSrc) + '"' : '') +
    ' data-media-id="' + item.id + '"' +
    ' alt="' + escHtml(item.title) + '" decoding="async" loading="lazy"' +
    ' onload="this.classList.add(\'is-loaded\')"' +
    ' onerror="if(window._handleImgError)window._handleImgError(this,' + item.id + ')" />';

  /* Serialise item for retro-cards.js */
  var itemJson = JSON.stringify({
    id: item.id, title: item.title,
    stream_url: fullSrc, telegramUrl: tgUrl
  });
  itemJson = escHtml(itemJson);

  return '<div class="feed-card" data-media-id="' + item.id +
      '" data-file-type="' + item.file_type + '" data-item="' + itemJson + '">' +
    '<div class="gallery-card" tabindex="0">' +
      '<div class="card-inner">' +
        /* Front — white polaroid with photo */
        '<section class="card-face card-front">' +
          '<div class="media-shell">' +
            imgHtml +
            (item.is_nsfw ? '<span class="nsfw-hint">NSFW · Double-click to view</span>' : '') +
            (item.source_username ? '<span class="photo-source">@' + escHtml(item.source_username) + '</span>' : '') +
            (isVideo ? '<div class="media-type-badge">&#9654;</div>' : '') +
          '</div>' +
        '</section>' +
        /* Back — yellow sticky note */
        '<section class="card-face card-back">' +
          '<div class="back-shell">' +
            '<h4 class="back-title">' + escHtml(item.title || 'Untitled') + '</h4>' +
            (tgUrl
              ? '<a class="message-link" href="' + escHtml(tgUrl) + '" target="_blank" rel="noopener noreferrer nofollow">Open message &#8599;</a>'
              : '<span style="color:#888;font-size:1rem">[no link]</span>'
            ) +
            '<p class="back-text" style="font-size:.85rem;color:#666">dbl-click = fullscreen</p>' +
          '</div>' +
        '</section>' +
      '</div>' +
    '</div>' +
  '</div>';
}



/* ======= Toast ======= */
function showToast(msg, type, duration) {
  type = type || 'info';
  duration = duration || 3500;
  var container = $('toast-container');
  if (!container) return;
  var el = document.createElement('div');
  var cls = type==='success' ? 'toast-success' : type==='error' ? 'toast-error' : 'toast-info';
  el.className = 'toast ' + cls;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(function() {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.3s';
    setTimeout(function() { if(el.parentNode) el.parentNode.removeChild(el); }, 320);
  }, duration);
}

/* ======= Auth Nav ======= */
function updateNavAuth() {
  var user = Auth.getUser();
  var loggedIn = Auth.isLoggedIn();

  var guestEl   = $('guest-actions');
  var userMenuEl= $('user-menu');
  var uploadBtn = $('upload-btn');
  var adminLink = $('admin-link');
  var adminItem = $('admin-menu-item');

  if (loggedIn && user) {
    if(guestEl)    guestEl.classList.add('hidden');
    if(userMenuEl) userMenuEl.classList.remove('hidden');
    if(uploadBtn)  uploadBtn.classList.remove('hidden');

    var avatar = $('user-avatar');
    if (avatar) {
      if (user.avatar) { avatar.src = user.avatar; }
      else {
        var ph = document.createElement('div');
        ph.className = 'avatar-placeholder avatar-sm';
        ph.id = 'user-avatar';
        ph.style.cssText = 'width:28px;height:28px;font-size:11px';
        ph.textContent = user.username[0].toUpperCase();
        avatar.parentNode.replaceChild(ph, avatar);
      }
    }
    if($('user-name')) $('user-name').textContent = user.username;

    if (Auth.isAdmin()) {
      if(adminLink) adminLink.classList.remove('hidden');
      if(adminItem) adminItem.classList.remove('hidden');
    }
  } else {
    if(guestEl)    guestEl.classList.remove('hidden');
    if(userMenuEl) userMenuEl.classList.add('hidden');
    if(uploadBtn)  uploadBtn.classList.add('hidden');
  }
}

/* ======= Router ======= */
var routes = {
  '/':          function() { renderFeedView('latest');   },
  '/discover':  function() { renderFeedView('latest');   },
  '/trending':  function() { renderFeedView('trending'); },
  '/popular':   function() { renderFeedView('popular');  },
  '/following': function() { renderFeedView('following');},
  '/search':    function() { renderSearchView();         },
  '/profile':   function() { renderMyProfile();         },
  '/uploads':   function() { renderMyUploads();         },
  '/bookmarks': function() { renderMyBookmarks();       },
  '/collections':function(){ renderCollectionsView();   },
  '/folders':   function() { renderFoldersView();       },
  '/admin':     function() { renderAdminView();         },
};

function navigate(path) {
  if (path === AppState.route && path !== '/') return;
  AppState.route = path;
  history.pushState({ path: path }, '', path);
  renderView(path);
  updateActiveSidebarLink(path);
}

function renderView(path) {
  var mediaMatch     = path.match(/^\/media\/(\d+)$/);
  var profileMatch   = path.match(/^\/u\/(.+)$/);
  var tagMatch       = path.match(/^\/tag\/(.+)$/);
  var catMatch       = path.match(/^\/category\/(.+)$/);
  var collectionMatch= path.match(/^\/collection\/(\d+)$/);

  if (mediaMatch)      { renderMediaDetail(parseInt(mediaMatch[1])); return; }
  if (profileMatch)    { renderUserProfile(profileMatch[1]);         return; }
  if (tagMatch)        { renderTagView(tagMatch[1]);                 return; }
  if (catMatch)        { renderCategoryView(catMatch[1]);            return; }
  if (collectionMatch) { renderCollectionDetail(parseInt(collectionMatch[1])); return; }

  var handler = routes[path];
  if (handler) handler();
  else renderFeedView('latest');
}

function updateActiveSidebarLink(path) {
  document.querySelectorAll('.sidebar-link').forEach(function(el) {
    el.classList.toggle('active', el.dataset.route === path);
  });
}

/* ======= Sidebar =======
   NOTE: loadSidebar() is defined in channels.js — it owns the full
   sidebar lifecycle (categories + channels). Do not redefine it here.
   app.js only caches category data into AppState after channels.js loads. */

/* ======= Upload modal ======= */
function initUpload() {
  var uploadBtn = $('upload-btn');
  if (uploadBtn) uploadBtn.addEventListener('click', function() { openUploadModal(); });
  var closeBtn = $('upload-modal-close');
  if (closeBtn) closeBtn.addEventListener('click', closeUploadModal);
  var cancelBtn = $('upload-cancel-btn');
  if (cancelBtn) cancelBtn.addEventListener('click', closeUploadModal);
  var modal = $('upload-modal');
  if (modal) modal.addEventListener('click', function(e) { if (e.target === modal) closeUploadModal(); });
  initDropZone();
  initUploadForm();
}

function openUploadModal() {
  if (!Auth.isLoggedIn()) { openAuthModal(); return; }
  var modal = $('upload-modal');
  if (modal) { modal.classList.remove('hidden'); document.body.style.overflow = 'hidden'; }
  populateUploadCategories();
}

function closeUploadModal() {
  var modal = $('upload-modal');
  if (modal) { modal.classList.add('hidden'); document.body.style.overflow = ''; }
  resetUploadModal();
}

function resetUploadModal() {
  var els = ['upload-queue','upload-meta','upload-error','upload-progress-wrap'];
  els.forEach(function(id) { var el = $(id); if (el) el.classList.add('hidden'); });
  var q = $('upload-queue'); if (q) q.innerHTML = '';
  var t = $('upload-title'); if (t) t.value = '';
  var d = $('upload-description'); if (d) d.value = '';
  var tg= $('upload-tags'); if (tg) tg.value = '';
  var sb= $('upload-submit-btn'); if (sb) sb.disabled = true;
  var fi= $('file-input'); if (fi) fi.value = '';
  window._uploadFiles = [];
}

async function populateUploadCategories() {
  try {
    var cats = AppState.categories.length ? AppState.categories : await api.getCategories();
    var sel = $('upload-category');
    if (sel) sel.innerHTML = '<option value="">None</option>' + cats.map(function(c) {
      return '<option value="'+c.id+'">'+escHtml(c.name)+'</option>';
    }).join('');
  } catch(e) {}
}

/* ======= Auth modal ======= */
function openAuthModal() {
  var m = $('auth-modal');
  if (m) { m.classList.remove('hidden'); document.body.style.overflow = 'hidden'; }
  setTimeout(function() { var i = $('access-code-input'); if (i) i.focus(); }, 80);
}

function closeAuthModal() {
  var m = $('auth-modal');
  if (m) { m.classList.add('hidden'); document.body.style.overflow = ''; }
  var i = $('access-code-input'); if (i) i.value = '';
  var e = $('auth-error');
  if (e) { e.classList.add('hidden'); e.textContent = ''; }
}

function initAuthModal() {
  document.querySelectorAll('[data-open-auth]').forEach(function(el) {
    el.addEventListener('click', openAuthModal);
  });
  var modal = $('auth-modal');
  if (modal) modal.addEventListener('click', function(e) { if (e.target===modal) closeAuthModal(); });
  var closeBtn = $('auth-modal-close');
  if (closeBtn) closeBtn.addEventListener('click', closeAuthModal);
  var input = $('access-code-input');
  if (input) input.addEventListener('keydown', function(e) { if (e.key==='Enter') { var s=$('redeem-submit'); if(s) s.click(); } });
}

/* ======= User dropdown ======= */
function initUserMenu() {
  var btn      = $('user-menu-btn');
  var dropdown = $('user-dropdown');
  if (!btn || !dropdown) return;

  btn.addEventListener('click', function(e) {
    e.stopPropagation();
    dropdown.classList.toggle('hidden');
  });
  document.addEventListener('click', function() { dropdown.classList.add('hidden'); });

  var logoutBtn = $('logout-btn');
  if (logoutBtn) logoutBtn.addEventListener('click', function() {
    Auth.clearToken();
    updateNavAuth();
    showToast('Signed out.', 'info');
    navigate('/');
  });
}

/* ======= Router init ======= */
function initRouter() {
  document.addEventListener('click', function(e) {
    var link = e.target.closest('[data-route]');
    if (!link) return;
    var route = link.dataset.route;
    if (!route) return;
    e.preventDefault();
    navigate(route);
  });

  /* Card clicks (flip/fullscreen) are handled by retro-cards.js */

  window.addEventListener('popstate', function(e) {
    var path = (e.state && e.state.path) ? e.state.path : '/';
    AppState.route = path;
    renderView(path);
  });
}

/* ======= Init ======= */
document.addEventListener('DOMContentLoaded', async function() {
  function safe(name, fn) { try { fn(); } catch(e) { console.error('[init] '+name+':', e); } }

  safe('updateNavAuth', updateNavAuth);
  safe('initRouter',    initRouter);
  safe('initAuthModal', initAuthModal);
  safe('initUserMenu',  initUserMenu);
  safe('initUpload',    initUpload);
  safe('initSearch',    initSearch);
  safe('initLightbox',  initLightbox);

  var path = window.location.pathname;
  AppState.route = path;
  try { renderView(path); } catch(e) { console.error('[init] renderView:', e); }

  /* loadSidebar() is owned by channels.js — loads categories + channels
     together, renders sidebar, then caches into AppState */
  try {
    if (typeof loadSidebar === 'function') {
      await loadSidebar();
      /* Build channel map for Telegram link generation */
      window._channelMap = {};
      (window._channels || []).forEach(function(ch) {
        window._channelMap[ch.id] = ch.username;
      });
    }
  } catch(e) { console.error('[init] loadSidebar:', e); }
});
