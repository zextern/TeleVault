/* feed.js — TeleVault photo wall
   Simple CSS grid (no JS masonry), flip/fullscreen handled by retro-cards.js
   -----------------------------------------------------------------------  */

var FeedState = {
  type: 'latest', page: 1,
  loading: false, exhausted: false,
  seed: Math.floor(Math.random() * 999983),
  totalShown: 0
};

var _feedObserver = null;
var _lazyObserver = null;
window._currentFeedTab = 'latest';

/* ── Build API path ── */
function feedApiUrl(type, page) {
  var ch   = (typeof getActiveChannelId === 'function') ? getActiveChannelId() : null;
  var cat  = (typeof getActiveCategoryId === 'function') ? getActiveCategoryId() : null;
  var seed = (type === 'latest') ? ('&seed=' + FeedState.seed) : '';
  return '/feed/' + type +
    '?page='     + page +
    '&per_page=60' +
    (ch ? ('&channel_id=' + ch) : '') +
    (cat ? ('&category_id=' + cat) : '') +
    seed;
}

/* ══════════════════════════════════════════════════════════════════════
   renderFeedView — called by the SPA router
   ══════════════════════════════════════════════════════════════════════ */
async function renderFeedView(type) {
  type = type || 'latest';
  window._currentFeedTab = type;
  FeedState.type      = type;
  FeedState.page      = 1;
  FeedState.exhausted = false;
  FeedState.loading   = false;
  FeedState.totalShown= 0;
  FeedState.seed      = Math.floor(Math.random() * 999983);

  if (_feedObserver) { _feedObserver.disconnect(); _feedObserver = null; }
  if (_lazyObserver) { _lazyObserver.disconnect(); _lazyObserver = null; }

  var tabMap = { latest:'Latest Photos', trending:'Trending Now', popular:'Most Popular', following:'Following' };
  var titlePrefix = '';
  if (typeof getActiveChannelId === 'function' && getActiveChannelId() && Array.isArray(window._channels)) {
    var activeCh = window._channels.find(function(c) { return c.id === getActiveChannelId(); });
    if (activeCh) titlePrefix = '@' + escHtml(activeCh.username) + ' — ';
  } else if (typeof getActiveCategoryId === 'function' && getActiveCategoryId() && Array.isArray(window._categories)) {
    var activeCat = window._categories.find(function(c) { return c.id === getActiveCategoryId(); });
    if (activeCat) titlePrefix = (activeCat.icon ? activeCat.icon + ' ' : '') + escHtml(activeCat.name) + ' — ';
  }

  document.getElementById('app-view').innerHTML =
    '<div class="feed-header">' +
      '<h1 class="feed-title">' + titlePrefix + (tabMap[type] || 'PHOTO WALL') + '</h1>' +
      '<div class="feed-tabs">' + _feedTabsHtml(type) + '</div>' +
    '</div>' +
    '<div id="feed-grid"></div>' +
    '<div id="feed-sentinel"></div>' +
    '<div id="feed-loader" class="load-more-wrap hidden"><div class="spinner"></div></div>' +
    '<div id="feed-empty" class="empty-state hidden">' +
      '<div class="empty-state-icon">&#128247;</div>' +
      '<h3 style="font-size:12px;color:#aaa">No photos yet</h3>' +
      '<p style="font-size:10px;color:#555">Add a Telegram channel in Admin and sync.</p>' +
    '</div>';

  var grid = document.getElementById('feed-grid');
  await _loadMore();
  if (!grid.isConnected) return;
  _setupInfiniteScroll();

  /* Start SSE watcher for real-time updates */
  if (typeof startSyncWatcher === 'function') startSyncWatcher();
}

function _feedTabsHtml(active) {
  var tabs = [
    { id:'latest',   label:'Latest',   route:'/' },
    { id:'trending', label:'Trending', route:'/trending' },
    { id:'popular',  label:'Popular',  route:'/popular' },
  ];
  if (typeof Auth !== 'undefined' && Auth.isLoggedIn())
    tabs.push({ id:'following', label:'Following', route:'/following' });
  return tabs.map(function(t) {
    return '<a href="' + t.route + '" class="feed-tab' + (active === t.id ? ' active' : '') +
      '" data-route="' + t.route + '">' + t.label + '</a>';
  }).join('');
}

/* ══════════════════════════════════════════════════════════════════════
   Load + append cards
   ══════════════════════════════════════════════════════════════════════ */
