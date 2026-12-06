/* ── search.js — Global search, tag/category pages ── */

let searchDebounce = null;

function initSearch() {
  const input = $('nav-search-input');
  const btn = $('nav-search-btn');
  const dropdown = $('search-dropdown');

  input.addEventListener('input', () => {
    clearTimeout(searchDebounce);
    const q = input.value.trim();
    if (!q) { dropdown.classList.add('hidden'); return; }
    searchDebounce = setTimeout(() => fetchSearchDropdown(q), 300);
  });

  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      dropdown.classList.add('hidden');
      const q = input.value.trim();
      if (q) navigateToSearch({ q });
    }
    if (e.key === 'Escape') {
      dropdown.classList.add('hidden');
      input.blur();
    }
  });

  btn.addEventListener('click', () => {
    const q = input.value.trim();
    if (q) navigateToSearch({ q });
  });

  document.addEventListener('click', e => {
    if (!input.contains(e.target) && !dropdown.contains(e.target)) {
      dropdown.classList.add('hidden');
    }
  });
}

async function fetchSearchDropdown(q) {
  const dropdown = $('search-dropdown');
  try {
    const [tags, results] = await Promise.all([
      api.tagAutocomplete(q).catch(() => []),
      api.search({ q, per_page: 5 }).catch(() => ({ items: [] })),
    ]);

    const items = results?.items || [];
    if (!tags.length && !items.length) {
      dropdown.classList.add('hidden');
      return;
    }

    let html = '';
    if (tags.length) {
      html += `<div class="search-dropdown-type">Tags</div>`;
      html += tags.map(t => `
        <button class="search-dropdown-item" data-tag="${escHtml(t.slug)}">
          <span style="color:var(--accent-400)">#</span>
          <span>${escHtml(t.name)}</span>
          <span style="margin-left:auto;color:var(--text-500);font-size:11px">${t.count}</span>
        </button>
      `).join('');
    }

    if (items.length) {
      html += `<div class="search-dropdown-type">Media</div>`;
      html += items.map(m => `
        <button class="search-dropdown-item" data-media-id="${m.id}">
          <div style="width:32px;height:32px;background:var(--surface-600);border-radius:6px;overflow:hidden;flex-shrink:0">
            ${m.thumbnail ? `<img src="${escHtml(m.thumbnail)}" style="width:100%;height:100%;object-fit:cover">` : ''}
          </div>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(m.title)}</span>
          <span style="margin-left:auto;flex-shrink:0" class="feed-card-type-badge badge-${m.file_type}">${m.file_type}</span>
        </button>
      `).join('');
    }

    if (!html) { dropdown.classList.add('hidden'); return; }

    dropdown.innerHTML = html;
    dropdown.classList.remove('hidden');

    dropdown.querySelectorAll('[data-tag]').forEach(el => {
      el.addEventListener('click', () => {
        dropdown.classList.add('hidden');
        navigate('/tag/' + el.dataset.tag);
      });
    });
    dropdown.querySelectorAll('[data-media-id]').forEach(el => {
      el.addEventListener('click', () => {
        dropdown.classList.add('hidden');
        openMediaLightbox(parseInt(el.dataset.mediaId));
      });
    });
  } catch { dropdown.classList.add('hidden'); }
}

function navigateToSearch(params) {
  const qs = new URLSearchParams(params).toString();
  const path = '/search?' + qs;
  history.pushState({ path }, '', path);
  AppState.route = '/search';
  renderSearchView(params);
}

