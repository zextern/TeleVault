/* ── collections.js — Collections and folders views ── */

async function renderCollectionsView() {
  if (!Auth.isLoggedIn()) { navigate('/'); openAuthModal('login'); return; }
  const view = $('app-view');
  view.innerHTML = `
    <div class="feed-header">
      <h1 class="feed-title">Collections</h1>
      <button id="new-collection-btn" class="btn btn-primary">+ New Collection</button>
    </div>
    <div id="collections-grid" class="collections-grid">
      <div class="load-more-wrap"><div class="spinner"></div></div>
    </div>
  `;

  $('new-collection-btn').addEventListener('click', () => {
    const title = prompt('Collection name:');
    if (!title) return;
    api.createCollection({ title, is_public: false })
      .then(() => { showToast('Collection created!', 'success'); renderCollectionsView(); })
      .catch(err => showToast(err.message, 'error'));
  });

  try {
    const res = await api.getCollections();
    const items = res?.items || [];
    const grid = $('collections-grid');
    if (!items.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">
        <h3>No collections yet.</h3><p class="text-muted">Create a collection to organize your media.</p>
      </div>`;
      return;
    }
    grid.innerHTML = items.map(c => `
      <div class="collection-card" data-route="/collection/${c.id}">
        <div class="collection-card-cover">
          <div class="collection-card-cover-placeholder">
            <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/></svg>
          </div>
        </div>
        <div class="collection-card-body">
          <div class="collection-card-title">${escHtml(c.title)}</div>
          <div class="collection-card-meta">
            <span>${c.item_count || 0} items</span>
            <span class="badge ${c.is_public ? 'badge-success' : 'badge-neutral'}">${c.is_public ? 'Public' : 'Private'}</span>
          </div>
        </div>
      </div>
    `).join('');
  } catch (err) { showToast(err.message, 'error'); }
}

async function renderCollectionDetail(collectionId) {
  const view = $('app-view');
  view.innerHTML = `<div class="load-more-wrap"><div class="spinner"></div></div>`;
  try {
    const res = await api.getCollectionItems(collectionId, 1);
    const col = res.collection;
    view.innerHTML = `
      <div class="feed-header">
        <div>
          <h1 class="feed-title">${escHtml(col.title)}</h1>
          <p class="text-muted">${col.item_count || 0} items · ${col.is_public ? 'Public' : 'Private'}</p>
        </div>
        <div style="display:flex;gap:8px">
          <button class="btn btn-ghost btn-sm" id="col-visibility-btn">${col.is_public ? 'Make Private' : 'Make Public'}</button>
          <button class="btn btn-danger btn-sm" id="col-delete-btn">Delete Collection</button>
        </div>
      </div>
      <div id="col-grid" class="feed-grid"></div>
      <div class="empty-state hidden" id="col-empty"><h3>This collection is empty.</h3></div>
    `;

    $('col-delete-btn').addEventListener('click', async () => {
      if (!confirm('Delete this collection?')) return;
      try {
        await api.deleteCollection(collectionId);
        showToast('Collection deleted.', 'default');
        navigate('/collections');
      } catch (err) { showToast(err.message, 'error'); }
    });

    $('col-visibility-btn').addEventListener('click', async () => {
      try {
        await api.updateCollection(collectionId, { is_public: !col.is_public });
        showToast('Updated.', 'success');
        renderCollectionDetail(collectionId);
      } catch (err) { showToast(err.message, 'error'); }
    });

    const items = res.items || [];
    if (!items.length) { $('col-empty').classList.remove('hidden'); return; }
    const grid = $('col-grid');
    const frag = document.createDocumentFragment();
    items.forEach(item => {
      const div = document.createElement('div');
      div.innerHTML = mediaCardHtml(item);
      frag.appendChild(div.firstElementChild);
    });
    grid.appendChild(frag);
    observeReveal(grid.querySelectorAll('.feed-card'));
  } catch (err) {
    view.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function renderFoldersView() {
  if (!Auth.isLoggedIn()) { navigate('/'); openAuthModal('login'); return; }
  const view = $('app-view');
  view.innerHTML = `
    <div class="feed-header">
      <h1 class="feed-title">Folders</h1>
      <button id="new-folder-btn" class="btn btn-primary">+ New Folder</button>
    </div>
    <div id="folders-list"></div>
  `;

  $('new-folder-btn').addEventListener('click', () => {
    const name = prompt('Folder name:');
    if (!name) return;
    api.createFolder({ name })
      .then(() => { showToast('Folder created!', 'success'); renderFoldersView(); })
      .catch(err => showToast(err.message, 'error'));
  });

  try {
    const res = await api.getFolders();
    const folders = res?.items || [];
    const listEl = $('folders-list');
    if (!folders.length) {
      listEl.innerHTML = `<div class="empty-state"><h3>No folders yet.</h3><p class="text-muted">Create folders to organize your media.</p></div>`;
      return;
    }
    listEl.innerHTML = folders.map(f => `
      <div class="card" style="padding:16px;margin-bottom:12px;display:flex;align-items:center;gap:16px;cursor:pointer" data-route="/folder/${f.id}">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="var(--accent-400)" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
        <div style="flex:1">
          <div style="font-weight:600;color:var(--text-100)">${escHtml(f.name)}</div>
        </div>
        <button class="btn btn-danger btn-sm folder-delete-btn" data-folder-id="${f.id}">Delete</button>
      </div>
    `).join('');

    listEl.querySelectorAll('.folder-delete-btn').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (!confirm('Delete this folder?')) return;
        try {
          await api.deleteFolder(parseInt(btn.dataset.folderId));
          showToast('Folder deleted.', 'default');
          renderFoldersView();
        } catch (err) { showToast(err.message, 'error'); }
      });
    });
  } catch (err) { showToast(err.message, 'error'); }
}