async function _loadMore() {
  var grid = document.getElementById('feed-grid');
  if (!grid || FeedState.loading || FeedState.exhausted) return;
  FeedState.loading = true;

  var loader = document.getElementById('feed-loader');
  if (loader) loader.classList.remove('hidden');

  try {
    var res   = await apiFetch(feedApiUrl(FeedState.type, FeedState.page));
    if (!grid.isConnected) return;
    var items = (res && res.items) ? res.items : [];

    if (!items.length && FeedState.page === 1) {
      var empty = document.getElementById('feed-empty');
      if (empty) empty.classList.remove('hidden');
      return;
    }

    if (!res.has_next) FeedState.exhausted = true;
    FeedState.page++;
    FeedState.totalShown += items.length;

    _appendCards(items);
    _updateStatusBar();

  } catch (err) {
    console.error('[feed] load error:', err);
    if (grid.isConnected && typeof showToast === 'function') showToast('Load failed: ' + err.message, 'error');
  } finally {
    if (grid.isConnected) FeedState.loading = false;
    if (loader) loader.classList.add('hidden');
  }
}

function _appendCards(items) {
  var grid = document.getElementById('feed-grid');
  if (!grid) return;

  var frag = document.createDocumentFragment();
  items.forEach(function(item) {
    var wrap = document.createElement('div');
    wrap.innerHTML = typeof mediaCardHtml === 'function' ? mediaCardHtml(item) : '';
    var card = wrap.firstElementChild;
    if (card) frag.appendChild(card);
  });
  grid.appendChild(frag);

  /* Lazy-load images that just entered DOM */
  _lazyLoadImages(grid.querySelectorAll('.lazy-img:not([data-lazy-watched])'));

  /* Wire flip/fullscreen on new cards */
  if (typeof _wireNewCards === 'function') _wireNewCards();
}

/* ══════════════════════════════════════════════════════════════════════
   Lazy image loading
   ══════════════════════════════════════════════════════════════════════ */
function _lazyLoadImages(imgs) {
  if (!imgs || !imgs.length) return;

  if (!window.IntersectionObserver) {
    imgs.forEach(_swapSrc);
    return;
  }

  if (!_lazyObserver) {
    _lazyObserver = new IntersectionObserver(function(entries) {
      entries.forEach(function(e) {
        if (e.isIntersecting) {
          _swapSrc(e.target);
          _lazyObserver.unobserve(e.target);
        }
      });
    }, { rootMargin: '0px 0px 400px 0px', threshold: 0 });
  }

  imgs.forEach(function(img) {
    img.dataset.lazyWatched = '1';
    if (!img.dataset.src) {
      /* No lazy src — already showing full image, mark loaded */
      img.classList.remove('blurred');
      img.classList.add('loaded');
    } else {
      _lazyObserver.observe(img);
    }
  });
}

function _handleImgError(img, mediaId) {
  if (!img || img.dataset.fbTried) {
    if (img) {
      img.classList.remove('blurred');
      img.classList.add('is-loaded');
    }
    return;
  }
  var id = mediaId || img.dataset.mediaId;
  if (!id) return;
  img.dataset.fbTried = '1';
  img.removeAttribute('data-src');
  img.src = '/api/media/' + id + '/thumb?fallback=1';
}
window._handleImgError = _handleImgError;

function _swapSrc(img) {
  var src = img.dataset.src;
  if (!src) {
    img.classList.remove('blurred'); img.classList.add('loaded');
    return;
  }
  var fresh = new Image();
  fresh.onload = function() {
    img.src = src;
    img.classList.remove('blurred');
    img.classList.add('loaded');
    img.removeAttribute('data-src');
  };
  fresh.onerror = function() {
    var id = img.dataset.mediaId;
    if (id && !img.dataset.fbTried && src.indexOf('http') === 0) {
      img.dataset.fbTried = '1';
      var fbSrc = '/api/media/' + id + '/thumb?fallback=1';
      var fbImg = new Image();
      fbImg.onload = function() {
        img.src = fbSrc;
        img.classList.remove('blurred');
        img.classList.add('loaded');
        img.removeAttribute('data-src');
      };
      fbImg.onerror = function() {
        img.classList.remove('blurred');
        img.classList.add('loaded');
        img.removeAttribute('data-src');
      };
      fbImg.src = fbSrc;
      return;
    }
    img.classList.remove('blurred');
    img.classList.add('loaded');
    img.removeAttribute('data-src');
  };
  fresh.src = src;
}