async function renderSearchView(initParams) {
  const urlParams = new URLSearchParams(window.location.search);
  const params = initParams || {
    q:         urlParams.get('q') || '',
    category:  urlParams.get('category') || '',
    tags:      urlParams.get('tags') || '',
    file_type: urlParams.get('file_type') || '',
    sort:      urlParams.get('sort') || 'latest',
  };

  const view = $('app-view');
  view.innerHTML = `
    <div class="search-hero">
      <h1>Search Media</h1>
      <div class="search-hero-input-wrap">
        <input id="search-page-input" class="search-hero-input"
          type="search" placeholder="Search by title, tags, uploader…"
          value="${escHtml(params.q || '')}" autocomplete="off" />
        <button class="nav-search-btn" id="search-page-btn" style="right:16px;top:50%;transform:translateY(-50%)" aria-label="Search">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
        </button>
      </div>
    </div>

    <div class="search-filters" id="search-filters">
      <div style="font-size:12px;color:var(--text-400);font-weight:600;text-transform:uppercase;letter-spacing:.08em">File type:</div>
      ${['', 'image', 'video', 'gif', 'pdf', 'zip', 'document', 'audio'].map(ft => `
        <button class="filter-chip ${params.file_type === ft ? 'active' : ''}" data-ft="${ft}">
          ${ft || 'All'}
        </button>
      `).join('')}

      <div style="margin-left:auto;display:flex;gap:8px;align-items:center">
        <span style="font-size:12px;color:var(--text-400)">Sort:</span>
        <select id="search-sort" class="form-input form-select" style="width:auto;height:34px;padding:0 32px 0 12px;font-size:13px">
          <option value="latest" ${params.sort === 'latest' ? 'selected' : ''}>Latest</option>
          <option value="popular" ${params.sort === 'popular' ? 'selected' : ''}>Popular</option>
          <option value="trending" ${params.sort === 'trending' ? 'selected' : ''}>Trending</option>
        </select>
      </div>
    </div>

    <div id="search-results-info" class="text-muted" style="margin-bottom:16px"></div>
    <div id="search-results-grid" class="feed-grid"></div>
    <div id="search-loader" class="load-more-wrap hidden"><div class="spinner"></div></div>
    <div id="search-empty" class="empty-state hidden">
      <svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
      <h3>No results found</h3>
      <p class="text-muted">Try different keywords or filters.</p>
    </div>
  `;

  let currentParams = { ...params };

  async function doSearch() {
    $('search-results-grid').innerHTML = '';
    $('search-loader').classList.remove('hidden');
    $('search-empty').classList.add('hidden');
    $('search-results-info').textContent = '';
    try {
      const res = await api.search(currentParams);
      $('search-loader').classList.add('hidden');
      if (!res?.items?.length) {
        $('search-empty').classList.remove('hidden');
        return;
      }
      $('search-results-info').textContent = `${res.total.toLocaleString()} results`;
      const grid = $('search-results-grid');
      const frag = document.createDocumentFragment();
      res.items.forEach(item => {
        const div = document.createElement('div');
        div.innerHTML = mediaCardHtml(item);
        frag.appendChild(div.firstElementChild);
      });
      grid.appendChild(frag);
      observeReveal(grid.querySelectorAll('.feed-card'));
    } catch (err) {
      $('search-loader').classList.add('hidden');
      showToast('Search failed: ' + err.message, 'error');
    }
  }

  $('search-page-input').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      currentParams.q = $('search-page-input').value.trim();
      doSearch();
    }
  });

  $('search-page-btn').addEventListener('click', () => {
    currentParams.q = $('search-page-input').value.trim();
    doSearch();
  });

  $('search-sort').addEventListener('change', () => {
    currentParams.sort = $('search-sort').value;
    doSearch();
  });

  document.querySelectorAll('.filter-chip[data-ft]').forEach(chip => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('.filter-chip[data-ft]').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      currentParams.file_type = chip.dataset.ft;
      doSearch();
    });
  });

  if (params.q || params.category || params.tags) doSearch();
}

async function renderTagView(slug) {
  const view = $('app-view');
  view.innerHTML = `<div class="tag-hero"><span class="tag-hero-pill">#${escHtml(slug)}</span><span class="tag-hero-count" id="tag-count"></span></div>
    <div id="tag-grid" class="feed-grid"></div>
    <div class="load-more-wrap hidden" id="tag-loader"><div class="spinner"></div></div>
    <div id="tag-empty" class="empty-state hidden"><h3>No media with this tag yet.</h3></div>`;

  try {
    $('tag-loader').classList.remove('hidden');
    const res = await api.getTag(slug);
    $('tag-loader').classList.add('hidden');
    if (!res) return;
    $('tag-count').textContent = `${(res.tag?.count || 0).toLocaleString()} items`;
    const grid = $('tag-grid');
    if (!res.items?.length) { $('tag-empty').classList.remove('hidden'); return; }
    const frag = document.createDocumentFragment();
    res.items.forEach(item => {
      const div = document.createElement('div');
      div.innerHTML = mediaCardHtml(item);
      frag.appendChild(div.firstElementChild);
    });
    grid.appendChild(frag);
    observeReveal(grid.querySelectorAll('.feed-card'));
  } catch (err) {
    showToast('Failed to load tag: ' + err.message, 'error');
  }
}

async function renderCategoryView(slug) {
  if (typeof loadCategories === 'function' && (!window._categories || !window._categories.length)) {
    try { await loadCategories(); } catch(_) {}
  }
  var cats = window._categories || [];
  var cat = cats.find(function(c) { return c.slug === slug; }) || null;
  if (cat && typeof setActiveCategory === 'function') {
    setActiveCategory(cat.id);
    if (typeof renderFeedView === 'function') {
      await renderFeedView(window._currentFeedTab || 'latest');
      return;
    }
  }
  if (typeof renderFeedView === 'function') {
    await renderFeedView('latest');
  }
}