/* ══════════════════════════════════════════════════════════════════════
   Status bar
   ══════════════════════════════════════════════════════════════════════ */
function _updateStatusBar() {
  var el = document.getElementById('status-count');
  if (el) {
    var suffix = FeedState.exhausted ? '' : '+';
    el.textContent = FeedState.totalShown + suffix + ' items';
  }
}

/* Called by retro-cards.js when a card is selected (single click to flip) */
window.onCardSelected = function(item) {
  var el   = document.getElementById('status-tg-link');
  var count= document.getElementById('status-count');
  if (el && item && item.telegramUrl) {
    el.href = item.telegramUrl;
    el.style.display = '';
  } else if (el) {
    el.style.display = 'none';
  }
};

/* ══════════════════════════════════════════════════════════════════════
   Infinite scroll
   ══════════════════════════════════════════════════════════════════════ */
function _setupInfiniteScroll() {
  var sentinel = document.getElementById('feed-sentinel');
  if (!sentinel || !window.IntersectionObserver) return;

  _feedObserver = new IntersectionObserver(function(entries) {
    if (entries[0].isIntersecting) _loadMore();
  }, { rootMargin: '400px' });
  _feedObserver.observe(sentinel);
}

/* ══════════════════════════════════════════════════════════════════════
   Real-time sync watcher (SSE)
   ══════════════════════════════════════════════════════════════════════ */
var _sseSource = null;
var _lastTotal = null;

function startSyncWatcher() {
  if (_sseSource && _sseSource.readyState !== 2) return;
  _sseSource = new EventSource('/api/sync/stream');
  _sseSource.onmessage = function(e) {
    try {
      var data = JSON.parse(e.data);
      var total = data.total_images || 0;
      if (_lastTotal === null) {
        _lastTotal = total;
        return;
      }
      if (total > _lastTotal) {
        var diff = total - _lastTotal;
        _lastTotal = total;
        /* Keep sidebar counts synced with new imports */
        if (typeof loadSidebar === 'function') loadSidebar();
        /* Only prepend into active 'latest' feed, respecting active filters */
        if (FeedState.type === 'latest') {
          _silentRefresh(diff);
        }
      }
    } catch(_) {}
  };
  _sseSource.onerror = function() { _sseSource.close(); _sseSource = null; };
}

async function _silentRefresh(newCount) {
  var grid = document.getElementById('feed-grid');
  if (!grid) return;
  try {
    /* Respect active channel/category filter and session seed */
    var ch  = (typeof getActiveChannelId === 'function') ? getActiveChannelId() : null;
    var cat = (typeof getActiveCategoryId === 'function') ? getActiveCategoryId() : null;
    var url = '/feed/latest?page=1&per_page=' + Math.min((newCount || 1) + 4, 30) +
              (ch ? ('&channel_id=' + ch) : '') +
              (cat ? ('&category_id=' + cat) : '') +
              '&seed=' + FeedState.seed;
    var res   = await apiFetch(url);
    if (!grid.isConnected) return;
    var items = (res && res.items) ? res.items : [];
    if (!items.length) return;

    var existingIds = new Set();
    grid.querySelectorAll('.feed-card').forEach(function(c) {
      existingIds.add(c.dataset.mediaId);
    });

    var fresh = items.filter(function(i) { return !existingIds.has(String(i.id)); });
    if (!fresh.length) return;

    var frag = document.createDocumentFragment();
    fresh.forEach(function(item) {
      var wrap = document.createElement('div');
      wrap.innerHTML = typeof mediaCardHtml === 'function' ? mediaCardHtml(item) : '';
      var card = wrap.firstElementChild;
      if (card) frag.appendChild(card);
    });
    grid.insertBefore(frag, grid.firstChild);
    FeedState.totalShown += fresh.length;
    _updateStatusBar();
    _lazyLoadImages(grid.querySelectorAll('.lazy-img:not([data-lazy-watched])'));
    if (typeof _wireNewCards === 'function') _wireNewCards();
  } catch (_) {}
}

function debounce(fn, ms) {
  var t; return function() { clearTimeout(t); t = setTimeout(fn, ms); };
}

/* Expose for external callers */
window.renderFeedView = renderFeedView;
window.startSyncWatcher = startSyncWatcher;
window.loadMoreFeed = _loadMore;
